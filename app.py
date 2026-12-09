# -*- coding: utf-8 -*-
"""Streamlit 3-tab visual workbench for SmartHMI-TestAgent."""

import json
from pathlib import Path
import subprocess
import sys
import urllib.request
import streamlit as st

from ai_engine.case_generator import generate_test_cases, render_pytest_skeleton
from ai_engine.llm_client import DEFAULT_BASE_URL, DEFAULT_MODEL, LLMClient, LLMConfig
from ai_engine.log_diagnoser import diagnose_failure
from ai_engine.rag_store import LocalRagStore


PROJECT_ROOT = Path(__file__).resolve().parent
ARTIFACTS_DIR = PROJECT_ROOT / "artifacts"
SAMPLE_FAILURE = PROJECT_ROOT / "data" / "sample_failure.json"

PRESET_REQUIREMENTS = {
    "储液罐液位调节与水泵开关联动": (
        "工业 Web HMI 储液罐监控面板包含：\n"
        "1. 0~100% 垂直调节滑块，拖动后储液罐蓝色液柱、数字读数与圆形仪表盘需同步更新；\n"
        "2. 水泵启停开关，开启后阀门变色激活、管道出现水流动画且水泵叶轮旋转；\n"
        "3. 画面需通过无 DOM 视觉识别点击以及静态区域 SSIM 回归对比，不得出现 ##.## 断链符号。"
    ),
    "工业温度阈值设置与超限告警": (
        "设备参数配置界面包含温度上限输入框（允许范围 0.0~120.0℃）、保存按钮与超限红色告警指示灯。\n"
        "输入超限值或非法字符时需拦截提示，达到设定上限时触发红灯告警并写入系统日志。"
    ),
}


def check_fuxa_alive(url: str = "http://localhost:1881") -> bool:
    try:
        with urllib.request.urlopen(f"{url.rstrip('/')}/api/project", timeout=2) as resp:
            return resp.status == 200
    except Exception:
        return False


def main() -> None:
    st.set_page_config(page_title="SmartHMI-TestAgent Workbench", layout="wide")
    st.title("SmartHMI-TestAgent · 工业 HMI 智能自动化测试工作台")
    st.caption("Pytest + Playwright (POM) + OpenCV 无 DOM 视觉校验 + Zhipu GLM / RAG 智能诊断")

    env_cfg = LLMConfig.from_env(PROJECT_ROOT)

    with st.sidebar:
        st.header("环境与模型配置")
        fuxa_ok = check_fuxa_alive()
        if fuxa_ok:
            st.success("FUXA 靶场在线 (http://localhost:1881)")
        else:
            st.warning("FUXA 靶场未启动（离线单元测试仍可运行）")

        st.divider()
        api_key = st.text_input(
            "LLM API Key（智谱 / OpenAI 兼容）",
            value=env_cfg.api_key,
            type="password",
            help="优先从根目录 .env 读取；留空则自动使用本地离线 Mock + 真实 RAG。",
        )
        base_url = st.text_input("Base URL", value=env_cfg.base_url or DEFAULT_BASE_URL)
        model_name = st.text_input("Model ID", value=env_cfg.model or DEFAULT_MODEL)
        force_mock = st.checkbox("强制使用离线 Mock 模式（不消耗 Token）", value=False)

        client = LLMClient(LLMConfig(api_key=api_key.strip(), base_url=base_url.strip(), model=model_name.strip()))
        if client.is_live and not force_mock:
            st.info(f"大模型模式：Live ({client.config.model})")
        else:
            st.info("大模型模式：Offline Mock + 本地 TF-IDF RAG")

    tab1, tab2, tab3 = st.tabs([
        "1. AI 测试用例生成",
        "2. HMI 自动化与视觉回归",
        "3. AI 失败日志诊断 (RAG)",
    ])

    # === Tab 1: AI Test Case Generation ===
    with tab1:
        preset_name = st.selectbox("选择预设工业 HMI 需求模板", list(PRESET_REQUIREMENTS.keys()))
        req_text = st.text_area("输入或修改 HMI 功能需求描述", value=PRESET_REQUIREMENTS[preset_name], height=140)

        if st.button("生成结构化测试用例与 Pytest 骨架", type="primary"):
            with st.spinner("正在调用 AI 生成结构化测试计划..."):
                try:
                    plan, source = generate_test_cases(req_text, client=client, force_mock=force_mock)
                    st.success(f"生成成功！推理模式：{source} | 功能模块：{plan.feature_name}")
                    st.write(f"**测试策略概述**：{plan.summary}")

                    table_rows = [
                        {
                            "编号": tc.case_id,
                            "类型": tc.category,
                            "优先级": tc.priority,
                            "用例标题": tc.title,
                            "步骤": " → ".join(tc.steps),
                            "预期结果": tc.expected_result,
                        }
                        for tc in plan.cases
                    ]
                    st.dataframe(table_rows, use_container_width=True, hide_index=True)

                    col_a, col_b = st.columns(2)
                    with col_a:
                        st.subheader("Pytest 可编辑骨架代码")
                        st.code(render_pytest_skeleton(plan), language="python")
                    with col_b:
                        st.subheader("Pydantic 结构化 JSON 输出")
                        st.json(plan.model_dump())
                except Exception as exc:
                    st.error(f"生成失败：{exc}")

    # === Tab 2: Automation & Visual Regression Runner ===
    with tab2:
        st.write("在当前环境中一键触发 Pytest 测试套件，并查看阶段 3 生成的视觉匹配与异常标红图像。")
        c1, c2, c3, c4 = st.columns(4)
        marker_cmd = None
        if c1.button("运行离线单元测试 (unit)"):
            marker_cmd = ["-m", "unit"]
        if c2.button("运行冒烟测试 (smoke)"):
            marker_cmd = ["-m", "smoke"]
        if c3.button("运行视觉校验 (visual)"):
            marker_cmd = ["-m", "visual"]
        if c4.button("运行全量测试 (全部 14 条)", type="primary"):
            marker_cmd = []

        if marker_cmd is not None:
            cmd = [sys.executable, "-m", "pytest", "-v", *marker_cmd]
            with st.spinner(f"正在执行：{' '.join(cmd)}"):
                proc = subprocess.run(
                    cmd,
                    cwd=str(PROJECT_ROOT),
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                )
            if proc.returncode == 0:
                st.success("测试执行全部通过！")
            else:
                st.error(f"测试存在失败（退出码 {proc.returncode}），可前往 Tab 3 查看自动抓取的失败现场诊断。")
            st.code(proc.stdout + ("\n" + proc.stderr if proc.stderr else ""), language="text")

        st.divider()
        st.subheader("阶段 3 OpenCV 视觉校验产物预览")
        col_v1, col_v2 = st.columns(2)
        match_img = ARTIFACTS_DIR / "visual_switch_match.png"
        diff_img = ARTIFACTS_DIR / "visual_ssim_anomaly_diff.png"
        with col_v1:
            if match_img.exists():
                st.image(str(match_img), caption="无 DOM 模板匹配定位结果 (visual_switch_match.png)")
            else:
                st.info("暂无模板匹配调试图，点击上方「运行视觉校验 (visual)」即可生成。")
        with col_v2:
            if diff_img.exists():
                st.image(str(diff_img), caption="SSIM 画面差异红框标定结果 (visual_ssim_anomaly_diff.png)")
            else:
                st.info("暂无 SSIM 差异对比图，点击上方「运行视觉校验 (visual)」即可生成。")

    # === Tab 3: RAG Failure Log Diagnoser ===
    with tab3:
        fail_files = sorted(ARTIFACTS_DIR.glob("*_fail.json")) if ARTIFACTS_DIR.exists() else []
        options = [str(p) for p in fail_files]
        if SAMPLE_FAILURE.exists():
            options.append(str(SAMPLE_FAILURE))

        selected_file = st.selectbox(
            "选择失败现场 JSON（自动读取 artifacts/*_fail.json 或内置示例）",
            options=options if options else ["(无可用 JSON)"],
        )
        custom_tb = st.text_area("或直接粘贴一段报错 Traceback / 日志进行即时诊断（留空则读取上方选中文件）", height=110)

        if st.button("启动 RAG 检索 + AI 根因诊断", type="primary"):
            try:
                if custom_tb.strip():
                    payload = {
                        "test_name": "custom_pasted_failure",
                        "url": "http://localhost:1881/",
                        "page_errors": [],
                        "console_logs": [],
                        "traceback": custom_tb.strip(),
                    }
                else:
                    payload = json.loads(Path(selected_file).read_text(encoding="utf-8"))

                rag_store = LocalRagStore()
                with st.spinner("正在检索本地故障知识库并生成诊断报告..."):
                    report, chunks, source = diagnose_failure(
                        payload,
                        rag_store=rag_store,
                        client=client,
                        top_k=3,
                        force_mock=force_mock,
                    )

                st.success(f"诊断完成！模式：{source} | 置信度：{report.confidence.upper()}")
                st.markdown(f"**故障摘要**：{report.summary}")
                st.markdown(f"**疑似根因**：{report.suspected_root_cause}")
                st.markdown("**排查与修复建议**：")
                for item in report.action_items:
                    st.write(f"- {item}")

                st.subheader("本地故障知识库 Top-3 召回依据")
                for ch in chunks:
                    with st.expander(f"[{ch.doc.doc_id}] {ch.doc.title}（相似度 {ch.score:.3f}）"):
                        st.write(f"**分类**：{ch.doc.category}")
                        st.write(f"**典型症状**：{ch.doc.symptoms}")
                        st.write(f"**根因**：{ch.doc.root_cause}")
                        st.write(f"**方案**：{ch.doc.solution}")

                shot_path = payload.get("screenshot_path", "")
                if shot_path and Path(shot_path).exists():
                    st.image(shot_path, caption="失败瞬间自动保存的页面截图")
            except Exception as exc:
                st.error(f"诊断出错：{exc}")


if __name__ == "__main__":
    main()

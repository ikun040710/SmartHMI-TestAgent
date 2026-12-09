# -*- coding: utf-8 -*-
"""Structured LLM test-case generator with Pydantic validation and Pytest skeleton renderer."""

import re
from typing import List, Literal, Tuple
from pydantic import BaseModel, Field

from ai_engine.llm_client import LLMClient


class GeneratedTestCase(BaseModel):
    """Single structured test case schema produced by the LLM."""

    case_id: str = Field(..., description="如 TC-001")
    title: str
    category: Literal["smoke", "functional", "boundary", "negative", "visual"]
    priority: Literal["P0", "P1", "P2"]
    preconditions: List[str]
    steps: List[str]
    expected_result: str


class TestSuitePlan(BaseModel):
    """Complete structured test suite plan for an HMI feature requirement."""

    feature_name: str
    summary: str
    cases: List[GeneratedTestCase]


SYSTEM_PROMPT = """你是一位资深工业自动化软件（HMI/SCADA）测试架构师。
请根据用户提供的 HMI 功能需求，生成结构化测试用例集合，覆盖正常功能、边界值、异常/非法输入以及视觉校验（如适用）。
必须严格输出合法 JSON 对象，字段结构如下：
{
  "feature_name": "功能模块名称",
  "summary": "一句话测试策略概述",
  "cases": [
    {
      "case_id": "TC-001",
      "title": "用例标题",
      "category": "smoke | functional | boundary | negative | visual 五选一",
      "priority": "P0 | P1 | P2 三选一",
      "preconditions": ["前置条件1"],
      "steps": ["步骤1", "步骤2"],
      "expected_result": "明确可断言的预期结果"
    }
  ]
}
请至少生成 4 条高质量用例，不要输出除 JSON 以外的多余文字。"""


def _build_mock_suite(requirement_text: str) -> dict:
    """Deterministic structured fallback used when running in offline/CI mock mode."""
    snippet = requirement_text.strip().splitlines()[0][:40] if requirement_text.strip() else "HMI 参数监控面板"
    return {
        "feature_name": f"{snippet}（离线推理示例）",
        "summary": "覆盖基础加载、正常数值联动、0/100 极值边界、非法输入拦截及视觉渲染一致性校验。",
        "cases": [
            {
                "case_id": "TC-001",
                "title": "验证 HMI 监控页面加载正常且无通信断链符号 ##.##",
                "category": "smoke",
                "priority": "P0",
                "preconditions": ["FUXA 服务已启动且加载 FuxaServer 模拟设备"],
                "steps": ["打开 http://localhost:1881", "等待实时遥测数值渲染完成", "检查浏览器 Console 无 JS Error"],
                "expected_result": "页面正常显示有效数值（非 ##.##），且无 pageerror 报错",
            },
            {
                "case_id": "TC-002",
                "title": "验证正常工况下设定参数与液位/仪表及水泵开关联动",
                "category": "functional",
                "priority": "P0",
                "preconditions": ["HMI 处于初始就绪状态，水泵默认关闭"],
                "steps": ["将水泵开关切换为 ON", "将滑块拖动至 60%", "观察阀门颜色、管道动画与液位读数"],
                "expected_result": "阀门激活变色、管道开始流动、液位读数与仪表盘同步收敛至 60±3",
            },
            {
                "case_id": "TC-003",
                "title": "验证参数设定最小值 0% 与最大值 100% 边界行为",
                "category": "boundary",
                "priority": "P0",
                "preconditions": ["HMI 运行正常"],
                "steps": ["分别设置滑块至 0% 与 100%", "读取水箱数值与填充柱高度"],
                "expected_result": "0% 时液位柱高度归零，100% 时液位柱满格且无溢出异常",
            },
            {
                "case_id": "TC-004",
                "title": "验证异常输入或超限阈值触发告警且不崩溃",
                "category": "negative",
                "priority": "P1",
                "preconditions": ["HMI 运行正常"],
                "steps": ["尝试输入超限值或负数（如 -10 / 999）", "检查系统校验提示与后台日志"],
                "expected_result": "系统拦截非法数值或触发超限告警，页面不出现未捕获异常",
            },
            {
                "case_id": "TC-005",
                "title": "验证无 DOM 视觉识别点击与 SSIM 画面回归无异常偏移",
                "category": "visual",
                "priority": "P1",
                "preconditions": ["已采集基准图与控件模板"],
                "steps": ["使用模板匹配定位开关并执行坐标点击", "连续 3 帧防抖比对静态区域 SSIM"],
                "expected_result": "模板匹配分 >= 0.80 且 3 帧防抖 SSIM >= 0.985",
            },
        ],
    }


def generate_test_cases(
    requirement_text: str,
    client: LLMClient,
    force_mock: bool = False,
) -> Tuple[TestSuitePlan, str]:
    """Generate a Pydantic-validated TestSuitePlan from natural language requirements."""
    user_prompt = f"以下是待测工业 HMI 功能需求：\n\n{requirement_text.strip()}"
    raw_dict, source = client.chat_json(
        system_prompt=SYSTEM_PROMPT,
        user_prompt=user_prompt,
        fallback_builder=lambda: _build_mock_suite(requirement_text),
        force_mock=force_mock,
    )
    plan = TestSuitePlan.model_validate(raw_dict)
    return plan, source


def render_pytest_skeleton(plan: TestSuitePlan) -> str:
    """Render a runnable Pytest skeleton script from a TestSuitePlan."""
    lines: List[str] = [
        "# -*- coding: utf-8 -*-",
        f'"""Auto-generated Pytest skeleton for: {plan.feature_name}"""',
        "",
        "import pytest",
        "",
        "",
    ]

    for idx, tc in enumerate(plan.cases, start=1):
        safe_id = re.sub(r"[^a-z0-9]+", "_", tc.case_id.lower()).strip("_") or f"case_{idx}"
        marker = "e2e" if tc.category in ("functional", "negative") else tc.category
        lines.append(f"@pytest.mark.{marker}")
        lines.append(f"def test_{safe_id}_{idx}(hmi_page):")
        lines.append(f'    """[{tc.priority}] {tc.case_id}: {tc.title}"""')
        for pre in tc.preconditions:
            lines.append(f"    # Precondition: {pre}")
        for step_i, step in enumerate(tc.steps, start=1):
            lines.append(f"    # Step {step_i}: {step}")
        lines.append(f"    # Expected: {tc.expected_result}")
        lines.append("    assert hmi_page.get_tank_value() >= 0.0")
        lines.append("")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"

# SmartHMI-TestAgent

> **AI-Powered Industrial Web HMI Automation & Visual Testing Prototype**  
> 基于 **Pytest + Playwright (POM) + OpenCV + 大模型 API / RAG + Streamlit** 的工业 Web HMI 智能自动化测试原型。

---

## 核心能力与架构

针对工业 HMI 界面控件复杂、部分 SVG/画布元素难以依赖 DOM 定位、动态图表导致传统截图对比误报（Flaky）及失败日志人工排查耗时痛点，构建端到端智能测试闭环：

1. **POM 自动化测试底座（Playwright + Pytest）**：封装页面对象模型与显式等待（解决 SVG `textContent` 读取与 `noUiSlider` 初始化竞态），支持参数化数据驱动、极值边界测试及失败自动保存全屏截图 + 现场日志 JSON。
2. **OpenCV 无 DOM 视觉校验与多帧防抖**：
   - `matchTemplate`（支持 `CLAHE` 低对比度增强开关）实现 **0 DOM 依赖**控件坐标盲点；
   - `SSIM` 结构相似度回归对比 + HSV 液位/开关颜色空间核验，自动框出差异区域；
   - 连续 3 帧防抖确认机制，屏蔽动画过渡或刷新瞬间的误报。
3. **LLM 用例生成 & 轻量 RAG 根因诊断**：
   - 兼容智谱 `BigModel (glm-4-flash)` / DeepSeek / OpenAI SDK，通过 Pydantic 强约束输出结构化 JSON 用例并一键渲染 `Pytest` 骨架；
   - 基于本地工业故障知识库（TF-IDF RAG）结合 Traceback 与浏览器 Console 日志，自动输出高可信度根因定位与修复建议；内置离线 Mock 兜底保障 CI 零 Token 稳定运行。
4. **可视化工作台与 CI 流水线**：内置 3-Tab `Streamlit` 演示台与 `GitHub Actions` 自动回归测试。

### 目录结构
```text
SmartHMI-TestAgent/
├── ai_engine/                  # 大模型客户端、TF-IDF RAG 检索、用例生成与日志诊断
├── config/settings.yaml        # 测试环境与超时配置
├── data/
│   ├── baselines/              # SSIM 基准截图
│   ├── docs/                   # 本地 HMI 故障知识库 JSON
│   ├── templates/              # OpenCV 控件模板截图
│   └── sample_failure.json     # 失败现场示例
├── pages/                      # Playwright POM 页面对象层
├── target_hmi/                 # FUXA 免硬件实时联动工程生成脚本
├── tests/                      # 14 条自动化测试（smoke / e2e / boundary / visual / unit）
├── vision/                     # OpenCV 模板匹配、SSIM 对比、HSV 检测与多帧防抖
├── .github/workflows/ci.yml    # GitHub Actions CI 流水线
├── .env.example                # 大模型 API Key 环境变量模板
└── app.py                      # Streamlit 3-Tab 可视化交互工作台
```

---

## 快速上手

### 1. 激活环境并配置智谱 API Key
```bat
conda activate smarthmi
cd /d D:\train\SmartHMI-TestAgent
copy .env.example .env
```
用记事本或 VS Code 打开 `.env`，将 `LLM_API_KEY` 替换为你的智谱 API Key（默认配置 `https://open.bigmodel.cn/api/paas/v4/` 与 `glm-4-flash`）。

### 2. 运行测试套件（确保 FUXA 正在 `http://localhost:1881` 运行）
- **仅跑离线单元测试（无需 FUXA 与 API Key）**：`pytest -m unit -v`
- **运行全量 14 条测试**：`pytest -v`
- **有界面慢放跑视觉测试**：`pytest -m visual -v --headed --slowmo 300`

### 3. 启动 Streamlit 可视化交互工作台
```bat
streamlit run app.py
```
浏览器打开提示地址，即可体验 **AI 用例生成**、**一键跑自动化与视觉对比**、**RAG 失败日志根因诊断** 三大功能。

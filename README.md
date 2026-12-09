# SmartHMI-TestAgent

基于 **Pytest + Playwright (POM) + OpenCV + LLM** 的工业 Web HMI 智能自动化测试原型项目。

## 当前进度：阶段 2 & 阶段 3（POM 自动化 + OpenCV 无 DOM 视觉校验已就绪）

### 目录说明
- `target_hmi/generate_and_load_demo.py`：将 FUXA 官方演示工程中的离线西门子 S7 设备替换为内置内存模拟设备 `FuxaServer`，实现无硬件 PLC 下的全画面实时联动。
- `config/settings.yaml`：测试环境地址、超时与截图/报告目录配置。
- `pages/base_page.py` & `pages/hmi_panel_page.py`：POM（Page Object Model）页面封装层，隔离元素定位与测试用例逻辑，使用显式等待替代硬编码 `sleep`。
- `vision/matcher.py`：基于 `CLAHE` 局部对比度增强 + OpenCV `matchTemplate` 的无 DOM 控件视觉定位与坐标点击模块。
- `vision/anomaly_detector.py`：基于 `SSIM` 结构相似度的画面回归比对与差异轮廓标红模块，以及基于 HSV 颜色空间的液位/开关视觉状态校验。
- `vision/debounce.py`：多帧连续采样防抖确认模块，抑制画面过渡或刷新瞬间引发的 Flaky 误报。
- `vision/capture_assets.py`：从运行中的 FUXA 自动采集控件模板与基准截图，保存在 `data/`。
- `tests/conftest.py`：Pytest 全局夹具与失败钩子（用例一旦失败，自动保存失败全屏截图与包含 Console 日志 / JS 报错 / Traceback 的 JSON 现场文件到 `artifacts/`）。
- `tests/test_hmi_controls.py`：阶段 2 冒烟测试、开关联动 E2E 测试、滑块参数化数据驱动测试与 `0% / 100%` 边界测试。
- `tests/test_hmi_visual.py`：阶段 3 纯视觉定位点击、液位 HSV 核验、SSIM 正常回归与异常差异标红测试。

## 快速运行

1. 确保本地 FUXA 正在 `http://localhost:1881` 运行，并激活 `smarthmi` 环境：
   ```bat
   conda activate smarthmi
   cd /d D:\train\SmartHMI-TestAgent
   ```

2. （可选）重新采集视觉模板与基准图：
   ```bat
   python -m vision.capture_assets
   ```

3. 运行自动化测试：
   - **全量测试（11 条）**：`pytest -v`
   - **仅跑阶段 3 视觉测试**：`pytest -m visual -v`
   - **有界面慢放观察浏览器动作**：`pytest -v --headed --slowmo 300`

4. 查看报告与视觉调试图：
   - 可视化测试报告：`reports\report.html`
   - 视觉匹配框与 SSIM 异常标红对比图：`artifacts\visual_switch_match.png`、`artifacts\visual_ssim_anomaly_diff.png`

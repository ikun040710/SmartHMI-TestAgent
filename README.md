# SmartHMI-TestAgent

基于 **Pytest + Playwright (POM) + OpenCV + LLM** 的工业 Web HMI 智能自动化测试原型项目。

## 当前进度：阶段 2（Pytest + Playwright POM 自动化底座已就绪）

### 目录说明
- `target_hmi/generate_and_load_demo.py`：将 FUXA 官方演示工程中的离线西门子 S7 设备替换为内置内存模拟设备 `FuxaServer`，实现无硬件 PLC 下的全画面实时联动。
- `config/settings.yaml`：测试环境地址、超时与截图/报告目录配置。
- `pages/base_page.py` & `pages/hmi_panel_page.py`：POM（Page Object Model）页面封装层，隔离元素定位与测试用例逻辑，使用显式等待替代硬编码 `sleep`。
- `tests/conftest.py`：Pytest 全局夹具与失败钩子（用例一旦失败，自动保存失败全屏截图与包含 Console 日志 / JS 报错 / Traceback 的 JSON 现场文件到 `artifacts/`，供后续大模型日志诊断使用）。
- `tests/test_hmi_controls.py`：冒烟测试、开关联动 E2E 测试、滑块参数化数据驱动测试与 0%/100% 边界测试。

## 快速运行

1. 确保本地 FUXA 正在 `http://localhost:1881` 运行，并激活 `smarthmi` 环境：
   ```bat
   conda activate smarthmi
   cd /d D:\train\SmartHMI-TestAgent
   ```

2. 加载免硬件实时联动工程（仅需执行一次或重置初始状态时运行）：
   ```bat
   python target_hmi\generate_and_load_demo.py
   ```

3. 运行自动化测试：
   - **无头模式（默认）**：`pytest -v`
   - **有界面模式（看着浏览器自动点开关、拖滑块）**：`pytest -v --headed --slowmo 300`
   - **只跑冒烟或边界用例**：`pytest -m smoke` 或 `pytest -m boundary`

4. 查看可视化测试报告：打开 `reports\report.html`。

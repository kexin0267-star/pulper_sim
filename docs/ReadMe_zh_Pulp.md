# IndusSim 快速入门

## 前置条件

1. 安装 Python 3.10+ 并创建/激活虚拟环境（可选但推荐）。
2. 从仓库根目录安装项目依赖：
   ```bash
   pip install -r requirements.txt
   ```

## 1. 使用正确的输入文件运行仿真

1. 在 `IndusSim/input/` 下准备必须的 JSON 输入：
   - `device_info.json` - 定义工厂内所有打浆机、储罐、链接以及默认链接。
   - `scenario_config_<ScenarioName>.json` - 列出当前仿真参与的设备。`<ScenarioName>` 需要与 `IndusSim/run_sim.py` 中选择的 `Scenario` 枚举一致。
2. 在 `IndusSim/config/duration.json` 设置仿真开始/结束时间。必须是合法的 ISO 字符串，例如 "2025-01-01T00:00:00"。
3. 编辑 `IndusSim/run_sim.py` 内的 `scenario = Scenario.<Name>` 选择要运行的场景，并确保存在对应的 `scenario_config_<Name>.json` 文件。
4. 在仓库根目录启动仿真：
   ```bash
   python IndusSim/run_sim.py
   ```
   这会加载时长和输入文件，运行 `SimManager`，并在 `IndusSim/output/` 写出合并的储罐/打浆机日志（例如 `tank_recorder_<scenario>_<timestamp>.csv` 以及 `current_scenario.json`）。

## 2. 启动 Streamlit 仪表板

1. 确保至少运行过一次仿真，使 `IndusSim/output/` 下存在 `tank_recorder_*.csv`。
2. 在仓库根目录启动 Streamlit：
   ```bash
   python -m streamlit run IndusSim/ui_factory/main.py
   ```
3. 在 Streamlit 侧边栏选择要分析的罐记录 CSV。使用仪表板标签页查看：
   - 储罐级别趋势（静态）。
   - 自动播放或单步模式的柱状动画（可在侧边栏切换）。
   - 原始记录数据和汇总统计。
4. 可选：切换到侧边栏的“Scenario Config & Run”页面，直接编辑场景 JSON 并触发仿真。

## 仿真假设

- 当多个罐共享同一来源且来源量不足以满足全部罐时，分配采用贪心策略：最先扫描/关联的罐优先从来源取料，后续罐可能获得较少或无法获得。

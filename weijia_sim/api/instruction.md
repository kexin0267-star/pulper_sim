# WeijiaSim Data Requirement Instruction

| 模块              | 字段英文名                           | 中文名        | 类型    | 示例   | 说明                      | 受理方 |
|-----------------|---------------------------------|------------|-------|------|-------------------------|-----|
| 折叠机（Folder）     | `generation_interval`           | 产生间隔       | float | 1.00 | 折叠机产出物料的时间间隔 / 节拍       |     |
| 外循环（Outer Loop） | `total_slots`                   | 总槽位数       | int   | 15   | 外循环料架总位置数               |     |
| 外循环（Outer Loop） | `init_quantity`                 | 初始数量       | int   | 9    | 仿真开始时外循环内已有数量           |     |
| 外循环（Outer Loop） | `max_quantity`                  | 最大容量       | int   | 13   | 外循环业务允许的最大占用数           |     |
| 外循环（Outer Loop） | `min_quantity`                  | 外循环 0% 的基数 | int   | 1    | 用于定义外循环容量百分比计算时的 0% 基准值 |     |
| 外循环（Outer Loop） | `pickup_position_to_inner_loop` | 到内循环抓取位置   | int   | 10   | 内循环从外循环取料的位置编号          |     |
| 内循环（Inner Loop） | `total_slots`                   | 总槽位数       | int   | 19   | 内循环总位置数                 |     |
| 内循环（Inner Loop） | `roll_length_slots`             | 卷长         | int   | 25   | 单卷对应的离散长度参数             |     |
| 内循环（Inner Loop） | `rotate_interval`               | 旋转间隔       | float | 2.00 | 内循环每次旋转的时间间隔            |     |


## Simulation API (FastAPI)

提供本地 HTTP API，方便后端同学调用仿真。

### 1) 启动服务

在仓库根目录运行：

```bash
python -m uvicorn weijia_sim.api.main:app --host 0.0.0.0 --port 8000
```

### Host binding (`--host`) 说明

- `--host 127.0.0.1`：仅监听本机回环地址，只能本机访问。
- `--host 0.0.0.0`：监听本机所有 IPv4 网卡地址；同一局域网/Wi-Fi 设备可通过你的局域网 IP 访问（例如 `http://192.168.12.20:8000`），前提是防火墙允许。
- `0.0.0.0` 不等于“直接暴露到公网”。是否能被公网访问，取决于路由器/NAT/防火墙策略。

浏览器打开（Swagger）：

- `http://127.0.0.1:8000/docs`

### 2) 常用接口

- `GET /health`
- `GET /scenarios`（列出 `weijia_sim/input/` 下可用的场景 JSON）
- `GET /scenarios/{scenario_id}/runs`（列出该场景可用的 `run_id`）
- `POST /simulate`（运行一次仿真并导出结果文件）

### 3) 调用示例（PowerShell）

说明：Windows PowerShell 里 `curl` 是 `Invoke-WebRequest` 的别名，建议用 `Invoke-RestMethod`。

```powershell
Invoke-RestMethod -Method Post "http://127.0.0.1:8000/simulate" `
  -ContentType "application/json" `
  -Body '{"scenario_id":"s_multi_4_real_rate_change"}'
```

快速烟测（更短的仿真时间）：

```powershell
Invoke-RestMethod -Method Post "http://127.0.0.1:8000/simulate" -ContentType "application/json" -Body '{"scenario_id":"s_multi_4_real_rate_change"}'
```

返回值里包含 `out_dir` 和 `files`；默认输出目录：

- `weijia_sim/api_output/<scenario_id>/<run_id>/<timestamp>/`

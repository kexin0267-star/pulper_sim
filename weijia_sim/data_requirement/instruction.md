# WeijiaSim Data Requirement Instruction

| 模块              | 字段英文名                           | 中文名        | 类型    | 示例   | 说明                      | 受理方 |
| --------------- | ------------------------------- | ---------- | ----- | ---- | ----------------------- | --- |
| 折叠机（Folder）     | `generation_interval`           | 产生间隔       | float | 1.00 | 折叠机产出物料的时间间隔 / 节拍       |     |
| 外循环（Outer Loop） | `total_slots`                   | 总槽位数       | int   | 15   | 外循环料架总位置数               |     |
| 外循环（Outer Loop） | `init_quantity`                 | 初始数量       | int   | 9    | 仿真开始时外循环内已有数量           |     |
| 外循环（Outer Loop） | `max_quantity`                  | 最大容量       | int   | 13   | 外循环业务允许的最大占用数           |     |
| 外循环（Outer Loop） | `min_quantity`                  | 外循环 0% 的基数 | int   | 1    | 用于定义外循环容量百分比计算时的 0% 基准值 |     |
| 外循环（Outer Loop） | `pickup_position_to_inner_loop` | 到内循环抓取位置   | int   | 10   | 内循环从外循环取料的位置编号          |     |
| 内循环（Inner Loop） | `total_slots`                   | 总槽位数       | int   | 19   | 内循环总位置数                 |     |
| 内循环（Inner Loop） | `roll_length_slots`             | 卷长         | int   | 25   | 单卷对应的离散长度参数             |     |
| 内循环（Inner Loop） | `rotate_interval`               | 旋转间隔       | float | 2.00 | 内循环每次旋转的时间间隔            |     |

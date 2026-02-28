# Fields: 单站迁移方案

## 必填字段与提问顺序

| 优先级 | 字段 | 提问示例 |
|--------|------|---------|
| 1 | site_name | "这次迁移的站点名称是？" |
| 2 | device_model | "设备型号是什么？" → 收到后调用 get_device_template |
| 3 | port_dimension | "这个站点有几个维度需要割接？" |
| 4 | pre_config_done | "新网元的基本配置和交叉配置，提前预配置好了吗？" |
| 5 | cutover_window | "割接窗口定在哪天，几点开始？" |
| 6 | rollback_owner | "回退决策人是谁，联系方式？" |

## 选填字段（缺失时用默认值）

| 字段 | 默认值 |
|------|--------|
| emergency_contact | 同回退决策人 |
| supervision_team | 待现场确认 |
| fiber_type | G.652D单模 |

## 模糊回答处理
追问一次，仍模糊则记录原话标注"待确认"，继续下一字段。

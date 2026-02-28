# Fields: 光层环插 / 上行链路扩容方案

## 必填字段与提问顺序

| 优先级 | 字段 | 提问示例 |
|--------|------|---------|
| 1 | site_name | "这次环插涉及哪个站点？" |
| 2 | device_model | "设备是什么型号？" → 收到后调用 get_device_template |
| 3 | insertion_point | "环插位置在哪段链路上，哪两个节点之间？" |
| 4 | wavelength_count | "需要扩容几个波道？" |
| 5 | upstream_link | "上行链路的对端站点是哪里？" |
| 6 | cutover_window | "割接窗口定在哪天，几点到几点？" |
| 7 | rollback_owner | "回退决策人是谁，联系方式？" |

## 选填字段（缺失时用默认值）

| 字段 | 默认值 |
|------|--------|
| fiber_type | G.652D单模 |
| emergency_contact | 同回退决策人 |
| supervision_team | 待现场确认 |

## 模糊回答处理
追问一次，仍模糊则记录原话标注"待确认"，继续下一字段。

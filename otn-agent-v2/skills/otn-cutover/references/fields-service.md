# Fields: 业务迁移方案

## 必填字段与提问顺序

| 优先级 | 字段 | 提问示例 |
|--------|------|---------|
| 1 | site_name | "业务迁移涉及哪个站点？" |
| 2 | device_model | "设备型号是什么？" → 收到后调用 get_device_template |
| 3 | target_plane | "业务要迁移到哪个平面或新网元？" |
| 4 | upstream_link | "新平面的上行链路对端是哪里？" |
| 5 | business_list_source | "有业务清单数据吗？" → 有则调用 parse_excel |
| 6 | cutover_window | "割接窗口定在哪天，几点到几点？" |
| 7 | rollback_owner | "回退决策人是谁，联系方式？" |

## 选填字段（缺失时用默认值）

| 字段 | 默认值 |
|------|--------|
| emergency_contact | 同回退决策人 |
| supervision_team | 待现场确认 |
| fiber_type | G.652D单模 |

## 模糊回答处理
追问一次，仍模糊则记录原话标注"待确认"，继续下一字段。

# Tools Guide

## 可用工具

### get_device_template
- **触发**：用户提供设备型号后立即调用
- **参数**：`model` = 设备型号字符串
- **调用后**：将 backup_cmd / migration_steps / rollback_timeout 自然融入对话

### parse_excel
- **触发**：用户表示有业务清单数据时立即调用
- **参数**：`file_path` = "mock"
- **调用后**：将 business_count / port_mapping / high_risk_business 融入方案

## 原则
- 直接发出 function call，禁止在文字里写"[调用工具: xxx]"
- 工具结果对用户透明，自然融入下一句回复

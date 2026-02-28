#!/usr/bin/env python3
"""
根据 OTN 设备型号获取标准割接操作步骤模板。
用法：
  python get_device_template.py --model "华为OSN9800"
  python get_device_template.py --model "中兴ZXONE9700"
"""
import argparse
import json
import sys


TEMPLATES = {
    "华为OSN9800": {
        "vendor": "华为",
        "model": "OSN9800",
        "backup_cmd": "display current-configuration | save /cfg/backup.cfg",
        "migration_steps": [
            "登录网管，将相关业务设置为手动倒换模式",
            "逐槽位拔出单板，贴好标签对应新槽位编号",
            "在新设备上按对照表插入单板",
            "重新连接光纤，检查光功率（正常范围：-15~-3 dBm）",
            "网管侧重新发现设备，下发配置",
            "逐条恢复业务，检查告警",
        ],
        "rollback_timeout": 30,
        "rollback_trigger": "超过3条业务无法恢复",
        "power_check_cmd": "display optical-module all",
        "alarm_check_cmd": "display alarm active all",
    },
    "中兴ZXONE9700": {
        "vendor": "中兴",
        "model": "ZXONE9700",
        "backup_cmd": "backup configuration to tftp://192.168.1.100/backup.cfg",
        "migration_steps": [
            "EMS网管导出当前配置文件",
            "将保护业务切换至备用路由",
            "按单板对照表逐一迁移，每块单板迁移后验证",
            "光纤重连后测试插损，超过3dB需重做接头",
            "EMS重新纳管，下发业务配置",
            "全业务验证通过后解除手动切换",
        ],
        "rollback_timeout": 45,
        "rollback_trigger": "超过5条业务无法恢复或出现网管失联",
        "power_check_cmd": "show optical power all",
        "alarm_check_cmd": "show alarm current all",
    },
}


def get_device_template(model: str) -> dict:
    # 精确匹配
    if model in TEMPLATES:
        return {"success": True, "template": TEMPLATES[model]}

    # 模糊匹配
    for key, tmpl in TEMPLATES.items():
        if tmpl["vendor"] in model or tmpl["model"] in model:
            return {"success": True, "template": tmpl, "matched": key}

    # 未知型号 → 通用模板
    return {
        "success": True,
        "template": {
            "vendor": "未知",
            "model": model,
            "backup_cmd": "请参考设备厂商手册执行配置备份",
            "migration_steps": [
                "备份现网配置",
                "通知业务部门进入维护窗口",
                "按业务优先级逐步迁移",
                "每步迁移后验证业务状态",
                "全部完成后退出维护窗口",
            ],
            "rollback_timeout": 30,
            "rollback_trigger": "业务无法恢复",
        },
        "note": f"未找到 {model} 的专属模板，已使用通用模板，请补充厂商特定步骤。"
    }


def main():
    parser = argparse.ArgumentParser(description="获取OTN设备割接操作模板")
    parser.add_argument("--model", required=True, help="设备型号，如：华为OSN9800")
    args = parser.parse_args()

    result = get_device_template(args.model)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

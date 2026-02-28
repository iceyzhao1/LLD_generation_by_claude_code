#!/usr/bin/env python3
"""
解析业务清单 Excel，返回结构化 JSON。
用法：
  python parse_excel.py --file_path mock
  python parse_excel.py --file_path /path/to/business.xlsx
"""
import argparse
import json
import sys
from pathlib import Path


def parse_excel(file_path: str = "mock") -> dict:
    """
    解析业务清单 Excel。
    当前为 mock 实现，替换真实逻辑只需修改此函数，接口不变。
    """
    if file_path == "mock" or not Path(file_path).exists():
        # ── Mock 数据 ──────────────────────────────────────────
        return {
            "success": True,
            "source": file_path,
            "business_count": 12,
            "businesses": [
                {"id": "BIZ-001", "type": "10GE专线",    "client": "XX银行",  "src_port": "1-1-1", "dst_port": "2-1-1", "protection": "1+1"},
                {"id": "BIZ-002", "type": "100GE数据",   "client": "XX政务网", "src_port": "1-1-2", "dst_port": "2-1-2", "protection": "无"},
                {"id": "BIZ-003", "type": "2.5G STM-16", "client": "XX广电",  "src_port": "1-2-1", "dst_port": "2-2-1", "protection": "MSP"},
            ],
            "port_mapping": {
                "原设备槽位1": "新设备槽位2",
                "原设备槽位2": "新设备槽位3",
            },
            "high_risk_business": ["BIZ-002"],
            "summary": "共12条业务，其中1条无保护业务(BIZ-002)需重点关注。"
        }

    # ── 真实 Excel 解析（替换 mock 时启用）─────────────────────
    # import openpyxl
    # wb = openpyxl.load_workbook(file_path)
    # ws = wb.active
    # businesses = []
    # for row in ws.iter_rows(min_row=2, values_only=True):
    #     businesses.append({...})
    # return {"success": True, "businesses": businesses, ...}

    return {"success": False, "error": f"文件不存在: {file_path}"}


def main():
    parser = argparse.ArgumentParser(description="解析业务清单Excel")
    parser.add_argument("--file_path", default="mock", help="Excel文件路径，传mock使用测试数据")
    args = parser.parse_args()

    result = parse_excel(args.file_path)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

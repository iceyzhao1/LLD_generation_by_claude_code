"""
excel_parser.py — 通用 Excel 解析工具
"""
import json
from pathlib import Path


def read_excel(file_path: str, sheet: str = None, max_rows: int = 100) -> dict:
    """
    读取 Excel 文件，返回结构化数据。
    依赖 openpyxl，未安装时返回提示。
    """
    try:
        import openpyxl
    except ImportError:
        return {"success": False, "error": "请先安装 openpyxl: pip install openpyxl"}

    path = Path(file_path)
    if not path.exists():
        return {"success": False, "error": f"文件不存在: {file_path}"}

    try:
        wb = openpyxl.load_workbook(path, data_only=True)
        ws = wb[sheet] if sheet and sheet in wb.sheetnames else wb.active

        headers = [str(c.value or "").strip() for c in next(ws.iter_rows(max_row=1))]
        rows = []
        for row in ws.iter_rows(min_row=2, max_row=max_rows + 1, values_only=True):
            if all(v is None for v in row):
                continue
            rows.append(dict(zip(headers, [str(v or "").strip() for v in row])))

        return {
            "success": True,
            "file": str(path.name),
            "sheet": ws.title,
            "row_count": len(rows),
            "headers": headers,
            "rows": rows,
        }
    except Exception as e:
        return {"success": False, "error": str(e)}

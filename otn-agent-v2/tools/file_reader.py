"""
file_reader.py — 通用文件读取工具
"""
import json
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent.parent


def read_file(path: str) -> str:
    """读取文本文件内容，路径相对于项目根目录"""
    full = PROJECT_ROOT / path
    if full.exists():
        return full.read_text(encoding="utf-8")
    return f"[错误] 文件不存在: {path}"


def list_dir(path: str = ".") -> list[str]:
    """列出目录内容，路径相对于项目根目录"""
    full = PROJECT_ROOT / path
    if not full.exists():
        return []
    return sorted([
        str(p.relative_to(PROJECT_ROOT)) + ("/" if p.is_dir() else "")
        for p in full.iterdir()
        if not p.name.startswith(".")
    ])


def read_json(path: str) -> dict:
    """读取 JSON 文件"""
    content = read_file(path)
    try:
        return json.loads(content)
    except Exception as e:
        return {"error": str(e), "raw": content[:200]}

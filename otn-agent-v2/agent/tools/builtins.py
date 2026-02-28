"""
agent/tools/builtins.py — 内置工具实现

包装 tools/ 目录下的现有工具，并扩展写入能力。
每个工具声明权限级别，由权限管理器统一管控。

权限约定：
  read    → list_skills, load_reference, read_file, list_dir
  execute → run_script（skill 脚本）
  write   → write_file
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from tools.skill_loader  import list_skills  as _list_skills
from tools.skill_loader  import load_reference as _load_reference
from tools.script_runner import run_script   as _run_script
from tools.file_reader   import read_file    as _read_file
from tools.file_reader   import list_dir     as _list_dir

from agent.models.registry import ToolDef


# ── 处理函数 ──────────────────────────────────────────────────────

def _h_list_skills(args: dict) -> dict:
    skills = _list_skills()
    return {"success": True, "skills": skills, "count": len(skills)}


def _h_load_reference(args: dict) -> dict:
    content = _load_reference(args["skill_dir"], args["filename"])
    return {
        "success":  bool(content),
        "content":  content,
        "filename": args["filename"],
    }


def _h_run_script(args: dict) -> dict:
    return _run_script(
        skill_dir=args["skill_dir"],
        script_name=args["script_name"],
        args=args.get("args", {}),
    )


def _h_read_file(args: dict) -> dict:
    try:
        content = _read_file(args["path"])
        return {"success": True, "content": content}
    except Exception as e:
        return {"success": False, "error": str(e)}


def _h_list_dir(args: dict) -> dict:
    try:
        entries = _list_dir(args.get("path", "."))
        return {"success": True, "entries": entries}
    except Exception as e:
        return {"success": False, "error": str(e)}


def _h_write_file(args: dict) -> dict:
    try:
        path = ROOT / args["path"]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(args["content"], encoding="utf-8")
        return {"success": True, "path": str(path), "bytes": len(args["content"])}
    except Exception as e:
        return {"success": False, "error": str(e)}


# ── 工具注册表 ────────────────────────────────────────────────────

BUILTIN_TOOLS: list[ToolDef] = [
    ToolDef(
        name="list_skills",
        description="列出所有可用的 skill，包含名称、描述、脚本和参考文件清单",
        parameters={"type": "object", "properties": {}, "required": []},
        handler=_h_list_skills,
        permission="read",
    ),
    ToolDef(
        name="load_reference",
        description="加载某个 skill 下的参考文件（.md），用于获取字段定义或方案模板",
        parameters={
            "type": "object",
            "properties": {
                "skill_dir": {
                    "type": "string",
                    "description": "skill 目录名，如 otn-cutover",
                },
                "filename": {
                    "type": "string",
                    "description": "参考文件名，如 fields-optical.md",
                },
            },
            "required": ["skill_dir", "filename"],
        },
        handler=_h_load_reference,
        permission="read",
    ),
    ToolDef(
        name="run_script",
        description=(
            "执行某个 skill 下的 Python 脚本，获取结构化数据"
            "（如查询设备模板、解析 Excel 业务清单）"
        ),
        parameters={
            "type": "object",
            "properties": {
                "skill_dir": {
                    "type": "string",
                    "description": "skill 目录名，如 otn-cutover",
                },
                "script_name": {
                    "type": "string",
                    "description": "脚本名（不含 .py），如 get_device_template",
                },
                "args": {
                    "type": "object",
                    "description": '传给脚本的 argparse 参数，如 {"model": "华为OSN9800"}',
                },
            },
            "required": ["skill_dir", "script_name"],
        },
        handler=_h_run_script,
        permission="execute",
    ),
    ToolDef(
        name="read_file",
        description="读取项目目录下的任意文本文件",
        parameters={
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "相对于项目根目录的文件路径",
                },
            },
            "required": ["path"],
        },
        handler=_h_read_file,
        permission="read",
    ),
    ToolDef(
        name="list_dir",
        description="列出项目目录下某个路径的文件和子目录",
        parameters={
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "相对于项目根目录的路径，默认为根目录",
                },
            },
            "required": [],
        },
        handler=_h_list_dir,
        permission="read",
    ),
    ToolDef(
        name="write_file",
        description="向项目目录下的文件写入内容（会覆盖已有内容）",
        parameters={
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "相对于项目根目录的文件路径",
                },
                "content": {
                    "type": "string",
                    "description": "要写入的文本内容",
                },
            },
            "required": ["path", "content"],
        },
        handler=_h_write_file,
        permission="write",
    ),
]

# 按名称索引，便于 O(1) 查找
BUILTIN_TOOLS_MAP: dict[str, ToolDef] = {t.name: t for t in BUILTIN_TOOLS}

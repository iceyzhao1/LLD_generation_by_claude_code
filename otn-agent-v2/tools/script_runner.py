"""
script_runner.py — 通用脚本执行工具

包装 subprocess 调用，让 FastAPI 和 Claude Code 使用同一套 scripts。
所有脚本约定：入参通过 argparse，结果以 JSON 输出到 stdout。
"""
import json
import subprocess
import sys
from pathlib import Path

SKILLS_ROOT = Path(__file__).parent.parent / "skills"


def run_script(skill_dir: str, script_name: str, args: dict = None) -> dict:
    """
    执行 skills/{skill_dir}/scripts/{script_name}.py。

    参数：
      skill_dir   : skill 目录名，如 "otn-cutover"
      script_name : 脚本名（不含 .py），如 "parse_excel"
      args        : 传给脚本的参数 dict，如 {"file_path": "mock"}

    返回：脚本 stdout 解析后的 dict，失败时返回 {"success": False, "error": ...}
    """
    script_path = SKILLS_ROOT / skill_dir / "scripts" / f"{script_name}.py"
    if not script_path.exists():
        return {"success": False, "error": f"脚本不存在: {script_path}"}

    # 构造命令行参数
    cmd = [sys.executable, str(script_path)]
    for key, val in (args or {}).items():
        cmd += [f"--{key}", str(val)]

    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=30,
            encoding="utf-8",
        )
        if result.returncode != 0:
            return {
                "success": False,
                "error": result.stderr.strip() or f"脚本退出码: {result.returncode}"
            }
        return json.loads(result.stdout)

    except subprocess.TimeoutExpired:
        return {"success": False, "error": "脚本执行超时（>30s）"}
    except json.JSONDecodeError as e:
        return {"success": False, "error": f"脚本输出非合法JSON: {e}", "raw": result.stdout[:200]}
    except Exception as e:
        return {"success": False, "error": str(e)}


def list_scripts(skill_dir: str) -> list[str]:
    """列出 skill 下所有可用脚本名"""
    scripts_dir = SKILLS_ROOT / skill_dir / "scripts"
    if scripts_dir.exists():
        return [f.stem for f in sorted(scripts_dir.glob("*.py")) if not f.stem.startswith("_")]
    return []

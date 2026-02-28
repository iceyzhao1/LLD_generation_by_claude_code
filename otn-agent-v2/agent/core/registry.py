"""
agent/core/registry.py — Skill/Tool 注册中心

启动时自动：
  1. 扫描 skills/ 目录，注册所有带 SKILL.md 的 skill
  2. 注册所有内置工具（来自 agent/tools/builtins.py）

提供运行时查询、工具调用、热重载接口。
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from tools.skill_loader import list_skills as scan_skills, build_skills_menu

from agent.models.registry import SkillDef, ToolDef
from agent.tools.builtins  import BUILTIN_TOOLS


class AgentRegistry:
    """Agent 能力注册中心（单例）"""

    def __init__(self):
        self._skills: dict[str, SkillDef] = {}   # key: dir_name
        self._tools:  dict[str, ToolDef]  = {}   # key: tool name
        self._initialized = False

    # ── 初始化 ────────────────────────────────────────────────────

    def initialize(self):
        """启动时调用一次，注册所有 skills 和 tools"""
        self._register_tools()
        self._register_skills()
        self._initialized = True
        print(
            f"[Registry] 初始化完成：{len(self._skills)} skills, "
            f"{len(self._tools)} tools"
        )

    def _register_skills(self):
        """扫描 skills/ 目录，自动注册所有合法 skill"""
        self._skills = {}
        for s in scan_skills():
            skill = SkillDef(
                name=s["name"],
                dir_name=s["dir_name"],
                description=s["description"],
                path=Path(s["path"]),
                has_scripts=s["has_scripts"],
                has_references=s["has_references"],
                scripts=s.get("scripts", []),
                references=s.get("references", []),
            )
            self._skills[skill.dir_name] = skill
            print(f"[Registry] [skill] {skill.name} ({skill.dir_name})")

    def _register_tools(self):
        """注册内置工具"""
        self._tools = {t.name: t for t in BUILTIN_TOOLS}
        for name in self._tools:
            print(f"[Registry] [tool] {name} [{self._tools[name].permission}]")

    # ── 热重载 ────────────────────────────────────────────────────

    def refresh(self):
        """热重载 skills（运行时新增 skill 无需重启）"""
        old_count = len(self._skills)
        self._register_skills()
        new_count = len(self._skills)
        print(f"[Registry] 热重载完成: {old_count} → {new_count} skills")

    # ── 查询接口 ──────────────────────────────────────────────────

    def get_skill(self, dir_name: str) -> SkillDef | None:
        return self._skills.get(dir_name)

    def get_tool(self, name: str) -> ToolDef | None:
        return self._tools.get(name)

    def list_skills(self) -> list[SkillDef]:
        return list(self._skills.values())

    def list_tools(self) -> list[ToolDef]:
        return list(self._tools.values())

    # ── 提示词构建 ────────────────────────────────────────────────

    def skills_summary(self) -> str:
        """供 LLM 使用的 skill 摘要（Markdown 格式）"""
        return build_skills_menu()

    def tools_summary(self) -> str:
        """供 LLM 使用的工具摘要（Markdown 格式）"""
        lines = ["## 内置工具\n"]
        for t in self._tools.values():
            lines.append(f"### {t.name}  `[权限: {t.permission}]`")
            lines.append(f"{t.description}\n")
        return "\n".join(lines)

    def all_llm_tools(self) -> list[dict]:
        """返回所有工具的 LLM function calling 格式（用于 skill 内部对话）"""
        return [t.to_llm_spec() for t in self._tools.values()]

    # ── 工具调用 ──────────────────────────────────────────────────

    def call_tool(self, name: str, args: dict) -> dict:
        """执行指定工具，返回 dict 结果"""
        tool = self._tools.get(name)
        if not tool:
            return {"success": False, "error": f"未知工具: {name}"}
        try:
            return tool.handler(args)
        except Exception as e:
            return {"success": False, "error": str(e)}


# ── 全局单例 ──────────────────────────────────────────────────────
registry = AgentRegistry()

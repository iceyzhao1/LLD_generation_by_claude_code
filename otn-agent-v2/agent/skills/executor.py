"""
agent/skills/executor.py — Claude Code 规范 Skill 执行器

负责执行符合 SKILL.md 规范的 skill：
  - 解析 SKILL.md（frontmatter + phase 指令）
  - Phase 驱动的多轮 LLM 对话
  - 按需加载 references/（load_reference）
  - 调用 scripts/（argparse + JSON stdout 契约）
  - 检测完成信号（===方案生成完毕===）

使用方式（跨多轮对话，skill_state 持久化在 session 中）：
  executor = SkillExecutor(skill_def)
  result = executor.run_turn(skill_state, user_message)
  # result["skill_state"] 保存到 session，下轮继续传入
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from tools.skill_loader  import load_skill_main, load_reference
from tools.script_runner import run_script

from agent.core.llm      import call_llm, strip_thinking, build_messages_with_system
from agent.models.registry import SkillDef

# 完成信号列表（与 backend/main.py 一致）
COMPLETION_SIGNALS = [
    "===方案生成完毕===",
    "===生成完毕===",
    "===DONE===",
]


def _make_skill_tools(skill_dir: str) -> list[dict]:
    """构造 skill 内部可用的 LLM 工具定义（仅 load_reference 和 run_script）"""
    return [
        {
            "type": "function",
            "function": {
                "name": "load_reference",
                "description": "按需加载 skill 的参考文件（.md）",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "filename": {
                            "type": "string",
                            "description": "参考文件名，如 fields-optical.md",
                        },
                    },
                    "required": ["filename"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "run_script",
                "description": "执行 skill 脚本，获取结构化 JSON 数据",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "script_name": {
                            "type": "string",
                            "description": "脚本名（不含 .py），如 get_device_template",
                        },
                        "args": {
                            "type": "object",
                            "description": '脚本参数，如 {"model": "华为OSN9800"}',
                        },
                    },
                    "required": ["script_name"],
                },
            },
        },
    ]


class SkillExecutor:
    """
    执行单个符合 SKILL.md 规范的 Skill。
    无持久状态，所有状态通过 skill_state dict 传入传出。
    """

    def __init__(self, skill: SkillDef):
        self.skill         = skill
        self.skill_content = load_skill_main(skill.dir_name)
        self.tools         = _make_skill_tools(skill.dir_name)

    # ── 工具调用分发 ──────────────────────────────────────────────

    def _dispatch(self, name: str, args: dict) -> str:
        """执行 skill 内部工具，返回 JSON 字符串"""
        try:
            if name == "load_reference":
                filename = args["filename"]
                content  = load_reference(self.skill.dir_name, filename)
                if content:
                    result = {
                        "success":  True,
                        "content":  content,
                        "filename": filename,
                    }
                else:
                    # 文件不存在：列出可用文件，帮助 LLM 纠正文件名
                    from tools.skill_loader import list_references
                    available = list_references(self.skill.dir_name)
                    result = {
                        "success": False,
                        "error":   f"文件 '{filename}' 不存在",
                        "available_references": available,
                        "hint": (
                            f"请从以下可用文件中选择正确的文件名重新调用："
                            f"{', '.join(available)}"
                        ),
                    }
            elif name == "run_script":
                result = run_script(
                    skill_dir=self.skill.dir_name,
                    script_name=args["script_name"],
                    args=args.get("args", {}),
                )
            else:
                result = {"success": False, "error": f"未知工具: {name}"}
        except Exception as e:
            result = {"success": False, "error": str(e)}

        return json.dumps(result, ensure_ascii=False, indent=2)

    # ── 系统提示构建 ──────────────────────────────────────────────

    def _build_system_prompt(self, phase: int) -> str:
        return (
            f"{self.skill_content}\n\n"
            f"---\n\n"
            f"<!-- [SkillExecutor] skill={self.skill.dir_name} phase={phase} -->\n"
            f"当前处于 Phase {phase}。请严格按照 SKILL.md 中对应阶段的指令执行。\n"
            f"每次只问用户 1 个问题（最多 2 个）。"
        )

    # ── 主执行方法 ────────────────────────────────────────────────

    def run_turn(self, skill_state: dict, user_message: str) -> dict:
        """
        执行一轮 skill 对话。

        参数：
          skill_state  — 持久化状态 dict，含 history/phase/done
          user_message — 本轮用户消息

        返回 dict：
          reply       : str         — Agent 回复文本
          done        : bool        — skill 是否已完成
          tool_calls  : list[dict]  — 本轮调用的工具列表
          phase       : int         — 当前 phase
          skill_state : dict        — 更新后的状态（须保存回 session）
        """
        history = list(skill_state.get("history", []))
        phase   = skill_state.get("phase", 0)

        history.append({"role": "user", "content": user_message})

        system_prompt  = self._build_system_prompt(phase)
        tool_calls_log = []
        max_iter       = 8

        for iteration in range(max_iter):
            messages = build_messages_with_system(history, system_prompt)
            message  = call_llm(messages, tools=self.tools)
            history.append(message)

            tc_list = message.get("tool_calls") or []

            # ── 无工具调用 → 返回文本回复 ─────────────────────────
            if not tc_list:
                reply = strip_thinking(message.get("content") or "")
                done  = any(sig in reply for sig in COMPLETION_SIGNALS)

                # 如果内容有完成信号但没有标准终止标记，补充标准标记
                if done and "===方案生成完毕===" not in reply:
                    reply += "\n\n===方案生成完毕==="

                updated_state = {
                    **skill_state,
                    "history": history,
                    "phase":   phase,
                    "done":    done,
                }
                print(
                    f"[SkillExec:{self.skill.dir_name}] "
                    f"phase={phase} done={done} iter={iteration}"
                )
                return {
                    "reply":       reply,
                    "done":        done,
                    "tool_calls":  tool_calls_log,
                    "phase":       phase,
                    "skill_state": updated_state,
                }

            # ── 执行工具调用 ──────────────────────────────────────
            for tc in tc_list:
                func      = tc.get("function") or {}
                func_name = func.get("name", "")
                try:
                    func_args = json.loads(func.get("arguments") or "{}")
                except json.JSONDecodeError:
                    func_args = {}

                print(
                    f"[SkillExec:{self.skill.dir_name}] "
                    f"tool={func_name} args={func_args}"
                )
                raw = self._dispatch(func_name, func_args)
                tool_calls_log.append({"name": func_name, "args": func_args})

                history.append({
                    "role":         "tool",
                    "tool_call_id": tc.get("id", ""),
                    "name":         func_name,
                    "content":      raw,
                })

                # phase 推进
                if func_name == "run_script":
                    phase = max(phase, 3)
                elif func_name == "load_reference":
                    phase = max(phase, 2)

        # 超出最大迭代次数
        return {
            "reply":       "（技能执行超过最大迭代次数，请重试）",
            "done":        False,
            "tool_calls":  tool_calls_log,
            "phase":       phase,
            "skill_state": {**skill_state, "history": history, "phase": phase},
        }

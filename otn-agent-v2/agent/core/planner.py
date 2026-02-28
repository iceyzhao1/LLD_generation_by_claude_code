"""
agent/core/planner.py — 意图理解 + Workflow 规划

流程：
  1. 接收用户意图文本
  2. 将注册的 skills + tools 描述注入 LLM 提示
  3. LLM 返回结构化 JSON 方案
  4. 解析为 WorkflowPlan 对象

若 LLM 输出澄清问题而非 JSON，则返回 (None, clarification)。
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from agent.core.registry  import registry
from agent.core.llm       import call_llm, strip_thinking
from agent.models.workflow import (
    WorkflowPlan, WorkflowStep,
    StepType, PermissionLevel,
)

# ── 规划器系统提示 ────────────────────────────────────────────────

_PLANNER_PROMPT = """\
你是一个 Workflow 规划器。分析用户意图，结合可用 Skills 和工具，生成结构化执行方案。

## 输出格式（严格 JSON，禁止任何额外文字）

{
  "intent": "用户意图的简短中文描述（≤30字）",
  "matched_skill": "skill 的 dir_name，如 otn-cutover；若只需内置工具则为 null",
  "steps": [
    {
      "type": "skill_run | tool_call | llm_generate",
      "description": "该步骤的用户可读描述（中文，≤50字）",
      "action": "skill dir_name（skill_run）或工具名（tool_call）或描述（llm_generate）",
      "args": {},
      "permission": "read | write | execute | admin"
    }
  ]
}

## 步骤类型说明

- `skill_run`：执行完整 Skill 工作流（多轮对话），action = skill dir_name
  → 如果意图明确匹配某个 skill，**优先生成一个 skill_run 步骤**
- `tool_call`：调用单个内置工具，action = 工具名
  → 用于简单查询、读取、写入
- `llm_generate`：纯 LLM 生成，无工具，action = 任务描述

## 权限分配规则

- 读取文件/参考文档/列目录 → read
- 执行 skill 脚本 → execute
- skill_run 整体 → execute（内部权限由 skill 管理）
- 写入文件 → write
- 删除/系统命令 → admin

## 重要规则

1. 意图匹配 skill → 一个 skill_run 步骤即可（skill 自己管理内部工具调用）
2. 只做简单查询 → 用 tool_call 组合
3. 步骤数 3-6 个为宜，不要过度拆分
4. **只输出 JSON**，不要 markdown 代码块，不要解释
5. 若意图不明确，输出一句中文澄清问题（不是 JSON），不要猜测
"""


class WorkflowPlanner:
    """意图理解与 Workflow 规划"""

    def plan(
        self, user_intent: str, context: str = ""
    ) -> tuple[WorkflowPlan | None, str]:
        """
        规划 workflow。

        返回：
          (WorkflowPlan, "")           — 规划成功
          (None, clarification_str)    — 意图不明确，需要澄清
        """
        skills_info = registry.skills_summary()
        tools_info  = registry.tools_summary()

        context_block = f"\n## 对话上下文\n{context}\n" if context else ""

        full_prompt = (
            f"{_PLANNER_PROMPT}\n\n"
            f"## 当前可用 Skills\n\n{skills_info}\n\n"
            f"{tools_info}\n"
            f"{context_block}\n"
            f"## 用户意图\n\n{user_intent}\n\n"
            f"请输出规划方案（JSON）："
        )

        messages = [{"role": "user", "content": full_prompt}]
        message  = call_llm(messages, temperature=0.1)
        content  = strip_thinking(message.get("content") or "")

        plan_data = self._extract_json(content)
        if plan_data is None:
            # LLM 输出了澄清问题
            return None, content

        return self._build_plan(plan_data), ""

    # ── JSON 提取 ──────────────────────────────────────────────────

    def _extract_json(self, text: str) -> dict | None:
        """从 LLM 输出中尝试提取 JSON 对象"""
        # 1. 直接解析
        try:
            return json.loads(text.strip())
        except json.JSONDecodeError:
            pass

        # 2. 提取 ```json ... ``` 代码块
        m = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
        if m:
            try:
                return json.loads(m.group(1).strip())
            except json.JSONDecodeError:
                pass

        # 3. 提取第一个完整的 { ... } 块
        m = re.search(r"\{.*\}", text, re.DOTALL)
        if m:
            try:
                return json.loads(m.group(0))
            except json.JSONDecodeError:
                pass

        return None

    # ── 对象构建 ──────────────────────────────────────────────────

    def _build_plan(self, data: dict) -> WorkflowPlan:
        plan = WorkflowPlan.make(
            intent=data.get("intent", "用户请求"),
            matched_skill=data.get("matched_skill"),
        )

        for raw_step in data.get("steps", []):
            # 解析 type
            try:
                step_type = StepType(raw_step.get("type", "tool_call"))
            except ValueError:
                step_type = StepType.TOOL_CALL

            # 解析 permission
            try:
                permission = PermissionLevel(raw_step.get("permission", "read"))
            except ValueError:
                permission = PermissionLevel.READ

            step = WorkflowStep.make(
                type=step_type,
                description=raw_step.get("description", ""),
                action=raw_step.get("action", ""),
                args=raw_step.get("args", {}),
                permission=permission,
            )
            plan.steps.append(step)

        return plan


# ── 全局单例 ──────────────────────────────────────────────────────
planner = WorkflowPlanner()

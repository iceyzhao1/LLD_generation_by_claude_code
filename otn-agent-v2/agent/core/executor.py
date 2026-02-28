"""
agent/core/executor.py — Workflow 执行引擎

逐步执行 WorkflowPlan：
  - READ 权限 → 自动执行，无需用户确认
  - WRITE / EXECUTE / ADMIN 权限 → 暂停，发起权限申请
  - SKILL_RUN 步骤 → 切换到 SKILL_DIALOGUE 模式（多轮对话）
  - LLM_GENERATE 步骤 → 调用 LLM 生成内容
  - 每步完成后可视化进度条
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from agent.models.workflow import (
    WorkflowPlan, WorkflowStep,
    StepType, StepStatus, PlanStatus, PermissionLevel,
)
from agent.core.permissions import PermissionManager
from agent.core.registry    import registry
from agent.core.llm         import call_llm, strip_thinking


class WorkflowExecutor:
    """
    执行 WorkflowPlan 中的步骤，管理权限检查和可视化。
    无持久状态（状态保存在 session.plan + session.permissions）。
    """

    def __init__(self, plan: WorkflowPlan, permissions: PermissionManager):
        self.plan        = plan
        self.permissions = permissions

    # ── 状态查询 ──────────────────────────────────────────────────

    def get_current_step(self) -> Optional[WorkflowStep]:
        """返回第一个待执行（PENDING）或待批准（WAITING_APPROVAL）的步骤"""
        for step in self.plan.steps:
            if step.status in (StepStatus.PENDING, StepStatus.WAITING_APPROVAL):
                return step
        return None

    def is_done(self) -> bool:
        """所有步骤都已完成/跳过/失败"""
        return all(
            s.status in (StepStatus.DONE, StepStatus.SKIPPED, StepStatus.FAILED)
            for s in self.plan.steps
        )

    # ── 进度可视化 ────────────────────────────────────────────────

    def format_progress(self) -> str:
        """生成可视化进度条，供用户查看各步骤状态"""
        STATUS_ICONS = {
            "pending":          "⏳",
            "waiting_approval": "🔐",
            "running":          "▶️ ",
            "done":             "✅",
            "failed":           "❌",
            "skipped":          "⏭️ ",
        }
        PERM_ICONS = {
            "read": "📖", "write": "✏️ ", "execute": "⚡", "admin": "⚠️ "
        }
        lines = ["\n---", "### 📊 执行进度\n"]
        for i, step in enumerate(self.plan.steps, 1):
            status_icon = STATUS_ICONS.get(step.status.value, "?")
            perm_icon   = PERM_ICONS.get(step.permission.value, "")
            lines.append(
                f"{status_icon} **步骤 {i}** {perm_icon}：{step.description}"
            )
            if step.status == StepStatus.DONE and step.result:
                summary = self._summarize_result(step.result)
                if summary:
                    lines.append(f"   > {summary}")
            elif step.status == StepStatus.FAILED and step.error:
                lines.append(f"   > ❗ 错误：{step.error}")
        return "\n".join(lines)

    def _summarize_result(self, result) -> str:
        """从步骤结果中提取简短摘要"""
        if isinstance(result, dict):
            if not result.get("success", True):
                return f"失败：{result.get('error', '未知错误')}"
            for key in ("summary", "message", "content"):
                val = result.get(key)
                if val and isinstance(val, str):
                    return val[:120] + ("..." if len(val) > 120 else "")
            return "完成"
        if isinstance(result, str):
            return result[:120] + ("..." if len(result) > 120 else "")
        return "完成"

    # ── 步骤执行 ──────────────────────────────────────────────────

    def execute_step(
        self, step: WorkflowStep, skill_state: dict = None
    ) -> dict:
        """
        执行单个步骤。

        返回 dict，status 字段：
          "done"              — 步骤完成，可继续下一步
          "failed"            — 步骤失败
          "needs_permission"  — 需要用户授权，已暂停
          "needs_user_input"  — 进入 skill 多轮对话，需要用户输入
        """
        # ── 权限检查 ──────────────────────────────────────────────
        if self.permissions.needs_approval(step.permission.value, step.action):
            step.status = StepStatus.WAITING_APPROVAL
            return {
                "status": "needs_permission",
                "result": None,
                "reply":  self.permissions.format_request(
                    step.permission.value,
                    step.action,
                    step.description,
                    step.args,
                ),
            }

        step.status = StepStatus.RUNNING

        # ── 按类型分发 ────────────────────────────────────────────
        if step.type == StepType.TOOL_CALL:
            return self._exec_tool_call(step)
        elif step.type == StepType.SKILL_RUN:
            return self._exec_skill_run(step, skill_state)
        elif step.type == StepType.LLM_GENERATE:
            return self._exec_llm_generate(step)
        else:
            step.status = StepStatus.FAILED
            step.error  = f"不支持的步骤类型: {step.type}"
            return {
                "status": "failed",
                "result": None,
                "reply":  f"❌ 不支持的步骤类型：`{step.type}`",
            }

    def _exec_tool_call(self, step: WorkflowStep) -> dict:
        """执行内置工具调用"""
        print(f"[Executor] tool_call: {step.action}({step.args})")
        result = registry.call_tool(step.action, step.args)

        if result.get("success") is False:
            step.status = StepStatus.FAILED
            step.error  = result.get("error", "未知错误")
            return {
                "status": "failed",
                "result": result,
                "reply":  f"❌ **{step.description}** 失败：{step.error}",
            }

        step.status = StepStatus.DONE
        step.result = result
        summary     = self._summarize_result(result)
        return {
            "status": "done",
            "result": result,
            "reply":  f"✅ **{step.description}** 完成\n> {summary}",
        }

    def _exec_skill_run(
        self, step: WorkflowStep, skill_state: dict = None
    ) -> dict:
        """
        Skill 步骤：进入多轮对话模式。
        仅切换状态，实际执行在 _handle_skill_dialogue 中完成。
        """
        print(f"[Executor] skill_run: {step.action}")
        skill = registry.get_skill(step.action)
        if not skill:
            step.status = StepStatus.FAILED
            step.error  = f"Skill 不存在: {step.action}"
            return {
                "status": "failed",
                "result": None,
                "reply":  f"❌ Skill `{step.action}` 不存在",
            }
        # 保持 RUNNING 状态，上层切换到 SKILL_DIALOGUE
        return {
            "status":      "needs_user_input",
            "result":      None,
            "reply":       f"▶️  开始执行技能：**{skill.name}**",
            "skill_state": skill_state or {"history": [], "phase": 0},
        }

    def _exec_llm_generate(self, step: WorkflowStep) -> dict:
        """纯 LLM 生成步骤"""
        prompt   = step.args.get("prompt", step.description)
        messages = [{"role": "user", "content": prompt}]
        message  = call_llm(messages)
        content  = strip_thinking(message.get("content") or "")

        step.status = StepStatus.DONE
        step.result = content
        return {
            "status": "done",
            "result": content,
            "reply":  content,
        }

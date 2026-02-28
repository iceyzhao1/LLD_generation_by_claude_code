"""
agent/models/workflow.py — Workflow 数据模型

定义 WorkflowStep 和 WorkflowPlan 的结构，
贯穿规划、确认、执行全流程。
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional


class PermissionLevel(str, Enum):
    READ    = "read"     # 默认开放，自动执行
    WRITE   = "write"    # 需用户确认
    EXECUTE = "execute"  # 脚本执行（skill 脚本自动，其他需确认）
    ADMIN   = "admin"    # 高危，永远需要逐次确认


class StepStatus(str, Enum):
    PENDING          = "pending"
    WAITING_APPROVAL = "waiting_approval"  # 等待权限批准
    RUNNING          = "running"
    DONE             = "done"
    FAILED           = "failed"
    SKIPPED          = "skipped"


class StepType(str, Enum):
    TOOL_CALL    = "tool_call"    # 调用内置工具
    SKILL_RUN    = "skill_run"    # 执行 skill 完整工作流（多轮对话）
    LLM_GENERATE = "llm_generate" # 纯 LLM 生成


class PlanStatus(str, Enum):
    DRAFT     = "draft"      # LLM 规划完成，等待用户确认
    APPROVED  = "approved"   # 用户已确认
    RUNNING   = "running"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


@dataclass
class WorkflowStep:
    id:          str
    type:        StepType
    description: str                        # 用户可读描述
    action:      str                        # 工具名 / skill dir_name / 动作标识
    args:        dict         = field(default_factory=dict)
    permission:  PermissionLevel = PermissionLevel.READ
    status:      StepStatus   = StepStatus.PENDING
    result:      Optional[Any] = None
    error:       Optional[str] = None

    @staticmethod
    def make(
        type: StepType,
        description: str,
        action: str,
        args: dict = None,
        permission: PermissionLevel = PermissionLevel.READ,
    ) -> "WorkflowStep":
        return WorkflowStep(
            id=str(uuid.uuid4())[:8],
            type=type,
            description=description,
            action=action,
            args=args or {},
            permission=permission,
        )

    def to_dict(self) -> dict:
        return {
            "id":          self.id,
            "type":        self.type.value,
            "description": self.description,
            "action":      self.action,
            "args":        self.args,
            "permission":  self.permission.value,
            "status":      self.status.value,
            "result":      self.result if not isinstance(self.result, str)
                           else self.result[:500],  # 截断大文本
            "error":       self.error,
        }


@dataclass
class WorkflowPlan:
    id:            str
    intent:        str
    matched_skill: Optional[str]
    steps:         list[WorkflowStep] = field(default_factory=list)
    status:        PlanStatus         = PlanStatus.DRAFT

    @staticmethod
    def make(intent: str, matched_skill: Optional[str] = None) -> "WorkflowPlan":
        return WorkflowPlan(
            id=str(uuid.uuid4())[:8],
            intent=intent,
            matched_skill=matched_skill,
        )

    def to_dict(self) -> dict:
        return {
            "id":            self.id,
            "intent":        self.intent,
            "matched_skill": self.matched_skill,
            "steps":         [s.to_dict() for s in self.steps],
            "status":        self.status.value,
        }

    def format_for_user(self) -> str:
        """格式化方案表格，供用户确认"""
        PERM_ICONS = {
            "read":    "📖",
            "write":   "✏️ ",
            "execute": "⚡",
            "admin":   "⚠️ ",
        }
        skill_label = self.matched_skill or "内置工具组合"
        lines = [
            f"## 📋 规划方案（共 {len(self.steps)} 步）",
            f"",
            f"**意图**：{self.intent}",
            f"**技能**：{skill_label}",
            f"",
            "| # | 权限 | 步骤描述 |",
            "|---|------|----------|",
        ]
        for i, step in enumerate(self.steps, 1):
            icon = PERM_ICONS.get(step.permission.value, "")
            perm = step.permission.value
            lines.append(f"| {i} | {icon}`{perm}` | {step.description} |")

        lines += [
            "",
            "> 📌 `read` 权限步骤自动执行；`write`/`execute`/`admin` 步骤执行前会向您确认。",
            "",
            "**请回复**：",
            "- `确认` — 开始执行",
            "- `修改 <说明>` — 描述调整需求，重新规划",
            "- `取消` — 放弃此方案",
        ]
        return "\n".join(lines)

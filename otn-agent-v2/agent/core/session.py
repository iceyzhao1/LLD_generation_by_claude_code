"""
agent/core/session.py — 会话状态管理

会话状态机：
  INIT
    ↓ 用户发消息
  PLANNING（LLM 规划 workflow）
    ↓ 规划完成
  AWAITING_PLAN_CONFIRM（等待用户确认方案）
    ↓ 用户确认
  EXECUTING（自动执行 read 步骤）
    ↓ 遇到需要权限的步骤
  AWAITING_PERMISSION（等待权限批准）
    ↓ 遇到 skill 步骤
  SKILL_DIALOGUE（skill 内部多轮对话）
    ↓ skill 完成 / 所有步骤完成
  COMPLETED
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

from agent.models.workflow import WorkflowPlan, WorkflowStep
from agent.core.permissions import PermissionManager


class SessionState(str, Enum):
    INIT                  = "init"
    PLANNING              = "planning"
    AWAITING_PLAN_CONFIRM = "awaiting_plan_confirm"
    EXECUTING             = "executing"
    AWAITING_PERMISSION   = "awaiting_permission"
    SKILL_DIALOGUE        = "skill_dialogue"   # skill 内部多轮对话
    COMPLETED             = "completed"


@dataclass
class AgentSession:
    session_id: str
    state:      SessionState = SessionState.INIT

    # ── 主对话历史（LLM 视角）────────────────────────────────────
    history: list[dict] = field(default_factory=list)

    # ── 当前工作流 ────────────────────────────────────────────────
    plan:             Optional[WorkflowPlan] = None
    current_step_idx: int                   = 0

    # ── 权限管理 ──────────────────────────────────────────────────
    permissions:             PermissionManager      = field(default_factory=PermissionManager)
    pending_permission_step: Optional[WorkflowStep] = None

    # ── Skill 子对话状态（state == SKILL_DIALOGUE 时使用）────────
    # skill_state 是一个普通 dict，由 SkillExecutor 管理：
    #   history: list[dict]   skill 内部对话历史
    #   phase:   int          当前 phase
    #   done:    bool         skill 是否完成
    skill_state: dict = field(default_factory=lambda: {"history": [], "phase": 0})

    # ── 最终输出 ──────────────────────────────────────────────────
    output: Optional[str] = None

    @staticmethod
    def create() -> "AgentSession":
        return AgentSession(session_id=str(uuid.uuid4()))

    def to_status(self) -> dict:
        return {
            "session_id":   self.session_id,
            "state":        self.state.value,
            "plan":         self.plan.to_dict() if self.plan else None,
            "current_step": self.current_step_idx,
            "completed":    self.state == SessionState.COMPLETED,
        }


# ── 全局会话存储（进程内内存，生产可替换为 Redis）─────────────────
_sessions: dict[str, AgentSession] = {}


def create_session() -> AgentSession:
    s = AgentSession.create()
    _sessions[s.session_id] = s
    return s


def get_session(session_id: str) -> Optional[AgentSession]:
    return _sessions.get(session_id)


def delete_session(session_id: str):
    _sessions.pop(session_id, None)


def list_sessions() -> list[str]:
    return list(_sessions.keys())

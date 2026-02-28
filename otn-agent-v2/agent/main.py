"""
agent/main.py — Agent 主入口（FastAPI，端口 8001）

会话状态机（SessionState）：
  INIT → PLANNING → AWAITING_PLAN_CONFIRM → EXECUTING
       → AWAITING_PERMISSION → SKILL_DIALOGUE → COMPLETED

API 端点：
  POST /agent/session                    创建会话（注册所有 skills）
  POST /agent/chat/{session_id}          发送消息，获取 agent 回复
  GET  /agent/session/{session_id}       查询会话状态
  GET  /agent/session/{session_id}/plan  查询当前工作流方案
  POST /agent/skills/refresh             热重载 skills
  GET  /agent/skills                     列出已注册的 skills 和 tools
  GET  /agent/health                     健康检查

运行：
  python agent/main.py
  # 或
  uvicorn agent.main:app --port 8001 --reload
"""
from __future__ import annotations

import sys
import io
from pathlib import Path

# Windows 控制台 UTF-8 兼容（避免中文/emoji 打印报错）
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from typing import Dict, List, Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from agent.core.registry    import registry
from agent.core.session     import (
    AgentSession, SessionState,
    create_session, get_session, list_sessions,
)
from agent.core.planner     import planner
from agent.core.executor    import WorkflowExecutor
from agent.core.permissions import PermissionGrant
from agent.models.workflow  import (
    WorkflowStep, StepStatus, StepType, PlanStatus,
)
from agent.skills.executor  import SkillExecutor

# ── 启动时注册 ─────────────────────────────────────────────────────
registry.initialize()

# ── FastAPI App ────────────────────────────────────────────────────
app = FastAPI(title="OTN Agent v2 — New Agent Framework", version="2.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── 请求/响应模型 ──────────────────────────────────────────────────

class ChatRequest(BaseModel):
    message: str


class ChatResponse(BaseModel):
    reply:      str
    state:      str
    plan:       Optional[Dict]    = None
    progress:   Optional[str]     = None
    tool_calls: List[Dict]        = []


# ══════════════════════════════════════════════════════════════════
# 核心对话处理（状态机）
# ══════════════════════════════════════════════════════════════════

def handle_message(session: AgentSession, user_message: str) -> ChatResponse:
    """
    根据当前 session.state 路由到对应处理函数。
    所有用户消息都经由此函数分发。
    """
    state = session.state

    if state == SessionState.INIT:
        return _handle_init(session, user_message)

    elif state == SessionState.AWAITING_PLAN_CONFIRM:
        return _handle_plan_confirm(session, user_message)

    elif state == SessionState.AWAITING_PERMISSION:
        return _handle_permission(session, user_message)

    elif state == SessionState.SKILL_DIALOGUE:
        return _handle_skill_dialogue(session, user_message)

    elif state == SessionState.EXECUTING:
        # 执行中收到消息：检查是否是中止指令
        if any(kw in user_message for kw in ["取消", "停止", "中断", "abort"]):
            session.state = SessionState.COMPLETED
            return ChatResponse(
                reply="已中止执行。",
                state=session.state.value,
            )
        return ChatResponse(
            reply="正在执行步骤，请稍候...",
            state=session.state.value,
        )

    elif state == SessionState.COMPLETED:
        return ChatResponse(
            reply="当前任务已完成。如需开始新任务，请创建新会话。",
            state=session.state.value,
        )

    else:
        return ChatResponse(
            reply=f"未知状态: {state}，请创建新会话。",
            state=str(state),
        )


# ── 各状态处理函数 ────────────────────────────────────────────────

def _handle_init(session: AgentSession, user_message: str) -> ChatResponse:
    """INIT: 调用规划器，生成 WorkflowPlan，等待用户确认"""
    session.state = SessionState.PLANNING

    # 构建简短上下文（避免传入过长历史）
    context = ""
    if session.history:
        recent = session.history[-4:]
        context = "\n".join(
            f"{m['role']}: {str(m.get('content',''))[:200]}"
            for m in recent
            if isinstance(m.get("content"), str)
        )

    plan, clarification = planner.plan(user_message, context)

    session.history.append({"role": "user", "content": user_message})

    if plan is None:
        # LLM 需要澄清意图
        session.state = SessionState.INIT
        session.history.append({"role": "assistant", "content": clarification})
        return ChatResponse(
            reply=clarification,
            state=session.state.value,
        )

    session.plan  = plan
    session.state = SessionState.AWAITING_PLAN_CONFIRM

    reply = plan.format_for_user()
    session.history.append({"role": "assistant", "content": reply})

    return ChatResponse(
        reply=reply,
        state=session.state.value,
        plan=plan.to_dict(),
    )


def _handle_plan_confirm(
    session: AgentSession, user_message: str
) -> ChatResponse:
    """AWAITING_PLAN_CONFIRM: 解析用户对方案的确认/修改/取消"""
    msg = user_message.strip()

    session.history.append({"role": "user", "content": user_message})

    # 确认执行
    if any(kw in msg for kw in ["确认", "开始", "执行", "好", "yes", "ok", "是", "可以"]):
        session.plan.status = PlanStatus.APPROVED
        session.state       = SessionState.EXECUTING
        intro = "✅ 方案已确认，开始执行...\n\n"
        cont  = _execute_next_steps(session)
        cont.reply = intro + cont.reply
        session.history.append({"role": "assistant", "content": cont.reply})
        return cont

    # 修改方案
    if msg.startswith("修改"):
        feedback = msg[2:].strip()
        combined = f"{session.plan.intent}\n\n修改意见：{feedback}"
        session.state = SessionState.INIT
        # 重新规划（递归调用 _handle_init）
        return _handle_init(session, combined)

    # 取消
    if any(kw in msg for kw in ["取消", "算了", "不要", "no", "否", "放弃"]):
        session.state = SessionState.COMPLETED
        reply = "已取消。如需重新开始，请创建新会话。"
        session.history.append({"role": "assistant", "content": reply})
        return ChatResponse(reply=reply, state=session.state.value)

    # 无法识别
    return ChatResponse(
        reply="请回复 `确认` 开始执行，`修改 <说明>` 调整方案，或 `取消` 放弃。",
        state=session.state.value,
        plan=session.plan.to_dict(),
    )


def _handle_permission(
    session: AgentSession, user_message: str
) -> ChatResponse:
    """AWAITING_PERMISSION: 解析用户对权限申请的响应"""
    step = session.pending_permission_step
    session.history.append({"role": "user", "content": user_message})

    if not step:
        # 没有待处理的权限请求，直接继续执行
        session.state = SessionState.EXECUTING
        return _execute_next_steps(session)

    decision = session.permissions.parse_user_decision(user_message)

    if decision is None:
        return ChatResponse(
            reply="请回复 `允许本次`、`允许会话` 或 `拒绝`。",
            state=session.state.value,
        )

    if decision == PermissionGrant.DENY:
        # 跳过此步骤
        step.status = StepStatus.SKIPPED
        session.pending_permission_step = None
        session.state = SessionState.EXECUTING
        prefix = f"⏭️  已跳过：{step.description}\n\n"
        result = _execute_next_steps(session)
        result.reply = prefix + result.reply
        session.history.append({"role": "assistant", "content": result.reply})
        return result
    else:
        # 授权并重新执行
        session.permissions.grant(step.permission.value, step.action, decision)
        step.status = StepStatus.PENDING  # 重置为 pending，让 executor 重新执行
        session.pending_permission_step = None
        session.state = SessionState.EXECUTING
        grant_label = "本次" if decision == PermissionGrant.ONCE else "本会话"
        prefix = f"✅ 已授权（{grant_label}），继续执行...\n\n"
        result = _execute_next_steps(session)
        result.reply = prefix + result.reply
        session.history.append({"role": "assistant", "content": result.reply})
        return result


def _handle_skill_dialogue(
    session: AgentSession, user_message: str
) -> ChatResponse:
    """SKILL_DIALOGUE: 转发用户消息给当前运行中的 Skill"""
    # 找到正在运行的 skill 步骤
    current_step: WorkflowStep | None = None
    for step in session.plan.steps:
        if step.status == StepStatus.RUNNING and step.type == StepType.SKILL_RUN:
            current_step = step
            break

    if not current_step:
        # 没有运行中的 skill 步骤，切回执行
        session.state = SessionState.EXECUTING
        session.history.append({"role": "user", "content": user_message})
        return _execute_next_steps(session)

    skill = registry.get_skill(current_step.action)
    if not skill:
        current_step.status = StepStatus.FAILED
        current_step.error  = f"Skill 不存在: {current_step.action}"
        session.state       = SessionState.EXECUTING
        session.history.append({"role": "user", "content": user_message})
        return _execute_next_steps(session)

    # 执行一轮 skill 对话
    skill_exec = SkillExecutor(skill)
    result     = skill_exec.run_turn(session.skill_state, user_message)
    session.skill_state = result["skill_state"]

    session.history.append({"role": "user",      "content": user_message})
    session.history.append({"role": "assistant",  "content": result["reply"]})

    if result["done"]:
        # Skill 完成，标记步骤，继续执行后续步骤
        current_step.status = StepStatus.DONE
        current_step.result = result["reply"]
        session.output      = result["reply"]
        session.state       = SessionState.EXECUTING

        cont = _execute_next_steps(session)
        # 将 skill 的最终输出拼接到后续执行摘要前
        cont.reply     = result["reply"] + "\n\n---\n\n" + cont.reply
        cont.tool_calls = result.get("tool_calls", [])
        return cont

    # Skill 仍在进行中
    return ChatResponse(
        reply=result["reply"],
        state=session.state.value,
        plan=session.plan.to_dict(),
        tool_calls=result.get("tool_calls", []),
    )


# ── 自动推进执行 ──────────────────────────────────────────────────

def _get_executor(session: AgentSession) -> WorkflowExecutor:
    return WorkflowExecutor(session.plan, session.permissions)


def _execute_next_steps(session: AgentSession) -> ChatResponse:
    """
    自动执行所有可以直接运行的步骤（read 权限）。
    遇到以下情况暂停：
      - 需要权限确认的步骤 → AWAITING_PERMISSION
      - Skill 步骤           → SKILL_DIALOGUE
      - 步骤失败             → 提示用户，保持 EXECUTING
      - 所有步骤完成         → COMPLETED
    """
    executor   = _get_executor(session)
    replies    = []
    tool_calls = []

    while True:
        # ── 全部完成 ──────────────────────────────────────────────
        if executor.is_done():
            session.state       = SessionState.COMPLETED
            session.plan.status = PlanStatus.COMPLETED
            replies.append("🎉 **所有步骤执行完毕！**")
            break

        step = executor.get_current_step()
        if not step:
            # 理论上不会到达这里，但加一道安全检查
            break

        result = executor.execute_step(step, session.skill_state)

        # ── 需要权限确认 ──────────────────────────────────────────
        if result["status"] == "needs_permission":
            session.state                   = SessionState.AWAITING_PERMISSION
            session.pending_permission_step = step
            replies.append(result["reply"])
            break

        # ── 进入 Skill 多轮对话 ───────────────────────────────────
        elif result["status"] == "needs_user_input":
            session.state       = SessionState.SKILL_DIALOGUE
            session.skill_state = result.get("skill_state", {"history": [], "phase": 0})

            skill = registry.get_skill(step.action)
            if skill:
                skill_exec  = SkillExecutor(skill)
                # 发送初始化消息，触发 skill 的 Phase 0 介绍
                init_result = skill_exec.run_turn(session.skill_state, "请开始")
                session.skill_state = init_result["skill_state"]
                replies.append(result["reply"])        # "▶️ 开始执行技能..."
                replies.append(init_result["reply"])   # skill 的第一个问题
                tool_calls.extend(init_result.get("tool_calls", []))

                # 如果 skill 第一轮就完成了（极少见）
                if init_result["done"]:
                    step.status   = StepStatus.DONE
                    step.result   = init_result["reply"]
                    session.state = SessionState.EXECUTING
                    continue  # 继续执行后续步骤
            else:
                replies.append(result["reply"])
            break

        # ── 步骤完成 ──────────────────────────────────────────────
        elif result["status"] == "done":
            replies.append(result["reply"])
            tool_calls.extend(result.get("tool_calls") or [])
            # 继续执行下一步（loop）

        # ── 步骤失败 ──────────────────────────────────────────────
        elif result["status"] == "failed":
            replies.append(result["reply"])
            replies.append(
                "\n> 步骤失败，已跳过。继续执行后续步骤..."
            )
            # 将失败步骤标记为 SKIPPED，避免死循环
            step.status = StepStatus.SKIPPED
            # 继续执行 loop

    # ── 拼接回复 + 进度条 ────────────────────────────────────────
    combined = "\n\n".join(r for r in replies if r)

    # 非 skill 对话状态下，追加进度条
    if session.state not in (SessionState.SKILL_DIALOGUE,):
        combined += executor.format_progress()

    return ChatResponse(
        reply=combined,
        state=session.state.value,
        plan=session.plan.to_dict() if session.plan else None,
        tool_calls=tool_calls,
    )


# ══════════════════════════════════════════════════════════════════
# API 路由
# ══════════════════════════════════════════════════════════════════

@app.post("/agent/session")
async def create_agent_session():
    """创建新会话，注册所有 skills 和工具"""
    session = create_session()
    skills  = [s.to_dict() for s in registry.list_skills()]
    tools   = [
        {"name": t.name, "description": t.description, "permission": t.permission}
        for t in registry.list_tools()
    ]
    print(
        f"[Agent] 新会话: {session.session_id[:8]}  "
        f"skills={len(skills)} tools={len(tools)}"
    )
    return {
        "session_id":         session.session_id,
        "state":              session.state.value,
        "registered_skills":  skills,
        "registered_tools":   tools,
        "message": (
            "会话已创建。Agent 已加载所有 Skills 和工具，"
            "请描述您的需求，我将为您规划执行方案。"
        ),
    }


@app.post("/agent/chat/{session_id}", response_model=ChatResponse)
async def agent_chat(session_id: str, req: ChatRequest):
    """向 Agent 发送消息，获取回复"""
    session = get_session(session_id)
    if not session:
        raise HTTPException(
            status_code=404,
            detail="会话不存在，请先 POST /agent/session",
        )
    try:
        return handle_message(session, req.message)
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(
            status_code=500,
            detail=f"Agent 执行错误: {str(e)}",
        )


@app.get("/agent/session/{session_id}")
async def get_session_status(session_id: str):
    """查询会话状态"""
    session = get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="会话不存在")
    return session.to_status()


@app.get("/agent/session/{session_id}/plan")
async def get_session_plan(session_id: str):
    """查询当前工作流方案详情"""
    session = get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="会话不存在")
    if not session.plan:
        return {"plan": None, "message": "当前没有活跃的工作流方案"}
    return {"plan": session.plan.to_dict()}


@app.post("/agent/skills/refresh")
async def refresh_skills():
    """热重载 skills（新增 skill 无需重启服务）"""
    registry.refresh()
    return {
        "message": "Skills 已热重载",
        "skills":  [s.to_dict() for s in registry.list_skills()],
    }


@app.get("/agent/skills")
async def list_agent_skills():
    """列出所有已注册的 skills 和内置工具"""
    return {
        "skills": [s.to_dict() for s in registry.list_skills()],
        "tools":  [
            {
                "name":        t.name,
                "description": t.description,
                "permission":  t.permission,
            }
            for t in registry.list_tools()
        ],
    }


@app.get("/agent/health")
async def health():
    return {
        "status":        "ok",
        "skills_count":  len(registry.list_skills()),
        "tools_count":   len(registry.list_tools()),
        "sessions_count": len(list_sessions()),
    }


# ── 入口 ──────────────────────────────────────────────────────────
if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8001, reload=False)

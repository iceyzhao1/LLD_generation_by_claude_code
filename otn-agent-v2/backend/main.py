"""
backend/main.py — 通用 Skill Agent + FastAPI

两阶段设计：
  Phase I  · Intent Match  → 扫描 skills/，模型判断匹配哪个 skill
  Phase II · Skill Workflow → 按匹配 skill 的 SKILL.md 逐阶段执行
"""
import sys
import json
import uuid
import re
import tempfile
import subprocess
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel
import httpx

# ── 路径设置 ──────────────────────────────────────────────────────
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tools.skill_loader  import list_skills, load_skill_main, load_reference, build_skills_menu
from tools.script_runner import run_script, list_scripts

# ── 网关配置 ──────────────────────────────────────────────────────
X_HW_ID     = "com.huawei.gtsdata.datalinkpro"
X_HW_APPKEY = "uk1X3CPJfs4zkdK9mB0qSw=="
BASE_URL    = "https://apigw-dgg-b0.huawei.com/api/prod/pangu_s_maas/deepseek-r1/v1/chat/completions"
MODEL       = "DeepSeek-R1"

HEADERS = {
    "X-HW-ID":      X_HW_ID,
    "X-HW-APPKEY":  X_HW_APPKEY,
    "Content-Type": "application/json",
}

# ── 通用 Function Calling Tools ───────────────────────────────────
# 三类：skill 发现类 / 脚本执行类 / 文件读取类
TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "list_skills",
            "description": "列出所有可用的 skill 及其名称和描述，用于匹配用户意图",
            "parameters": {"type": "object", "properties": {}, "required": []}
        }
    },
    {
        "type": "function",
        "function": {
            "name": "load_reference",
            "description": "按需加载某个 skill 下的 reference 文件（渐进式上下文披露）",
            "parameters": {
                "type": "object",
                "properties": {
                    "skill_dir": {"type": "string", "description": "skill 目录名，如 otn-cutover"},
                    "filename":  {"type": "string", "description": "reference 文件名，如 fields-optical.md"},
                },
                "required": ["skill_dir", "filename"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "run_script",
            "description": "执行某个 skill 下的 Python 脚本获取结构化数据（如解析Excel、查询设备模板）",
            "parameters": {
                "type": "object",
                "properties": {
                    "skill_dir":   {"type": "string", "description": "skill 目录名，如 otn-cutover"},
                    "script_name": {"type": "string", "description": "脚本名（不含.py），如 parse_excel"},
                    "args":        {"type": "object", "description": "传给脚本的参数，如 {\"file_path\": \"mock\"}"},
                },
                "required": ["skill_dir", "script_name"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "读取项目目录下的任意文本文件",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "相对于项目根目录的文件路径"}
                },
                "required": ["path"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "list_dir",
            "description": "列出项目目录下某个路径的文件和子目录",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "相对于项目根目录的路径，默认为根目录"}
                },
                "required": []
            }
        }
    },
]

# ── Tool 执行分发 ─────────────────────────────────────────────────
def dispatch_tool(name: str, args: dict) -> str:
    """统一工具调用入口，返回 JSON 字符串"""
    try:
        if name == "list_skills":
            result = list_skills()

        elif name == "load_reference":
            content = load_reference(args["skill_dir"], args["filename"])
            result = {"success": bool(content), "content": content}

        elif name == "run_script":
            result = run_script(
                skill_dir=args["skill_dir"],
                script_name=args["script_name"],
                args=args.get("args", {}),
            )

        elif name == "read_file":
            from tools.file_reader import read_file
            content = read_file(args["path"])
            result = {"success": True, "content": content}

        elif name == "list_dir":
            from tools.file_reader import list_dir
            result = {"success": True, "entries": list_dir(args.get("path", "."))}

        else:
            result = {"success": False, "error": f"未知工具: {name}"}

    except Exception as e:
        result = {"success": False, "error": str(e)}

    return json.dumps(result, ensure_ascii=False, indent=2)

# ── 系统 Prompt 构建 ──────────────────────────────────────────────
INTENT_MATCH_PROMPT = """你是一个通用 Skill Agent。

你的职责分两个阶段：

## Phase 0 · Intent Match（skill 未确定时）
可用 skill 列表已预加载在本 prompt 末尾。
根据用户意图直接判断匹配哪个 skill，然后：
1. 用 `read_file` 读取对应 skill 的 SKILL.md（路径格式：skills/{dir_name}/SKILL.md）
2. 按 SKILL.md 中的 workflow 立即开始执行
意图不明确时，简短询问用户后再判断，不要自行猜测。

## Phase 1+ · Skill Workflow（skill 已确定后）
- 严格按照已加载 SKILL.md 的 phase 指令执行
- 需要参考文档时调用 `load_reference` 按需加载
- 需要数据时调用 `run_script` 执行对应脚本
- 需要读文件或列目录时调用 `read_file` / `list_dir`

## 核心原则
- 每次只问用户 1 个问题，最多 2 个
- 禁止列清单式提问
- 工具调用对用户透明，结果自然融入回复
- 如果没有匹配的 skill，如实告知用户
"""

def build_system_prompt(session: dict) -> str:
    """根据会话状态构建 system prompt"""
    matched_skill = session.get("matched_skill")

    if not matched_skill:
        # Phase 0: 把 skills 菜单直接嵌入 prompt
        # 用户第一句话到来时模型就能直接判断意图，无需额外工具调用
        skills_menu = session.get("skills_menu", build_skills_menu())
        prompt = INTENT_MATCH_PROMPT + f"""

---

## 当前可用 Skills（已预加载）

{skills_menu}

> 根据用户意图，调用 `read_file` 读取对应 skill 的 SKILL.md 开始执行。
> 如果意图不明确，可以向用户询问后再判断。
"""
    else:
        # Phase II: 通用指令 + 已加载的 skill 主文件
        skill_content = session.get("skill_content", "")
        prompt = INTENT_MATCH_PROMPT + f"\n\n---\n\n## 当前激活的 Skill\n\n{skill_content}"

    # 状态注释（对模型可见，帮助定位）
    phase = session.get("current_phase", 0)
    skill = matched_skill or "未匹配"
    prompt += f"\n\n<!-- [Agent State] Phase={phase} Skill={skill} -->"
    return prompt

# ── 会话存储 ──────────────────────────────────────────────────────
sessions: dict[str, dict] = {}

# ── FastAPI ───────────────────────────────────────────────────────
app = FastAPI(title="Universal Skill Agent API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

class ChatRequest(BaseModel):
    message: str

class ChatResponse(BaseModel):
    reply: str
    done: bool
    phase: int = 0
    matched_skill: str = ""
    tool_calls_made: list[str] = []
    tool_results: list[dict] = []

# ── Agent Loop ────────────────────────────────────────────────────
def run_agent(session_id: str, user_message: str) -> ChatResponse:
    session = sessions[session_id]
    session["history"].append({"role": "user", "content": user_message})

    system_prompt = build_system_prompt(session)

    tool_calls_made = []
    tool_results    = []
    max_iter        = 8  # 通用 Agent 可能需要更多轮（意图匹配 + workflow）

    for _ in range(max_iter):

        # ── 构造 messages（华为网关不支持 system role）────────
        messages = []
        for i, msg in enumerate(session["history"]):
            if i == 0 and msg["role"] == "user":
                messages.append({
                    "role":    "user",
                    "content": f"[背景说明]\n{system_prompt}\n\n[用户消息]\n{msg['content']}"
                })
            else:
                messages.append(msg)

        payload = {
            "model":    MODEL,
            "messages": messages,
            "tools":    TOOLS,
            "tool_choice": "auto",
            "temperature": 0.3,
            "chat_template_kwargs": {"enable_thinking": False},
        }

        # ── 调用网关 ──────────────────────────────────────────
        try:
            resp = httpx.post(BASE_URL, headers=HEADERS, json=payload,
                              timeout=300.0, trust_env=False)
            resp.raise_for_status()
        except httpx.HTTPStatusError as e:
            status = e.response.status_code
            text   = e.response.text
            print(f"=== 请求失败 status={status} ===\n{text}")
            raise RuntimeError(f"调用大模型接口失败: status={status}") from e

        data    = resp.json()
        choice  = data["choices"][0]
        message = choice["message"]
        session["history"].append(message)

        tool_calls = message.get("tool_calls") or []

        # ── 无工具调用 → 返回 ─────────────────────────────────
        if not tool_calls:
            reply = message.get("content") or ""
            reply = re.sub(r"<think>.*?</think>", "", reply, flags=re.DOTALL).strip()

            # 检测方案完成
            DONE_SIGNALS = ["===方案生成完毕===", "## 一、割接概述", "## 五、回退方案"]
            done = any(s in reply for s in DONE_SIGNALS)
            if done and "===方案生成完毕===" not in reply:
                reply += "\n\n===方案生成完毕==="
            if done:
                session["done"] = True

            # 打印阶段日志
            phase = session.get("current_phase", 0)
            skill = session.get("matched_skill", "未匹配")
            print(f"\n{'='*55}")
            print(f"  Phase={phase}  Skill={skill}  Done={done}")
            print(f"{'='*55}\n")

            return ChatResponse(
                reply=reply,
                done=done,
                phase=phase,
                matched_skill=skill,
                tool_calls_made=tool_calls_made,
                tool_results=tool_results,
            )

        # ── 有工具调用 → 执行 ────────────────────────────────
        for tc in tool_calls:
            func      = tc.get("function") or {}
            func_name = func.get("name", "")
            try:
                func_args = json.loads(func.get("arguments") or "{}")
            except json.JSONDecodeError:
                func_args = {}

            print(f"[Tool] {func_name}({func_args})")
            raw = dispatch_tool(func_name, func_args)

            # 更新会话状态
            _update_session_state(session, func_name, func_args, raw)

            # 记录给前端
            tool_calls_made.append(func_name)
            try:
                parsed = json.loads(raw)
            except Exception:
                parsed = raw
            tool_results.append({"tool": func_name, "args": func_args, "result": parsed})

            session["history"].append({
                "role":         "tool",
                "tool_call_id": tc.get("id", ""),
                "name":         func_name,
                "content":      raw,
            })

            # system prompt 可能需要更新（skill 刚被匹配到）
            system_prompt = build_system_prompt(session)

    return ChatResponse(
        reply="（Agent 超过最大迭代次数，请重试）",
        done=False,
        phase=session.get("current_phase", 0),
        matched_skill=session.get("matched_skill", ""),
        tool_calls_made=tool_calls_made,
        tool_results=tool_results,
    )


def _update_session_state(session: dict, tool_name: str, args: dict, raw_result: str):
    """工具调用后更新会话状态（skill 匹配、阶段推进等）"""
    try:
        result = json.loads(raw_result)
    except Exception:
        return

    if tool_name == "list_skills":
        # 模型拿到 skill 列表后，下一轮会判断匹配哪个
        session["current_phase"] = 1

    elif tool_name == "read_file":
        # 如果读的是某个 SKILL.md，记录为已匹配的 skill
        path = args.get("path", "")
        if "SKILL.md" in path and result.get("success"):
            content = result.get("content", "")
            # 从路径推断 skill dir_name
            parts = Path(path).parts
            if "skills" in parts:
                idx = list(parts).index("skills")
                if idx + 1 < len(parts):
                    session["matched_skill"]  = parts[idx + 1]
                    session["skill_content"]  = content
                    session["current_phase"]  = 2

    elif tool_name == "run_script":
        session["current_phase"] = max(session.get("current_phase", 0), 3)

    elif tool_name == "load_reference":
        session["current_phase"] = max(session.get("current_phase", 0), 2)

# ── 路由 ──────────────────────────────────────────────────────────
@app.post("/session")
async def create_session():
    sid = str(uuid.uuid4())
    # 会话创建时预加载 skills 菜单，避免用户第一句话时还要调工具
    skills_list = list_skills()
    skills_menu = build_skills_menu()

    sessions[sid] = {
        "history":       [],
        "done":          False,
        "matched_skill": None,
        "skill_content": "",
        "current_phase": 0,
        "skills_menu":   skills_menu,   # 预加载，直接嵌入 Phase 0 prompt
    }
    print(f"[Session {sid[:8]}] 预加载 {len(skills_list)} 个 skill: "
          f"{[s['name'] for s in skills_list]}")
    return {"session_id": sid, "available_skills": [s["name"] for s in skills_list]}


@app.post("/chat/{session_id}", response_model=ChatResponse)
async def chat(session_id: str, req: ChatRequest):
    if session_id not in sessions:
        raise HTTPException(status_code=404, detail="会话不存在，请先 POST /session")
    if sessions[session_id]["done"]:
        raise HTTPException(status_code=400, detail="方案已生成完毕，请开启新会话")
    return run_agent(session_id, req.message)


@app.get("/session/{session_id}/status")
async def session_status(session_id: str):
    if session_id not in sessions:
        raise HTTPException(status_code=404, detail="会话不存在")
    s = sessions[session_id]
    return {
        "session_id":    session_id,
        "done":          s["done"],
        "matched_skill": s.get("matched_skill"),
        "current_phase": s.get("current_phase", 0),
        "message_count": len(s["history"]),
    }


@app.get("/export/{session_id}")
async def export_plan(session_id: str):
    if session_id not in sessions:
        raise HTTPException(status_code=404, detail="会话不存在")
    s = sessions[session_id]
    if not s["done"]:
        raise HTTPException(status_code=400, detail="方案尚未生成完毕")

    plan_content = ""
    for msg in reversed(s["history"]):
        if msg.get("role") == "assistant" and msg.get("content"):
            plan_content = msg["content"]
            break

    with tempfile.NamedTemporaryFile(mode="w", suffix=".txt", delete=False, encoding="utf-8") as f:
        f.write(plan_content)
        tmp_path = f.name

    skill = s.get("matched_skill", "plan")
    return FileResponse(tmp_path, filename=f"OTN割接方案_{skill}_{session_id[:8]}.txt",
                        media_type="text/plain")


@app.get("/skills")
async def get_skills():
    """列出所有可用 skill（供前端展示）"""
    return {"skills": list_skills()}


@app.get("/health")
async def health():
    return {"status": "ok", "skills_count": len(list_skills())}

# Agent v2 — 通用 Skill Agent 框架

OTN Agent v2 的新一代 agent 核心，设计目标是**通用性**、**可视化**和**安全可控**。

与原 `backend/main.py` 的主要区别：

| | 原有 backend | 新 agent 框架 |
|--|------------|------------|
| 架构 | LLM 直接驱动 tool call，单体循环 | **显式 Workflow 规划 → 用户确认 → 逐步执行** |
| 权限 | 无权限控制 | read/write/execute/admin 分级，需用户批准 |
| 可视化 | 前端展示工具卡片 | 每步状态实时可见，含进度条 |
| 多轮确认 | 隐式 | 每个关键决策点都有明确的用户交互节点 |
| 端口 | 8000 | **8001**（独立运行，互不影响） |

---

## 目录结构

```
agent/
├── main.py               # FastAPI 入口（端口 8001）
├── models/
│   ├── workflow.py       # WorkflowPlan / WorkflowStep / PermissionLevel
│   └── registry.py       # SkillDef / ToolDef 数据结构
├── core/
│   ├── llm.py            # LLM 客户端（Huawei DeepSeek-R1 网关）
│   ├── permissions.py    # 权限管理器
│   ├── session.py        # 会话状态机（7 个状态）
│   ├── registry.py       # Skill/Tool 注册中心（启动时自动扫描）
│   ├── planner.py        # 意图理解 → WorkflowPlan（LLM 生成 JSON）
│   └── executor.py       # Workflow 执行引擎（逐步 + 权限拦截）
├── skills/
│   └── executor.py       # SKILL.md 规范执行器（phase 驱动多轮对话）
├── tools/
│   └── builtins.py       # 6 个内置工具
└── frontend/
    └── index.html        # 测试前端（单文件，Vue 3）
```

---

## 快速开始

### 1. 安装依赖

```bash
pip install -r requirements.txt
```

### 2. 启动 Agent 服务

```bash
# 方式一：直接运行
python agent/main.py
```

```bash
# 方式二：uvicorn（开发热重载）
uvicorn agent.main:app --port 8001 --reload
```

服务启动后输出：
```
[Registry] [tool] list_skills [read]
[Registry] [tool] run_script [execute]
...
[Registry] [skill] otn-cutover-planner (otn-cutover)
[Registry] 初始化完成：1 skills, 6 tools
INFO:     Uvicorn running on http://0.0.0.0:8001
```

### 3. 打开前端

直接在浏览器打开 `agent/frontend/index.html`（保持 agent 服务运行）。

---

## 会话状态机

```
用户发消息
    ↓
INIT ──→ PLANNING（LLM 规划 workflow）
              ↓ 规划成功
    AWAITING_PLAN_CONFIRM（展示方案，等用户确认）
              ↓ 用户说"确认"
         EXECUTING（自动执行 read 步骤）
              ↓                      ↓
   AWAITING_PERMISSION        SKILL_DIALOGUE
   （等待权限批准）              （Skill 内部多轮对话）
              ↓                      ↓
              └──────→ COMPLETED ←──┘
```

每个状态对应不同的用户交互方式：

| 状态 | 用户需要做什么 |
|------|--------------|
| `awaiting_plan_confirm` | 回复 `确认` / `修改 <说明>` / `取消` |
| `awaiting_permission` | 回复 `允许本次` / `允许会话` / `拒绝` |
| `skill_dialogue` | 正常对话（回答 Skill 的问题） |
| `completed` | 创建新会话 |

---

## 权限系统

操作分四个级别，级别越高需要越明确的授权：

| 级别 | 说明 | 默认行为 |
|------|------|---------|
| `read` | 读取文件、列目录、查询 skill 列表 | **自动执行** |
| `execute` | 执行 Skill 脚本（argparse + JSON stdout） | 需确认（Skill 脚本可设为自动） |
| `write` | 写入文件（覆盖） | **需要用户确认** |
| `admin` | 高危操作（删除等） | **永远需要逐次确认** |

授权粒度：
- `允许本次` — 仅此次操作
- `允许会话` — 本会话内同级别操作自动通过

---

## API 参考

Base URL: `http://localhost:8001`

### 创建会话

```http
POST /agent/session
```

响应：
```json
{
  "session_id": "uuid",
  "state": "init",
  "registered_skills": [...],
  "registered_tools": [...],
  "message": "会话已创建..."
}
```

### 发送消息

```http
POST /agent/chat/{session_id}
Content-Type: application/json

{ "message": "帮我生成一个OTN割接方案" }
```

响应：
```json
{
  "reply": "## 规划方案（共 2 步）...",
  "state": "awaiting_plan_confirm",
  "plan": {
    "id": "...",
    "intent": "生成OTN割接方案",
    "matched_skill": "otn-cutover",
    "steps": [
      {
        "id": "...",
        "type": "skill_run",
        "description": "执行OTN割接方案生成技能",
        "action": "otn-cutover",
        "permission": "execute",
        "status": "pending"
      }
    ],
    "status": "draft"
  },
  "tool_calls": []
}
```

### 查询会话状态

```http
GET /agent/session/{session_id}
```

### 查询工作流方案

```http
GET /agent/session/{session_id}/plan
```

### 热重载 Skills

```http
POST /agent/skills/refresh
```

新增 skill 目录后无需重启，调用此接口即可生效。

### 列出已注册能力

```http
GET /agent/skills
```

### 健康检查

```http
GET /agent/health
```

---

## 内置工具（6 个）

| 工具名 | 权限 | 说明 |
|--------|------|------|
| `list_skills` | read | 列出所有注册 skill |
| `load_reference` | read | 加载 skill 的参考 .md 文件 |
| `read_file` | read | 读取项目目录下的文件 |
| `list_dir` | read | 列目录 |
| `run_script` | execute | 执行 skill Python 脚本 |
| `write_file` | write | 写入文件（需用户确认） |

---

## 扩展指南

### 添加新 Skill

1. 创建 `skills/{name}/SKILL.md`（含 YAML frontmatter）：

```markdown
---
name: my-skill-name
description: |
  一句话描述这个 skill 的用途
---

## 使用规范
...

## Phase 0 · 开始
...
```

2. 可选：添加 `skills/{name}/references/*.md` 和 `skills/{name}/scripts/*.py`

3. 调用 `POST /agent/skills/refresh` 热重载，无需重启服务

### 添加新内置工具

在 `agent/tools/builtins.py` 中添加处理函数和 `ToolDef` 注册：

```python
def _h_my_tool(args: dict) -> dict:
    # 处理逻辑...
    return {"success": True, "result": ...}

ToolDef(
    name="my_tool",
    description="工具描述",
    parameters={
        "type": "object",
        "properties": { "param": {"type": "string"} },
        "required": ["param"],
    },
    handler=_h_my_tool,
    permission="read",  # read / execute / write / admin
)
```

---

## 与原有 backend 的关系

两套系统**独立运行，互不影响**：

- `backend/main.py` → 端口 8000，原有前端 `frontend/index.html`
- `agent/main.py` → 端口 8001，新前端 `agent/frontend/index.html`

共享资源（只读）：
- `skills/otn-cutover/` — 同一套 skill 定义
- `tools/` — 同一套工具库（agent 层包装调用）

---

## 开发说明

- **Python 版本**：3.9+（Pydantic 模型使用 `Optional[X]`，不用 `X | None`）
- **LLM**：Huawei DeepSeek-R1 网关，配置在 `agent/core/llm.py`
- **会话存储**：进程内 dict，重启后丢失（生产可替换为 Redis）
- **Windows 兼容**：`main.py` 启动时强制 UTF-8 控制台输出

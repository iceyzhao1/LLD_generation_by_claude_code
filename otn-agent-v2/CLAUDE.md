# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

OTN Agent v2 is a multi-skill AI agent platform for generating OTN (Optical Transport Network) cutover and migration plans through multi-turn dialogue. The backend is Python (FastAPI) with a Vue.js frontend, driven by Huawei's DeepSeek-R1 LLM via a gateway API.

## Development Commands

```bash
# Install dependencies
pip install -r requirements.txt

# Run the backend server (serves API on http://localhost:8000)
python backend/main.py

# Test skill scripts directly
python skills/otn-cutover/scripts/get_device_template.py --model "华为OSN9800"
python skills/otn-cutover/scripts/parse_excel.py --file_path mock
```

The frontend is a single HTML file (`frontend/index.html`) — open in a browser with the backend running.

## Architecture

### Two-Phase Agent Design

**Phase 0 — Intent Match**: The agent calls `list_skills()` to discover available skills, then the LLM matches user intent to a skill.

**Phase 1+ — Skill Workflow**: The matched skill's `SKILL.md` drives the conversation through numbered phases. The agent progressively loads reference documents and runs scripts as needed.

The main agent loop lives in `backend/main.py → run_agent()`. It runs up to 8 iterations per user message, making tool calls until the LLM responds with plain text.

### Core Tools (Function Calling)

The LLM has access to 5 tools defined in `backend/main.py`:
- `list_skills()` — discovers all skills under `skills/`
- `load_reference(skill_dir, filename)` — loads a reference `.md` file on-demand
- `run_script(skill_dir, script_name, args)` — runs a Python script, expects JSON stdout
- `read_file(path)` — reads arbitrary project files
- `list_dir(path)` — lists directory contents

Tool dispatch is in `dispatch_tool()`. State transitions (phase advancement) are in `_update_session_state()`.

### Skill System

Skills live in `skills/{skill-name}/` and are auto-discovered. Each skill needs:
- `SKILL.md` — frontmatter with `name`/`description` + phase-by-phase workflow instructions
- `references/` — `.md` files loaded on-demand (e.g., field lists, plan templates)
- `scripts/` — Python scripts that accept argparse args and **must output valid JSON to stdout**

The only current skill is `otn-cutover`, which supports 3 plan types: optical-layer (`optical`), single-site (`single-site`), and service migration (`service`). Reference files follow naming conventions: `fields-{type}.md` and `plan-{type}.md`.

### Session State

Sessions are held in-memory in `sessions: dict` keyed by UUID. Each session tracks:
- `history` — full message history for the LLM
- `matched_skill` / `current_phase` — workflow position
- `skill_content` — loaded SKILL.md text
- `done` — whether the `===方案生成完毕===` completion signal has been seen

### API Endpoints

| Method | Path | Purpose |
|--------|------|---------|
| POST | `/session` | Create session, preloads skills menu |
| POST | `/chat/{session_id}` | Send message, get agent reply |
| GET | `/session/{session_id}/status` | Check session state |
| GET | `/export/{session_id}` | Download generated plan as `.txt` |
| GET | `/skills` | List available skills |
| GET | `/health` | Health check |

## Claude Code Permissions

See `.claude/settings.json` — writing to `backend/` and `.claude/` is **denied**. You can read all files and write under `skills/`. Scripts under `skills/` and `tools/` can be run with `python`.

## Extending the System

**New skill**: Create `skills/{name}/SKILL.md` (with `name:` and `description:` in frontmatter). It's auto-discovered by `tools/skill_loader.py`.

**New plan type in otn-cutover**: Add `fields-{type}.md` and `plan-{type}.md` to `skills/otn-cutover/references/`, then update `skills/otn-cutover/SKILL.md` to reference them.

**New scripts**: Add to `skills/{name}/scripts/`. Scripts must use argparse and print a single JSON object to stdout. Return `{"error": "..."}` on failure (non-zero exit is also caught).

**New agent tools**: Add to `TOOLS` list in `backend/main.py` and add a handler in `dispatch_tool()`.

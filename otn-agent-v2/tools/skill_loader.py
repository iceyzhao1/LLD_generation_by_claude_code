"""
skill_loader.py — 通用 Skill 发现与加载工具

提供：
  list_skills()              → 扫描 skills/ 目录，返回所有 skill 的 name+description
  load_skill_main(name)      → 读取某个 skill 的 SKILL.md 完整内容
  load_reference(name, file) → 读取某个 skill 的 references/{file}
  get_skill_path(name)       → 返回 skill 根目录路径
"""
import re
from pathlib import Path

# skills 目录（相对于项目根）
SKILLS_ROOT = Path(__file__).parent.parent / "skills"


def _parse_frontmatter(content: str) -> dict:
    """从 SKILL.md 解析 YAML frontmatter（仅解析 name 和 description）"""
    if not content.startswith("---"):
        return {}
    end = content.find("---", 3)
    if end == -1:
        return {}
    fm_block = content[3:end].strip()
    result = {}
    # 简单解析：支持 name: xxx 和多行 description: |
    lines = fm_block.split("\n")
    current_key = None
    current_val_lines = []
    for line in lines:
        if re.match(r"^\w+:", line) and not line.startswith(" "):
            if current_key:
                result[current_key] = "\n".join(current_val_lines).strip()
            parts = line.split(":", 1)
            current_key = parts[0].strip()
            val = parts[1].strip() if len(parts) > 1 else ""
            current_val_lines = [val] if val and val != "|" else []
        elif current_key and line.startswith(" "):
            current_val_lines.append(line.strip())
    if current_key:
        result[current_key] = "\n".join(current_val_lines).strip()
    return result


def list_skills() -> list[dict]:
    """
    扫描 skills/ 目录，返回所有可用 skill 列表。
    每个元素：{name, description, path, has_scripts, has_references}
    热加载：新增 skill 目录无需修改代码。
    """
    skills = []
    if not SKILLS_ROOT.exists():
        return skills

    for skill_dir in sorted(SKILLS_ROOT.iterdir()):
        if not skill_dir.is_dir():
            continue
        skill_md = skill_dir / "SKILL.md"
        if not skill_md.exists():
            continue

        content = skill_md.read_text(encoding="utf-8")
        fm = _parse_frontmatter(content)

        skills.append({
            "name":             fm.get("name", skill_dir.name),
            "dir_name":         skill_dir.name,
            "description":      fm.get("description", ""),
            "path":             str(skill_dir),
            "has_scripts":      (skill_dir / "scripts").exists(),
            "has_references":   (skill_dir / "references").exists(),
            "scripts":          [f.stem for f in (skill_dir / "scripts").glob("*.py")]
                                if (skill_dir / "scripts").exists() else [],
            "references":       [f.name for f in (skill_dir / "references").glob("*.md")]
                                if (skill_dir / "references").exists() else [],
        })
    return skills


def load_skill_main(dir_name: str) -> str:
    """读取 skill 的 SKILL.md 完整内容"""
    path = SKILLS_ROOT / dir_name / "SKILL.md"
    if path.exists():
        return path.read_text(encoding="utf-8")
    return ""


def load_reference(dir_name: str, filename: str) -> str:
    """读取 skill 的某个 reference 文件"""
    path = SKILLS_ROOT / dir_name / "references" / filename
    if path.exists():
        return path.read_text(encoding="utf-8")
    return ""


def list_references(dir_name: str) -> list[str]:
    """列出 skill 下所有 reference 文件名"""
    ref_dir = SKILLS_ROOT / dir_name / "references"
    if ref_dir.exists():
        return [f.name for f in sorted(ref_dir.glob("*.md"))]
    return []


def get_skill_path(dir_name: str) -> Path:
    """返回 skill 根目录路径"""
    return SKILLS_ROOT / dir_name


def build_skills_menu() -> str:
    """生成供模型判断意图用的 skill 菜单文本"""
    skills = list_skills()
    if not skills:
        return "当前没有可用的 skill。"
    lines = ["# 可用 Skills\n"]
    for s in skills:
        lines.append(f"## {s['name']} (dir: {s['dir_name']})")
        lines.append(f"{s['description']}\n")
    return "\n".join(lines)

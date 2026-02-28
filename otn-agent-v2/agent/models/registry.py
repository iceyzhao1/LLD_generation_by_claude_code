"""
agent/models/registry.py — Skill 和 Tool 注册表数据模型
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable


@dataclass
class SkillDef:
    """已注册 Skill 的描述"""
    name:            str
    dir_name:        str
    description:     str
    path:            Path
    has_scripts:     bool
    has_references:  bool
    scripts:         list[str] = field(default_factory=list)
    references:      list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "name":           self.name,
            "dir_name":       self.dir_name,
            "description":    self.description,
            "path":           str(self.path),
            "has_scripts":    self.has_scripts,
            "has_references": self.has_references,
            "scripts":        self.scripts,
            "references":     self.references,
        }


@dataclass
class ToolDef:
    """已注册内置工具的描述"""
    name:        str
    description: str
    parameters:  dict       # JSON Schema
    handler:     Callable
    permission:  str = "read"

    def to_llm_spec(self) -> dict:
        """转为 OpenAI function calling 格式"""
        return {
            "type": "function",
            "function": {
                "name":        self.name,
                "description": self.description,
                "parameters":  self.parameters,
            },
        }

"""
agent/core/permissions.py — 权限管理器

权限分级：
  read    → 默认开放，自动执行，无需确认
  execute → Skill 脚本自动允许（action 含 skill 路径）；其他需要确认
  write   → 每次需要用户确认（除非已授予会话权限）
  admin   → 永远需要逐次确认

授予粒度：
  once    → 仅允许本次操作
  session → 本会话内同级别权限全部自动允许
  deny    → 拒绝，步骤将被跳过
"""
from __future__ import annotations

import json
from enum import Enum
from typing import Optional


class PermissionGrant(str, Enum):
    ONCE    = "once"     # 仅本次
    SESSION = "session"  # 本会话
    DENY    = "deny"     # 拒绝


class PermissionManager:
    """管理单个会话内的权限状态"""

    # 永远自动允许的权限级别
    AUTO_ALLOW = {"read"}

    def __init__(self):
        # 会话级别已授予权限：存储 (permission_level, action_or_"*") 元组
        self._session_grants: set[tuple[str, str]] = set()

    def needs_approval(self, permission: str, action: str = "*") -> bool:
        """判断某操作是否需要用户审批"""
        if permission in self.AUTO_ALLOW:
            return False

        # 检查超级授权（所有权限）
        if ("*", "*") in self._session_grants:
            return False

        # 检查该级别的会话授权（作用于所有 action）
        if (permission, "*") in self._session_grants:
            return False

        # 检查精确 action 授权
        if (permission, action) in self._session_grants:
            return False

        return True

    def grant(self, permission: str, action: str, grant: PermissionGrant):
        """记录用户的授权决定"""
        if grant == PermissionGrant.SESSION:
            # 授予该级别下所有 action
            self._session_grants.add((permission, "*"))
        # ONCE 和 DENY 不持久化到 session_grants

    def format_request(
        self,
        permission: str,
        action: str,
        description: str,
        args: dict = None,
    ) -> str:
        """格式化权限申请提示，供前端展示"""
        ICONS = {"write": "✏️ ", "execute": "⚡", "admin": "⚠️ "}
        icon = ICONS.get(permission, "🔐")

        lines = [
            f"",
            f"### {icon} 需要权限确认",
            f"",
            f"**操作**：{description}",
            f"**权限级别**：`{permission}`",
            f"**动作**：`{action}`",
        ]
        if args:
            lines.append(f"**参数**：`{json.dumps(args, ensure_ascii=False)}`")

        lines += [
            f"",
            f"请选择授权方式：",
            f"- `允许本次` — 仅允许此次操作",
            f"- `允许会话` — 本会话内同类操作均自动允许",
            f"- `拒绝` — 跳过此步骤",
        ]
        return "\n".join(lines)

    def parse_user_decision(self, text: str) -> Optional[PermissionGrant]:
        """解析用户的权限响应文本"""
        t = text.strip()
        if any(kw in t for kw in ["允许本次", "本次", "once", "yes", "是", "好"]):
            return PermissionGrant.ONCE
        if any(kw in t for kw in ["允许会话", "会话", "session", "全部允许", "一直"]):
            return PermissionGrant.SESSION
        if any(kw in t for kw in ["拒绝", "跳过", "no", "deny", "否", "不"]):
            return PermissionGrant.DENY
        return None

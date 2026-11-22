"""运维连接后端：SSH / 数据库 / Redis / ES / Docker。

服务模块各自懒加载第三方客户端；连接成功后登记到活动会话表，
应用退出时由 ``close_all()`` 统一释放。
"""

from __future__ import annotations

from typing import Any

_live_sessions: list[Any] = []


def track(session: Any) -> None:
    if session not in _live_sessions:
        _live_sessions.append(session)


def untrack(session: Any) -> None:
    if session in _live_sessions:
        _live_sessions.remove(session)


def close_all() -> None:
    for session in list(_live_sessions):
        try:
            session.close()
        except Exception:  # noqa: BLE001 - 退出路径上的清理不应抛出
            pass
    _live_sessions.clear()
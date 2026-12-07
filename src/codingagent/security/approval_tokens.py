"""Scoped, expiring approval grants.

A grant records who approved what, for which repository/branch, and may be
limited by expiry and use count. Persisted at ``~/.codingagent/approvals.json``.
"""

from __future__ import annotations

import json
import os
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path

from codingagent.app.paths import approvals_path

APPROVALS_PATH = approvals_path()


@dataclass(frozen=True)
class ApprovalScope:
    policy: str
    action: str
    repository: str = ""
    branch: str = ""


@dataclass
class ApprovalGrant:
    token: str
    scope: ApprovalScope
    actor: str = "user"
    reason: str = ""
    created_at: float = field(default_factory=time.time)
    expires_at: float | None = None
    max_uses: int | None = None
    uses: int = 0
    revoked: bool = False

    def active(self, now: float | None = None) -> bool:
        if self.revoked:
            return False
        now = now or time.time()
        if self.expires_at is not None and now >= self.expires_at:
            return False
        if self.max_uses is not None and self.uses >= self.max_uses:
            return False
        return True


class ApprovalTokenStore:
    def __init__(self, path: Path | None = None, load: bool = True):
        self.path = path or APPROVALS_PATH
        self._grants: dict[str, ApprovalGrant] = {}
        if load:
            self.load()

    # -- persistence -------------------------------------------------------

    def load(self) -> None:
        if not self.path.is_file():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        for raw in data.get("grants") or []:
            try:
                scope = ApprovalScope(**raw["scope"])
                grant = ApprovalGrant(scope=scope, **{k: v for k, v in raw.items() if k != "scope"})
            except (KeyError, TypeError):
                continue
            self._grants[grant.token] = grant

    def save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            payload = {"grants": [asdict(grant) for grant in self._grants.values()]}
            self.path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            os.chmod(self.path, 0o600)
        except OSError:
            pass

    # -- operations --------------------------------------------------------

    def grant(
        self,
        scope: ApprovalScope,
        *,
        actor: str = "user",
        reason: str = "",
        ttl: int | None = None,
        max_uses: int | None = None,
    ) -> ApprovalGrant:
        grant = ApprovalGrant(
            token=uuid.uuid4().hex,
            scope=scope,
            actor=actor,
            reason=reason,
            expires_at=time.time() + ttl if ttl else None,
            max_uses=max_uses,
        )
        self._grants[grant.token] = grant
        self.save()
        return grant

    def matches(
        self,
        policy: str,
        action: str,
        repository: str = "",
        branch: str = "",
        *,
        consume: bool = False,
    ) -> bool:
        for grant in self._grants.values():
            scope = grant.scope
            if scope.policy != policy or scope.action != action:
                continue
            if scope.repository and scope.repository != repository:
                continue
            if scope.branch and scope.branch != branch:
                continue
            if not grant.active():
                continue
            if consume:
                grant.uses += 1
                self.save()
            return True
        return False

    def verify(
        self, policy: str, action: str, repository: str = "", branch: str = ""
    ) -> bool:
        return self.matches(policy, action, repository, branch)

    def revoke(self, token: str, actor: str = "user") -> bool:
        grant = self._grants.get(token)
        if grant is None or grant.revoked:
            return False
        grant.revoked = True
        self.save()
        return True

    def list_active(self) -> list[ApprovalGrant]:
        return [grant for grant in self._grants.values() if grant.active()]

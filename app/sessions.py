"""伺服器端 session(ASGI middleware)。

為什麼不用 Starlette 內建的 SessionMiddleware:那個把整包資料簽章後放在 cookie,
內容(含 refresh token)會跑到瀏覽器 —— 契約 §4.10 禁止 token 落地到瀏覽器。
這裡 cookie 只放一個隨機 token,資料存在 PostgreSQL 的 sessions 表,
而且表裡存的是 token 的 sha256(資料庫外洩也無法拿來冒用)。

介面與 Starlette 相同(`request.session` 是一個 dict),所以 Authlib 可以直接用。
"""

import hashlib
import logging
import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session as DBSession
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import MutableHeaders
from starlette.requests import HTTPConnection
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.models import Session as SessionRow

log = logging.getLogger(__name__)

COOKIE_NAME = "apppulse_session"


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class ServerSession(dict):
    """會記錄「有沒有被改過」的 dict;沒改過就不寫資料庫。"""

    def __init__(self, data: dict | None = None, *, row_id: str | None = None):
        super().__init__(data or {})
        self.row_id = row_id  # 目前資料庫裡那一列的 id(= token 雜湊)
        self.modified = False
        self.regenerate = False

    def _touch(self) -> None:
        self.modified = True

    def __setitem__(self, key, value):
        self._touch()
        super().__setitem__(key, value)

    def __delitem__(self, key):
        self._touch()
        super().__delitem__(key)

    def clear(self):
        self._touch()
        super().clear()

    def pop(self, *args):
        self._touch()
        return super().pop(*args)

    def update(self, *args, **kwargs):
        self._touch()
        super().update(*args, **kwargs)

    def setdefault(self, key, default=None):
        if key not in self:
            self._touch()
        return super().setdefault(key, default)

    def rotate(self) -> None:
        """登入成功時換一個新的 session id,防 session fixation。"""
        self.regenerate = True
        self.modified = True


class SessionMiddleware:
    def __init__(self, app: ASGIApp, *, base_path: str, hours: int, secure: bool):
        self.app = app
        self.base = base_path.rstrip("/")
        self.hours = hours
        self.secure = secure

    def _cookie(self, value: str, max_age: int) -> str:
        parts = [
            f"{COOKIE_NAME}={value}",
            f"Path={self.base}/",
            f"Max-Age={max_age}",
            "HttpOnly",
            "SameSite=Lax",
        ]
        if self.secure:
            parts.append("Secure")
        return "; ".join(parts)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path = scope.get("path", "")
        # 靜態檔與範圍外的路徑不碰 session:省掉每個 CSS / JS 都查一次資料庫
        if (
            scope["type"] != "http"
            or not path.startswith(f"{self.base}/")
            or path.startswith(f"{self.base}/static/")
        ):
            await self.app(scope, receive, send)
            return

        engine = scope["app"].state.engine
        token = HTTPConnection(scope).cookies.get(COOKIE_NAME)
        session = await run_in_threadpool(self._load, engine, token)
        scope["session"] = session

        async def send_wrapper(message: Message) -> None:
            if message["type"] == "http.response.start":
                cookie = await run_in_threadpool(self._save, engine, session)
                if cookie:
                    MutableHeaders(scope=message).append("set-cookie", cookie)
            await send(message)

        await self.app(scope, receive, send_wrapper)

    def _load(self, engine, token: str | None) -> ServerSession:
        if not token:
            return ServerSession()
        row_id = _hash(token)
        try:
            with DBSession(engine) as db:
                row = db.get(SessionRow, row_id)
                if row is None or row.expires_at <= datetime.now(UTC):
                    return ServerSession()
                return ServerSession(row.data, row_id=row_id)
        except Exception:  # noqa: BLE001 —— DB 不通時當作沒登入,healthz 仍要能回 503
            log.warning("session load failed")
            return ServerSession()

    def _save(self, engine, session: ServerSession) -> str | None:
        """把 session 寫回資料庫,回傳要送出的 Set-Cookie(不需要時回 None)。"""
        if not session.modified:
            return None
        with DBSession(engine) as db:
            # 清空 = 登出:刪列、清 cookie
            if not session:
                if session.row_id:
                    db.execute(delete(SessionRow).where(SessionRow.id == session.row_id))
                    db.commit()
                return self._cookie("", 0)

            if session.regenerate and session.row_id:
                db.execute(delete(SessionRow).where(SessionRow.id == session.row_id))
                session.row_id = None

            new_token = None
            if session.row_id is None:
                new_token = secrets.token_urlsafe(32)
                session.row_id = _hash(new_token)
                # 順手清掉過期的列:不需要另外排程(排程沒跑就等於沒有)
                db.execute(delete(SessionRow).where(SessionRow.expires_at <= datetime.now(UTC)))
                row = SessionRow(
                    id=session.row_id,
                    expires_at=datetime.now(UTC) + timedelta(hours=self.hours),
                )
                db.add(row)
            else:
                row = db.scalar(select(SessionRow).where(SessionRow.id == session.row_id))
                if row is None:  # 這期間被 front-channel logout 刪掉了:不復活它
                    return self._cookie("", 0)

            user = session.get("user") or {}
            row.data = dict(session)
            row.sub = user.get("sub")
            row.oidc_sid = session.get("oidc_sid")
            db.commit()
            if new_token:
                return self._cookie(new_token, self.hours * 3600)
            return None


def delete_sessions_by_oidc_sid(engine, sid: str) -> int:
    """front-channel logout:刪掉同一個 Keycloak session 的所有本地 session。"""
    with DBSession(engine) as db:
        n = db.execute(delete(SessionRow).where(SessionRow.oidc_sid == sid)).rowcount
        db.commit()
        return n

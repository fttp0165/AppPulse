"""登入使用者、CSRF 與權限判斷。

🔴 授權只看 session 裡登入當下 token 的 `sub` 與 groups(憲法 Keycloak/OIDC 紅線);
姓名、email 只用來顯示。
"""

import secrets
from dataclasses import dataclass

from fastapi import HTTPException, Request

from app import oidc


@dataclass(frozen=True)
class User:
    sub: str
    name: str
    email: str | None
    username: str | None
    groups: tuple[str, ...]
    is_admin: bool


class LoginRequired(Exception):  # noqa: N818 —— 這是流程訊號,不是錯誤
    """未登入:由 main.py 的例外處理導向登入頁。"""


def _user_from_session(request: Request) -> User | None:
    data = request.session.get("user")
    if not data:
        return None
    groups = tuple(data.get("groups") or ())
    admin_group = request.app.state.settings.admin_group
    return User(
        sub=data["sub"],
        name=data.get("name") or data["sub"],
        email=data.get("email"),
        username=data.get("username"),
        groups=groups,
        is_admin=admin_group in groups,
    )


async def current_user(request: Request) -> User | None:
    """目前登入者;沒登入或續期失敗(帳號被停用)時回 None。

    伺服器端算繪的 App 必須自己續期(契約 §3.3):access token 只有 300 秒,
    到期就用 refresh token 換;Keycloak 拒絕(帳號停用、SSO session 結束)就登出。
    """
    user = _user_from_session(request)
    if user is None:
        return None
    if not await oidc.ensure_fresh(request):
        request.session.clear()
        return None
    return user


async def require_user(request: Request) -> User:
    user = await current_user(request)
    if user is None:
        raise LoginRequired()
    return user


def csrf_token(request: Request) -> str:
    """表單用 CSRF token,一個 session 一個(模板裡呼叫)。"""
    token = request.session.get("csrf")
    if not token:
        token = secrets.token_urlsafe(32)
        request.session["csrf"] = token
    return token


async def verify_csrf(request: Request) -> None:
    """所有 POST 都要過這關。比對用常數時間,避免逐字元猜測。"""
    form = await request.form()
    sent = form.get("csrf_token")
    expected = request.session.get("csrf")
    if not expected or not isinstance(sent, str) or not secrets.compare_digest(sent, expected):
        raise HTTPException(status_code=403, detail="表單已過期,請重新整理頁面後再送出")

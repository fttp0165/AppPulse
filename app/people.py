"""登入紀錄、處理人指派與稽核(畫面無關的部分)。"""

from datetime import UTC, datetime

from sqlalchemy import exists, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session as DBSession

from app.models import AppHandler, AuditLog, KnownUser


def record_login(engine, user: dict) -> None:
    """登入時更新「登入過的人」。供管理員挑處理人用。"""
    values = {
        "sub": user["sub"],
        "name": (user.get("name") or user["sub"])[:100],
        "username": (user.get("username") or None),
        "email": (user.get("email") or None),
        "last_login_at": datetime.now(UTC),
    }
    stmt = insert(KnownUser).values(**values)
    stmt = stmt.on_conflict_do_update(
        index_elements=["sub"], set_={k: stmt.excluded[k] for k in values if k != "sub"}
    )
    with DBSession(engine) as db:
        db.execute(stmt)
        db.commit()


def handled_slugs(db: DBSession, sub: str) -> set[str]:
    return set(db.scalars(select(AppHandler.app_slug).where(AppHandler.user_sub == sub)))


def is_handler(db: DBSession, sub: str) -> bool:
    return bool(db.scalar(select(exists().where(AppHandler.user_sub == sub))))


def audit(db: DBSession, actor_sub: str, action: str, target: str, **detail) -> None:
    """寫一筆稽核紀錄(與業務異動在同一個交易裡,一起成功或一起失敗)。"""
    db.add(AuditLog(actor_sub=actor_sub, action=action, target=target, detail=detail))

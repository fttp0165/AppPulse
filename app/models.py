"""ORM 模型。M0 只有共用的 Base;資料表自 M1 起加(設計計畫書 §5)。"""

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass

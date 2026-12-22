"""統計儀表板(M4a)。

指標的定義寫在 dev-log `2026-12-22_M4a_統計儀表板.md` 的「定義」表,
`tests/test_stats.py` 照那張表驗;改定義要三處一起改。

做法:把範圍內每一筆回報連同「結案時間」「首次回覆時間」一次撈出來,
在 Python 裡分桶計算。回報量是每月數十筆等級,這樣比寫一串 GROUP BY 好讀、好驗;
哪天慢了再改成資料庫端彙總(介面不變)。
"""

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from html import escape
from statistics import median

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session as DBSession

from app.models import CLOSED_STATUSES, STATUSES, App, Ticket, TicketMessage

# 台灣沒有日光節約時間,固定 +8 即可;不用 zoneinfo,容器裡少一個要裝 tzdata 的理由
TAIPEI = timezone(timedelta(hours=8))
OPEN_STATUSES = ("new", "in_progress")
WEEKS = 12
RECENT_DAYS = 30

# dataviz 預設色盤第 1、2 格(已驗證的色覺安全組合);兩條線的顏色跟著「指標」走,不跟排序走
COLOR_CREATED = "#257de0"
COLOR_CLOSED = "#f47230"


@dataclass
class Summary:
    open_count: int = 0
    new_count: int = 0
    created_30d: int = 0
    closed_30d: int = 0
    first_reply_median_hours: float | None = None
    first_reply_sample: int = 0


@dataclass
class WeekBucket:
    start: date  # 台北時間的週一
    created: int = 0
    closed: int = 0


@dataclass
class AppRow:
    slug: str
    name: str
    counts: dict[str, int] = field(default_factory=lambda: dict.fromkeys(STATUSES, 0))
    oldest_open_days: int | None = None


@dataclass
class Stats:
    summary: Summary
    weeks: list[WeekBucket]
    apps: list[AppRow]


def _week_start(moment: datetime) -> date:
    """這個時刻在台北時間屬於哪一週(回傳該週週一)。"""
    local = moment.astimezone(TAIPEI).date()
    return local - timedelta(days=local.weekday())


def compute(db: DBSession, *, scope: list[str] | None, app: str | None, now: datetime) -> Stats:
    """算出儀表板的全部數字。

    scope: 看得到的系統(None = 全部,平台管理員);app: 使用者選的系統。
    兩者取交集 —— 處理人帶別人的 app 只會得到 0,不會看到別人的數字。
    now 由呼叫端傳入,測試才能用固定時間驗。
    """
    conds = []
    if scope is not None:
        conds.append(Ticket.app_slug.in_(scope))
    if app:
        conds.append(Ticket.app_slug == app)

    # 結案時間:目前已結案的回報,最後一則狀態訊息的時間。
    # 只對「現在是結案狀態」的回報有意義 —— 重開後還沒再結案的,就不算結案。
    closed_at = (
        select(func.max(TicketMessage.created_at))
        .where(TicketMessage.ticket_id == Ticket.id, TicketMessage.kind == "status")
        .correlate(Ticket)
        .scalar_subquery()
    )
    # 首次回覆:回報人看得到的、別人寫的第一則留言。內部備註回報人看不到,不算回覆。
    first_reply = (
        select(func.min(TicketMessage.created_at))
        .where(
            TicketMessage.ticket_id == Ticket.id,
            TicketMessage.kind == "comment",
            TicketMessage.is_internal.is_(False),
            TicketMessage.author_sub != Ticket.reporter_sub,
        )
        .correlate(Ticket)
        .scalar_subquery()
    )
    rows = db.execute(
        select(Ticket.app_slug, Ticket.status, Ticket.created_at, closed_at, first_reply).where(*conds)
    ).all()

    # 範圍內的系統:啟用中的,加上已停用但還有回報的(否則那些回報在表上消失)
    app_conds = []
    if scope is not None:
        app_conds.append(App.slug.in_(scope))
    if app:
        app_conds.append(App.slug == app)
    used = select(Ticket.app_slug).distinct()
    apps = db.scalars(
        select(App)
        .where(*app_conds, or_(App.is_active, App.slug.in_(used)))
        .order_by(App.sort_order, App.slug)
    ).all()
    app_rows = {a.slug: AppRow(slug=a.slug, name=a.name_zh) for a in apps}

    this_week = _week_start(now)
    weeks = [WeekBucket(start=this_week - timedelta(weeks=WEEKS - 1 - i)) for i in range(WEEKS)]
    by_start = {w.start: w for w in weeks}
    recent = now - timedelta(days=RECENT_DAYS)

    summary = Summary()
    reply_hours: list[float] = []
    oldest_open: dict[str, datetime] = {}
    for slug, status, created, closed, replied in rows:
        is_open = status in OPEN_STATUSES
        is_closed = status in CLOSED_STATUSES
        if is_open:
            summary.open_count += 1
            if slug not in oldest_open or created < oldest_open[slug]:
                oldest_open[slug] = created
        if status == "new":
            summary.new_count += 1
        if created >= recent:
            summary.created_30d += 1
            if replied is not None:
                reply_hours.append((replied - created).total_seconds() / 3600)
        if is_closed and closed is not None and closed >= recent:
            summary.closed_30d += 1

        bucket = by_start.get(_week_start(created))
        if bucket:
            bucket.created += 1
        if is_closed and closed is not None:
            bucket = by_start.get(_week_start(closed))
            if bucket:
                bucket.closed += 1

        row = app_rows.get(slug)
        if row:
            row.counts[status] += 1

    if reply_hours:
        summary.first_reply_median_hours = median(reply_hours)
        summary.first_reply_sample = len(reply_hours)
    for slug, created in oldest_open.items():
        if slug in app_rows:
            app_rows[slug].oldest_open_days = (now - created).days

    return Stats(summary=summary, weeks=weeks, apps=list(app_rows.values()))


# ── 趨勢圖 ──────────────────────────────────────────────────────────

_W, _H = 720, 260
_LEFT, _RIGHT, _TOP, _BOTTOM = 36, 84, 16, 32  # 右邊留給線尾標名


def _nice_max(value: int) -> int:
    """y 軸上限取「好讀」的數:至少 4,且能被 4 等分成整數格。"""
    top = max(value, 4)
    return top + (-top % 4)


def trend_svg(weeks: list[WeekBucket]) -> str:
    """近 12 週新增 vs 結案的折線圖,回傳一段內嵌 SVG。

    伺服器端畫圖:不引入圖表套件、不需放寬 CSP、離線可開(portal 憲法第四條 5)。
    所有文字都是數字與日期,仍一律 escape。
    """
    top = _nice_max(max([w.created for w in weeks] + [w.closed for w in weeks] + [0]))
    plot_w = _W - _LEFT - _RIGHT
    plot_h = _H - _TOP - _BOTTOM
    step = plot_w / (len(weeks) - 1) if len(weeks) > 1 else 0

    def x(i: int) -> float:
        return _LEFT + i * step

    def y(v: int) -> float:
        return _TOP + plot_h - v / top * plot_h

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {_W} {_H}" width="100%" '
        'role="img" aria-label="近 12 週每週新增與結案件數" class="trend-chart">'
    ]
    # 格線與 y 軸刻度:淺灰、退到後面
    for k in range(5):
        v = top * k // 4
        gy = y(v)
        parts.append(
            f'<line x1="{_LEFT}" x2="{_W - _RIGHT}" y1="{gy:.1f}" y2="{gy:.1f}" '
            f'stroke="{"#bdbdbd" if k == 0 else "#ececec"}" stroke-width="1"/>'
        )
        parts.append(
            f'<text x="{_LEFT - 8}" y="{gy + 4:.1f}" text-anchor="end" font-size="11" '
            f'fill="#666666">{v}</text>'
        )
    # x 軸:隔週標日期,避免擠在一起
    for i, w in enumerate(weeks):
        if i % 2 == 1 or i == len(weeks) - 1:
            label = escape(f"{w.start.month}/{w.start.day}")
            parts.append(
                f'<text x="{x(i):.1f}" y="{_H - 10}" text-anchor="middle" font-size="11" '
                f'fill="#666666">{label}</text>'
            )

    series = [
        ("新增", COLOR_CREATED, [w.created for w in weeks]),
        ("結案", COLOR_CLOSED, [w.closed for w in weeks]),
    ]
    # 線尾標名:兩個值太近時錯開,免得字疊在一起
    end_y = [y(vals[-1]) for _, _, vals in series]
    if abs(end_y[0] - end_y[1]) < 14:
        mid = (end_y[0] + end_y[1]) / 2
        end_y = [mid - 8, mid + 8] if series[0][2][-1] >= series[1][2][-1] else [mid + 8, mid - 8]

    for (name, color, vals), label_y in zip(series, end_y, strict=True):
        points = " ".join(f"{x(i):.1f},{y(v):.1f}" for i, v in enumerate(vals))
        parts.append(
            f'<polyline points="{points}" fill="none" stroke="{color}" stroke-width="2" '
            'stroke-linejoin="round" stroke-linecap="round"/>'
        )
        for i, (w, v) in enumerate(zip(weeks, vals, strict=True)):
            tip = escape(f"{w.start.month}/{w.start.day} 那週 {name} {v} 件")
            # 點 8px、白色描邊隔開兩條線;外圈透明大圈當滑過的熱區(比點本身大)
            parts.append(
                f"<g><title>{tip}</title>"
                f'<circle cx="{x(i):.1f}" cy="{y(v):.1f}" r="10" fill="transparent"/>'
                f'<circle cx="{x(i):.1f}" cy="{y(v):.1f}" r="4" fill="{color}" '
                'stroke="#ffffff" stroke-width="2"/></g>'
            )
        parts.append(
            f'<text x="{x(len(vals) - 1) + 10:.1f}" y="{label_y + 4:.1f}" font-size="12" '
            f'fill="#191919">{escape(name)} {vals[-1]}</text>'
        )
    parts.append("</svg>")
    return "".join(parts)

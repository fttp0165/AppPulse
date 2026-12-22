"""M4a:統計儀表板(dev-log 2026-12-22_M4a_統計儀表板.md 的「定義」表)。

計算以固定的「現在」驗:台北 2026-12-22(週二)12:00 = 04:00 UTC。
資料直接用 SQL 寫入,才能控制送出時間;sub 一律 test-…(不放真實人員資料)。
"""

import re
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session as DBSession

from app import stats
from tests.conftest import csrf_from, dev_login, engine_for, requires_db

pytestmark = requires_db

NOW = datetime(2026, 12, 22, 4, 0, tzinfo=UTC)


def _ticket(conn, *, app, kind="bug", status, created, reporter="test-alice"):
    return conn.execute(
        text(
            "INSERT INTO tickets (app_slug, kind, title, body_html, status, reporter_sub, "
            "reporter_name, created_at, updated_at) VALUES (:a, :k, '標題', '<p>x</p>', :s, :r, "
            "'回報甲', :c, :c) RETURNING id"
        ),
        {"a": app, "k": kind, "s": status, "r": reporter, "c": created},
    ).scalar_one()


def _msg(conn, tid, *, at, author="test-hank", kind="comment", internal=False):
    conn.execute(
        text(
            "INSERT INTO ticket_messages (ticket_id, kind, author_sub, author_name, body_html, "
            "is_internal, created_at) VALUES (:t, :k, :au, '某人', '<p>y</p>', :i, :at)"
        ),
        {"t": tid, "k": kind, "au": author, "i": internal, "at": at},
    )


@pytest.fixture
def scenario(clean_db):
    """六筆回報(rfwo 五筆、core 一筆),涵蓋每一條定義。"""
    d, h = timedelta(days=1), timedelta(hours=1)
    engine = engine_for(clean_db)
    with engine.begin() as conn:
        # T1 新回報、沒人回
        _ticket(conn, app="rfwo", status="new", created=NOW - 2 * d)
        # T2 處理中;回報人自己留言、內部備註都不算首次回覆,處理人公開回覆在 +5h
        t2_at = NOW - 10 * d
        t2 = _ticket(conn, app="rfwo", kind="feature", status="in_progress", created=t2_at)
        _msg(conn, t2, at=t2_at + 0.5 * h, author="test-alice")
        _msg(conn, t2, at=t2_at + 1 * h, internal=True)
        _msg(conn, t2, at=t2_at + 5 * h)
        # T3 已完成:+3h 回覆、15 天前結案
        t3_at = NOW - 20 * d
        t3 = _ticket(conn, app="rfwo", status="done", created=t3_at)
        _msg(conn, t3, at=t3_at + 3 * h)
        _msg(conn, t3, at=NOW - 15 * d, kind="status")
        # T4 已完成,但送出與結案都在 30 天外
        t4 = _ticket(conn, app="rfwo", status="done", created=NOW - 60 * d)
        _msg(conn, t4, at=NOW - 40 * d, kind="status")
        # T5 結案後被回報人重開(現在是處理中)→ 不算結案;+1h 回覆
        t5_at = NOW - 25 * d
        t5 = _ticket(conn, app="rfwo", status="in_progress", created=t5_at)
        _msg(conn, t5, at=t5_at + 1 * h)
        _msg(conn, t5, at=NOW - 20 * d, kind="status")
        # T6 core 不處理:+2h 回覆、昨天結案
        t6_at = NOW - 5 * d
        t6 = _ticket(conn, app="core", status="wontfix", created=t6_at)
        _msg(conn, t6, at=t6_at + 2 * h, author="test-olga")
        _msg(conn, t6, at=NOW - 1 * d, kind="status", author="test-olga")
    yield engine
    engine.dispose()


def _compute(engine, scope, app=None):
    with DBSession(engine) as db:
        return stats.compute(db, scope=scope, app=app, now=NOW)


# ── 計算 ────────────────────────────────────────────────────────────


def test_summary_for_admin_counts_everything(scenario):
    s = _compute(scenario, None).summary
    assert (s.open_count, s.new_count, s.created_30d, s.closed_30d) == (3, 1, 5, 2)
    # 首次回覆:T2 5h、T3 3h、T5 1h、T6 2h → 中位數 2.5
    assert s.first_reply_median_hours == pytest.approx(2.5)
    assert s.first_reply_sample == 4


def test_summary_for_handler_only_counts_own_apps(scenario):
    s = _compute(scenario, ["rfwo"]).summary
    assert (s.open_count, s.new_count, s.created_30d, s.closed_30d) == (3, 1, 4, 1)
    assert s.first_reply_median_hours == pytest.approx(3.0)
    assert s.first_reply_sample == 3


def test_app_filter_cannot_widen_scope(scenario):
    """處理人帶別人的系統:只會得到 0,不會看到別人的數字。"""
    s = _compute(scenario, ["rfwo"], app="core").summary
    assert (s.open_count, s.new_count, s.created_30d, s.closed_30d) == (0, 0, 0, 0)
    assert s.first_reply_median_hours is None
    assert s.first_reply_sample == 0


def test_app_filter_narrows_for_admin(scenario):
    s = _compute(scenario, None, app="core").summary
    assert (s.open_count, s.created_30d, s.closed_30d) == (0, 1, 1)


def test_weekly_buckets_use_taipei_monday(scenario):
    weeks = _compute(scenario, None).weeks
    assert len(weeks) == 12
    assert weeks[0].start == date(2026, 10, 5)
    assert weeks[-1].start == date(2026, 12, 21)  # 本週(週一)
    created = {w.start: w.created for w in weeks if w.created}
    closed = {w.start: w.closed for w in weeks if w.closed}
    assert created == {
        date(2026, 10, 19): 1,  # T4
        date(2026, 11, 23): 1,  # T5
        date(2026, 11, 30): 1,  # T3
        date(2026, 12, 7): 1,  # T2
        date(2026, 12, 14): 2,  # T1(週日 12:00)、T6
    }
    # T5 重開後未結案,不算;T4 結案在 11-12
    assert closed == {date(2026, 11, 9): 1, date(2026, 12, 7): 1, date(2026, 12, 21): 1}


def test_monday_midnight_taipei_belongs_to_that_week(clean_db):
    engine = engine_for(clean_db)
    monday_0000_taipei = datetime(2026, 12, 20, 16, 0, tzinfo=UTC)
    with engine.begin() as conn:
        _ticket(conn, app="rfwo", status="new", created=monday_0000_taipei)
        _ticket(conn, app="rfwo", status="new", created=monday_0000_taipei - timedelta(seconds=1))
    weeks = _compute(engine, None).weeks
    engine.dispose()
    assert weeks[-1].created == 1
    assert weeks[-2].created == 1


def test_per_app_rows(scenario):
    rows = {r.slug: r for r in _compute(scenario, None).apps}
    rfwo, core = rows["rfwo"], rows["core"]
    assert rfwo.counts == {"new": 1, "in_progress": 2, "done": 2, "wontfix": 0}
    assert rfwo.oldest_open_days == 25  # T5
    assert core.counts == {"new": 0, "in_progress": 0, "done": 0, "wontfix": 1}
    assert core.oldest_open_days is None


def test_per_app_rows_respect_scope(scenario):
    slugs = {r.slug for r in _compute(scenario, ["rfwo"]).apps}
    assert slugs == {"rfwo"}


def test_trend_svg_is_self_contained(scenario):
    svg = stats.trend_svg(_compute(scenario, None).weeks)
    assert svg.startswith("<svg") and svg.rstrip().endswith("</svg>")
    assert svg.count("<polyline") == 2  # 新增、結案兩條線
    assert "#257de0" in svg and "#f47230" in svg
    assert "新增" in svg and "結案" in svg  # 線尾直接標名
    assert svg.count("<title>") >= 24  # 每個點有滑過提示
    assert "http://" not in svg.replace("http://www.w3.org/2000/svg", "")
    assert "https://" not in svg


def test_trend_svg_handles_all_zero():
    weeks = [stats.WeekBucket(start=date(2026, 12, 21) - timedelta(weeks=11 - i)) for i in range(12)]
    svg = stats.trend_svg(weeks)
    assert svg.count("<polyline") == 2
    assert "nan" not in svg.lower()


# ── 頁面與權限 ────────────────────────────────────────────────────────


def _assign(root, slug, sub):
    token = csrf_from(root, "/feedback/admin/apps")
    r = root.post(f"/feedback/admin/apps/{slug}/handlers", data={"csrf_token": token, "user_sub": sub})
    assert r.status_code == 303


def test_stats_requires_login(client_db):
    r = client_db.get("/feedback/stats/")
    assert r.status_code == 303
    assert r.headers["location"].startswith("/feedback/oidc/login")


def test_reporter_gets_403(dev_client):
    dev_login(dev_client, sub="test-alice", name="回報甲")
    assert dev_client.get("/feedback/stats/").status_code == 403
    assert "/feedback/stats/" not in dev_client.get("/feedback/").text  # 導覽列不出現


def test_handler_sees_only_own_apps(make_dev_client):
    hank, root = make_dev_client(), make_dev_client()
    dev_login(hank, sub="test-hank", name="處理乙")
    dev_login(root, sub="test-root", name="管理丁", admin=True)
    _assign(root, "rfwo", "test-hank")
    page = hank.get("/feedback/stats/")
    assert page.status_code == 200
    assert "RF 工作委託單" in page.text
    assert "Sporton Core" not in page.text and "/feedback/stats/?app=core" not in page.text
    assert 'href="/feedback/stats/"' in hank.get("/feedback/").text  # 導覽列有連結


def test_admin_page_has_chart_legend_and_table(dev_client):
    dev_login(dev_client, sub="test-root", name="管理丁", admin=True)
    html = dev_client.get("/feedback/stats/").text
    assert "<svg" in html and html.count("<polyline") == 2
    assert "近 12 週" in html
    assert "<details" in html and "<table" in html  # 數字表(不靠顏色辨識)
    assert "首次回覆" in html and "未結案" in html
    # 零外部資源
    assert not re.search(r'(src|href)="https?://', html)


def test_admin_app_filter_select(dev_client):
    dev_login(dev_client, sub="test-root", name="管理丁", admin=True)
    r = dev_client.get("/feedback/stats/?app=rfwo")
    assert r.status_code == 200
    assert '<option value="rfwo" selected' in r.text

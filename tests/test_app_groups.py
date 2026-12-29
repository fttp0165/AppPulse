"""UI-4(Q-20261218-1416):回報表單的「系統」下拉選單依使用者群組過濾。

下拉選單過濾是減少雜訊、不是授權:伺服器端不擋送出(dev-log 寫明理由)。
"""

import re

import pytest
from sqlalchemy import text

from tests.conftest import csrf_from, engine_for, requires_db

pytestmark = requires_db

DEFAULTS = {
    "core": "/svc/core",
    "plm": "/svc/plm",
    "rfwo": "/svc/rfwo",
    "compliance": "/svc/compliance",
    "specdb": "/svc/specdb",
    "sense-bookmark": "/svc/sense-bookmark",
    "upload": "/svc/upload",
    "survey": "/svc/survey",
    "training": "/svc/training",
    "portal": None,
    "inbox": None,
    "sense": None,
    "feedback": None,
}


def login(client, sub, name, groups=(), admin=False):
    data = {
        "csrf_token": csrf_from(client, "/feedback/dev-login"),
        "sub": sub,
        "name": name,
        "next": "/feedback/",
    }
    data["groups"] = "\n".join(groups)
    if admin:
        data["admin"] = "true"
    assert client.post("/feedback/dev-login", data=data).status_code == 303


def options(html):
    """回報表單「系統」下拉選單的 slug(依出現順序)。"""
    select = re.search(r'<select[^>]*id="app".*?</select>', html, re.S).group(0)
    return [s for s in re.findall(r'<option value="([^"]*)"', select) if s]


def selected(html):
    select = re.search(r'<select[^>]*id="app".*?</select>', html, re.S).group(0)
    m = re.search(r'<option value="([^"]+)"\s+selected', select)
    return m.group(1) if m else None


@pytest.fixture
def db_url(clean_db):
    # 每個測試從預設值開始(別的測試可能改過)
    eng = engine_for(clean_db)
    with eng.begin() as conn:
        for slug, group in DEFAULTS.items():
            conn.execute(text("UPDATE apps SET required_group = :g WHERE slug = :s"), {"g": group, "s": slug})
        conn.execute(text("TRUNCATE app_handlers, audit_log"))
    eng.dispose()
    return clean_db


def test_migration_seeds_required_groups(db_url):
    eng = engine_for(db_url)
    with eng.connect() as conn:
        rows = dict(conn.execute(text("SELECT slug, required_group FROM apps")).all())
    eng.dispose()
    assert rows == DEFAULTS


def test_member_sees_only_open_and_own_systems(db_url, make_dev_client):
    c = make_dev_client()
    login(c, "u1", "一般甲", groups=["/svc/rfwo", "/svc/other"])
    got = options(c.get("/feedback/").text)
    assert "rfwo" in got
    for open_slug in ("portal", "inbox", "sense", "feedback"):
        assert open_slug in got
    for hidden in ("plm", "core", "survey", "training"):
        assert hidden not in got


def test_user_without_groups_sees_only_open_systems(db_url, make_dev_client):
    c = make_dev_client()
    login(c, "u2", "一般乙")
    assert sorted(options(c.get("/feedback/").text)) == sorted(["portal", "inbox", "sense", "feedback"])


def test_link_from_app_preselects_even_without_group(db_url, make_dev_client):
    c = make_dev_client()
    login(c, "u2", "一般乙")
    html = c.get("/feedback/new?app=plm").text
    assert "plm" in options(html)
    assert selected(html) == "plm"


def test_failed_submit_keeps_chosen_system(db_url, make_dev_client):
    c = make_dev_client()
    login(c, "u2", "一般乙")
    token = csrf_from(c, "/feedback/")
    r = c.post(
        "/feedback/tickets",
        data={
            "csrf_token": token,
            "app": "plm",
            "kind": "bug",
            "title": "",
            "body_html": "",
            "source_url": "",
        },
    )
    assert r.status_code == 400
    assert selected(r.text) == "plm"


def test_submit_not_blocked_by_group(db_url, make_dev_client):
    c = make_dev_client()
    login(c, "u2", "一般乙")
    token = csrf_from(c, "/feedback/")
    r = c.post(
        "/feedback/tickets",
        data={"csrf_token": token, "app": "plm", "kind": "bug", "title": "PLM 卡住", "body_html": "<p>x</p>"},
    )
    assert r.status_code == 303


def test_admin_sees_all(db_url, make_dev_client):
    c = make_dev_client()
    login(c, "root", "管理員", admin=True)
    assert set(options(c.get("/feedback/").text)) == set(DEFAULTS)


def test_handler_sees_all(db_url, make_dev_client):
    h = make_dev_client()
    login(h, "hank", "處理人")
    eng = engine_for(db_url)
    with eng.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO app_handlers (app_slug, user_sub, created_by_sub) "
                "VALUES ('rfwo', 'hank', 'root')"
            )
        )
    eng.dispose()
    assert set(options(h.get("/feedback/").text)) == set(DEFAULTS)


def test_inactive_system_still_hidden(db_url, make_dev_client):
    eng = engine_for(db_url)
    with eng.begin() as conn:
        conn.execute(text("UPDATE apps SET is_active = false WHERE slug = 'inbox'"))
    eng.dispose()
    c = make_dev_client()
    login(c, "u2", "一般乙")
    try:
        assert "inbox" not in options(c.get("/feedback/").text)
    finally:
        with eng.begin() as conn:
            conn.execute(text("UPDATE apps SET is_active = true WHERE slug = 'inbox'"))
        eng.dispose()


# ── 系統管理:改群組 ─────────────────────────────────────────────


def _update(client, slug, group, **over):
    page = client.get("/feedback/admin/apps").text
    token = re.search(r'name="csrf_token" value="([^"]+)"', page).group(1)
    data = {
        "csrf_token": token,
        "name_zh": over.get("name_zh", "RF 工作委託單"),
        "base_path": over.get("base_path", "/rfwo/"),
        "sort_order": "40",
        "is_active": "true",
        "required_group": group,
    }
    return client.post(f"/feedback/admin/apps/{slug}", data=data)


def test_admin_page_shows_and_updates_required_group(db_url, make_dev_client):
    c = make_dev_client()
    login(c, "root", "管理員", admin=True)
    page = c.get("/feedback/admin/apps").text
    assert re.search(r'name="required_group"[^>]*value="/svc/rfwo"', page)
    assert _update(c, "rfwo", "/svc/rfwo-new").status_code == 303
    eng = engine_for(db_url)
    with eng.connect() as conn:
        assert (
            conn.execute(text("SELECT required_group FROM apps WHERE slug='rfwo'")).scalar()
            == "/svc/rfwo-new"
        )
        audit = conn.execute(
            text("SELECT detail FROM audit_log WHERE action='app_update' ORDER BY id DESC LIMIT 1")
        )
        assert audit.scalar()["required_group"] == "/svc/rfwo-new"
    eng.dispose()


def test_admin_can_clear_required_group(db_url, make_dev_client):
    c = make_dev_client()
    login(c, "root", "管理員", admin=True)
    assert _update(c, "rfwo", "  ").status_code == 303
    eng = engine_for(db_url)
    with eng.connect() as conn:
        assert conn.execute(text("SELECT required_group FROM apps WHERE slug='rfwo'")).scalar() is None
    eng.dispose()


@pytest.mark.parametrize("bad", ["svc/rfwo", "/svc/rf wo", "/svc/<x>", "/" + "a" * 120])
def test_admin_rejects_bad_group(db_url, make_dev_client, bad):
    c = make_dev_client()
    login(c, "root", "管理員", admin=True)
    r = _update(c, "rfwo", bad)
    assert r.status_code == 400
    assert "群組" in r.text

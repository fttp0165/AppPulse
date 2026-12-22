"""M2:處理人後台與管理員維護(設計計畫書 §2、§3.3、§8 M2)。

角色:
  alice = 回報人      hank = rfwo 的處理人
  olga  = core 的處理人  root = 平台管理員
"""

import re

import pytest
from sqlalchemy import text

from tests.conftest import csrf_from, dev_login, engine_for, requires_db

pytestmark = requires_db


def _submit(client, *, app="rfwo", kind="bug", title="按鈕沒反應", body="<p>點了沒反應</p>"):
    token = csrf_from(client, "/feedback/")
    data = {
        "csrf_token": token,
        "app": app,
        "kind": kind,
        "title": title,
        "body_html": body,
        "source_url": "",
    }
    r = client.post("/feedback/tickets", data=data, headers={"user-agent": "TestBrowser/1.0"})
    assert r.status_code == 303, r.text
    return re.search(r"/t/(FB-\d{6})", r.headers["location"]).group(1)


def _post(client, path, data, page="/feedback/"):
    """帶 CSRF token 送出表單。token 從 page 取(預設首頁;非管理員打不開管理頁時也拿得到)。"""
    token = csrf_from(client, page if page != "/feedback/admin/apps" or _is_admin(client) else "/feedback/")
    return client.post(path, data={"csrf_token": token, **data})


def _is_admin(client):
    return client.get("/feedback/admin/apps").status_code == 200


def _assign(admin, slug, sub):
    return _post(
        admin, f"/feedback/admin/apps/{slug}/handlers", {"user_sub": sub}, page="/feedback/admin/apps"
    )


def _audit(db_url):
    engine = engine_for(db_url)
    with engine.connect() as conn:
        rows = conn.execute(text("SELECT action, actor_sub FROM audit_log ORDER BY id")).all()
    engine.dispose()
    return rows


@pytest.fixture
def people(make_dev_client):
    """四個登入好的瀏覽器;hank 負責 rfwo、olga 負責 core。"""
    alice, hank, olga, root = (make_dev_client() for _ in range(4))
    dev_login(alice, sub="test-alice", name="回報甲")
    dev_login(hank, sub="test-hank", name="處理乙")
    dev_login(olga, sub="test-olga", name="處理丙")
    dev_login(root, sub="test-root", name="管理丁", admin=True)
    assert _assign(root, "rfwo", "test-hank").status_code == 303
    assert _assign(root, "core", "test-olga").status_code == 303
    return {"alice": alice, "hank": hank, "olga": olga, "root": root}


# ── 使用者紀錄與指定處理人 ──────────────────────────────────────────


def test_users_are_recorded_on_login(dev_client, clean_db):
    dev_login(dev_client, sub="test-zed", name="登入過的人")
    engine = engine_for(clean_db)
    with engine.connect() as conn:
        name = conn.execute(text("SELECT name FROM users WHERE sub = 'test-zed'")).scalar_one()
    engine.dispose()
    assert name == "登入過的人"


def test_cannot_assign_user_who_never_logged_in(make_dev_client):
    root = make_dev_client()
    dev_login(root, sub="test-root", name="管理丁", admin=True)
    r = _assign(root, "rfwo", "test-nobody")
    assert r.status_code == 400
    assert "沒有登入過" in r.text


def test_assignment_is_audited(people, clean_db):
    actions = _audit(clean_db)
    assert ("handler_add", "test-root") in actions


# ── 處理人權限 ─────────────────────────────────────────────────────


def test_handler_sees_only_assigned_app(people):
    rfwo = _submit(people["alice"], app="rfwo", title="委託單問題")
    core = _submit(people["alice"], app="core", title="Core 問題")
    hank = people["hank"]
    listing = hank.get("/feedback/manage/").text
    assert rfwo in listing and core not in listing
    assert hank.get(f"/feedback/t/{rfwo}").status_code == 200
    assert hank.get(f"/feedback/t/{core}").status_code == 404


def test_non_handler_cannot_open_manage(people):
    assert people["alice"].get("/feedback/manage/").status_code == 403


def test_admin_sees_all_in_manage(people):
    a = _submit(people["alice"], app="rfwo")
    b = _submit(people["alice"], app="specdb")  # 沒有處理人的系統 → 管理員處理
    listing = people["root"].get("/feedback/manage/").text
    assert a in listing and b in listing


def test_manage_filters(people, clean_db):
    alice, root = people["alice"], people["root"]
    bug = _submit(alice, app="rfwo", kind="bug", title="匯出失敗")
    feat = _submit(alice, app="core", kind="feature", title="希望可以排序")
    done = _submit(alice, app="rfwo", title="已處理的那筆")
    engine = engine_for(clean_db)
    with engine.begin() as conn:
        conn.execute(text("UPDATE tickets SET status = 'done' WHERE id = :i"), {"i": int(done[3:])})
    engine.dispose()

    default = root.get("/feedback/manage/").text  # 預設只列未結案
    assert bug in default and feat in default and done not in default
    assert done in root.get("/feedback/manage/?status=all").text
    assert done in root.get("/feedback/manage/?status=done").text
    by_app = root.get("/feedback/manage/?app=core").text
    assert feat in by_app and bug not in by_app
    by_kind = root.get("/feedback/manage/?kind=feature").text
    assert feat in by_kind and bug not in by_kind
    by_q = root.get("/feedback/manage/?q=匯出").text
    assert bug in by_q and feat not in by_q


def test_handler_cannot_filter_into_other_app(people):
    core = _submit(people["alice"], app="core")
    assert core not in people["hank"].get("/feedback/manage/?app=core").text


# ── 改狀態 ────────────────────────────────────────────────────────


def _set_status(client, code, status, reason=""):
    return _post(client, f"/feedback/t/{code}/status", {"status": status, "reason": reason})


def test_handler_changes_status(people, clean_db):
    code = _submit(people["alice"])
    r = _set_status(people["hank"], code, "done")
    assert r.status_code == 303
    page = people["alice"].get(f"/feedback/t/{code}").text
    assert "已完成" in page
    assert "狀態改為「已完成」" in page
    assert ("status_change", "test-hank") in _audit(clean_db)


def test_wontfix_requires_reason(people):
    code = _submit(people["alice"])
    assert _set_status(people["hank"], code, "wontfix").status_code == 400
    assert _set_status(people["hank"], code, "wontfix", "屬於規格,不修改").status_code == 303
    assert "屬於規格,不修改" in people["alice"].get(f"/feedback/t/{code}").text


def test_invalid_status_rejected(people):
    code = _submit(people["alice"])
    assert _set_status(people["hank"], code, "deleted").status_code == 400


def test_reporter_cannot_change_status(people):
    code = _submit(people["alice"])
    assert _set_status(people["alice"], code, "done").status_code == 403


def test_other_handler_cannot_change_status(people):
    code = _submit(people["alice"], app="rfwo")
    assert _set_status(people["olga"], code, "done").status_code == 404


# ── 回覆與內部備註 ──────────────────────────────────────────────────


def _say(client, code, body, internal=False):
    data = {"body": body}
    if internal:
        data["internal"] = "true"
    return _post(client, f"/feedback/t/{code}/messages", data)


def test_internal_note_hidden_from_reporter(people):
    alice, hank = people["alice"], people["hank"]
    code = _submit(alice)
    assert _say(hank, code, "這是後端的錯,下週修", internal=True).status_code == 303
    assert "這是後端的錯" not in alice.get(f"/feedback/t/{code}").text
    listing = alice.get("/feedback/").text
    assert "新回覆" not in listing and "對話 0" in listing
    hank_page = hank.get(f"/feedback/t/{code}").text
    assert "這是後端的錯" in hank_page and "內部備註" in hank_page


def test_reporter_cannot_post_internal_note(people):
    alice = people["alice"]
    code = _submit(alice)
    _say(alice, code, "我自己的補充", internal=True)
    assert "我自己的補充" in alice.get(f"/feedback/t/{code}").text


def test_first_public_reply_moves_new_to_in_progress(people, clean_db):
    alice, hank = people["alice"], people["hank"]
    code = _submit(alice)

    def status():
        engine = engine_for(clean_db)
        with engine.connect() as conn:
            s = conn.execute(text("SELECT status FROM tickets")).scalar_one()
        engine.dispose()
        return s

    _say(hank, code, "內部先看", internal=True)
    assert status() == "new"  # 內部備註不算回覆
    _say(hank, code, "收到,處理中")
    assert status() == "in_progress"
    assert "新回覆" in alice.get("/feedback/").text


def test_manage_list_flags_new_comments(people):
    alice, hank = people["alice"], people["hank"]
    code = _submit(alice)
    hank.get(f"/feedback/t/{code}")  # 處理人看過了
    assert "新留言" not in hank.get("/feedback/manage/").text
    _say(alice, code, "補充:用 Edge 也一樣")
    assert "新留言" in hank.get("/feedback/manage/").text


def test_manager_sees_reporter_details(people):
    code = _submit(people["alice"])
    assert "TestBrowser/1.0" in people["hank"].get(f"/feedback/t/{code}").text
    assert "TestBrowser/1.0" not in people["alice"].get(f"/feedback/t/{code}").text


def test_nav_links_follow_roles(people):
    assert "處理回報" not in people["alice"].get("/feedback/").text
    assert "處理回報" in people["hank"].get("/feedback/").text
    assert "系統管理" not in people["hank"].get("/feedback/").text
    assert "系統管理" in people["root"].get("/feedback/").text


# ── 管理員:系統清單 ─────────────────────────────────────────────────


def test_admin_pages_forbidden_for_non_admin(people):
    hank = people["hank"]
    assert hank.get("/feedback/admin/apps").status_code == 403
    r = _post(
        hank, "/feedback/admin/apps", {"slug": "x", "name_zh": "x", "base_path": "/x/", "sort_order": "1"}
    )
    assert r.status_code == 403
    assert _assign(hank, "rfwo", "test-alice").status_code == 403


def _create_app(root, **overrides):
    data = {"slug": "newapp", "name_zh": "新系統", "base_path": "/newapp/", "sort_order": "200", **overrides}
    return _post(root, "/feedback/admin/apps", data, page="/feedback/admin/apps")


def test_admin_creates_app(people, clean_db):
    root, alice = people["root"], people["alice"]
    assert _create_app(root).status_code == 303
    assert '<option value="newapp"' in alice.get("/feedback/").text
    assert ("app_create", "test-root") in _audit(clean_db)
    try:
        assert _create_app(root).status_code == 400  # 重複
    finally:
        engine = engine_for(clean_db)
        with engine.begin() as conn:
            conn.execute(text("DELETE FROM apps WHERE slug = 'newapp'"))
        engine.dispose()


@pytest.mark.parametrize(
    "overrides",
    [
        {"slug": "New App"},
        {"slug": "a/b"},
        {"slug": ""},
        {"name_zh": ""},
        {"base_path": "newapp"},
        {"base_path": "/newapp"},
        {"sort_order": "abc"},
    ],
)
def test_admin_create_app_validation(people, overrides):
    assert _create_app(people["root"], **overrides).status_code == 400


def test_admin_deactivates_app(people, clean_db):
    root, alice = people["root"], people["alice"]
    data = {"name_zh": "法規資料庫", "base_path": "/specdb/", "sort_order": "60"}  # 不帶 is_active = 停用
    try:
        r = _post(root, "/feedback/admin/apps/specdb", data, page="/feedback/admin/apps")
        assert r.status_code == 303
        assert '<option value="specdb"' not in alice.get("/feedback/").text
        assert ("app_update", "test-root") in _audit(clean_db)
    finally:
        engine = engine_for(clean_db)
        with engine.begin() as conn:
            conn.execute(text("UPDATE apps SET is_active = true WHERE slug = 'specdb'"))
        engine.dispose()


def test_admin_removes_handler(people, clean_db):
    code = _submit(people["alice"], app="rfwo")
    root, hank = people["root"], people["hank"]
    r = _post(root, "/feedback/admin/apps/rfwo/handlers/test-hank/delete", {}, page="/feedback/admin/apps")
    assert r.status_code == 303
    assert hank.get(f"/feedback/t/{code}").status_code == 404
    assert ("handler_remove", "test-root") in _audit(clean_db)


def test_admin_page_lists_handlers(people):
    page = people["root"].get("/feedback/admin/apps").text
    assert "處理乙" in page and "處理丙" in page


def test_status_reason_is_escaped(people):
    code = _submit(people["alice"])
    _set_status(people["hank"], code, "wontfix", "<script>alert(1)</script>")
    page = people["alice"].get(f"/feedback/t/{code}").text
    assert "<script>alert(1)</script>" not in page
    assert "&lt;script&gt;" in page


def test_handler_cannot_post_to_other_app(people):
    code = _submit(people["alice"], app="rfwo")
    assert _say(people["olga"], code, "我不是負責人").status_code == 404


def test_removed_handler_loses_manage_link(people):
    root, hank = people["root"], people["hank"]
    _post(root, "/feedback/admin/apps/rfwo/handlers/test-hank/delete", {}, page="/feedback/admin/apps")
    assert hank.get("/feedback/manage/").status_code == 403

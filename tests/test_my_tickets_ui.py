"""UI-2(Q-20261218-1416):「我送出的回報」依系統分頁、展開就能回覆、送出前確認。

角色:alice = 回報人、bob = 另一個回報人、root = 平台管理員(代替處理人回覆)。
"""

import re

import pytest

from tests.conftest import csrf_from, dev_login, requires_db

pytestmark = requires_db


def _submit(client, *, app="rfwo", title="按鈕沒反應", body="<p>點了沒反應</p>"):
    token = csrf_from(client, "/feedback/")
    data = {
        "csrf_token": token,
        "app": app,
        "kind": "bug",
        "title": title,
        "body_html": body,
        "source_url": "",
    }
    r = client.post("/feedback/tickets", data=data)
    assert r.status_code == 303, r.text
    return re.search(r"/t/(FB-\d{6})", r.headers["location"]).group(1)


def _say(client, code, body, *, internal=False, back=None, sys=None):
    data = {"csrf_token": csrf_from(client, f"/feedback/t/{code}"), "body": body}
    if internal:
        data["internal"] = "true"
    if back:
        data["back"] = back
    if sys is not None:
        data["sys"] = sys
    return client.post(f"/feedback/t/{code}/messages", data=data)


@pytest.fixture
def alice(make_dev_client):
    c = make_dev_client()
    dev_login(c, sub="alice", name="回報人甲")
    return c


@pytest.fixture
def root(make_dev_client):
    c = make_dev_client()
    dev_login(c, sub="root", name="管理員", admin=True)
    return c


def _details(html, code):
    """取出某一筆的 <details> 區塊。"""
    m = re.search(rf'<details[^>]*id="{code}"[^>]*>.*?</details>', html, re.S)
    assert m, f"找不到 {code} 的展開區塊"
    return m.group(0)


# ── 1. 依系統分頁 ──────────────────────────────────────────────


def test_tabs_list_all_and_each_reported_system_with_counts(alice):
    _submit(alice, app="rfwo", title="工單一")
    _submit(alice, app="rfwo", title="工單二")
    _submit(alice, app="feedback", title="回報本身")
    html = alice.get("/feedback/").text
    count = r"\s*<span[^>]*>{}</span>"
    assert re.search(r'href="/feedback/\?sys=rfwo#mine"[^>]*>\s*RF 工作委託單' + count.format(2), html)
    assert re.search(
        r'href="/feedback/\?sys=feedback#mine"[^>]*>\s*AppPulse 問題回報\(本系統\)' + count.format(1), html
    )
    assert re.search(r'href="/feedback/#mine"[^>]*aria-current="page"[^>]*>\s*全部' + count.format(3), html)
    # 沒回報過的系統不出現分頁
    assert "?sys=core" not in html


def test_tab_filters_rows(alice):
    _submit(alice, app="rfwo", title="工單一")
    _submit(alice, app="feedback", title="回報本身")
    html = alice.get("/feedback/?sys=rfwo").text
    assert "工單一" in html and "回報本身" not in html
    assert re.search(r'href="/feedback/\?sys=rfwo#mine"[^>]*aria-current="page"', html)


def test_unknown_tab_means_all(alice):
    _submit(alice, app="rfwo", title="工單一")
    r = alice.get("/feedback/?sys=<script>")
    assert r.status_code == 200
    assert "工單一" in r.text
    assert "<script>" not in r.text.split("我送出的回報", 1)[1]


# ── 2. 展開可回覆 ──────────────────────────────────────────────


def test_expand_shows_body_public_messages_and_reply_form(alice, root):
    code = _submit(alice, app="rfwo", title="工單一", body="<p>原始說明</p>")
    assert _say(root, code, "我們看一下").status_code == 303
    assert _say(root, code, "只給處理人看", internal=True).status_code == 303
    block = _details(alice.get("/feedback/").text, code)
    assert "原始說明" in block
    assert "我們看一下" in block
    assert "只給處理人看" not in block
    assert f'action="/feedback/t/{code}/messages"' in block
    assert 'name="back" value="home"' in block
    assert re.search(r'<textarea[^>]*name="body"', block)


def test_reply_from_home_returns_to_same_tab_with_row_open(alice):
    code = _submit(alice, app="rfwo", title="工單一")
    r = _say(alice, code, "補充:重新整理後還是一樣", back="home", sys="rfwo")
    assert r.status_code == 303
    assert r.headers["location"] == f"/feedback/?sys=rfwo&open={code}#{code}"
    page = alice.get(r.headers["location"]).text
    block = _details(page, code)
    assert re.search(r"<details[^>]*\bopen\b", block)
    assert "補充:重新整理後還是一樣" in block


def test_reply_from_home_ignores_bad_tab(alice):
    code = _submit(alice, app="rfwo", title="工單一")
    r = _say(alice, code, "再補一句", back="home", sys="https://evil.example/")
    assert r.headers["location"] == f"/feedback/?open={code}#{code}"


def test_reply_without_back_still_goes_to_ticket_page(alice):
    code = _submit(alice, app="rfwo", title="工單一")
    r = _say(alice, code, "一般留言")
    assert r.headers["location"] == f"/feedback/t/{code}#messages"


def test_only_open_param_row_is_expanded(alice):
    a = _submit(alice, app="rfwo", title="工單一")
    b = _submit(alice, app="rfwo", title="工單二")
    html = alice.get(f"/feedback/?open={a}").text
    assert re.search(r"<details[^>]*\bopen\b", _details(html, a))
    assert not re.search(r"<details[^>]*\bopen\b", _details(html, b))


# ── 展開 = 看過:清掉「新回覆」 ──────────────────────────────────


def test_mark_read_clears_new_reply_badge(alice, root):
    code = _submit(alice, app="rfwo", title="工單一")
    _say(root, code, "已修正,請再試")
    assert "新回覆" in _details(alice.get("/feedback/").text, code)
    token = csrf_from(alice, "/feedback/")
    r = alice.post(f"/feedback/t/{code}/read", data={"csrf_token": token})
    assert r.status_code == 204
    assert "新回覆" not in _details(alice.get("/feedback/").text, code)


def test_mark_read_requires_csrf_and_visibility(alice, make_dev_client):
    code = _submit(alice, app="rfwo", title="工單一")
    assert alice.post(f"/feedback/t/{code}/read", data={}).status_code == 403
    bob = make_dev_client()
    dev_login(bob, sub="bob", name="回報人乙")
    token = csrf_from(bob, "/feedback/")
    assert bob.post(f"/feedback/t/{code}/read", data={"csrf_token": token}).status_code == 404


# ── 3. 送出前確認 ──────────────────────────────────────────────


def test_confirm_dialog_and_hooks_present(alice):
    code = _submit(alice, app="rfwo", title="工單一")
    html = alice.get("/feedback/").text
    assert re.search(r'<dialog[^>]*id="confirm-dialog"', html)
    assert re.search(r'<form id="report-form"[^>]*data-confirm="report"', html)
    assert re.search(r'<form[^>]*data-confirm="reply"', _details(html, code))
    assert "/feedback/static/js/my-tickets.js" in html
    assert alice.get("/feedback/static/js/my-tickets.js").status_code == 200


def test_tabs_row_has_no_vertical_scrollbar(alice):
    """UI-3:overflow-x:auto 會連帶讓 overflow-y 變 auto,nav-link 的 -1px 下邊界讓 Windows 畫出 ▲▼。"""
    _submit(alice, app="rfwo", title="工單一")
    html = alice.get("/feedback/").text
    assert re.search(r'<ul class="[^"]*\bnav-tabs\b[^"]*\bmine-tabs\b', html)
    css = alice.get("/feedback/static/app.css").text
    assert re.search(r"\.mine-tabs\s*\{[^}]*overflow-y:\s*hidden", css)

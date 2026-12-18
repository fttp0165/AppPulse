"""回報:新增、清單、單筆、留言、權限、附件。"""

import re

import pytest
from sqlalchemy import text

from app.models import App
from app.tickets import normalize_source
from tests.conftest import PUBLIC_URL, csrf_from, dev_login, engine_for, requires_db

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
PDF = b"%PDF-1.4\n" + b"0" * 64


def _submit(
    client, *, app="rfwo", kind="bug", title="按鈕沒反應", body="<p>點了沒反應</p>", source="", files=None
):
    token = csrf_from(client, "/feedback/")
    data = {
        "csrf_token": token,
        "app": app,
        "kind": kind,
        "title": title,
        "body_html": body,
        "source_url": source,
    }
    return client.post("/feedback/tickets", data=data, files=files or [])


def _code(response) -> str:
    m = re.search(r"/t/(FB-\d{6})", response.headers["location"])
    assert m
    return m.group(1)


@requires_db
def test_new_preselects_app_and_source(dev_client):
    dev_login(dev_client)
    html = dev_client.get(
        "/feedback/new", params={"app": "rfwo", "from": f"{PUBLIC_URL}/rfwo/orders/12?tab=2"}
    ).text
    assert '<option value="rfwo" selected>' in html
    assert f'value="{PUBLIC_URL}/rfwo/orders/12?tab=2"' in html


@requires_db
def test_new_uses_referer_when_no_from(dev_client):
    dev_login(dev_client)
    html = dev_client.get("/feedback/new?app=core", headers={"referer": f"{PUBLIC_URL}/core/cases"}).text
    assert f'value="{PUBLIC_URL}/core/cases"' in html


@requires_db
def test_create_list_and_view(dev_client):
    dev_login(dev_client)
    r = _submit(dev_client, source=f"{PUBLIC_URL}/rfwo/x")
    assert r.status_code == 303
    code = _code(r)
    assert code == "FB-000001"
    page = dev_client.get(f"/feedback/t/{code}?created=1").text
    assert "按鈕沒反應" in page and "已送出" in page and "RF 工作委託單" in page
    listing = dev_client.get("/feedback/").text
    assert code in listing and "新回報" in listing and "對話 0" in listing


@requires_db
@pytest.mark.parametrize(
    "overrides, message",
    [
        ({"app": ""}, "請選擇系統"),
        ({"app": "no-such-app"}, "請選擇系統"),
        ({"kind": "other"}, "請選擇類型"),
        ({"title": "  "}, "請填標題"),
        ({"title": "長" * 101}, "標題最多 100 字"),
        ({"body": "<p><br></p>"}, "請填詳細說明"),
        ({"body": "<script>alert(1)</script>"}, "請填詳細說明"),
    ],
)
def test_validation_errors(dev_client, overrides, message):
    dev_login(dev_client)
    r = _submit(dev_client, **overrides)
    assert r.status_code == 400
    assert message in r.text


@requires_db
def test_body_is_sanitized_on_write(dev_client, clean_db):
    dev_login(dev_client)
    evil = (
        '<p>ok<script>alert(1)</script><img src=x onerror="alert(2)">'
        '<a href="javascript:alert(3)">j</a>'
        '<span style="position:fixed;color:red">c</span></p>'
    )
    _submit(dev_client, body=evil)
    engine = engine_for(clean_db)
    with engine.connect() as conn:
        stored = conn.execute(text("SELECT body_html FROM tickets")).scalar_one()
    engine.dispose()
    for bad in ("<script", "onerror", "javascript:", "position", "<img"):
        assert bad not in stored
    assert "color:red" in stored  # 文字顏色保留


@requires_db
def test_source_url_from_hidden_field_is_revalidated(dev_client):
    dev_login(dev_client)
    code = _code(_submit(dev_client, source="https://evil.example/phish"))
    assert "evil.example" not in dev_client.get(f"/feedback/t/{code}").text


def test_normalize_source():
    rfwo = App(slug="rfwo", name_zh="x", base_path="/rfwo/")
    ok = f"{PUBLIC_URL}/rfwo/a?b=1"
    assert normalize_source(PUBLIC_URL, rfwo, ok) == ok
    assert normalize_source(PUBLIC_URL, rfwo, "/rfwo/a") == f"{PUBLIC_URL}/rfwo/a"
    assert normalize_source(PUBLIC_URL, rfwo, f"{PUBLIC_URL}/rfwo/a#frag") == f"{PUBLIC_URL}/rfwo/a"
    for bad in (
        "https://evil.example/rfwo/",
        "http://catsapp.sporton.com.tw/rfwo/",  # scheme 不同
        f"{PUBLIC_URL}/core/",  # 別的系統
        "//evil.example/rfwo/",
        "javascript:alert(1)",
        "",
        None,
    ):
        assert normalize_source(PUBLIC_URL, rfwo, bad) is None, bad


@requires_db
def test_other_user_cannot_see_ticket(make_dev_client):
    alice, bob = make_dev_client(), make_dev_client()
    dev_login(alice, sub="test-alice", name="甲")
    code = _code(_submit(alice))
    dev_login(bob, sub="test-bob", name="乙")
    assert bob.get(f"/feedback/t/{code}").status_code == 404
    assert code not in bob.get("/feedback/").text
    token = csrf_from(bob, "/feedback/")
    assert (
        bob.post(f"/feedback/t/{code}/messages", data={"csrf_token": token, "body": "x"}).status_code == 404
    )


@requires_db
def test_admin_can_see_and_reply_and_badge_appears(make_dev_client):
    alice, admin = make_dev_client(), make_dev_client()
    dev_login(alice, sub="test-alice", name="甲")
    code = _code(_submit(alice))
    dev_login(admin, sub="test-admin", name="管理員", admin=True)
    assert admin.get(f"/feedback/t/{code}").status_code == 200
    token = csrf_from(admin, f"/feedback/t/{code}")
    admin.post(f"/feedback/t/{code}/messages", data={"csrf_token": token, "body": "請提供截圖"})

    listing = alice.get("/feedback/").text
    assert "新回覆" in listing and "對話 1" in listing
    alice.get(f"/feedback/t/{code}")  # 看過之後徽章消失
    assert "新回覆" not in alice.get("/feedback/").text


@requires_db
def test_own_comment_does_not_create_badge(dev_client):
    dev_login(dev_client)
    code = _code(_submit(dev_client))
    token = csrf_from(dev_client, f"/feedback/t/{code}")
    dev_client.post(f"/feedback/t/{code}/messages", data={"csrf_token": token, "body": "補充"})
    assert "新回覆" not in dev_client.get("/feedback/").text


@requires_db
def test_comment_is_escaped(dev_client):
    dev_login(dev_client)
    code = _code(_submit(dev_client))
    token = csrf_from(dev_client, f"/feedback/t/{code}")
    dev_client.post(f"/feedback/t/{code}/messages", data={"csrf_token": token, "body": "<b>hi</b>\n第二行"})
    page = dev_client.get(f"/feedback/t/{code}").text
    assert "&lt;b&gt;hi&lt;/b&gt;<br>第二行" in page


@requires_db
def test_reporter_comment_reopens_closed_ticket(dev_client, clean_db):
    dev_login(dev_client)
    code = _code(_submit(dev_client))
    engine = engine_for(clean_db)
    with engine.begin() as conn:
        conn.execute(text("UPDATE tickets SET status = 'done'"))
    token = csrf_from(dev_client, f"/feedback/t/{code}")
    dev_client.post(f"/feedback/t/{code}/messages", data={"csrf_token": token, "body": "還是壞的"})
    with engine.connect() as conn:
        assert conn.execute(text("SELECT status FROM tickets")).scalar_one() == "in_progress"
    engine.dispose()
    assert "狀態改回「處理中」" in dev_client.get(f"/feedback/t/{code}").text


@requires_db
def test_empty_comment_rejected(dev_client):
    dev_login(dev_client)
    code = _code(_submit(dev_client))
    token = csrf_from(dev_client, f"/feedback/t/{code}")
    r = dev_client.post(f"/feedback/t/{code}/messages", data={"csrf_token": token, "body": "   "})
    assert r.status_code == 400


@requires_db
def test_create_requires_csrf(dev_client):
    dev_login(dev_client)
    r = dev_client.post(
        "/feedback/tickets", data={"app": "rfwo", "kind": "bug", "title": "t", "body_html": "<p>x</p>"}
    )
    assert r.status_code == 403


# ── 附件 ─────────────────────────────────────────────────────────────


@requires_db
def test_attachment_upload_and_download(make_dev_client):
    alice, bob = make_dev_client(), make_dev_client()
    dev_login(alice, sub="test-alice", name="甲")
    files = [("files", ("畫面 1.png", PNG, "image/png")), ("files", ("log.pdf", PDF, "application/pdf"))]
    code = _code(_submit(alice, files=files))
    page = alice.get(f"/feedback/t/{code}").text
    ids = re.findall(r'href="/feedback/attachments/(\d+)"', page)
    assert len(ids) == 2

    img = alice.get(f"/feedback/attachments/{ids[0]}")
    assert img.status_code == 200 and img.content == PNG
    assert img.headers["content-type"] == "image/png"
    assert img.headers["content-disposition"].startswith("inline;")
    assert "sandbox" in img.headers["content-security-policy"]
    pdf = alice.get(f"/feedback/attachments/{ids[1]}")
    assert pdf.headers["content-disposition"].startswith("attachment;")

    dev_login(bob, sub="test-bob", name="乙")
    assert bob.get(f"/feedback/attachments/{ids[0]}").status_code == 404


@requires_db
@pytest.mark.parametrize(
    "files, message",
    [
        ([("files", ("fake.png", b"<html><script>", "image/png"))], "內容與副檔名不符"),
        ([("files", ("run.exe", b"MZ", "application/octet-stream"))], "不是允許的格式"),
        ([("files", ("big.png", PNG + b"0" * (5 * 1024 * 1024), "image/png"))], "超過 5 MB"),
        ([("files", (f"{i}.png", PNG, "image/png")) for i in range(6)], "最多 5 個"),
    ],
)
def test_bad_attachments_rejected(dev_client, files, message):
    dev_login(dev_client)
    r = _submit(dev_client, files=files)
    assert r.status_code == 400
    assert message in r.text


def test_safe_filename():
    from app.uploads import safe_filename

    assert safe_filename("../../etc/passwd") == "passwd"
    assert safe_filename("C:\\Users\\a\\截圖.png") == "截圖.png"
    assert safe_filename('a"\x00b.png') == "ab.png"
    assert safe_filename("") == "附件"

"""富文字消毒白名單:Quill 會產生的格式要留下,其他一律拿掉。"""

from app.sanitize import clean_rich_html, plain_text, text_to_html


def test_keeps_quill_formats():
    src = (
        '<p class="ql-align-center"><strong>粗</strong><em>斜</em><u>底</u><s>刪</s>'
        '<span style="color: rgb(230, 0, 0); background-color: yellow;">色</span></p>'
        '<ol><li data-list="bullet" class="ql-indent-1">項目</li></ol>'
        '<p><a href="https://catsapp.sporton.com.tw/rfwo/">連結</a></p>'
    )
    out = clean_rich_html(src)
    for keep in (
        'class="ql-align-center"',
        "<strong>",
        "<em>",
        "<u>",
        "<s>",
        "color:rgb(230, 0, 0)",
        "background-color:yellow",
        'data-list="bullet"',
        'class="ql-indent-1"',
        'href="https://catsapp.sporton.com.tw/rfwo/"',
        'rel="noopener noreferrer nofollow"',
    ):
        assert keep in out, keep


def test_strips_dangerous_content():
    src = (
        '<p onclick="x()" class="evil">a</p><script>alert(1)</script><style>*{}</style>'
        '<iframe src="https://evil"></iframe><img src=x onerror=alert(1)>'
        '<a href="javascript:alert(1)">j</a><a href="data:text/html,x">d</a>'
        '<span style="position:fixed;background-image:url(https://evil)">s</span>'
        '<li data-list="evil">l</li>'
    )
    out = clean_rich_html(src)
    for bad in (
        "onclick",
        "evil",
        "<script",
        "alert",
        "<style",
        "<iframe",
        "<img",
        "javascript:",
        "data:",
        "position",
        "url(",
    ):
        assert bad not in out, bad


def test_plain_text_detects_empty_quill_content():
    assert plain_text(clean_rich_html("<p><br></p>")) == ""
    assert plain_text(clean_rich_html("<p>&nbsp;</p>")) == ""
    assert plain_text(clean_rich_html("<p>內容</p>")) == "內容"


def test_text_to_html_escapes():
    assert text_to_html("<b>x</b>\r\ny") == "&lt;b&gt;x&lt;/b&gt;<br>y"

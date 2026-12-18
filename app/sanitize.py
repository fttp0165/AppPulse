"""使用者 HTML 的消毒(憲法:輸出使用者 HTML 前必須消毒)。

在**寫入時**消毒、存消毒後的結果:前端編輯器(Quill)送來的東西不可信 ——
任何人都能繞過瀏覽器直接 POST 任意 HTML。
白名單只放 Quill 工具列會產生的格式(粗體、斜體、底線、刪除線、文字顏色、背景色、
對齊、縮排、清單、連結);圖片一律不收,截圖走附件。
"""

import html
import re

import nh3

_INDENT = {f"ql-indent-{i}" for i in range(1, 9)}
_ALIGN = {"ql-align-center", "ql-align-right", "ql-align-justify"}
_BLOCK_CLASSES = _ALIGN | _INDENT

TAGS = {"p", "br", "strong", "em", "u", "s", "span", "ol", "ul", "li", "a", "blockquote", "pre", "code"}
ATTRIBUTES = {
    "span": {"style"},
    "strong": {"style"},
    "em": {"style"},
    "u": {"style"},
    "s": {"style"},
    "a": {"href", "style"},
}
# class 只由 allowed_classes 控制(nh3 規定兩邊不得同時列 class,否則直接 panic)
CLASSES = {"p": _BLOCK_CLASSES, "li": _BLOCK_CLASSES}
# Quill 2 的清單一律是 <ol>,靠 li 的 data-list 分項目符號 / 編號
TAG_VALUES = {"li": {"data-list": {"bullet", "ordered"}}}
# 只留顏色:position、background-image(可塞外部網址)等一律拿掉
STYLES = {"color", "background-color"}
URL_SCHEMES = {"http", "https", "mailto"}

MAX_INPUT_CHARS = 100_000


def clean_rich_html(raw: str) -> str:
    """消毒富文字。回傳可安全直接輸出的 HTML。"""
    return nh3.clean(
        raw[:MAX_INPUT_CHARS],
        tags=TAGS,
        attributes=ATTRIBUTES,
        allowed_classes=CLASSES,
        tag_attribute_values=TAG_VALUES,
        filter_style_properties=STYLES,
        url_schemes=URL_SCHEMES,
        clean_content_tags={"script", "style"},
        link_rel="noopener noreferrer nofollow",
    )


def plain_text(cleaned_html: str) -> str:
    """去掉標籤後的純文字,用來判斷「是不是空的」(Quill 的空內容是 <p><br></p>)。"""
    text = nh3.clean(cleaned_html, tags=set())
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def text_to_html(text: str) -> str:
    """純文字留言 → HTML:先跳脫,再把換行變成 <br>。"""
    return html.escape(text.strip()).replace("\r\n", "\n").replace("\n", "<br>")

"""附件:檢查、存檔、檔名處理(設計計畫書 §7)。

檢查兩層:副檔名決定「宣稱的類型」,檔頭 magic bytes 必須與它一致 ——
只看副檔名的話,把 HTML 改名成 .png 就能上傳。
存檔用伺服器亂數產生的 storage_key 當檔名,使用者給的檔名只存在資料庫裡
(避免路徑穿越與覆蓋別人的檔案)。
"""

import hashlib
import os
import re
import secrets
from dataclasses import dataclass
from pathlib import Path

from fastapi import UploadFile

MAX_FILES = 5
MAX_BYTES = 5 * 1024 * 1024

EXTENSIONS = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".pdf": "application/pdf"}
SIGNATURES = {
    "image/png": b"\x89PNG\r\n\x1a\n",
    "image/jpeg": b"\xff\xd8\xff",
    "application/pdf": b"%PDF-",
}
INLINE_TYPES = {"image/png", "image/jpeg"}


class UploadError(ValueError):
    """給使用者看的錯誤訊息。"""


@dataclass
class ValidUpload:
    filename: str
    mime: str
    data: bytes

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.data).hexdigest()


def safe_filename(name: str) -> str:
    """只留最後一段檔名、去掉控制字元與路徑符號,限 200 字。"""
    name = name.replace("\\", "/").rsplit("/", 1)[-1]
    name = re.sub(r"[\x00-\x1f\x7f\"]", "", name).strip() or "附件"
    return name[-200:]


async def validate(files: list[UploadFile]) -> list[ValidUpload]:
    # 瀏覽器在沒選檔案時也會送一個空檔名的欄位,先濾掉
    files = [f for f in files if f.filename]
    if len(files) > MAX_FILES:
        raise UploadError(f"附件最多 {MAX_FILES} 個")
    result = []
    for f in files:
        name = safe_filename(f.filename or "")
        ext = os.path.splitext(name)[1].lower()
        mime = EXTENSIONS.get(ext)
        if mime is None:
            raise UploadError(f"「{name}」不是允許的格式(只收 png、jpg、pdf)")
        data = await f.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise UploadError(f"「{name}」超過 5 MB")
        if not data.startswith(SIGNATURES[mime]):
            raise UploadError(f"「{name}」的內容與副檔名不符")
        result.append(ValidUpload(filename=name, mime=mime, data=data))
    return result


def store(upload_dir: str, data: bytes) -> str:
    """寫入檔案,回傳 storage_key。"""
    key = secrets.token_hex(16)
    directory = Path(upload_dir)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / key
    with open(path, "xb") as fh:  # x:絕不覆蓋既有檔案
        fh.write(data)
    return key


def path_for(upload_dir: str, storage_key: str) -> Path:
    if not re.fullmatch(r"[0-9a-f]{32}", storage_key):
        raise ValueError("bad storage key")
    return Path(upload_dir) / storage_key

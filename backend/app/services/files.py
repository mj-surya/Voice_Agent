"""Upload validation: extension allow-list + content sniffing (magic bytes / UTF-8) + size limit."""
import zipfile
from io import BytesIO

from app.core.config import settings
from app.core.errors import AppError

ALLOWED = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".txt": "text/plain",
    ".csv": "text/csv",
}
MAX_FILES_PER_REQUEST = 10
MAX_REQUEST_BYTES = 50 * 1024 * 1024  # proxy allows 60 MB bodies


def validate(filename: str, data: bytes) -> tuple[str, str]:
    """Returns (safe_extension, mime). Raises AppError with a friendly message."""
    name = (filename or "").strip()
    ext = ("." + name.rsplit(".", 1)[-1].lower()) if "." in name else ""
    if ext not in ALLOWED:
        raise AppError(f"“{name or 'file'}” isn't a supported type. Upload PDF, DOCX, TXT or CSV files.", "unsupported_file", 422)
    if not data:
        raise AppError(f"“{name}” is empty.", "empty_file", 422)
    if len(data) > settings.upload_max_bytes:
        raise AppError(f"“{name}” is larger than {settings.upload_max_bytes // (1024 * 1024)} MB.", "file_too_large", 413)
    ok = True
    if ext == ".pdf":
        ok = data[:5] == b"%PDF-"
    elif ext == ".docx":
        try:
            ok = data[:2] == b"PK" and "word/document.xml" in zipfile.ZipFile(BytesIO(data)).namelist()
        except zipfile.BadZipFile:
            ok = False
    else:
        try:
            data.decode("utf-8")
        except UnicodeDecodeError:
            try:
                data.decode("utf-16")
            except UnicodeDecodeError:
                ok = False
    if not ok:
        raise AppError(f"“{name}” doesn't look like a valid {ext[1:].upper()} file.", "invalid_file", 422)
    return ext, ALLOWED[ext]

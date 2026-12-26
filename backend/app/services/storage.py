"""Local file storage for uploaded knowledge documents (kept so failed uploads can be retried).
Paths are tenant-scoped and generated server-side; user-supplied names never touch the filesystem."""
import pathlib

from app.core.config import settings


def _root() -> pathlib.Path:
    p = pathlib.Path(settings.storage_dir).resolve()
    p.mkdir(parents=True, exist_ok=True)
    return p


def save(workspace_id: str, key: str, data: bytes) -> str:
    folder = _root() / "kb" / workspace_id
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / key
    path.write_bytes(data)
    return str(path.relative_to(_root()))


def load(rel: str) -> bytes:
    path = (_root() / rel).resolve()
    if _root() not in path.parents:
        raise ValueError("invalid storage path")
    return path.read_bytes()


def delete(rel: str | None) -> None:
    if not rel:
        return
    path = (_root() / rel).resolve()
    if _root() in path.parents and path.exists():
        path.unlink()

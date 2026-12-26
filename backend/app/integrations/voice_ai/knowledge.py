from .client import client


def create_from_file(filename: str, content: bytes, mime: str, name: str | None = None) -> str:
    data = {"name": name} if name else {}
    return client(timeout=120).json("POST", "/v1/convai/knowledge-base/file", data=data,
                                    files={"file": (filename, content, mime)})["id"]


def create_from_url(url: str, name: str | None = None) -> str:
    body = {"url": url, **({"name": name} if name else {})}
    return client(timeout=120).json("POST", "/v1/convai/knowledge-base/url", json=body)["id"]


def create_from_text(text: str, name: str | None = None) -> str:
    body = {"text": text, **({"name": name} if name else {})}
    return client().json("POST", "/v1/convai/knowledge-base/text", json=body)["id"]


def delete(doc_ref: str, force: bool = True) -> None:
    client().request("DELETE", f"/v1/convai/knowledge-base/{doc_ref}", params={"force": str(force).lower()})


def locator(doc_ref: str, name: str, source_type: str) -> dict:
    """Item for conversation_config.agent.prompt.knowledge_base[]."""
    return {"id": doc_ref, "name": name, "type": {"file": "file", "url": "url"}.get(source_type, "text")}

"""Status of the platform-owned inbound AI call flow."""
from app.core.config import settings


def configured() -> bool:
    """The shared platform call flow is configured for automatic number routing."""
    return bool(settings.exotel_voice_app_id)

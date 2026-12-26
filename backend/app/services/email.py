"""Configurable email delivery: console (development) or SMTP."""
import logging
import smtplib
from email.message import EmailMessage

from app.core.config import settings

log = logging.getLogger("auralink.email")
outbox: list[dict] = []  # captured messages for tests / console backend


def send_email(to: str, subject: str, text: str) -> None:
    if settings.email_backend == "smtp":
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = settings.email_from, to, subject
        msg.set_content(text)
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20) as s:
            if settings.smtp_use_tls:
                s.starttls()
            if settings.smtp_username:
                s.login(settings.smtp_username, settings.smtp_password)
            s.send_message(msg)
        return
    outbox.append({"to": to, "subject": subject, "text": text})
    del outbox[:-200]
    log.info("EMAIL (console backend) to=%s subject=%s\n%s", to, subject, text)

"""Outbound transactional email via Mailtrap.

One entry point — :func:`send_email` — used for account verification mails
(and any future transactional mail). Transport is chosen by ``EMAIL_TRANSPORT``:

* ``api``  — Mailtrap HTTPS Email Sending API (default; works on every Railway
  plan because outbound SMTP is blocked on Free/Trial/Hobby).
* ``smtp`` — raw SMTP via aiosmtplib for hosts where SMTP is allowed.

The function NEVER raises: a mail failure must not fail account creation or
any other business write. It returns ``True`` only when Mailtrap accepted the
message; every skip/failure is logged.
"""

from email.message import EmailMessage
from typing import Optional

import httpx

from backend.libs.common.config import get_config
from backend.libs.common.logging import get_logger

logger = get_logger(__name__)


async def _send_via_api(
    *,
    to_email: str,
    to_name: Optional[str],
    subject: str,
    html_body: str,
    text_body: str,
) -> bool:
    """POST the message to the Mailtrap Email Sending API."""
    config = get_config().email
    recipient = {"email": to_email}
    if to_name:
        recipient["name"] = to_name
    payload = {
        "from": {"email": config.from_email, "name": config.from_name},
        "to": [recipient],
        "subject": subject,
        "html": html_body,
        "text": text_body,
        "category": "Next CRM",
    }
    async with httpx.AsyncClient(timeout=config.timeout_seconds) as client:
        response = await client.post(
            config.api_url,
            json=payload,
            headers={"Authorization": f"Bearer {config.smtp_password}"},
        )
    if response.status_code >= 400:
        logger.error(
            "Mailtrap API rejected email: status=%s to=%s body=%s",
            response.status_code,
            to_email,
            response.text[:500],
        )
        return False
    return True


async def _send_via_smtp(
    *,
    to_email: str,
    to_name: Optional[str],
    subject: str,
    html_body: str,
    text_body: str,
) -> bool:
    """Hand the message to Mailtrap over SMTP (STARTTLS/SSL/plain)."""
    import aiosmtplib

    config = get_config().email
    message = EmailMessage()
    message["From"] = f"{config.from_name} <{config.from_email}>"
    message["To"] = f"{to_name} <{to_email}>" if to_name else to_email
    message["Subject"] = subject
    message.set_content(text_body)
    message.add_alternative(html_body, subtype="html")

    await aiosmtplib.send(
        message,
        hostname=config.smtp_host,
        port=config.smtp_port,
        username=config.smtp_username,
        password=config.smtp_password,
        start_tls=config.smtp_security == "starttls" or None,
        use_tls=config.smtp_security == "ssl",
        timeout=config.timeout_seconds,
    )
    return True


async def send_email(
    *,
    to_email: str,
    subject: str,
    html_body: str,
    text_body: str,
    to_name: Optional[str] = None,
) -> bool:
    """Send one transactional email; returns False on any skip or failure."""
    config = get_config().email
    if not config.enabled:
        logger.debug("Email disabled (EMAIL_ENABLED=false); skipping send to %s", to_email)
        return False
    if not config.is_configured:
        logger.warning(
            "Email enabled but Mailtrap is not configured "
            "(EMAIL_SMTP_PASSWORD / EMAIL_FROM_EMAIL); skipping send to %s",
            to_email,
        )
        return False

    try:
        if config.transport == "smtp":
            sent = await _send_via_smtp(
                to_email=to_email,
                to_name=to_name,
                subject=subject,
                html_body=html_body,
                text_body=text_body,
            )
        else:
            sent = await _send_via_api(
                to_email=to_email,
                to_name=to_name,
                subject=subject,
                html_body=html_body,
                text_body=text_body,
            )
    except Exception:
        logger.exception("Email send failed: to=%s subject=%s", to_email, subject)
        return False

    if sent:
        logger.info("Email sent: to=%s subject=%s", to_email, subject)
    return sent
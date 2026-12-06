"""Versand der Meldungen per E-Mail (SMTP) und Webhook.

Die E-Mail geht an ALERT_EMAILS über SMTP_HOST, der Webhook an ALERT_WEBHOOK_URL mit einer
Signatur im Kopf `Feldblick-Signature` wie bei den Webhooks der Schnittstelle. Ein Fehler beim
Versand wird protokolliert und hält den Takt nicht an. Passwort und Inhalt der Signatur erscheinen
nie im Protokoll.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import smtplib
import ssl
import time
from email.message import EmailMessage
from typing import TYPE_CHECKING

import httpx

from feldblick import external
from feldblick.config import Settings
from feldblick.logs import get_logger
from feldblick.webhooks import SIGNATURE_HEADER, signature

if TYPE_CHECKING:
    from feldblick.monitoring.alerts import Message

log = get_logger("feldblick.ueberwachung")

TITLE = {
    "neu": ("Störung", "Problem"),
    "erinnerung": ("Störung besteht weiter", "Problem persists"),
    "behoben": ("Behoben", "Resolved"),
}
TIMEOUT_SECONDS = 20.0


def subject(message: Message) -> str:
    # Die Meldung „behoben“ trägt das Wort schon am Anfang ihres Texts.
    if message.kind == "behoben":
        return f"Feldblick: {message.alert.de}"[:200]
    return f"Feldblick: {TITLE[message.kind][0]}, {message.alert.de}"[:200]


def body(settings: Settings, message: Message) -> str:
    title_de, title_en = TITLE[message.kind]
    link = f"{settings.app_url}/betrieb/system"
    return (
        f"{title_de}\n\n{message.alert.de}\n\nRegel {message.alert.key}. Einzelheiten stehen "
        f"auf der Seite Betrieb unter System: {link}\n\n"
        f"{title_en}\n\n{message.alert.en}\n"
    )


def secret(settings: Settings) -> str:
    key = settings.session_secret.get_secret_value().encode()
    return hmac.new(key, b"feldblick-benachrichtigung", hashlib.sha256).hexdigest()


def _smtp(settings: Settings, mail: EmailMessage) -> None:
    host = settings.smtp_host or ""
    context = ssl.create_default_context()
    client: smtplib.SMTP
    if settings.smtp_security == "tls":
        client = smtplib.SMTP_SSL(
            host, settings.smtp_port, timeout=TIMEOUT_SECONDS, context=context
        )
    else:
        client = smtplib.SMTP(host, settings.smtp_port, timeout=TIMEOUT_SECONDS)
    with client:
        if settings.smtp_security == "starttls":
            client.starttls(context=context)
        if settings.smtp_user and settings.smtp_password:
            client.login(settings.smtp_user, settings.smtp_password.get_secret_value())
        client.send_message(mail)


async def send_mail(settings: Settings, message: Message) -> bool:
    if not settings.alert_emails or not settings.smtp_host:
        return False
    mail = EmailMessage()
    mail["Subject"] = subject(message)
    mail["From"] = settings.smtp_from or f"feldblick@{settings.smtp_host}"
    mail["To"] = ", ".join(settings.alert_emails)
    mail.set_content(body(settings, message))
    try:
        await asyncio.to_thread(_smtp, settings, mail)
    except (OSError, smtplib.SMTPException) as exc:
        log.warning("meldung_mail_fehler", extra={"fehler": type(exc).__name__})
        return False
    return True


async def send_webhook(settings: Settings, message: Message) -> bool:
    if not settings.alert_webhook_url:
        return False
    payload = {
        "ereignis": f"stoerung.{message.kind}",
        "regel": message.alert.key,
        "art": message.alert.code,
        "schwere": message.alert.severity,
        "text": {"de": message.alert.de, "en": message.alert.en},
        "angaben": message.alert.details,
    }
    data = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode()
    headers = {
        "content-type": "application/json",
        SIGNATURE_HEADER: signature(secret(settings), int(time.time()), data),
    }
    try:
        async with external.client() as client:
            response = await client.post(settings.alert_webhook_url, content=data, headers=headers)
    except httpx.HTTPError as exc:
        log.warning("meldung_webhook_fehler", extra={"fehler": type(exc).__name__})
        return False
    if response.status_code >= 400:
        log.warning("meldung_webhook_fehler", extra={"status": response.status_code})
        return False
    return True


async def send(settings: Settings, message: Message) -> None:
    await send_mail(settings, message)
    await send_webhook(settings, message)

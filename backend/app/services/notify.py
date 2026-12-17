"""Message delivery. Without API keys a reminder stays 'pending' for one-click manual WhatsApp."""
import os
import re
from urllib.parse import quote

import httpx


def intl_phone(phone: str) -> str:
    digits = re.sub(r"\D", "", phone)
    if digits.startswith("00"):
        return digits[2:]
    if digits.startswith("0"):
        return "92" + digits[1:]
    return digits


def wa_link(phone: str, message: str) -> str:
    return f"https://wa.me/{intl_phone(phone)}?text={quote(message)}"


def configured(channel: str) -> bool:
    if channel == "whatsapp":
        return bool(os.getenv("WHATSAPP_TOKEN") and os.getenv("WHATSAPP_PHONE_ID"))
    return bool(os.getenv("SMS_GATEWAY_URL"))


def send(channel: str, phone: str, message: str) -> None:
    """Raises on failure."""
    if channel == "whatsapp":
        template = os.getenv("WHATSAPP_TEMPLATE")
        body = {"messaging_product": "whatsapp", "to": intl_phone(phone)}
        if template:
            body |= {"type": "template", "template": {
                "name": template, "language": {"code": os.getenv("WHATSAPP_TEMPLATE_LANG") or "en"},
                "components": [{"type": "body", "parameters": [{"type": "text", "text": " ".join(message.split())}]}]}}
        else:
            body |= {"type": "text", "text": {"body": message}}
        url = f"https://graph.facebook.com/v21.0/{os.environ['WHATSAPP_PHONE_ID']}/messages"
        headers = {"Authorization": f"Bearer {os.environ['WHATSAPP_TOKEN']}"}
    else:
        url, body = os.environ["SMS_GATEWAY_URL"], {"to": intl_phone(phone), "message": message}
        headers = {"Authorization": f"Bearer {os.getenv('SMS_GATEWAY_KEY', '')}"}
    httpx.post(url, json=body, headers=headers, timeout=15).raise_for_status()

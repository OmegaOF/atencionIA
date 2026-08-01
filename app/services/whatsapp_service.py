import hashlib
import hmac
import logging
import uuid
from typing import Any

import httpx

logger = logging.getLogger(__name__)


class WhatsAppService:
    def __init__(self, settings: Any):
        self.settings = settings

    def validate_signature(self, body: bytes, signature: str | None) -> bool:
        if not self.settings.meta_validate_signature:
            return True
        if not signature or not self.settings.meta_app_secret:
            return False
        digest = hmac.new(
            self.settings.meta_app_secret.encode(), body, hashlib.sha256
        ).hexdigest()
        return hmac.compare_digest("sha256=" + digest, signature)

    async def send_text(self, phone: str, text: str) -> str:
        if self.settings.meta_send_mode == "mock":
            message_id = f"mock-message-{uuid.uuid4()}"
            logger.info(
                "Mensaje de WhatsApp simulado: id=%s destino=%s caracteres=%s",
                message_id, phone, len(text),
            )
            return message_id
        if self.settings.meta_send_mode != "real":
            raise RuntimeError("META_SEND_MODE debe ser mock o real")
        if not all([
            self.settings.meta_access_token,
            self.settings.meta_phone_number_id,
            self.settings.meta_graph_api_version,
        ]):
            raise RuntimeError("Credenciales de Meta incompletas")
        url = (
            f"https://graph.facebook.com/{self.settings.meta_graph_api_version}/"
            f"{self.settings.meta_phone_number_id}/messages"
        )
        headers = {"Authorization": f"Bearer {self.settings.meta_access_token}"}
        payload = {
            "messaging_product": "whatsapp", "to": phone, "type": "text",
            "text": {"body": text},
        }
        try:
            async with httpx.AsyncClient(timeout=30) as client:
                response = await client.post(url, headers=headers, json=payload)
            response.raise_for_status()
            return response.json()["messages"][0]["id"]
        except httpx.HTTPStatusError as exc:
            logger.error("Error de Meta: HTTP %s", exc.response.status_code)
            raise RuntimeError(f"Meta respondió HTTP {exc.response.status_code}") from exc
        except (httpx.HTTPError, KeyError, ValueError) as exc:
            logger.error("Error de conexión o respuesta inválida de Meta: %s", type(exc).__name__)
            raise RuntimeError("No se pudo completar el envío a Meta") from exc

import logging

import httpx

logger = logging.getLogger(__name__)

GRAPH_API_URL = "https://graph.facebook.com"


class WhatsAppError(Exception):
    """La Graph API de Meta devolvió un error."""


class WhatsAppClient:
    """Envía mensajes mediante la WhatsApp Cloud API.

    Recibe el httpx.AsyncClient desde fuera: así la app comparte un único pool
    de conexiones y los tests pueden inyectar un transporte falso.
    """

    def __init__(
        self,
        access_token: str,
        phone_number_id: str,
        api_version: str,
        http: httpx.AsyncClient,
    ):
        self._url = f"{GRAPH_API_URL}/{api_version}/{phone_number_id}/messages"
        self._headers = {"Authorization": f"Bearer {access_token}"}
        self._http = http

    async def send_text(self, to: str, body: str) -> None:
        payload = {
            "messaging_product": "whatsapp",
            "to": to,
            "type": "text",
            "text": {"body": body},
        }
        response = await self._http.post(self._url, json=payload, headers=self._headers)

        if response.is_error:
            # El cuerpo de error de Meta explica la causa (token caducado,
            # número no autorizado...). No contiene el token.
            logger.error("WhatsApp API error %s: %s", response.status_code, response.text)
            raise WhatsAppError(f"WhatsApp API respondió {response.status_code}")

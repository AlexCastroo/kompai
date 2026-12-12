import logging

import httpx

logger = logging.getLogger(__name__)

GRAPH_API_URL = "https://graph.facebook.com"


class WhatsAppError(Exception):
    """La Graph API de Meta devolvió un error."""


# Límite de WhatsApp para audios: 16 MB. Más que eso no es una nota de voz normal.
MAX_MEDIA_BYTES = 16 * 1024 * 1024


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
        self._graph = f"{GRAPH_API_URL}/{api_version}"
        self._url = f"{self._graph}/{phone_number_id}/messages"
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

    async def download_media(self, media_id: str) -> bytes:
        """Descarga un archivo recibido (p. ej. una nota de voz) por su id.

        El webhook solo trae el id. Meta da una URL temporal (unos minutos) y
        se descarga de ella con el mismo token.
        """
        info = await self._http.get(f"{self._graph}/{media_id}", headers=self._headers)
        self._check(info)
        meta = info.json()
        if meta.get("file_size", 0) > MAX_MEDIA_BYTES:
            raise WhatsAppError("Archivo demasiado grande")

        response = await self._http.get(meta["url"], headers=self._headers)
        self._check(response)
        if len(response.content) > MAX_MEDIA_BYTES:
            raise WhatsAppError("Archivo demasiado grande")
        return response.content

    def _check(self, response: httpx.Response) -> None:
        if response.is_error:
            # Sin el cuerpo: al descargar podría ser el propio audio.
            logger.error("WhatsApp API error %s al descargar un archivo", response.status_code)
            raise WhatsAppError(f"WhatsApp API respondió {response.status_code}")

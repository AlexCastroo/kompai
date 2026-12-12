import json

import httpx
import pytest

from app.infrastructure.whatsapp_client import WhatsAppClient, WhatsAppError


@pytest.mark.anyio  # plugin de anyio (viene con FastAPI) para tests async
async def test_send_text_calls_graph_api_correctly():
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["auth"] = request.headers["Authorization"]
        captured["json"] = json.loads(request.content)
        return httpx.Response(200, json={"messages": [{"id": "wamid.X"}]})

    # MockTransport: httpx no sale a internet, llama a nuestro handler.
    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    client = WhatsAppClient(
        access_token="TOKEN", phone_number_id="PNID", api_version="v23.0", http=http
    )

    await client.send_text(to="34600111222", body="Hola")

    assert captured["url"] == "https://graph.facebook.com/v23.0/PNID/messages"
    assert captured["auth"] == "Bearer TOKEN"
    assert captured["json"] == {
        "messaging_product": "whatsapp",
        "to": "34600111222",
        "type": "text",
        "text": {"body": "Hola"},
    }


# --- Descarga de audios (Hito 12) ---


def media_client(handler) -> WhatsAppClient:
    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return WhatsAppClient(access_token="TOKEN", phone_number_id="PNID", api_version="v23.0", http=http)


@pytest.mark.anyio
async def test_download_media_asks_for_the_url_then_downloads_it():
    # Meta no manda el audio en el webhook: primero da una URL temporal
    # (con el id) y luego se descarga de esa URL, con el mismo token.
    seen: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((str(request.url), request.headers["Authorization"]))
        if request.url.path == "/v23.0/MEDIA_ID":
            return httpx.Response(200, json={"url": "https://lookaside.example/audio", "file_size": 3})
        return httpx.Response(200, content=b"ogg")

    data = await media_client(handler).download_media("MEDIA_ID")

    assert data == b"ogg"
    assert seen == [
        ("https://graph.facebook.com/v23.0/MEDIA_ID", "Bearer TOKEN"),
        ("https://lookaside.example/audio", "Bearer TOKEN"),
    ]


@pytest.mark.anyio
async def test_download_media_refuses_files_too_big_before_downloading():
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        return httpx.Response(200, json={"url": "https://lookaside.example/a", "file_size": 20_000_000})

    with pytest.raises(WhatsAppError):
        await media_client(handler).download_media("MEDIA_ID")
    assert seen == ["/v23.0/MEDIA_ID"]  # no llegó a descargarlo


@pytest.mark.anyio
async def test_download_media_error_from_meta_raises():
    with pytest.raises(WhatsAppError):
        await media_client(lambda request: httpx.Response(404, json={})).download_media("X")

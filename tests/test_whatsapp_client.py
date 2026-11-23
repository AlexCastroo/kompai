import json

import httpx
import pytest

from app.infrastructure.whatsapp_client import WhatsAppClient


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

import hashlib
import hmac
import json

import pytest
from fastapi.testclient import TestClient

from app.api.whatsapp_webhook import get_accounts, get_agent, get_listener, get_user_locks, get_whatsapp_client
from app.application.handle_message import NON_TEXT_MESSAGE
from app.application.user_locks import UserLocks
from app.domain.accounts import Account, AccountDirectory
from app.main import app

URL = "/webhook/whatsapp"
APP_SECRET = "test-app-secret"  # el mismo que en conftest.py


class FakeWhatsAppClient:
    """Sustituye al cliente real: guarda lo que se enviaría en vez de llamar a Meta."""

    def __init__(self):
        self.sent: list[tuple[str, str]] = []

    async def send_text(self, to: str, body: str) -> None:
        self.sent.append((to, body))


class FakeResponder:
    """Sustituye a OpenAI: responde siempre con un texto fijo."""

    async def reply(self, user_id: str, text: str) -> str:
        return f"IA: {text}"

    def remember(self, user_id: str, text: str, answer: str) -> None:
        pass


class FakeListener:
    async def transcribe(self, media_id: str, account: str) -> str:
        return f"audio {media_id}"


@pytest.fixture
def fake_client():
    fake = FakeWhatsAppClient()
    app.dependency_overrides[get_whatsapp_client] = lambda: fake
    app.dependency_overrides[get_agent] = lambda: FakeResponder()
    app.dependency_overrides[get_listener] = lambda: FakeListener()
    # TestClient sin "with" no ejecuta el lifespan: app.state.user_locks no existe.
    app.dependency_overrides[get_user_locks] = lambda: UserLocks()
    # Sin cuentas en los tests: cada número es su propia cuenta (como en desarrollo).
    app.dependency_overrides[get_accounts] = lambda: AccountDirectory([], open_dev=True)
    yield fake
    app.dependency_overrides.clear()


@pytest.fixture
def client():
    return TestClient(app)


def sign(body: bytes, secret: str = APP_SECRET) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def text_message_payload(sender: str = "34600111222", text: str = "Hola") -> dict:
    """Forma real (simplificada) de lo que envía Meta al recibir un texto."""
    return {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "id": "WABA_ID",
                "changes": [
                    {
                        "field": "messages",
                        "value": {
                            "messaging_product": "whatsapp",
                            "metadata": {"phone_number_id": "123456789"},
                            "messages": [
                                {
                                    "from": sender,
                                    "id": "wamid.ABC",
                                    "timestamp": "1700000000",
                                    "type": "text",
                                    "text": {"body": text},
                                }
                            ],
                        },
                    }
                ],
            }
        ],
    }


def post_signed(client: TestClient, payload: dict, secret: str = APP_SECRET):
    body = json.dumps(payload).encode()
    return client.post(
        URL,
        content=body,
        headers={"Content-Type": "application/json", "X-Hub-Signature-256": sign(body, secret)},
    )


# --- Verificación (GET) ---


def test_verify_returns_challenge_with_correct_token(client):
    response = client.get(
        URL,
        params={"hub.mode": "subscribe", "hub.verify_token": "test-verify-token", "hub.challenge": "42"},
    )

    assert response.status_code == 200
    assert response.text == "42"


def test_verify_rejects_wrong_token(client):
    response = client.get(
        URL,
        params={"hub.mode": "subscribe", "hub.verify_token": "wrong", "hub.challenge": "42"},
    )

    assert response.status_code == 403


# --- Recepción (POST) ---


def test_text_message_is_answered(client, fake_client):
    response = post_signed(client, text_message_payload(sender="34600111222", text="Hola Kompai"))

    assert response.status_code == 200
    assert fake_client.sent == [("34600111222", "IA: Hola Kompai")]


def test_rejects_invalid_signature(client, fake_client):
    response = post_signed(client, text_message_payload(), secret="otro-secreto")

    assert response.status_code == 403
    assert fake_client.sent == []


def test_rejects_missing_signature(client, fake_client):
    response = client.post(URL, json=text_message_payload())

    assert response.status_code == 403
    assert fake_client.sent == []


def test_status_update_is_ignored(client, fake_client):
    # Meta también avisa de "entregado"/"leído": no hay que contestar a eso.
    payload = text_message_payload()
    value = payload["entry"][0]["changes"][0]["value"]
    del value["messages"]
    value["statuses"] = [{"id": "wamid.ABC", "status": "delivered"}]

    response = post_signed(client, payload)

    assert response.status_code == 200
    assert fake_client.sent == []


def test_non_text_message_gets_polite_reply(client, fake_client):
    payload = text_message_payload()
    message = payload["entry"][0]["changes"][0]["value"]["messages"][0]
    message["type"] = "image"
    del message["text"]
    message["image"] = {"id": "MEDIA_ID"}

    response = post_signed(client, payload)

    assert response.status_code == 200
    assert fake_client.sent == [("34600111222", NON_TEXT_MESSAGE)]


def test_voice_note_is_transcribed_and_answered(client, fake_client):
    payload = text_message_payload()
    message = payload["entry"][0]["changes"][0]["value"]["messages"][0]
    message["type"] = "audio"
    del message["text"]
    message["audio"] = {"id": "MEDIA_ID", "mime_type": "audio/ogg; codecs=opus", "voice": True}

    response = post_signed(client, payload)

    assert response.status_code == 200
    assert fake_client.sent == [("34600111222", "🎤 «audio MEDIA_ID»\n\nIA: audio MEDIA_ID")]


# --- Números autorizados (Hito 11) ---


class SpyResponder:
    def __init__(self):
        self.users: list[str] = []

    async def reply(self, user_id: str, text: str) -> str:
        self.users.append(user_id)
        return "ok"

    async def remember(self, user_id: str, text: str, answer: str) -> None:
        pass


class SpyListener:
    def __init__(self):
        self.calls = 0

    async def transcribe(self, media_id: str, account: str) -> str:
        self.calls += 1
        return "audio"


@pytest.fixture
def madre_only(fake_client):
    spy, listener = SpyResponder(), SpyListener()
    directory = AccountDirectory([Account("madre", ("34611111111", "34622222222"), False)])
    app.dependency_overrides[get_accounts] = lambda: directory
    app.dependency_overrides[get_agent] = lambda: spy
    app.dependency_overrides[get_listener] = lambda: listener
    return spy, listener


def test_known_number_is_answered_with_its_account_data(client, fake_client, madre_only):
    spy, _ = madre_only

    post_signed(client, text_message_payload(sender="34622222222", text="hola"))

    assert spy.users == ["madre"]
    assert fake_client.sent == [("34622222222", "ok")]


def test_unknown_number_is_ignored_without_ai(client, fake_client, madre_only, caplog):
    spy, listener = madre_only
    payload = text_message_payload(sender="34699990000")
    message = payload["entry"][0]["changes"][0]["value"]["messages"][0]
    message["type"] = "audio"
    del message["text"]
    message["audio"] = {"id": "MEDIA_ID", "mime_type": "audio/ogg", "voice": True}

    with caplog.at_level("INFO"):
        response = post_signed(client, payload)

    assert response.status_code == 200
    assert spy.users == [] and listener.calls == 0  # ni IA ni transcripción
    assert fake_client.sent == []  # sin respuesta
    assert "0000" in caplog.text and "34699990000" not in caplog.text

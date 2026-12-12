"""Token de acceso de Google renovado con el refresh token (Hito 15)."""

import asyncio
from urllib.parse import parse_qs

import httpx
import pytest

from app.domain.drive import DriveAuthError, DriveError
from app.infrastructure.google_tokens import TOKEN_URL, GoogleTokens


class FakeClock:
    def __init__(self):
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def make_tokens(handler, clock=None) -> GoogleTokens:
    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return GoogleTokens(http, "CID", "CSECRET", "REFRESH-SECRETO", clock=clock or FakeClock())


def issuing(*tokens: str):
    """Responde con un token nuevo en cada renovación y guarda las peticiones."""
    sent: list[httpx.Request] = []
    pending = list(tokens)

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return httpx.Response(200, json={"access_token": pending.pop(0), "expires_in": 3599})

    return handler, sent


@pytest.mark.anyio
async def test_first_call_refreshes_and_returns_token():
    handler, sent = issuing("A1")

    assert await make_tokens(handler).access_token() == "A1"

    assert str(sent[0].url) == TOKEN_URL
    assert parse_qs(sent[0].content.decode()) == {
        "grant_type": ["refresh_token"],
        "client_id": ["CID"],
        "client_secret": ["CSECRET"],
        "refresh_token": ["REFRESH-SECRETO"],
    }


@pytest.mark.anyio
async def test_token_is_reused_until_a_minute_before_expiry():
    handler, sent = issuing("A1", "A2")
    clock = FakeClock()
    tokens = make_tokens(handler, clock)

    assert await tokens.access_token() == "A1"
    clock.now = 3500
    assert await tokens.access_token() == "A1"
    assert len(sent) == 1
    clock.now = 3540  # a menos de un minuto de caducar: se renueva
    assert await tokens.access_token() == "A2"
    assert len(sent) == 2


@pytest.mark.anyio
async def test_concurrent_calls_refresh_once():
    handler, sent = issuing("A1", "A2", "A3")
    tokens = make_tokens(handler)

    results = await asyncio.gather(*(tokens.access_token() for _ in range(5)))

    assert results == ["A1"] * 5
    assert len(sent) == 1


@pytest.mark.anyio
async def test_revoked_refresh_token_raises_auth_error():
    tokens = make_tokens(lambda request: httpx.Response(400, json={"error": "invalid_grant"}))

    with pytest.raises(DriveAuthError):
        await tokens.access_token()


@pytest.mark.anyio
async def test_other_token_errors_raise_drive_error():
    tokens = make_tokens(lambda request: httpx.Response(500, text="boom"))

    with pytest.raises(DriveError) as info:
        await tokens.access_token()
    assert not isinstance(info.value, DriveAuthError)


@pytest.mark.anyio
async def test_token_is_not_logged(caplog):
    caplog.set_level("DEBUG")
    handler, _ = issuing("A1")
    await make_tokens(handler).access_token()
    with pytest.raises(DriveAuthError):
        await make_tokens(lambda request: httpx.Response(400, json={"error": "invalid_grant"})).access_token()

    assert "A1" not in caplog.text
    assert "REFRESH-SECRETO" not in caplog.text


@pytest.mark.anyio
async def test_invalidate_forces_a_new_token():
    handler, sent = issuing("A1", "A2")
    tokens = make_tokens(handler)

    assert await tokens.access_token() == "A1"
    tokens.invalidate()
    assert await tokens.access_token() == "A2"
    assert len(sent) == 2

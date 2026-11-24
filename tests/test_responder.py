from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from app.ai.responder import EmptyResponseError, OpenAIResponder, build_instructions

MADRID = ZoneInfo("Europe/Madrid")


class FakeResponses:
    """Imita client.responses de OpenAI: guarda los argumentos y devuelve una respuesta fija."""

    def __init__(self, output_text: str = "Hola, soy Kompai"):
        self.calls: list[dict] = []
        self.output_text = output_text

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        usage = SimpleNamespace(input_tokens=100, output_tokens=20)
        return SimpleNamespace(output_text=self.output_text, usage=usage, status="completed")


def make_responder(fake: FakeResponses) -> OpenAIResponder:
    client = SimpleNamespace(responses=fake)
    return OpenAIResponder(
        client=client,
        model="gpt-test",
        timezone="Europe/Madrid",
        max_output_tokens=800,
        reasoning_effort="low",
        now=lambda tz: datetime(2026, 11, 24, 9, 5, tzinfo=tz),
    )


def test_instructions_include_spanish_date_and_time():
    instructions = build_instructions(datetime(2026, 11, 24, 9, 5, tzinfo=MADRID))

    assert "Kompai" in instructions
    assert "martes 24 de noviembre de 2026" in instructions
    assert "09:05" in instructions
    assert "Europe/Madrid" in instructions


def test_instructions_forbid_pretending_to_save():
    # El modelo dijo "Apuntado en el chat" sin guardar nada: la regla debe ser explícita.
    instructions = build_instructions(datetime(2026, 11, 24, 9, 5, tzinfo=MADRID))

    assert "Nunca digas ni insinúes que has apuntado" in instructions


@pytest.mark.anyio
async def test_reply_sends_expected_request_to_openai():
    fake = FakeResponses(output_text="Hola, soy Kompai")

    answer = await make_responder(fake).reply("Hola")

    assert answer == "Hola, soy Kompai"
    call = fake.calls[0]
    assert call["model"] == "gpt-test"
    assert call["input"] == "Hola"
    assert call["max_output_tokens"] == 800
    assert call["reasoning"] == {"effort": "low"}
    assert "martes 24 de noviembre de 2026" in call["instructions"]
    # No guardamos conversaciones en OpenAI: la memoria será nuestra (Fase 4).
    assert call["store"] is False


@pytest.mark.anyio
async def test_empty_answer_raises():
    # Pasa si el razonamiento agota los tokens: mejor fallar que enviar un mensaje vacío.
    fake = FakeResponses(output_text="   ")

    with pytest.raises(EmptyResponseError):
        await make_responder(fake).reply("Hola")

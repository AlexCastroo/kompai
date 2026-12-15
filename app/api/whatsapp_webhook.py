import hashlib
import hmac
import logging
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field, ValidationError

from app.ai.agent import AccountTools, Agent
from app.ai.voice import VoiceNotes
from app.application.handle_message import IncomingMessage, handle_message
from app.application.user_locks import UserLocks
from app.config import Settings, get_settings
from app.domain.accounts import AccountDirectory
from app.infrastructure.whatsapp_client import WhatsAppClient

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/webhook/whatsapp", tags=["whatsapp"])

SettingsDep = Annotated[Settings, Depends(get_settings)]


# --- Esquema del payload de Meta (solo los campos que usamos) ---
# Pydantic ignora por defecto los campos extra, así que si Meta añade
# campos nuevos no se rompe nada.


class TextBody(BaseModel):
    body: str


class MediaRef(BaseModel):
    id: str  # el audio no viene en el webhook: solo su id (se descarga aparte)


class WAMessage(BaseModel):
    from_: str = Field(alias="from")  # "from" es palabra reservada en Python
    id: str
    type: str
    text: TextBody | None = None
    audio: MediaRef | None = None


class ChangeValue(BaseModel):
    messages: list[WAMessage] = []  # ausente en avisos de estado (entregado, leído)


class Change(BaseModel):
    field: str
    value: ChangeValue


class Entry(BaseModel):
    changes: list[Change] = []


class WebhookPayload(BaseModel):
    object: str
    entry: list[Entry] = []


# --- Dependencias ---


def get_whatsapp_client(request: Request, settings: SettingsDep) -> WhatsAppClient:
    return WhatsAppClient(
        access_token=settings.whatsapp_access_token.get_secret_value(),
        phone_number_id=settings.whatsapp_phone_number_id,
        api_version=settings.whatsapp_api_version,
        http=request.app.state.http,  # creado en el lifespan de main.py
    )


def get_agent(request: Request, settings: SettingsDep) -> Agent:
    return Agent(
        client=request.app.state.openai,  # creado en el lifespan de main.py
        store=request.app.state.task_store,  # uno para toda la app (main.py)
        conversations=request.app.state.conversations,  # historial, también compartido
        model=settings.openai_model,
        timezone=settings.timezone,
        max_output_tokens=settings.openai_max_output_tokens,
        reasoning_effort=settings.openai_reasoning_effort,
        cleanings=request.app.state.cleaning_store,  # cuadrantes (Hito 14)
        # Drive (Hito 15) y PDF (Hito 16) de la cuenta que escribe (Hito 11), o ninguno.
        tools_for=lambda account: request.app.state.account_tools.get(account, AccountTools()),
    )


def get_listener(
    request: Request,
    settings: SettingsDep,
    whatsapp: Annotated[WhatsAppClient, Depends(get_whatsapp_client)],
) -> VoiceNotes:
    # Notas de voz (Hito 12): gpt-transcribe transcribe con los nombres de la cuenta
    # (empleadas y edificios del almacén de cuadrantes); el agente actúa.
    return VoiceNotes(
        client=request.app.state.openai,
        media=whatsapp,
        model=settings.openai_audio_model,
        names=request.app.state.cleaning_store,
    )


def get_accounts(request: Request) -> AccountDirectory:
    # Número → cuenta (Hito 11), creado en el lifespan a partir de KOMPAI_ACCOUNTS.
    return request.app.state.accounts


def get_user_locks(request: Request) -> UserLocks:
    # Tiene que ser el MISMO para todas las peticiones (creado en el lifespan):
    # un candado nuevo por petición no protegería nada.
    return request.app.state.user_locks


def is_valid_signature(body: bytes, signature_header: str | None, app_secret: str) -> bool:
    """Meta firma el cuerpo con HMAC-SHA256 usando el App Secret.

    Si la firma no coincide, la petición no viene de Meta (o fue alterada).
    compare_digest compara en tiempo constante para no filtrar información
    a través del tiempo de respuesta (timing attack).
    """
    if not signature_header or not signature_header.startswith("sha256="):
        return False
    expected = hmac.new(app_secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature_header.removeprefix("sha256="))


# --- Endpoints ---


@router.get("", response_class=PlainTextResponse)
def verify(
    settings: SettingsDep,
    mode: Annotated[str, Query(alias="hub.mode")],
    token: Annotated[str, Query(alias="hub.verify_token")],
    challenge: Annotated[str, Query(alias="hub.challenge")],
) -> str:
    """Meta llama aquí una vez, al configurar el webhook, para comprobar que la URL es nuestra."""
    expected = settings.whatsapp_verify_token.get_secret_value()
    if mode == "subscribe" and hmac.compare_digest(token, expected):
        return challenge
    raise HTTPException(status_code=403, detail="Verification failed")


@router.post("")
async def receive(
    request: Request,
    background_tasks: BackgroundTasks,
    settings: SettingsDep,
    whatsapp: Annotated[WhatsAppClient, Depends(get_whatsapp_client)],
    agent: Annotated[Agent, Depends(get_agent)],
    locks: Annotated[UserLocks, Depends(get_user_locks)],
    listener: Annotated[VoiceNotes, Depends(get_listener)],
    accounts: Annotated[AccountDirectory, Depends(get_accounts)],
) -> dict[str, str]:
    """Recibe eventos de WhatsApp: mensajes nuevos y avisos de estado."""
    # Necesitamos el cuerpo crudo (bytes exactos) para validar la firma;
    # por eso no dejamos que FastAPI lo parsee automáticamente.
    body = await request.body()
    signature = request.headers.get("X-Hub-Signature-256")
    if not is_valid_signature(body, signature, settings.whatsapp_app_secret.get_secret_value()):
        logger.warning("Webhook con firma inválida rechazado")
        raise HTTPException(status_code=403, detail="Invalid signature")

    try:
        payload = WebhookPayload.model_validate_json(body)
    except ValidationError:
        # Respondemos 200 igualmente: si devolvemos error, Meta reintenta
        # el mismo payload una y otra vez.
        logger.exception("Payload de WhatsApp con formato inesperado")
        return {"status": "ignored"}

    for entry in payload.entry:
        for change in entry.changes:
            for msg in change.value.messages:
                # Registramos id y tipo, NUNCA el contenido: es información personal.
                logger.info("Mensaje recibido id=%s type=%s", msg.id, msg.type)
                account = accounts.for_phone(msg.from_)
                if account is None:
                    # Hito 11: solo responden los números de una cuenta. Sin IA, sin
                    # transcripción, sin respuesta. Solo los 4 últimos dígitos en el log.
                    logger.info("Mensaje de un número no autorizado (…%s) ignorado", msg.from_[-4:])
                    continue
                incoming = IncomingMessage(
                    message_id=msg.id,
                    sender=msg.from_,
                    account=account.name,
                    type=msg.type,
                    text=msg.text.body if msg.text else None,
                    media_id=msg.audio.id if msg.audio else None,
                )
                # Meta espera un 200 rápido: la respuesta se envía después.
                background_tasks.add_task(handle_message, incoming, whatsapp, agent, locks, listener)

    return {"status": "ok"}

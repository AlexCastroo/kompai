"""Simula un mensaje de texto entrante de WhatsApp contra el servidor local.

Construye un payload igual al que envía Meta, lo firma con WHATSAPP_APP_SECRET
y lo manda al webhook. Sirve para probar el flujo completo (incluida la
respuesta real por la Graph API) sin depender de que Meta entregue el webhook.

Uso:
    uv run python -m scripts.simulate_message <tu_numero> "Hola"

(con -m, Python añade la raíz del proyecto al path y encuentra el paquete app)

<tu_numero> en formato internacional sin "+" (p. ej. 34600111222), y debe
estar en la lista de destinatarios permitidos del número de prueba.
"""

import argparse
import hashlib
import hmac
import json
import time

import httpx

from app.config import get_settings


def build_payload(sender: str, text: str, phone_number_id: str) -> dict:
    return {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "id": "SIMULATED",
                "changes": [
                    {
                        "field": "messages",
                        "value": {
                            "messaging_product": "whatsapp",
                            "metadata": {"phone_number_id": phone_number_id},
                            "messages": [
                                {
                                    "from": sender,
                                    "id": f"wamid.SIMULATED.{int(time.time())}",
                                    "timestamp": str(int(time.time())),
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


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("sender", help="Número remitente, sin '+' (p. ej. 34600111222)")
    parser.add_argument("text", help="Texto del mensaje")
    parser.add_argument("--url", default="http://127.0.0.1:8000/webhook/whatsapp")
    args = parser.parse_args()

    settings = get_settings()
    body = json.dumps(
        build_payload(args.sender, args.text, settings.whatsapp_phone_number_id)
    ).encode()
    secret = settings.whatsapp_app_secret.get_secret_value().encode()
    signature = "sha256=" + hmac.new(secret, body, hashlib.sha256).hexdigest()

    response = httpx.post(
        args.url,
        content=body,
        headers={"Content-Type": "application/json", "X-Hub-Signature-256": signature},
    )
    print(f"{response.status_code} {response.text}")
    print("Revisa el log del servidor y tu WhatsApp.")


if __name__ == "__main__":
    main()

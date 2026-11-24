import os

# Valores falsos y deterministas para los tests. Se fijan ANTES de importar
# la app, porque app.main lee la configuración al importarse.
# Las variables de entorno tienen prioridad sobre .env, así que los tests
# nunca usan credenciales reales.
os.environ.update(
    {
        "ENVIRONMENT": "test",
        "WHATSAPP_ACCESS_TOKEN": "test-access-token",
        "WHATSAPP_PHONE_NUMBER_ID": "123456789",
        "WHATSAPP_VERIFY_TOKEN": "test-verify-token",
        "WHATSAPP_APP_SECRET": "test-app-secret",
        "OPENAI_API_KEY": "test-openai-key",
    }
)

from typing import Annotated

from fastapi import APIRouter, Depends

from app.config import Settings, get_settings

router = APIRouter()


@router.get("/health")
def health(settings: Annotated[Settings, Depends(get_settings)]) -> dict[str, str]:
    """Comprueba que el servicio está vivo. Lo usarán Docker y la monitorización."""
    return {"status": "ok", "app": settings.app_name}

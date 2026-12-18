"""Health and model-status endpoints."""

from fastapi import APIRouter

from app.core.config import get_settings
from app.core.logging import logger

router = APIRouter()


@router.get("/health", tags=["health"])
def health():
    settings = get_settings()
    return {
        "status": "ok",
        "service": settings.APP_NAME,
        "version": settings.APP_VERSION,
    }


@router.get("/model/status", tags=["model"])
def model_status():
    """Report whether the Qwen provider is configured/reachable.

    Never leaks API keys or endpoint credentials.
    """
    settings = get_settings()
    configured = bool(settings.QWEN_API_BASE_URL)
    detail = None
    if not configured:
        detail = "QWEN_API_BASE_URL is not configured; using mock LLM provider"
    elif settings.USE_MOCK_LLM:
        detail = "Mock LLM provider enabled (USE_MOCK_LLM=true)"
    logger.info("model status requested: configured=%s mock=%s", configured, settings.USE_MOCK_LLM)
    return {
        "configured": configured,
        "reachable": configured and not settings.USE_MOCK_LLM,
        "provider": "kaggle-qwen" if configured else "mock",
        "model": settings.QWEN_MODEL_NAME,
        "detail": detail,
    }

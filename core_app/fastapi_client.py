import os
import logging
from typing import Any, Dict, Optional
import httpx

logger = logging.getLogger(__name__)

FASTAPI_SERVICE_URL = os.environ.get("FASTAPI_SERVICE_URL", "http://127.0.0.1:8001").rstrip("/")


def check_fastapi_health(timeout: float = 2.0) -> Optional[Dict[str, Any]]:
    """Return the FastAPI /health JSON payload, or None if unreachable."""
    try:
        response = httpx.get(f"{FASTAPI_SERVICE_URL}/health", timeout=timeout)
        response.raise_for_status()
        return response.json()
    except httpx.HTTPError as exc:
        logger.warning("FastAPI health check failed: %s", exc)
        return None


def predict_adherence_via_fastapi(payload: Dict[str, Any], timeout: float = 3.0) -> Optional[Dict[str, Any]]:
    """Call FastAPI /api/ml/predict-adherence and return parsed JSON, or None on error."""
    try:
        response = httpx.post(
            f"{FASTAPI_SERVICE_URL}/api/ml/predict-adherence",
            json=payload,
            timeout=timeout,
        )
        response.raise_for_status()
        return response.json()
    except httpx.HTTPError as exc:
        logger.warning("FastAPI adherence prediction failed: %s", exc)
        return None


"""Health check endpoint."""

from fastapi import APIRouter
from pydantic import BaseModel

from equity_analyzer.config import get_settings


router = APIRouter()


class HealthResponse(BaseModel):
    status: str
    version: str
    database: str
    cache: str


@router.get("/health", response_model=HealthResponse)
async def health_check():
    """Check system health."""
    settings = get_settings()
    
    # Check database
    db_status = "healthy"
    try:
        from equity_analyzer.storage.models import get_session
        session_gen = get_session()
        session = next(session_gen)
        session.execute("SELECT 1")
        session.close()
    except Exception:
        db_status = "unhealthy"
    
    # Check cache
    cache_status = "healthy"
    try:
        from equity_analyzer.storage.cache import get_cache
        cache = get_cache()
        cache.set("health", "check", "ok", ttl_seconds=10)
    except Exception:
        cache_status = "unhealthy"
    
    return HealthResponse(
        status="healthy" if db_status == "healthy" else "degraded",
        version="1.0.0",
        database=db_status,
        cache=cache_status,
    )

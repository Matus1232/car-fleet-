import logging

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api import auth, bookings, services, users, vehicles
from app.api.request_logging import RequestLoggingMiddleware
from app.core.config import settings
from app.core.logging_setup import setup_logging
from app.db.session import get_db

# Logovanie nastavíme hneď na začiatku, aby sa nestratil ani prvý log.
setup_logging(settings.log_level, json_output=settings.log_json)
logger = logging.getLogger(__name__)
logger.info(
    "Starting %s",
    settings.app_name,
    extra={"event": "startup", "environment": settings.environment},
)

app = FastAPI(
    title=settings.app_name,
    docs_url="/docs" if settings.docs_enabled else None,
    redoc_url="/redoc" if settings.docs_enabled else None,
    openapi_url="/openapi.json" if settings.docs_enabled else None,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)
# Pridaný ako posledný = obaľuje všetko ostatné, takže zmeria a zaloguje celý request.
app.add_middleware(RequestLoggingMiddleware)

app.include_router(auth.router)
app.include_router(users.router)
app.include_router(vehicles.router)
app.include_router(services.router)
app.include_router(bookings.router)


@app.get("/health")  # zámerne verejný: monitoring sa nemusí prihlasovať
def health(db: Session = Depends(get_db)):
    """Overí, že API beží a vie sa spojiť s databázou."""
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        logger.exception("Health check failed: database unavailable", extra={"event": "db_down"})
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Database is unavailable") from exc
    return {"status": "ok", "database": "connected"}

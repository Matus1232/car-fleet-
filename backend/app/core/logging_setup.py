"""Nastavenie logovania pre celú aplikáciu.

Všetky logy idú na stdout, odkiaľ ich zbiera Docker aj Railway. Na produkcii je každý riadok
jeden JSON objekt: Railway z neho prečíta "level" a "message" a podľa ostatných polí sa dá
v jeho Log Exploreri filtrovať, napr. @request_id:3f9a1c2b7d4e5f60 alebo @status_code:500.
Pri vývoji je čitateľnejší obyčajný text.

Ku každému riadku sa automaticky pridá request_id a user_id requestu, počas ktorého vznikol.
Keď sa niečo pokazí, stačí nájsť chybu a podľa request_id si vytiahnuť všetko okolo nej.
"""

import json
import logging
import sys
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import UTC, datetime


@dataclass
class RequestContext:
    request_id: str
    user_id: int | None = None


# Kontext aktuálneho requestu. ContextVar má každý request vlastný, aj keď ich beží viac naraz.
# Ukladáme doň meniteľný objekt, nie hodnoty: FastAPI púšťa synchrónne endpointy a dependency
# vo vlákne s KÓPIOU kontextu, takže nové .set() z get_current_user by middleware už nevidel.
# Zmenu atribútu na tom istom objekte vidí.
request_context: ContextVar[RequestContext | None] = ContextVar("request_context", default=None)


def bind_user(user_id: int) -> None:
    """Zapamätá si, kto posiela request. Od tejto chvíle má user_id každý log tohto requestu."""
    ctx = request_context.get()
    if ctx is not None:
        ctx.user_id = user_id


# Atribúty, ktoré má každý LogRecord. Všetko ostatné prišlo cez extra={...} a patrí do výstupu.
_STANDARD_ATTRS = set(logging.makeLogRecord({}).__dict__) | {"message", "asctime", "taskName"}
_CONTEXT_ATTRS = {"request_id", "user_id"}

# Railway rozoznáva úrovne debug, info, warn, error.
_RAILWAY_LEVELS = {"WARNING": "warn", "CRITICAL": "error"}


def _extra_fields(record: logging.LogRecord) -> dict:
    return {
        key: value
        for key, value in record.__dict__.items()
        if key not in _STANDARD_ATTRS and key not in _CONTEXT_ATTRS
    }


_default_record_factory = logging.getLogRecordFactory()


def _record_factory(*args, **kwargs) -> logging.LogRecord:
    """Vyrobí záznam logu a doplní doň request_id a user_id aktuálneho requestu (mimo neho None).

    Záznam sa vyrába v okamihu volania logger.info(...), teda ešte v kontexte requestu.
    """
    record = _default_record_factory(*args, **kwargs)
    ctx = request_context.get()
    record.request_id = ctx.request_id if ctx else None
    record.user_id = ctx.user_id if ctx else None
    return record


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        data = {
            "timestamp": datetime.fromtimestamp(record.created, UTC).isoformat(
                timespec="milliseconds"
            ),
            "level": _RAILWAY_LEVELS.get(record.levelname, record.levelname.lower()),
            "message": record.getMessage(),
            "logger": record.name,
        }
        for key in ("request_id", "user_id"):
            if getattr(record, key, None) is not None:
                data[key] = getattr(record, key)
        data.update(_extra_fields(record))
        if record.exc_info:
            # Celý traceback v jednom poli, aby zostal v jednom riadku (jednom zázname) logu.
            data["exception"] = self.formatException(record.exc_info)
        # default=str: dátumy, enumy a podobne sa zapíšu ako text, namiesto pádu logovania.
        return json.dumps(data, ensure_ascii=False, default=str)


class TextFormatter(logging.Formatter):
    """Napr.: 12:03:41 INFO  app.request [req=3f9a1c2b user=1] POST /auth/token 200 (54 ms)"""

    def format(self, record: logging.LogRecord) -> str:
        time = datetime.fromtimestamp(record.created).strftime("%H:%M:%S")
        line = f"{time} {record.levelname:<5} {record.name}"
        request_id = getattr(record, "request_id", None)
        if request_id:
            line += f" [req={request_id} user={getattr(record, 'user_id', None)}]"
        line += f" {record.getMessage()}"
        extra = _extra_fields(record)
        if extra:
            line += "  " + " ".join(f"{key}={value}" for key, value in extra.items())
        if record.exc_info:
            line += "\n" + self.formatException(record.exc_info)
        return line


def setup_logging(level: str = "INFO", json_output: bool = True) -> None:
    """Nastaví koreňový logger. Dá sa volať viackrát (napr. pri --reload), handler sa nezdvojí."""
    logging.setLogRecordFactory(_record_factory)

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter() if json_output else TextFormatter())
    handler._car_fleet = True  # značka, podľa ktorej pri ďalšom volaní nájdeme starý handler

    root = logging.getLogger()
    # Odstránime len vlastný starý handler, cudzie (napr. pytest, ktorý zachytáva logy) necháme.
    for old in [h for h in root.handlers if getattr(h, "_car_fleet", False)]:
        root.removeHandler(old)
    root.addHandler(handler)
    root.setLevel(level)

    # Uvicorn má vlastné handlery s iným formátom. Jeho správy (štart, chyby) pošleme do nášho
    # handlera, aby boli všetky logy v jednom formáte.
    for name in ("uvicorn", "uvicorn.error"):
        uvicorn_logger = logging.getLogger(name)
        uvicorn_logger.handlers.clear()
        uvicorn_logger.propagate = True
    # Prístupový log uvicornu vypíname: každý request loguje náš middleware, a to aj s request_id,
    # používateľom a trvaním. Inak by bol každý request v logu dvakrát.
    access = logging.getLogger("uvicorn.access")
    access.handlers.clear()
    access.propagate = False
    access.disabled = True

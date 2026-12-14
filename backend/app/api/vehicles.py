import logging
from datetime import date, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from sqlalchemy import ColumnElement, delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import require_admin
from app.db.session import get_db
from app.models.vehicle import LICENSE_PLATE_UNIQUE, Vehicle
from app.schemas.vehicle import (
    VehicleCreate,
    VehiclePage,
    VehicleRead,
    VehicleStats,
    VehicleUpdate,
)

# Vozový park je len pre admina, a to aj čítanie. Registrácia je verejná, takže "prihlásený"
# už neznamená "zamestnanec firmy": bežný účet slúži len na rezerváciu termínu servisu.
# Dependency na celom routeri platí pre všetky jeho endpointy, žiadny sa tak nedá zabudnúť.
# require_admin si sám zavolá get_current_user: bez tokenu vráti 401, bez roly admin 403.
router = APIRouter(prefix="/vehicles", tags=["vehicles"], dependencies=[Depends(require_admin)])
logger = logging.getLogger(__name__)

# Najväčšia hodnota stĺpca INTEGER v PostgreSQL. Väčšie číslo by databáza odmietla chybou (500).
PG_INT_MAX = 2_147_483_647

# Koľko dní pred koncom platnosti sa STK ráta ako "čoskoro končí".
# To isté číslo má frontend v src/dates.ts, treba ich meniť spolu.
STK_SOON_DAYS = 30


def _get_or_404(db: Session, vehicle_id: int) -> Vehicle:
    vehicle = db.get(Vehicle, vehicle_id)
    if vehicle is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Vehicle not found")
    return vehicle


def _commit(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        diag = getattr(exc.orig, "diag", None)
        if getattr(diag, "constraint_name", None) == LICENSE_PLATE_UNIQUE:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "A vehicle with this license plate already exists",
            ) from exc
        raise


def _stk_conditions(today: date) -> dict[str, ColumnElement[bool]]:
    """Podmienky pre stav STK. Používa ich filter zoznamu aj štatistiky, aby rátali rovnako.

    Autá bez dátumu (NULL) nespĺňajú ani jednu, lebo porovnanie s NULL nie je pravda.
    """
    soon = today + timedelta(days=STK_SOON_DAYS)
    return {
        "expiring": Vehicle.stk_valid_until.between(today, soon),  # platí, ale čoskoro skončí
        "expired": Vehicle.stk_valid_until < today,  # už neplatí
    }


@router.get("", response_model=VehiclePage)
def list_vehicles(
    skip: int = Query(0, ge=0, le=PG_INT_MAX),
    limit: int = Query(100, ge=1, le=100),
    # Nepovinný filter: /vehicles?stk=expired. Literal dovolí len tieto dva texty,
    # čokoľvek iné FastAPI samo odmietne chybou 422.
    stk: Literal["expiring", "expired"] | None = Query(None),
    db: Session = Depends(get_db),
):
    query = select(Vehicle)
    count = select(func.count()).select_from(Vehicle)
    if stk is not None:
        # Rovnakú podmienku dostane zoznam aj počet, inak by stránkovanie rátalo so všetkými autami.
        condition = _stk_conditions(date.today())[stk]
        query = query.where(condition)
        count = count.where(condition)

    items = db.scalars(query.order_by(Vehicle.id).offset(skip).limit(limit)).all()
    total = db.scalar(count)
    return VehiclePage(items=items, total=total, skip=skip, limit=limit)


# Musí byť nad "/{vehicle_id}": FastAPI skúša cesty zhora nadol a "/vehicles/stats" by inak
# skončilo v get_vehicle, ktoré by sa zo slova "stats" snažilo spraviť číslo (chyba 422).
@router.get("/stats", response_model=VehicleStats)
def vehicle_stats(db: Session = Depends(get_db)):
    # Dnešok podľa hodín servera (v Dockeri UTC), okolo polnoci sa preto môže o deň líšiť.
    conditions = _stk_conditions(date.today())
    # Všetky tri čísla jedným dopytom: count() ráta riadky, filter() len tie, čo spĺňajú podmienku.
    total, expiring, expired = db.execute(
        select(
            func.count(),
            func.count().filter(conditions["expiring"]),
            func.count().filter(conditions["expired"]),
        ).select_from(Vehicle)
    ).one()
    return VehicleStats(total=total, stk_expiring=expiring, stk_expired=expired)


@router.get("/{vehicle_id}", response_model=VehicleRead)
def get_vehicle(vehicle_id: int = Path(ge=1, le=PG_INT_MAX), db: Session = Depends(get_db)):
    return _get_or_404(db, vehicle_id)


@router.post("", response_model=VehicleRead, status_code=status.HTTP_201_CREATED)
def create_vehicle(data: VehicleCreate, db: Session = Depends(get_db)):
    vehicle = Vehicle(**data.model_dump())
    db.add(vehicle)
    _commit(db)
    db.refresh(vehicle)
    logger.info(
        "Vehicle created",
        extra={
            "event": "vehicle_created",
            "vehicle_id": vehicle.id,
            "license_plate": vehicle.license_plate,
        },
    )
    return vehicle


@router.patch("/{vehicle_id}", response_model=VehicleRead)
def update_vehicle(
    data: VehicleUpdate,
    vehicle_id: int = Path(ge=1, le=PG_INT_MAX),
    db: Session = Depends(get_db),
):
    vehicle = _get_or_404(db, vehicle_id)
    changes = data.model_dump(exclude_unset=True)
    for field, value in changes.items():
        setattr(vehicle, field, value)
    _commit(db)
    db.refresh(vehicle)
    logger.info(
        "Vehicle updated",
        extra={"event": "vehicle_updated", "vehicle_id": vehicle.id, "fields": sorted(changes)},
    )
    return vehicle


@router.delete("/{vehicle_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_vehicle(vehicle_id: int = Path(ge=1, le=PG_INT_MAX), db: Session = Depends(get_db)):
    result = db.execute(delete(Vehicle).where(Vehicle.id == vehicle_id))
    db.commit()
    if result.rowcount == 0:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Vehicle not found")
    logger.info("Vehicle deleted", extra={"event": "vehicle_deleted", "vehicle_id": vehicle_id})

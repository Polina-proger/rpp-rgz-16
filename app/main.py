import logging
from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, FastAPI, Header, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import AwareDatetime
from sqlalchemy import func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.exceptions import HTTPException

from .db import get_db
from .errors import AppError
from .models import Appointment, History, Status, appointment_numbers
from .schemas import (
    ActionBody,
    ActionsRead,
    AppointmentCreate,
    AppointmentList,
    AppointmentRead,
    ErrorRead,
    HealthRead,
    HistoryRead,
    Role,
)
from .states import state_for

app = FastAPI(title="Запись к врачу", responses={422: {"model": ErrorRead}})
appointments = APIRouter(prefix="/api/v1/appointments", tags=["Записи на приём"])
Db = Annotated[Session, Depends(get_db)]
RoleHeader = Annotated[Role, Header(alias="X-Role")]
ActorHeader = Annotated[str, Header(alias="X-Actor", min_length=1, max_length=120)]


def error_response(status: int, error: str, detail: str):
    return JSONResponse(status_code=status, content={"error": error, "detail": detail})


@app.exception_handler(AppError)
async def app_error(request: Request, error: AppError):
    return error_response(error.status, error.code, error.detail)


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, error: RequestValidationError):
    issue = error.errors()[0]
    field = ".".join(str(part) for part in issue["loc"])
    return error_response(422, "validation_error", f"{field}: {issue['msg']}")


@app.exception_handler(HTTPException)
async def http_error(request: Request, error: HTTPException):
    return error_response(error.status_code, "http_error", str(error.detail))


@app.exception_handler(SQLAlchemyError)
async def database_error(request: Request, error: SQLAlchemyError):
    logging.getLogger(__name__).exception("Ошибка при работе с БД", exc_info=error)
    return error_response(500, "database_error", "Ошибка при работе с базой данных.")


def find_appointment(db: Session, item_id: UUID, *, lock: bool = False) -> Appointment:
    item = db.get(Appointment, item_id, with_for_update=lock)
    if item is None:
        raise AppError(404, "not_found", "Запись на приём не найдена.")
    return item


def write_history(db, item, action, previous, role, actor, comment):
    actor = actor.strip()
    if not actor:
        raise AppError(422, "invalid_actor", "Укажите имя исполнителя в X-Actor.")
    db.add(History(
        appointment_id=item.id, action=action, from_status=previous, to_status=item.status,
        actor_role=role, actor=actor, comment=comment,
    ))


@appointments.post("", status_code=201)
def create(body: AppointmentCreate, db: Db, role: RoleHeader, actor: ActorHeader) -> AppointmentRead:
    if role != Role.PATIENT:
        raise AppError(403, "forbidden", "Запись создаёт пациент.")
    with db.begin():
        number = db.scalar(select(appointment_numbers.next_value()))
        item = Appointment(number=f"ZP-{number:06d}", **body.model_dump())
        db.add(item)
        db.flush()
        write_history(db, item, "create", None, role, actor, None)
    return AppointmentRead.model_validate(item)


@appointments.get("")
def list_appointments(
    db: Db,
    status: Annotated[list[Status] | None, Query()] = None,
    created_from: AwareDatetime | None = None,
    created_to: AwareDatetime | None = None,
    specialty: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> AppointmentList:
    if created_from is not None and created_to is not None and created_from > created_to:
        raise AppError(422, "invalid_period", "Начало периода должно быть раньше его конца.")
    filters = []
    if status:
        filters.append(Appointment.status.in_(status))
    if created_from is not None:
        filters.append(Appointment.created_at >= created_from)
    if created_to is not None:
        filters.append(Appointment.created_at <= created_to)
    if specialty is not None:
        filters.append(Appointment.specialty == specialty)

    total = db.scalar(select(func.count()).select_from(Appointment).where(*filters))
    rows = db.scalars(
        select(Appointment)
        .where(*filters)
        .order_by(Appointment.created_at.desc(), Appointment.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return AppointmentList(items=[AppointmentRead.model_validate(item) for item in rows], total=total)


@appointments.get("/{item_id}")
def get_appointment(item_id: UUID, db: Db) -> AppointmentRead:
    return AppointmentRead.model_validate(find_appointment(db, item_id))


@appointments.get("/{item_id}/actions")
def get_actions(item_id: UUID, db: Db, role: RoleHeader) -> ActionsRead:
    item = find_appointment(db, item_id)
    return ActionsRead(actions=state_for(item).actions_for(role))


@appointments.post("/{item_id}/actions/{action}")
def perform_action(
    item_id: UUID, action: str, body: ActionBody, db: Db, role: RoleHeader, actor: ActorHeader,
) -> AppointmentRead:
    with db.begin():
        # Блокируем строку: две проверки могут прийти одновременно.
        item = find_appointment(db, item_id, lock=True)
        previous = item.status
        state_for(item).apply(item, action, role, body)
        item.updated_at = datetime.now(UTC)
        write_history(db, item, action, previous, role, actor, body.comment)
    return AppointmentRead.model_validate(item)


@appointments.get("/{item_id}/history")
def get_history(item_id: UUID, db: Db) -> list[HistoryRead]:
    find_appointment(db, item_id)
    rows = db.scalars(select(History).where(History.appointment_id == item_id).order_by(History.id))
    return [HistoryRead.model_validate(row) for row in rows]


app.include_router(appointments)


@app.get("/health", responses={503: {"model": ErrorRead}})
def health(db: Db) -> HealthRead:
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError as error:
        raise AppError(503, "database_unavailable", "База данных недоступна.") from error
    return HealthRead(status="ok", db="ok")

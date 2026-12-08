from datetime import UTC, datetime
from enum import StrEnum
from typing import Annotated
from uuid import UUID

from pydantic import AfterValidator, AwareDatetime, BaseModel, ConfigDict, StrictBool, StringConstraints

from .models import Status

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Phone = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^\+?[0-9 ()-]{7,23}$")]
Specialty = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
Comment = Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)]
RequestedAt = Annotated[AwareDatetime, AfterValidator(lambda value: value.astimezone(UTC))]


class Role(StrEnum):
    PATIENT = "patient"
    REGISTRAR = "registrar"
    DOCTOR = "doctor"
    SYSTEM = "system"


class AppointmentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    patient_name: Name
    phone: Phone
    doctor_name: Name
    specialty: Specialty
    requested_at: RequestedAt
    reason: Reason


class ActionBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    comment: Comment | None = None
    patient_name: Name | None = None
    phone: Phone | None = None
    doctor_name: Name | None = None
    specialty: Specialty | None = None
    requested_at: RequestedAt | None = None
    reason: Reason | None = None
    details_ok: StrictBool | None = None
    slot_available: StrictBool | None = None


class AppointmentRead(AppointmentCreate):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    number: str
    status: Status
    created_at: datetime
    updated_at: datetime
    details_ok: bool | None
    slot_available: bool | None


class AppointmentList(BaseModel):
    items: list[AppointmentRead]
    total: int


class ActionsRead(BaseModel):
    actions: list[str]


class HistoryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    appointment_id: UUID
    action: str
    from_status: Status | None
    to_status: Status
    actor_role: Role
    actor: str
    comment: str | None
    occurred_at: datetime


class HealthRead(BaseModel):
    status: str
    db: str


class ErrorRead(BaseModel):
    error: str
    detail: str

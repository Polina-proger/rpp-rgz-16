from .errors import AppError
from .models import Appointment, Status
from .schemas import ActionBody, AppointmentCreate, Role


class State:
    roles: dict[str, Role] = {}

    def actions_for(self, role: Role) -> list[str]:
        return [action for action, allowed in self.roles.items() if allowed == role]

    def apply(self, appointment: Appointment, action: str, role: Role, body: ActionBody) -> None:
        if action not in self.roles:
            raise AppError(409, "invalid_action", "Действие недоступно в текущем состоянии.")
        if self.roles[action] != role:
            raise AppError(403, "forbidden", "Для этой роли действие недоступно.")

        fields = body.model_dump(exclude_unset=True, exclude={"comment"})
        allowed = {
            "submit": AppointmentCreate.model_fields.keys(),
            "check_details": {"details_ok"},
            "check_slot": {"slot_available"},
        }.get(action, set())
        if fields.keys() - allowed or any(value is None for value in fields.values()):
            raise AppError(422, "invalid_fields", "Проверьте поля для выбранного действия.")
        getattr(self, action)(appointment, fields)


class Draft(State):
    roles = {"submit": Role.PATIENT}

    def submit(self, appointment, fields):
        for name, value in fields.items():
            setattr(appointment, name, value)
        # При повторной отправке обе проверки относятся уже к исправленной записи.
        appointment.details_ok = appointment.slot_available = None
        appointment.status = Status.IN_REVIEW


class InReview(State):
    roles = {
        "check_details": Role.REGISTRAR,
        "check_slot": Role.DOCTOR,
        "resolve_review": Role.SYSTEM,
    }

    def check_details(self, appointment, fields):
        if "details_ok" not in fields or appointment.details_ok is not None:
            raise AppError(422, "details_check", "Нужен новый результат проверки данных.")
        appointment.details_ok = fields["details_ok"]

    def check_slot(self, appointment, fields):
        if "slot_available" not in fields or appointment.slot_available is not None:
            raise AppError(422, "slot_check", "Нужен новый результат проверки времени.")
        appointment.slot_available = fields["slot_available"]

    def resolve_review(self, appointment, fields):
        if appointment.details_ok is None or appointment.slot_available is None:
            raise AppError(422, "checks_pending", "Дождитесь результатов обеих проверок.")
        if not appointment.details_ok:
            appointment.status = Status.DRAFT
        elif not appointment.slot_available:
            appointment.status = Status.REJECTED
        else:
            appointment.status = Status.AWAITING_CONFIRMATION


class AwaitingConfirmation(State):
    roles = {"confirm": Role.PATIENT, "cancel": Role.PATIENT, "expire": Role.SYSTEM}

    def confirm(self, appointment, fields):
        appointment.status = Status.CONFIRMED

    def cancel(self, appointment, fields):
        appointment.status = Status.CANCELLED

    def expire(self, appointment, fields):
        appointment.status = Status.EXPIRED


class Confirmed(State):
    roles = {"complete": Role.DOCTOR, "cancel": Role.PATIENT}

    def complete(self, appointment, fields):
        appointment.status = Status.COMPLETED

    def cancel(self, appointment, fields):
        appointment.status = Status.CANCELLED


class Completed(State):
    pass


class Rejected(State):
    pass


class Expired(State):
    pass


class Cancelled(State):
    pass


states = {
    Status.DRAFT: Draft,
    Status.IN_REVIEW: InReview,
    Status.AWAITING_CONFIRMATION: AwaitingConfirmation,
    Status.CONFIRMED: Confirmed,
    Status.COMPLETED: Completed,
    Status.REJECTED: Rejected,
    Status.EXPIRED: Expired,
    Status.CANCELLED: Cancelled,
}


def state_for(appointment: Appointment) -> State:
    return states[appointment.status]()

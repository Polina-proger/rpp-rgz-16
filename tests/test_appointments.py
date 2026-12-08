from datetime import datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, OperationalError

from app.db import engine, get_db
from app.main import app

API = "/api/v1/appointments"


def headers(role):
    return {"X-Role": role, "X-Actor": role + "-test"}


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client


def create(client, specialty=None):
    response = client.post(API, headers=headers("patient"), json={
        "patient_name": "Анна Демина",
        "phone": "+7 900 000 00 01",
        "doctor_name": "Ирина Смирнова",
        "specialty": specialty or "Терапия",
        "requested_at": "2027-01-20T10:00:00+07:00",
        "reason": "Плановый осмотр",
    })
    assert response.status_code == 201, response.text
    return response.json()


def action(client, item_id, action_name, role, **fields):
    return client.post(f"{API}/{item_id}/actions/{action_name}", json=fields, headers=headers(role))


def apply(client, item_id, action_name, role, **fields):
    response = action(client, item_id, action_name, role, **fields)
    assert response.status_code == 200, response.text
    return response.json()


def review(client, item_id, *, details=True, slot=True):
    apply(client, item_id, "submit", "patient")
    apply(client, item_id, "check_details", "registrar", details_ok=details)
    apply(client, item_id, "check_slot", "doctor", slot_available=slot)
    return apply(client, item_id, "resolve_review", "system")


def test_create_and_history(client):
    item = create(client)
    assert item["status"] == "draft"
    assert item["number"].startswith("ZP-")
    assert item["number"] != create(client)["number"]
    assert client.get(f"{API}/{item['id']}").json() == item
    events = client.get(f"{API}/{item['id']}/history").json()
    assert len(events) == 1
    assert (events[0]["action"], events[0]["from_status"], events[0]["to_status"]) == (
        "create", None, "draft",
    )
    assert events[0]["actor_role"] == "patient"


def test_parallel_checks_and_complete(client):
    item_id = create(client)["id"]
    apply(client, item_id, "submit", "patient")
    available = client.get(f"{API}/{item_id}/actions", headers=headers("system")).json()
    assert available == {"actions": ["resolve_review"]}
    assert action(client, item_id, "resolve_review", "system").status_code == 422
    assert apply(client, item_id, "check_slot", "doctor", slot_available=True)["status"] == "in_review"
    assert action(client, item_id, "check_slot", "doctor", slot_available=False).status_code == 422
    assert apply(client, item_id, "check_details", "registrar", details_ok=True)["status"] == "in_review"
    assert apply(client, item_id, "resolve_review", "system")["status"] == "awaiting_confirmation"
    assert apply(client, item_id, "confirm", "patient")["status"] == "confirmed"
    assert apply(client, item_id, "complete", "doctor", comment="Приём состоялся")["status"] == "completed"
    events = client.get(f"{API}/{item_id}/history").json()
    assert [event["action"] for event in events] == [
        "create", "submit", "check_slot", "check_details", "resolve_review", "confirm", "complete",
    ]
    assert events[2]["from_status"] == events[2]["to_status"] == "in_review"
    assert events[6]["comment"] == "Приём состоялся"


def test_correction_resets_checks(client):
    item_id = create(client)["id"]
    returned = review(client, item_id, details=False, slot=False)
    assert returned["status"] == "draft"
    fixed = apply(client, item_id, "submit", "patient", phone="+7 900 000 00 02")
    assert fixed["phone"] == "+7 900 000 00 02"
    assert fixed["details_ok"] is None and fixed["slot_available"] is None
    assert action(client, item_id, "resolve_review", "system").status_code == 422


@pytest.mark.parametrize(("slot", "confirm", "last_action", "role", "final_status"), [
    (False, False, None, None, "rejected"),
    (True, False, "expire", "system", "expired"),
    (True, False, "cancel", "patient", "cancelled"),
    (True, True, "cancel", "patient", "cancelled"),
])
def test_other_outcomes(client, slot, confirm, last_action, role, final_status):
    item_id = create(client)["id"]
    item = review(client, item_id, slot=slot)
    if confirm:
        item = apply(client, item_id, "confirm", "patient")
    if last_action:
        item = apply(client, item_id, last_action, role)
    assert item["status"] == final_status
    assert client.get(f"{API}/{item_id}/actions", headers=headers("patient")).json() == {"actions": []}
    assert action(client, item_id, "cancel", "patient").status_code == 409


def test_errors_and_transaction_rollback(client):
    item_id = create(client)["id"]
    assert client.get(f"{API}/{uuid4()}").status_code == 404
    assert action(client, item_id, "complete", "doctor").status_code == 409
    assert action(client, item_id, "submit", "doctor").status_code == 403
    response = action(client, item_id, "submit", "patient", phone="не телефон")
    assert response.status_code == 422
    assert set(response.json()) == {"error", "detail"}

    response = client.post(f"{API}/{item_id}/actions/submit", json={},
                           headers={"X-Role": "patient", "X-Actor": " "})
    assert response.status_code == 422
    assert client.get(f"{API}/{item_id}").json()["status"] == "draft"
    assert len(client.get(f"{API}/{item_id}/history").json()) == 1


def test_list_filters_and_total(client):
    specialty = f"Терапия {uuid4()}"
    draft = create(client, specialty)
    submitted = create(client, specialty)
    apply(client, submitted["id"], "submit", "patient")
    create(client)

    start = datetime.fromisoformat(draft["created_at"]) - timedelta(seconds=1)
    filters = [
        ("status", "draft"), ("status", "in_review"), ("specialty", specialty),
        ("created_from", start.isoformat()), ("limit", 1),
    ]
    result = client.get(API, params=filters).json()
    assert result["total"] == 2
    assert [item["id"] for item in result["items"]] == [submitted["id"]]
    result = client.get(API, params=[*filters, ("offset", 1)]).json()
    assert [item["id"] for item in result["items"]] == [draft["id"]]
    assert client.get(API, params={"limit": 101}).status_code == 422


def test_history_is_append_only(client):
    item_id = create(client)["id"]
    with pytest.raises(DBAPIError, match="append-only"):
        with engine.begin() as connection:
            connection.execute(
                text("DELETE FROM appointment_history WHERE appointment_id = :id"), {"id": item_id}
            )
    assert len(client.get(f"{API}/{item_id}/history").json()) == 1


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "db": "ok"}


def test_health_when_database_is_down(client):
    class DownDatabase:
        def execute(self, query):
            raise OperationalError("SELECT 1", None, ConnectionError("offline"))

    app.dependency_overrides[get_db] = DownDatabase
    try:
        response = client.get("/health")
        assert response.status_code == 503
        assert response.json()["error"] == "database_unavailable"
    finally:
        app.dependency_overrides.pop(get_db)

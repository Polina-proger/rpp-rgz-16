import json
import sys
import time
from datetime import datetime, timedelta, timezone
from urllib.error import HTTPError
from urllib.request import Request, urlopen


def request(base_url, path, expected_status, data=None):
    headers = {"X-Role": "patient", "X-Actor": "smoke"}
    body = None
    if data is not None:
        headers["Content-Type"] = "application/json"
        body = json.dumps(data).encode()

    with urlopen(Request(base_url + path, data=body, headers=headers), timeout=3) as response:
        if response.status != expected_status:
            raise RuntimeError(f"{path}: ожидался HTTP {expected_status}, получен {response.status}")
        return json.load(response)


def wait_for_health(base_url):
    deadline = time.monotonic() + 90
    while True:
        try:
            health = request(base_url, "/health", 200)
        except OSError as error:
            if time.monotonic() >= deadline:
                raise RuntimeError(f"/health недоступен: {error}") from error
            time.sleep(2)
        else:
            if health != {"status": "ok", "db": "ok"}:
                raise RuntimeError(f"Неожиданный ответ /health: {health}")
            return


def main(base_url):
    wait_for_health(base_url)
    path = "/api/v1/appointments"
    appointment = request(base_url, path, 201, {
        "patient_name": "Пациент Демо",
        "phone": "+79130000101",
        "doctor_name": "Врач Демо",
        "specialty": "Терапевт",
        "requested_at": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
        "reason": "Первичный приём",
    })
    if appointment["status"] != "draft":
        raise RuntimeError(f"После создания ожидался draft, получен {appointment['status']}")

    submitted = request(base_url, f"{path}/{appointment['id']}/actions/submit", 200, {
        "comment": "Отправка тестовой записи",
    })
    if submitted["status"] != "in_review":
        raise RuntimeError(f"После отправки ожидался in_review, получен {submitted['status']}")
    print(f"/health: 200, запись {appointment['id']}: draft → in_review")


if __name__ == "__main__":
    base_url = sys.argv[1].rstrip("/") if len(sys.argv) > 1 else "http://127.0.0.1:8000"
    try:
        main(base_url)
    except HTTPError as error:
        sys.exit(f"{error}: {error.read().decode(errors='replace')}")

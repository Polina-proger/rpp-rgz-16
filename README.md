# Запись к врачу — РГЗ, вариант 16

[![CI/CD](https://github.com/Polina-proger/rpp-rgz-16/actions/workflows/pipeline.yml/badge.svg?branch=main)](https://github.com/Polina-proger/rpp-rgz-16/actions/workflows/pipeline.yml)

Пациент заполняет и отправляет запись. Регистратура проверяет данные, врач — доступность времени. После обеих проверок система возвращает запись на исправление, отклоняет её или запрашивает подтверждение пациента.

## Запуск

Выполните из папки проекта. Файл `.env` создаётся один раз и игнорируется Git.

```bash
[ -f .env ] || (umask 077 && printf 'POSTGRES_PASSWORD=%s\n' "$(openssl rand -hex 24)" > .env)
docker compose up -d --build
python3 -m scripts.smoke_test
```

Swagger UI открывается по адресу [localhost:8000/docs](http://127.0.0.1:8000/docs). Если порт занят, задайте `APP_PORT=18016` перед командой Compose и передайте `http://127.0.0.1:18016` скрипту проверки. Порт PostgreSQL доступен только внутри Compose. Для остановки используйте `docker compose down`.

## Что где находится

- [Инструкция в HTML](guide.html) — запуск проекта в Codespaces и скриншоты для отчёта.
- [Таблица переходов](docs/transitions.md) — коды, роли и условия.
- [BPMN](docs/appointment-process.bpmn) · [PNG](docs/appointment-process.png).
- [UML](docs/appointment-states.drawio) · [PNG](docs/appointment-states.png).
- `app/` — API, модели PostgreSQL и классы состояний.
- `scripts/create_schema.py` — создание таблиц; запускается сервисом `migrate`.
- `tests/` — сценарии pytest с PostgreSQL. `requirements-dev.txt` включает зависимости для pytest и Ruff.
- `.github/workflows/pipeline.yml` — проверка кода, тесты, сборка и проверка развёртывания после слияния в `main`.

## API

Основной путь — `/api/v1/appointments`. Список поддерживает повторяющийся параметр `status`, фильтры `specialty`, `created_from`, `created_to` и пагинацию `limit` / `offset`. Время передаётся с часовым поясом.

Для создания и действий нужны `X-Role` и `X-Actor`. Роли: `patient`, `registrar`, `doctor`, `system`. Для списка доступных действий достаточно `X-Role`. Это учебная модель: роль задаётся заголовком, а таймер BPMN проверяется ручным вызовом `expire` от `system`. Для примеров используйте вымышленные данные.

Для GitHub добавьте секрет репозитория `POSTGRES_PASSWORD` и проверьте, что ссылка на бейдж открывается в README репозитория.

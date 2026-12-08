# Запись к врачу. Вариант 16

Ключевая сущность — запись на приём. Пациент (`patient`) — внешний участник.
В клинике работают регистратура (`registrar`), врач (`doctor`) и система (`system`).

- [Процесс записи (BPMN)](appointment-process.png) · [редактируемый исходник](appointment-process.bpmn)
- [Диаграмма состояний (UML)](appointment-states.png) · [редактируемый исходник](appointment-states.drawio)

## Состояния

| Код | Название | Описание |
| --- | --- | --- |
| `draft` | Черновик | Пациент готовит данные записи или исправляет их после проверки. |
| `in_review` | На проверке | Регистратура проверяет данные, а врач проверяет доступность времени приёма. |
| `awaiting_confirmation` | Ожидает подтверждения | Обе проверки пройдены, клиника ждёт ответа пациента. |
| `confirmed` | Подтверждена | Пациент подтвердил, что придёт на приём. |
| `completed` | Приём завершён | Врач отметил, что приём состоялся. |
| `rejected` | Отказано | Данные верны, но врач не может принять пациента в запрошенное время. |
| `expired` | Срок истёк | Пациент не подтвердил запись в течение 24 часов. |
| `cancelled` | Отменена | Пациент отменил запись. |

## Переходы

| Текущее состояние | Действие | Роль | Условие | Новое состояние |
| --- | --- | --- | --- | --- |
| — | `create` | `patient` | Данные принимаются API | `draft` |
| `draft` | `submit` | `patient` | Данные принимаются API; результаты прежних проверок очищаются | `in_review` |
| `in_review` | `check_details` | `registrar` | `details_ok` ещё не заполнено | `in_review` |
| `in_review` | `check_slot` | `doctor` | `slot_available` ещё не заполнено | `in_review` |
| `in_review` | `resolve_review` | `system` | Обе проверки завершены; `details_ok = false` | `draft` |
| `in_review` | `resolve_review` | `system` | `details_ok = true`, `slot_available = false` | `rejected` |
| `in_review` | `resolve_review` | `system` | `details_ok = true`, `slot_available = true` | `awaiting_confirmation` |
| `awaiting_confirmation` | `confirm` | `patient` | — | `confirmed` |
| `awaiting_confirmation` | `expire` | `system` | В процессе прошло 24 часа без подтверждения | `expired` |
| `awaiting_confirmation` | `cancel` | `patient` | — | `cancelled` |
| `confirmed` | `complete` | `doctor` | — | `completed` |
| `confirmed` | `cancel` | `patient` | — | `cancelled` |

Проверки могут завершиться в любом порядке. `null` означает, что результат
ещё не внесён. `false` означает, что проверка проведена с отрицательным результатом.
Регистратор записывает `details_ok`, врач записывает `slot_available`. После
обеих проверок система вызывает `resolve_review`. Если данные нужно уточнить,
пациент может исправить их при повторном `submit`.

На BPMN таймер запускается после запроса подтверждения. В учебном API роль
`system` вызывает `expire` вручную, также как `resolve_review`. Проверки времени
и автоматического запуска действий нет.

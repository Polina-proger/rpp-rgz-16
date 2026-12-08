from sqlalchemy import text

from app.db import Base, engine


def main():
    # Импорт моделей регистрирует таблицы и последовательность в Base.metadata.
    from app.models import Appointment

    with engine.begin() as connection:
        Base.metadata.create_all(connection)
        connection.execute(text("""
            CREATE OR REPLACE FUNCTION prevent_history_change() RETURNS trigger
            LANGUAGE plpgsql AS $$
            BEGIN
                RAISE EXCEPTION 'appointment_history is append-only';
            END;
            $$;
        """))
        connection.execute(text("""
            CREATE OR REPLACE TRIGGER appointment_history_append_only
            BEFORE UPDATE OR DELETE OR TRUNCATE ON appointment_history
            FOR EACH STATEMENT EXECUTE FUNCTION prevent_history_change();
        """))
    print(f"Схема готова: {Appointment.__tablename__}, appointment_history.")


if __name__ == "__main__":
    main()

import os

from sqlalchemy import URL, create_engine
from sqlalchemy.orm import DeclarativeBase, Session


class Base(DeclarativeBase):
    pass


engine = create_engine(
    URL.create(
        "postgresql+psycopg",
        username=os.getenv("POSTGRES_USER", "appointments"),
        password=os.getenv("POSTGRES_PASSWORD"),
        host=os.getenv("POSTGRES_HOST", "127.0.0.1"),
        port=int(os.getenv("POSTGRES_PORT", "5432")),
        database=os.getenv("POSTGRES_DB", "appointments"),
    ),
    connect_args={"connect_timeout": 3},
    pool_pre_ping=True,
)


def get_db():
    with Session(engine, expire_on_commit=False) as session:
        yield session

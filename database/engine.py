import os
import shutil
from pathlib import Path
from typing import Optional

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from config import settings
from database.models import Base, CourseContent
from texts.course_texts import COURSE_TASKS


def get_project_root() -> Path:
    return Path(__file__).resolve().parent.parent


def get_data_root() -> Path:
    """Возвращает каталог постоянного хранения данных (поддержка Docker/BotHost DATA_DIR и локального запуска)."""
    proj_root = get_project_root()
    env_data_dir = os.getenv("DATA_DIR") or settings.DATA_DIR
    if env_data_dir:
        target = Path(env_data_dir)
        target.mkdir(parents=True, exist_ok=True)
        return target
    if proj_root.as_posix() == "/app" and Path("/app/data").exists():
        return Path("/app/data")
    local_data = proj_root / "data"
    local_data.mkdir(parents=True, exist_ok=True)
    return local_data


def resolve_database_url(raw_url: Optional[str] = None) -> str:
    db_url = raw_url or settings.DATABASE_URL
    if db_url.startswith("sqlite+aiosqlite:///./"):
        rel_part = db_url[len("sqlite+aiosqlite:///./"):]
        proj_root = get_project_root()
        legacy_db_path = (proj_root / rel_part).resolve()

        env_data_dir = os.getenv("DATA_DIR") or settings.DATA_DIR
        container_data_dir = Path(env_data_dir) if env_data_dir else Path("/app/data")
        if env_data_dir or (proj_root.as_posix() == "/app" and container_data_dir.exists()):
            container_data_dir.mkdir(parents=True, exist_ok=True)
            target_db_path = (container_data_dir / Path(rel_part).name).resolve()
            if legacy_db_path.exists() and not target_db_path.exists() and legacy_db_path != target_db_path:
                shutil.copy2(legacy_db_path, target_db_path)
            return f"sqlite+aiosqlite:///{target_db_path.as_posix()}"
        return f"sqlite+aiosqlite:///{legacy_db_path.as_posix()}"
    return db_url


engine: AsyncEngine = create_async_engine(
    resolve_database_url(),
    echo=False,
    future=True,
    connect_args={"timeout": 30.0},
)

async_session: async_sessionmaker[AsyncSession] = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


def configure_database(db_url: str) -> None:
    """Перенастраивает движок БД (используется в автотестах)."""
    global engine, async_session
    engine = create_async_engine(
        db_url,
        echo=False,
        future=True,
        connect_args={"timeout": 30.0},
    )
    async_session = async_sessionmaker(
        engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )


async def _ensure_columns(conn) -> None:
    """Безопасная неразрушающая миграция недостающих колонок в существующих таблицах."""
    res = await conn.execute(text("PRAGMA table_info(users)"))
    existing_cols = {row[1] for row in res.fetchall()}

    expected_user_cols = [
        ("username", "VARCHAR(64)"),
        ("full_name", "VARCHAR(255)"),
        ("current_task", "INTEGER NOT NULL DEFAULT 1"),
        ("status", "VARCHAR(32) NOT NULL DEFAULT 'active'"),
        ("pending_advance", "BOOLEAN NOT NULL DEFAULT 0"),
        ("difficulties_submitted", "BOOLEAN NOT NULL DEFAULT 0"),
        ("consent_given", "BOOLEAN NOT NULL DEFAULT 0"),
        ("consent_given_at", "DATETIME"),
        ("consent_hash", "VARCHAR(64)"),
        ("consent_pdf_path", "VARCHAR(512)"),
        ("created_at", "DATETIME"),
        ("updated_at", "DATETIME"),
    ]
    for col_name, col_def in expected_user_cols:
        if col_name not in existing_cols:
            await conn.execute(text(f"ALTER TABLE users ADD COLUMN {col_name} {col_def};"))


async def _sync_course_content() -> None:
    """Заполняет и обновляет тексты заданий 1–3 в таблице course_content."""
    async with async_session() as session:
        for item in COURSE_TASKS:
            existing = await session.get(CourseContent, item["task"])
            if existing is None:
                session.add(
                    CourseContent(
                        task=item["task"],
                        text=item["text"],
                        motivation_text=item["motivation_text"],
                    )
                )
            else:
                existing.text = item["text"]
                existing.motivation_text = item["motivation_text"]
        await session.commit()


async def init_db() -> None:
    """Создаёт таблицы при отсутствии, накатывает недостающие колонки и синхронизирует задания."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await _ensure_columns(conn)
    await _sync_course_content()

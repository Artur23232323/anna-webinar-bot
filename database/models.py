from datetime import datetime
from typing import Optional

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class User(Base):
    """Модель пользователя курса (обратно совместима с существующей таблицей users)."""

    __tablename__ = "users"

    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    username: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    full_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)

    current_task: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    # Статусы: 'active', 'awaiting_difficulties', 'ready_to_finish', 'finished'
    status: Mapped[str] = mapped_column(String(32), default="active", nullable=False)
    pending_advance: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    difficulties_submitted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # Согласие 152-ФЗ и ПЭП (63-ФЗ)
    consent_given: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    consent_given_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    consent_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    consent_pdf_path: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)

    created_at: Mapped[Optional[datetime]] = mapped_column(DateTime, server_default=func.now(), nullable=True)
    updated_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), nullable=True
    )


class CourseContent(Base):
    """Контент заданий курса."""

    __tablename__ = "course_content"

    task: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    voice_file_id: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    video_file_id: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    photo_file_id: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    motivation_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    final_link: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)


class Submission(Base):
    """История отправленных ДЗ, дополнений и ответов о трудностях в продажах."""

    __tablename__ = "submissions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("users.user_id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    # 'homework', 'homework_addition', 'difficulties', 'difficulties_addition'
    submission_type: Mapped[str] = mapped_column(String(32), nullable=False)
    task_number: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    content_text: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)


class FSMStateRecord(Base):
    """Персистентное хранилище состояний FSM в SQLite."""

    __tablename__ = "fsm_states"

    key: Mapped[str] = mapped_column(String(255), primary_key=True)
    state: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    data_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), nullable=False
    )

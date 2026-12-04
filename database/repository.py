from datetime import datetime
from typing import Optional, Tuple

from sqlalchemy import func, select

import database.engine as db_engine
from database.models import CourseContent, Submission, User


async def ensure_user(
    user_id: int,
    username: Optional[str] = None,
    full_name: Optional[str] = None,
) -> User:
    """Создаёт пользователя при первом обращении или актуализирует профиль."""
    async with db_engine.async_session() as session:
        user = await session.get(User, user_id)
        if user is None:
            user = User(
                user_id=user_id,
                username=username,
                full_name=full_name,
                current_task=1,
                status="active",
                pending_advance=False,
                difficulties_submitted=False,
                consent_given=False,
            )
            session.add(user)
        else:
            if username is not None:
                user.username = username
            if full_name is not None:
                user.full_name = full_name
        await session.commit()
        await session.refresh(user)
        return user


async def get_user(user_id: int) -> Optional[User]:
    async with db_engine.async_session() as session:
        return await session.get(User, user_id)


async def mark_consent_signed(
    user_id: int,
    full_name: str,
    username: Optional[str],
    signed_at: datetime,
    consent_hash: str,
    pdf_path: Optional[str],
) -> User:
    async with db_engine.async_session() as session:
        user = await session.get(User, user_id)
        if user is None:
            user = User(user_id=user_id, current_task=1, status="active")
            session.add(user)
        user.full_name = full_name
        if username is not None:
            user.username = username
        user.consent_given = True
        user.consent_given_at = signed_at
        user.consent_hash = consent_hash
        user.consent_pdf_path = pdf_path
        await session.commit()
        await session.refresh(user)
        return user


async def get_user_progress(user_id: int) -> Optional[Tuple[int, str, bool, bool]]:
    async with db_engine.async_session() as session:
        user = await session.get(User, user_id)
        if not user:
            return None
        return (
            user.current_task,
            user.status,
            bool(user.pending_advance),
            bool(user.difficulties_submitted),
        )


async def set_pending_advance(user_id: int, value: bool) -> None:
    async with db_engine.async_session() as session:
        user = await session.get(User, user_id)
        if user:
            user.pending_advance = value
            await session.commit()


async def advance_user_task(user_id: int, next_task: int) -> None:
    async with db_engine.async_session() as session:
        user = await session.get(User, user_id)
        if user:
            user.current_task = next_task
            user.status = "active"
            user.pending_advance = False
            await session.commit()


async def mark_awaiting_difficulties(user_id: int) -> None:
    async with db_engine.async_session() as session:
        user = await session.get(User, user_id)
        if user:
            user.status = "awaiting_difficulties"
            user.pending_advance = False
            await session.commit()


async def mark_difficulties_submitted(user_id: int) -> None:
    async with db_engine.async_session() as session:
        user = await session.get(User, user_id)
        if user:
            user.difficulties_submitted = True
            user.status = "ready_to_finish"
            user.pending_advance = False
            await session.commit()


async def mark_course_finished(user_id: int, total_tasks: int) -> None:
    async with db_engine.async_session() as session:
        user = await session.get(User, user_id)
        if user:
            user.current_task = total_tasks
            user.status = "finished"
            user.pending_advance = False
            user.difficulties_submitted = True
            await session.commit()


async def reset_user_progress(user_id: int) -> None:
    """Сбрасывает прогресс курса (не затрагивая уже подписанное согласие 152-ФЗ)."""
    async with db_engine.async_session() as session:
        user = await session.get(User, user_id)
        if user:
            user.current_task = 1
            user.status = "active"
            user.pending_advance = False
            user.difficulties_submitted = False
            await session.commit()


async def save_submission(
    user_id: int,
    submission_type: str,
    content_text: str,
    task_number: Optional[int] = None,
) -> Submission:
    async with db_engine.async_session() as session:
        rec = Submission(
            user_id=user_id,
            submission_type=submission_type,
            task_number=task_number,
            content_text=content_text,
        )
        session.add(rec)
        await session.commit()
        await session.refresh(rec)
        return rec


async def get_task_content(task: int) -> Optional[CourseContent]:
    async with db_engine.async_session() as session:
        return await session.get(CourseContent, task)


async def get_total_tasks() -> int:
    async with db_engine.async_session() as session:
        res = await session.execute(select(func.count()).select_from(CourseContent))
        return int(res.scalar_one() or 0)

import html
import logging
from typing import Optional

from aiogram import Bot, F, Router
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from config import settings
from database.repository import (
    advance_user_task,
    ensure_user,
    get_task_content,
    get_total_tasks,
    get_user,
    get_user_progress,
    mark_awaiting_difficulties,
    mark_course_finished,
    mark_difficulties_submitted,
    reset_user_progress,
    save_submission,
    set_pending_advance,
)
from handlers.consent import send_consent_prompt, send_welcome_sequence
from handlers.states import CourseStates
from texts.course_texts import (
    AFTER_HOMEWORK_INFO_TEXT,
    DIFFICULTIES_PROMPT_TEXT,
    READY_TO_FINISH_TEXT,
    build_contact_text,
    build_final_course_text,
)

logger = logging.getLogger(__name__)
router = Router(name="course")


def format_user_label(user_id: int, username: Optional[str], full_name: Optional[str]) -> str:
    safe_name = html.escape(full_name or "Пользователь")
    if username:
        return f"@{html.escape(username)} ({safe_name}, ID: <code>{user_id}</code>)"
    return f'<a href="tg://user?id={user_id}">{safe_name}</a> (ID: <code>{user_id}</code>)'


def main_menu_keyboard(
    task: int,
    total_tasks: int,
    status: str,
    pending_advance: bool = False,
    consent_given: bool = True,
) -> InlineKeyboardMarkup:
    if status == "finished":
        primary_btn = InlineKeyboardButton(text="🎉 Пройти заново", callback_data="start_course")
    elif status == "ready_to_finish":
        primary_btn = InlineKeyboardButton(text="🎉 Завершить курс", callback_data="finish_course")
    elif status == "awaiting_difficulties":
        primary_btn = InlineKeyboardButton(text="🧩 Поделиться сложностями", callback_data="open_difficulties")
    elif pending_advance:
        if task < total_tasks:
            primary_btn = InlineKeyboardButton(text="➡️ Следующее задание", callback_data="next_task")
        else:
            primary_btn = InlineKeyboardButton(text="🧩 Поделиться сложностями", callback_data="open_difficulties")
    elif task == 1:
        primary_btn = InlineKeyboardButton(text="🚀 Начать курс", callback_data="start_course")
    elif task >= total_tasks:
        primary_btn = InlineKeyboardButton(text="🔥 Последнее задание", callback_data="start_course")
    else:
        primary_btn = InlineKeyboardButton(text="📚 Продолжить курс", callback_data="start_course")

    buttons = [
        [primary_btn],
        [InlineKeyboardButton(text="📊 Мой прогресс", callback_data="show_progress")],
    ]
    if consent_given:
        buttons.append([InlineKeyboardButton(text="📄 Моё согласие 152-ФЗ (PDF)", callback_data="my_consent_pdf")])
    buttons.extend(
        [
            [InlineKeyboardButton(text="🔄 Сбросить прогресс", callback_data="reset_course")],
            [InlineKeyboardButton(text="📩 Связаться", callback_data="contact")],
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def task_menu_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="📤 Сдать домашнее задание", callback_data="submit_homework")],
            [InlineKeyboardButton(text="📋 Главное меню", callback_data="main_menu")],
        ]
    )


def after_homework_keyboard(task: int, total_tasks: int) -> InlineKeyboardMarkup:
    buttons = []
    if task < total_tasks:
        buttons.append([InlineKeyboardButton(text="➡️ Следующее задание", callback_data="next_task")])
    else:
        buttons.append([InlineKeyboardButton(text="🧩 Поделиться сложностями", callback_data="open_difficulties")])
    buttons.append([InlineKeyboardButton(text="🔄 Дополнить ДЗ", callback_data="add_homework")])
    buttons.append([InlineKeyboardButton(text="📋 Главное меню", callback_data="main_menu")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def ready_to_finish_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🎉 Завершить курс", callback_data="finish_course")],
            [InlineKeyboardButton(text="🔄 Дополнить ответ", callback_data="add_difficulties")],
            [InlineKeyboardButton(text="📋 Главное меню", callback_data="main_menu")],
        ]
    )


def back_to_menu_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="📋 Главное меню", callback_data="main_menu")]]
    )


def confirm_reset_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="✅ Да, сбросить", callback_data="confirm_reset")],
            [InlineKeyboardButton(text="❌ Отмена", callback_data="main_menu")],
        ]
    )


async def notify_admin(
    bot: Bot,
    user_id: int,
    username: Optional[str],
    full_name: Optional[str],
    task: int,
    total_tasks: int,
    action: str,
) -> None:
    if not settings.ADMIN_ID:
        return
    who = format_user_label(user_id, username, full_name)
    try:
        if action == "task_completed":
            text = f"📊 Клиент {who} завершил задание {task} из {total_tasks}."
        elif action == "course_finished":
            text = f"🎉 Клиент {who} завершил все задания и поделился сложностями!"
        else:
            text = f"ℹ️ Клиент {who}: {html.escape(action)}."
        await bot.send_message(chat_id=settings.ADMIN_ID, text=text, parse_mode="HTML")
    except Exception as exc:
        logger.error(f"Не удалось отправить уведомление админу: {exc}")


async def _ensure_consent_or_prompt(callback: CallbackQuery) -> bool:
    user = await get_user(callback.from_user.id)
    if user and user.consent_given:
        return True
    await callback.answer("Сначала подпиши согласие 152-ФЗ", show_alert=True)
    if callback.message:
        await send_consent_prompt(callback.message, callback.from_user.first_name or "друг")
    return False


async def send_task(message: Message, task: int) -> None:
    content = await get_task_content(task)
    if not content:
        await message.answer("❌ Контент не найден. Пожалуйста, обратись к администратору.")
        return

    full_text = content.text
    marker_html = "<b>Зачем это делать:</b>"
    marker_plain = "Зачем это делать:"

    if marker_html in full_text:
        head, tail = full_text.split(marker_html, 1)
        await message.answer(head.strip(), parse_mode="HTML")
        await message.answer(f"{marker_html}\n{tail.strip()}", parse_mode="HTML")
    elif marker_plain in full_text:
        head, tail = full_text.split(marker_plain, 1)
        await message.answer(head.strip(), parse_mode="HTML")
        await message.answer(f"{marker_plain}\n{tail.strip()}", parse_mode="HTML")
    else:
        await message.answer(full_text, parse_mode="HTML")

    await message.answer(
        "📤 Теперь сдай домашнее задание, нажав кнопку ниже.",
        reply_markup=task_menu_keyboard(),
    )


async def _prompt_difficulties(message: Message, state: FSMContext, user_id: int) -> None:
    await mark_awaiting_difficulties(user_id)
    sent = await message.answer(
        DIFFICULTIES_PROMPT_TEXT,
        reply_markup=back_to_menu_keyboard(),
        parse_mode="HTML",
    )
    await state.set_state(CourseStates.waiting_difficulties)
    await state.update_data(difficulties_msg_id=sent.message_id)


@router.message(Command("start"))
async def cmd_start(message: Message, state: FSMContext) -> None:
    await state.clear()
    tg_user = message.from_user
    user = await ensure_user(
        user_id=tg_user.id,
        username=tg_user.username,
        full_name=tg_user.full_name,
    )
    if not user.consent_given:
        await send_consent_prompt(message, tg_user.first_name or "друг")
        return
    await send_welcome_sequence(message, tg_user.id)


@router.message(Command("menu"))
async def cmd_menu(message: Message, state: FSMContext) -> None:
    await state.clear()
    tg_user = message.from_user
    user = await ensure_user(
        user_id=tg_user.id,
        username=tg_user.username,
        full_name=tg_user.full_name,
    )
    if not user.consent_given:
        await send_consent_prompt(message, tg_user.first_name or "друг")
        return

    total_tasks = await get_total_tasks()
    await message.answer(
        "🧠 Главное меню",
        reply_markup=main_menu_keyboard(
            user.current_task,
            total_tasks,
            user.status,
            bool(user.pending_advance),
            True,
        ),
    )


@router.callback_query(F.data == "start_course")
async def cb_start_course(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _ensure_consent_or_prompt(callback):
        return
    await callback.answer()
    await state.clear()

    user_id = callback.from_user.id
    progress = await get_user_progress(user_id)
    if not progress:
        await callback.message.edit_text("❌ Ошибка: пользователь не найден. Напиши /start")
        return

    current_task, status, pending_advance, _ = progress
    total_tasks = await get_total_tasks()

    if status == "finished":
        await callback.message.edit_text(
            "🎉 Ты уже выполнил весь курс! Хочешь пройти заново? Нажми «Сбросить прогресс» в главном меню.",
            reply_markup=main_menu_keyboard(current_task, total_tasks, status, pending_advance, True),
        )
        return

    if status == "ready_to_finish":
        await callback.message.edit_text(READY_TO_FINISH_TEXT, reply_markup=ready_to_finish_keyboard())
        return

    if status == "awaiting_difficulties":
        try:
            await callback.message.delete()
        except Exception:
            pass
        await _prompt_difficulties(callback.message, state, user_id)
        return

    if pending_advance:
        await callback.message.edit_text(
            "📋 Задание уже сдано! Переходи к следующему шагу или дополни текущий ответ.",
            reply_markup=after_homework_keyboard(current_task, total_tasks),
        )
        return

    try:
        await callback.message.delete()
    except Exception:
        pass
    await send_task(callback.message, current_task)


@router.callback_query(F.data == "next_task")
async def cb_next_task(callback: CallbackQuery, state: FSMContext, bot: Bot) -> None:
    if not await _ensure_consent_or_prompt(callback):
        return
    await callback.answer()
    await state.clear()

    user_id = callback.from_user.id
    progress = await get_user_progress(user_id)
    if not progress:
        await callback.message.edit_text("❌ Пользователь не найден. Напиши /start")
        return

    current_task, status, _, difficulties_submitted = progress
    total = await get_total_tasks()

    if status == "finished":
        await callback.message.edit_text(
            "🎉 Ты уже всё прошёл! Нажми «Сбросить прогресс» в главном меню.",
            reply_markup=main_menu_keyboard(total, total, status, False, True),
        )
        return

    await notify_admin(
        bot=bot,
        user_id=user_id,
        username=callback.from_user.username,
        full_name=callback.from_user.full_name,
        task=current_task,
        total_tasks=total,
        action="task_completed",
    )

    next_num = current_task + 1
    if next_num > total:
        try:
            await callback.message.delete()
        except Exception:
            pass
        if not difficulties_submitted:
            await _prompt_difficulties(callback.message, state, user_id)
        else:
            await callback.message.answer(READY_TO_FINISH_TEXT, reply_markup=ready_to_finish_keyboard())
        return

    await advance_user_task(user_id, next_num)
    try:
        await callback.message.delete()
    except Exception:
        pass
    await send_task(callback.message, next_num)


@router.callback_query(F.data == "open_difficulties")
async def cb_open_difficulties(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _ensure_consent_or_prompt(callback):
        return
    await callback.answer()
    await state.clear()

    user_id = callback.from_user.id
    progress = await get_user_progress(user_id)
    if progress and progress[1] == "finished":
        total = await get_total_tasks()
        await callback.message.edit_text(
            "🎉 Ты уже завершил курс!",
            reply_markup=main_menu_keyboard(total, total, "finished", False, True),
        )
        return

    try:
        await callback.message.delete()
    except Exception:
        pass
    await _prompt_difficulties(callback.message, state, user_id)


@router.callback_query(F.data == "finish_course")
async def cb_finish_course(callback: CallbackQuery, state: FSMContext, bot: Bot) -> None:
    if not await _ensure_consent_or_prompt(callback):
        return
    await callback.answer()
    await state.clear()

    user_id = callback.from_user.id
    total = await get_total_tasks()
    await mark_course_finished(user_id, total)

    await notify_admin(
        bot=bot,
        user_id=user_id,
        username=callback.from_user.username,
        full_name=callback.from_user.full_name,
        task=total,
        total_tasks=total,
        action="course_finished",
    )

    final_text = build_final_course_text(settings.admin_mention)
    try:
        await callback.message.edit_text(final_text)
    except Exception:
        await callback.message.answer(final_text)

    await callback.message.answer(
        "📋 Главное меню",
        reply_markup=main_menu_keyboard(total, total, "finished", False, True),
    )


@router.callback_query(F.data == "show_progress")
async def cb_show_progress(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _ensure_consent_or_prompt(callback):
        return
    await callback.answer()
    await state.clear()

    user_id = callback.from_user.id
    progress = await get_user_progress(user_id)
    if not progress:
        await callback.message.edit_text("❌ Ты ещё не начал курс. Напиши /start")
        return

    current_task, status, pending_advance, _ = progress
    total = await get_total_tasks()

    if status == "finished":
        text = f"🎉 Ты выполнил все задания ({total}) и поделился сложностями!"
    elif status == "ready_to_finish":
        text = f"✅ Все задания ({total} из {total}) и шаг со сложностями выполнены. Осталось нажать «Завершить курс»."
    elif status == "awaiting_difficulties":
        text = f"🧩 Задания {total} из {total} выполнены. Остался финальный шаг — рассказать о сложностях в продажах."
    else:
        text = f"📊 Твой прогресс: задание {current_task} из {total}"

    await callback.message.edit_text(
        text,
        reply_markup=main_menu_keyboard(current_task, total, status, pending_advance, True),
    )


@router.callback_query(F.data == "reset_course")
async def cb_reset_course_confirm(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _ensure_consent_or_prompt(callback):
        return
    await callback.answer()
    await state.clear()
    await callback.message.edit_text(
        "⚠️ Ты уверен, что хочешь сбросить прогресс курса? Текущий прогресс вернётся к заданию 1.",
        reply_markup=confirm_reset_keyboard(),
    )


@router.callback_query(F.data == "confirm_reset")
async def cb_confirm_reset(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _ensure_consent_or_prompt(callback):
        return
    await callback.answer()
    await state.clear()

    user_id = callback.from_user.id
    await reset_user_progress(user_id)
    total = await get_total_tasks()
    await callback.message.edit_text(
        "🔄 Прогресс сброшен. Теперь можно пройти курс заново.",
        reply_markup=main_menu_keyboard(1, total, "active", False, True),
    )


@router.callback_query(F.data == "main_menu")
async def cb_main_menu(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _ensure_consent_or_prompt(callback):
        return
    await callback.answer()
    await state.clear()

    user_id = callback.from_user.id
    progress = await get_user_progress(user_id)
    current_task, status, pending_advance, _ = progress if progress else (1, "active", False, False)
    total_tasks = await get_total_tasks()

    await callback.message.edit_text(
        "🧠 Главное меню",
        reply_markup=main_menu_keyboard(current_task, total_tasks, status, pending_advance, True),
    )


@router.callback_query(F.data == "contact")
async def cb_contact(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _ensure_consent_or_prompt(callback):
        return
    await callback.answer()
    await state.clear()

    progress = await get_user_progress(callback.from_user.id)
    current_task, status, pending_advance, _ = progress if progress else (1, "active", False, False)
    total_tasks = await get_total_tasks()

    await callback.message.edit_text(
        build_contact_text(settings.admin_mention),
        parse_mode="HTML",
        reply_markup=main_menu_keyboard(current_task, total_tasks, status, pending_advance, True),
    )


# =========================================================
# СДАЧА ДЗ, ДОПОЛНЕНИЙ И СЛОЖНОСТЕЙ В ПРОДАЖАХ (ТОЛЬКО ТЕКСТ)
# =========================================================
@router.callback_query(F.data == "submit_homework")
async def cb_submit_homework(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _ensure_consent_or_prompt(callback):
        return
    await callback.answer()
    progress = await get_user_progress(callback.from_user.id)
    current_task = progress[0] if progress else 1

    await state.set_state(CourseStates.waiting_homework)
    await state.update_data(homework_msg_id=callback.message.message_id, task_number=current_task)
    await callback.message.edit_text(
        f"📤 Отправь домашнее задание №{current_task}.\n\n"
        "Пожалуйста, отправь только текст. Фото, файлы, голосовые и видео не принимаются.",
        reply_markup=back_to_menu_keyboard(),
    )


@router.callback_query(F.data == "add_homework")
async def cb_add_homework(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _ensure_consent_or_prompt(callback):
        return
    await callback.answer()
    progress = await get_user_progress(callback.from_user.id)
    current_task = progress[0] if progress else 1

    await state.set_state(CourseStates.adding_homework)
    await state.update_data(homework_msg_id=callback.message.message_id, task_number=current_task)
    await callback.message.edit_text(
        f"📤 Отправь дополнение к домашнему заданию №{current_task}.\n\n"
        "Пожалуйста, отправь только текст. Фото, файлы, голосовые и видео не принимаются.",
        reply_markup=back_to_menu_keyboard(),
    )


@router.callback_query(F.data == "add_difficulties")
async def cb_add_difficulties(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _ensure_consent_or_prompt(callback):
        return
    await callback.answer()

    await state.set_state(CourseStates.adding_difficulties)
    await state.update_data(difficulties_msg_id=callback.message.message_id)
    await callback.message.edit_text(
        "📤 Отправь дополнение про свои трудности и сложности в продажах.\n\n"
        "Пожалуйста, отправь только текст. Фото, файлы, голосовые и видео не принимаются.",
        reply_markup=back_to_menu_keyboard(),
    )


@router.message(StateFilter(CourseStates.waiting_homework, CourseStates.adding_homework))
async def receive_homework(message: Message, state: FSMContext, bot: Bot) -> None:
    if not message.text:
        await message.answer(
            "❌ Пожалуйста, отправь только текст. Фото, файлы, голосовые и видео не принимаются."
        )
        return

    tg_user = message.from_user
    user_id = tg_user.id
    username = tg_user.username
    full_name = tg_user.full_name
    current_state = await state.get_state()
    data = await state.get_data()
    homework_msg_id = data.get("homework_msg_id")

    progress = await get_user_progress(user_id)
    if not progress:
        await state.clear()
        await message.answer("❌ Ошибка: пользователь не найден. Напиши /start")
        return

    current_task, _, _, _ = progress
    task_num = int(data.get("task_number") or current_task)
    total_tasks = await get_total_tasks()
    who = format_user_label(user_id, username, full_name)
    safe_body = html.escape(message.text)

    if current_state == CourseStates.adding_homework:
        await save_submission(user_id, "homework_addition", message.text, task_number=task_num)
        try:
            await bot.send_message(
                chat_id=settings.ADMIN_ID,
                text=f"📩 <b>Дополнение к ДЗ №{task_num}</b> от {who}:\n\n{safe_body}",
                parse_mode="HTML",
            )
            await message.answer("✅ Дополнение отправлено Анне!")
        except Exception as exc:
            logger.error(f"Ошибка при отправке дополнения админу: {exc}")
            await message.answer("❌ Не удалось отправить дополнение. Попробуй позже.")

        if homework_msg_id:
            try:
                await bot.edit_message_text(
                    chat_id=user_id,
                    message_id=homework_msg_id,
                    text=f"✅ Дополнение к ДЗ №{task_num} отправлено!",
                )
            except Exception:
                pass

        await state.clear()
        await message.answer(
            "📋 Ты можешь продолжить или отправить ещё дополнения.",
            reply_markup=after_homework_keyboard(current_task, total_tasks),
        )
        return

    # Основное ДЗ
    await save_submission(user_id, "homework", message.text, task_number=task_num)
    try:
        await bot.send_message(
            chat_id=settings.ADMIN_ID,
            text=f"📩 <b>Домашнее задание №{task_num}</b> от {who}:\n\n{safe_body}",
            parse_mode="HTML",
        )
        await message.answer("✅ Домашнее задание отправлено Анне!")
    except Exception as exc:
        logger.error(f"Ошибка при отправке ДЗ админу: {exc}")
        await message.answer("❌ Не удалось отправить задание. Попробуй позже.")

    if homework_msg_id:
        try:
            await bot.edit_message_text(
                chat_id=user_id,
                message_id=homework_msg_id,
                text=f"✅ Домашнее задание №{task_num} сдано!",
            )
        except Exception:
            pass

    await state.clear()

    if current_task >= total_tasks:
        # 3-е задание выполнено → уведомляем админа и переходим к вопросу о сложностях
        await notify_admin(
            bot=bot,
            user_id=user_id,
            username=username,
            full_name=full_name,
            task=current_task,
            total_tasks=total_tasks,
            action="task_completed",
        )
        await _prompt_difficulties(message, state, user_id)
        return

    await set_pending_advance(user_id, True)
    await message.answer(AFTER_HOMEWORK_INFO_TEXT)

    content = await get_task_content(current_task)
    if content and content.motivation_text:
        await message.answer(f"💬 {content.motivation_text}")

    await message.answer(
        "📋 Теперь можешь перейти к следующему заданию или дополнить текущее.",
        reply_markup=after_homework_keyboard(current_task, total_tasks),
    )


@router.message(StateFilter(CourseStates.waiting_difficulties, CourseStates.adding_difficulties))
async def receive_difficulties(message: Message, state: FSMContext, bot: Bot) -> None:
    if not message.text:
        await message.answer(
            "❌ Пожалуйста, отправь только текст. Фото, файлы, голосовые и видео не принимаются."
        )
        return

    tg_user = message.from_user
    user_id = tg_user.id
    current_state = await state.get_state()
    data = await state.get_data()
    difficulties_msg_id = data.get("difficulties_msg_id")

    who = format_user_label(user_id, tg_user.username, tg_user.full_name)
    safe_body = html.escape(message.text)
    is_addition = current_state == CourseStates.adding_difficulties

    sub_type = "difficulties_addition" if is_addition else "difficulties"
    await save_submission(user_id, sub_type, message.text, task_number=None)

    header = "🧩 <b>Дополнение про трудности в продажах</b>" if is_addition else "🧩 <b>Трудности и сложности в продажах</b>"
    try:
        await bot.send_message(
            chat_id=settings.ADMIN_ID,
            text=f"{header} от {who}:\n\n{safe_body}",
            parse_mode="HTML",
        )
        await message.answer("✅ Ответ отправлен Анне!")
    except Exception as exc:
        logger.error(f"Ошибка при отправке трудностей админу: {exc}")
        await message.answer("❌ Не удалось отправить ответ. Попробуй позже.")

    if difficulties_msg_id:
        try:
            await bot.edit_message_text(
                chat_id=user_id,
                message_id=difficulties_msg_id,
                text="✅ Ответ о трудностях в продажах отправлен!",
            )
        except Exception:
            pass

    await state.clear()
    await mark_difficulties_submitted(user_id)
    await message.answer(READY_TO_FINISH_TEXT, reply_markup=ready_to_finish_keyboard())

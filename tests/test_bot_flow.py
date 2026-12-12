import asyncio
import re
import sqlite3
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiogram.fsm.storage.base import StorageKey

import database.engine as db_engine
from config import settings
from database.repository import get_user, get_user_progress
from handlers.consent import cb_accept_consent
from handlers.course import (
    cb_confirm_reset,
    cb_contact,
    cb_finish_course,
    cb_main_menu,
    cb_next_task,
    cb_show_progress,
    cb_start_course,
    cb_submit_homework,
    cmd_start,
    fallback_message_handler,
    receive_difficulties,
    receive_homework,
)
from handlers.states import CourseStates
from services.fsm_storage import SQLiteFSMStorage
from texts import course_texts


@pytest.fixture
def isolated_bot_db(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("DATA_DIR", str(data_dir))
    monkeypatch.setattr(settings, "DATA_DIR", str(data_dir))
    monkeypatch.setattr(settings, "ADMIN_ID", 999000)

    db_file = data_dir / "test_flow.db"
    db_engine.configure_database(f"sqlite+aiosqlite:///{db_file.as_posix()}")
    asyncio.run(db_engine.init_db())
    return db_file


def test_texts_have_no_vy_or_call_mentions():
    all_texts = [
        course_texts.BOT_DESCRIPTION,
        course_texts.WELCOME_MSG_1,
        course_texts.WELCOME_MSG_2,
        course_texts.WELCOME_MSG_3,
        course_texts.AFTER_HOMEWORK_INFO_TEXT,
        course_texts.DIFFICULTIES_PROMPT_TEXT,
        course_texts.READY_TO_FINISH_TEXT,
        course_texts.FINAL_COURSE_TEXT,
        *[t["text"] for t in course_texts.COURSE_TASKS],
    ]
    combined = "\n".join(all_texts)

    # Никаких упоминаний созвона / живых участников
    assert not re.search(r"созвон|фасилитац|живыми людьми|и участников", combined, re.IGNORECASE)

    # Никакого выканья и глаголов множественного числа в обращениях к клиенту
    forbidden_vy = re.findall(
        r"\b(вы|вам|вас|ваш|ваша|ваши|ваше|вашу|вашему|пропишите|ответьте|продадите)\b",
        combined,
        re.IGNORECASE,
    )
    assert forbidden_vy == [], f"Найдено нежелательное обращение на 'вы': {forbidden_vy}"

    # Проверка ключевых требований Ани
    assert "Всего 3 задания" in course_texts.BOT_DESCRIPTION
    assert "72 часов" in course_texts.WELCOME_MSG_2
    assert "72 часов" in course_texts.FINAL_COURSE_TEXT
    assert "@proany" in course_texts.FINAL_COURSE_TEXT
    assert course_texts.COURSE_TASKS[2]["motivation_text"] is None

    # Проверка новых текстов и жирных выделений в заданиях 1-3
    expected_bold = [
        "<b>Задание 1. Твоя самопрезентация</b>",
        "<b>Кто ты?</b>",
        "<b>С каким запросом к тебе приходят?</b>",
        "<b>Почему выбирают тебя?</b>",
        "<b>Твои сильные стороны?</b>",
        "<b>Задание 2. Описание твоего продукта</b>",
        "<b>Что конкретно ты делаешь?</b>",
        "<b>Для кого это?</b>",
        "<b>Какой результат получает клиент?</b>",
        "<b>Чем ты отличаешься от конкурентов?</b>",
        "<b>Задание 3. Продажа разным типам клиентов</b>",
        "<b>Клиент с проблемой</b>",
        "<b>Клиент-амбициозник</b>",
        "<b>Клиент-логик</b>",
        "<b>Клиент-эмоционал</b>",
    ]
    tasks_combined = "\n".join(t["text"] for t in course_texts.COURSE_TASKS)
    for snippet in expected_bold:
        assert snippet in tasks_combined, f"Не найден ожидаемый жирный фрагмент: {snippet}"


def test_legacy_db_migration_preserves_users(tmp_path, monkeypatch):
    data_dir = tmp_path / "legacy_data"
    data_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("DATA_DIR", str(data_dir))
    monkeypatch.setattr(settings, "DATA_DIR", str(data_dir))

    db_file = data_dir / "legacy.db"
    conn = sqlite3.connect(db_file)
    conn.execute(
        "CREATE TABLE users (user_id INTEGER PRIMARY KEY, username TEXT, current_task INTEGER DEFAULT 1, status TEXT DEFAULT 'active')"
    )
    conn.execute(
        "CREATE TABLE course_content (task INTEGER PRIMARY KEY, text TEXT, voice_file_id TEXT, video_file_id TEXT, photo_file_id TEXT, motivation_text TEXT, final_link TEXT)"
    )
    conn.execute("INSERT INTO users (user_id, username, current_task, status) VALUES (111, 'old_user', 2, 'active')")
    conn.execute("INSERT INTO course_content (task, text) VALUES (1, 'old text')")
    conn.commit()
    conn.close()

    db_engine.configure_database(f"sqlite+aiosqlite:///{db_file.as_posix()}")

    async def _run():
        await db_engine.init_db()
        u = await get_user(111)
        assert u is not None
        assert u.username == "old_user"
        assert u.current_task == 2
        assert u.consent_given is False

    asyncio.run(_run())


def test_full_funnel_and_persistent_fsm(isolated_bot_db):
    async def _run():
        storage = SQLiteFSMStorage()
        bot = AsyncMock()
        bot.get_me = AsyncMock(return_value=MagicMock(username="anna_bot"))
        bot.send_message = AsyncMock()
        bot.send_document = AsyncMock()
        bot.edit_message_text = AsyncMock()

        tg_user = MagicMock(id=777111, is_bot=False, username="student", full_name="Иван Смирнов", first_name="Иван")
        key = StorageKey(bot_id=1, chat_id=777111, user_id=777111)

        from aiogram.fsm.context import FSMContext

        state = FSMContext(storage=storage, key=key)

        # 1. /start до согласия — должен показать экран 152-ФЗ
        msg_start = MagicMock(from_user=tg_user)
        msg_start.answer = AsyncMock()
        await cmd_start(msg_start, state=state)
        assert "152-ФЗ" in msg_start.answer.await_args_list[0].args[0]

        # Попытка обойти согласие через callback блокируется
        cb_blocked = MagicMock(data="start_course", from_user=tg_user, answer=AsyncMock())
        cb_blocked.message = MagicMock(answer=AsyncMock())
        await cb_start_course(cb_blocked, state=state)
        cb_blocked.answer.assert_awaited_with("Сначала подпиши согласие 152-ФЗ", show_alert=True)

        # 2. Подписание согласия ПЭП
        cb_consent = MagicMock(data="accept_consent", from_user=tg_user, answer=AsyncMock())
        cb_consent.message = MagicMock(edit_reply_markup=AsyncMock(), answer=AsyncMock())
        await cb_accept_consent(cb_consent, state=state, bot=bot)
        assert (await get_user(777111)).consent_given is True
        assert bot.send_document.await_args_list[0].kwargs["chat_id"] == 777111

        # 3. Запуск задания 1 сразу включает приём ДЗ без кнопки «Сдать ДЗ»
        cb_go = MagicMock(data="start_course", from_user=tg_user, answer=AsyncMock())
        cb_go.message = MagicMock(
            delete=AsyncMock(),
            answer=AsyncMock(return_value=MagicMock(message_id=101)),
        )
        await cb_start_course(cb_go, state=state)
        assert await state.get_state() == CourseStates.waiting_homework.state
        prompt_markup = cb_go.message.answer.await_args_list[-1].kwargs["reply_markup"]
        prompt_callbacks = [b.callback_data for row in prompt_markup.inline_keyboard for b in row]
        assert "submit_homework" not in prompt_callbacks

        # Прохождение заданий 1 -> 2 -> 3
        for task_num in (1, 2, 3):
            assert await state.get_state() == CourseStates.waiting_homework.state

            # Проверка персистентности FSM в новом экземпляре storage
            fresh_storage = SQLiteFSMStorage()
            assert await fresh_storage.get_state(key) == CourseStates.waiting_homework.state

            # Для задания 1 проверяем длинный ответ > 4500 символов
            hw_text = (
                f"Ответ на задание {task_num} <тест & длинный текст>. " + ("Абзац эссе про работу. " * 220)
                if task_num == 1
                else f"Ответ на задание {task_num}"
            )
            msg_hw = MagicMock(from_user=tg_user, text=hw_text)
            msg_hw.answer = AsyncMock(return_value=MagicMock(message_id=200 + task_num))
            await receive_homework(msg_hw, state=state, bot=bot)

            if task_num == 1:
                # Ни одно сообщение админу не превышает лимит Telegram 4096 символов
                admin_calls = [c.kwargs["text"] for c in bot.send_message.await_args_list]
                assert all(len(t) <= 4096 for t in admin_calls)
                assert any("(часть 2)" in t for t in admin_calls)

            if task_num < 3:
                # Даже при уходе в главное меню прогресс не зависает
                cb_menu = MagicMock(data="main_menu", from_user=tg_user, answer=AsyncMock())
                cb_menu.message = MagicMock(edit_text=AsyncMock())
                await cb_main_menu(cb_menu, state=state)
                markup = cb_menu.message.edit_text.await_args.kwargs["reply_markup"]
                assert markup.inline_keyboard[0][0].callback_data == "next_task"

                cb_next = MagicMock(data="next_task", from_user=tg_user, answer=AsyncMock())
                cb_next.message = MagicMock(
                    delete=AsyncMock(),
                    answer=AsyncMock(return_value=MagicMock(message_id=300 + task_num)),
                )
                await cb_next_task(cb_next, state=state, bot=bot)
                # Уведомление админу содержит именно завершённый task_num
                admin_txt = bot.send_message.await_args_list[-1].kwargs["text"]
                assert f"завершил задание {task_num} из 3" in admin_txt
                # Следующее задание сразу ждёт ДЗ в FSM
                assert await state.get_state() == CourseStates.waiting_homework.state

        # 4. После 3-го ДЗ бот ждёт ответ о трудностях
        assert (await get_user_progress(777111))[1] == "awaiting_difficulties"
        assert await state.get_state() == CourseStates.waiting_difficulties.state

        msg_diff = MagicMock(from_user=tg_user, text="Боюсь называть цену клиенту")
        msg_diff.answer = AsyncMock()
        await receive_difficulties(msg_diff, state=state, bot=bot)
        assert (await get_user_progress(777111))[1] == "ready_to_finish"
        assert "Завершить курс" in msg_diff.answer.await_args_list[-1].args[0]

        # 5. Завершение курса -> status='finished' + новое финальное сообщение
        cb_fin = MagicMock(data="finish_course", from_user=tg_user, answer=AsyncMock())
        cb_fin.message = MagicMock(edit_text=AsyncMock(), answer=AsyncMock())
        await cb_finish_course(cb_fin, state=state, bot=bot)
        assert (await get_user_progress(777111))[1] == "finished"
        final_sent = cb_fin.message.edit_text.await_args.args[0]
        assert "72 часов" in final_sent
        assert "@proany" in final_sent
        assert "созвон" not in final_sent.lower()

        # 6. Кнопка contact и show_progress работают корректно
        cb_cnt = MagicMock(data="contact", from_user=tg_user, answer=AsyncMock())
        cb_cnt.message = MagicMock(edit_text=AsyncMock())
        await cb_contact(cb_cnt, state=state)
        assert cb_cnt.message.edit_text.await_args.kwargs["reply_markup"].inline_keyboard[0][0].text == "🎉 Пройти заново"

        cb_prog = MagicMock(data="show_progress", from_user=tg_user, answer=AsyncMock())
        cb_prog.message = MagicMock(edit_text=AsyncMock())
        await cb_show_progress(cb_prog, state=state)
        assert "выполнил все задания (3)" in cb_prog.message.edit_text.await_args.args[0]

        # 7. Сброс прогресса сбрасывает курс, но сохраняет согласие 152-ФЗ
        cb_res = MagicMock(data="confirm_reset", from_user=tg_user, answer=AsyncMock())
        cb_res.message = MagicMock(edit_text=AsyncMock())
        await cb_confirm_reset(cb_res, state=state)
        assert (await get_user_progress(777111))[0:2] == (1, "active")
        assert (await get_user(777111)).consent_given is True

        # 8. Проверка fallback-обработчика: бот принимает ДЗ и 2-ю часть длинного текста даже без FSM
        await state.clear()
        msg_fb_photo = MagicMock(from_user=tg_user, text=None)
        msg_fb_photo.answer = AsyncMock()
        await fallback_message_handler(msg_fb_photo, state=state, bot=bot)
        assert "только текстом" in msg_fb_photo.answer.await_args.args[0]

        msg_fb_hw = MagicMock(from_user=tg_user, text="Ответ отправленный напрямую без кнопки")
        msg_fb_hw.answer = AsyncMock()
        await fallback_message_handler(msg_fb_hw, state=state, bot=bot)
        assert (await get_user_progress(777111))[2] is True  # pending_advance=True

        msg_fb_part2 = MagicMock(from_user=tg_user, text="Вторая часть длинного эссе")
        msg_fb_part2.answer = AsyncMock()
        await fallback_message_handler(msg_fb_part2, state=state, bot=bot)
        assert "Дополнение отправлено Анне" in msg_fb_part2.answer.await_args_list[0].args[0]

    asyncio.run(_run())

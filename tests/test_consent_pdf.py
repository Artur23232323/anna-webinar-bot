import asyncio
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

import database.engine as db_engine
from config import settings
from database.repository import ensure_user, get_user
from handlers.consent import cb_accept_consent, cb_my_consent_pdf, cb_view_doc
from services.consent_service import compute_signature_hash, deliver_signed_consent, generate_consent_pdf


@pytest.fixture
def temp_env(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("DATA_DIR", str(data_dir))
    monkeypatch.setattr(settings, "DATA_DIR", str(data_dir))
    db_file = data_dir / "test_consent.db"
    db_engine.configure_database(f"sqlite+aiosqlite:///{db_file.as_posix()}")
    asyncio.run(db_engine.init_db())
    return data_dir


def test_generate_blank_and_signed_pdfs(temp_env):
    blank_pdf = generate_consent_pdf(
        full_name="Тест <Иван & Мария>",
        telegram_id=1001,
        username="test_user",
        signed=False,
    )
    assert blank_pdf.exists()
    assert blank_pdf.stat().st_size > 1500
    assert "Consent_152FZ_Agreement" in blank_pdf.name

    signed_dt = datetime(2026, 12, 5, 10, 0, 0, tzinfo=timezone.utc)
    signed_pdf = generate_consent_pdf(
        full_name="Тест <Иван & Мария>",
        telegram_id=1001,
        username="test_user",
        signed=True,
        signed_at=signed_dt,
        bot_username="anna_test_bot",
    )
    assert signed_pdf.exists()
    assert signed_pdf.stat().st_size > 1500
    assert "Signed_Consent_152FZ" in signed_pdf.name


def test_deliver_signed_consent_sends_to_user_and_admin(temp_env, monkeypatch):
    monkeypatch.setattr(settings, "ADMIN_ID", 999999)
    monkeypatch.setattr(settings, "SEND_SIGNED_CONSENT_TO_ADMIN", True)

    async def _run():
        await ensure_user(user_id=12345, username="client_anna", full_name="Мария Петрова")
        bot = AsyncMock()
        bot.send_document = AsyncMock()
        dt = datetime(2026, 12, 5, 9, 30, 0, tzinfo=timezone.utc)

        pdf_path = await deliver_signed_consent(
            bot=bot,
            telegram_id=12345,
            username="client_anna",
            full_name="Мария Петрова",
            signed_at=dt,
        )
        assert pdf_path is not None and pdf_path.exists()

        user = await get_user(12345)
        assert user is not None
        assert user.consent_given is True
        assert user.consent_hash == compute_signature_hash(12345, "Мария Петрова", dt)
        assert Path(user.consent_pdf_path).exists()

        # Должно быть 2 отправки: сначала пользователю (12345), потом копия админу (999999)
        assert bot.send_document.await_count == 2
        chat_ids = [call.kwargs["chat_id"] for call in bot.send_document.await_args_list]
        assert chat_ids == [12345, 999999]
        assert "Твоё подписанное согласие" in bot.send_document.await_args_list[0].kwargs["caption"]

    asyncio.run(_run())


def test_view_doc_and_my_consent_pdf_handlers(temp_env):
    async def _run():
        bot = AsyncMock()
        bot.get_me = AsyncMock(return_value=MagicMock(username="anna_bot"))
        bot.send_document = AsyncMock()

        # 1. Просмотр бланка до подписания
        cb_view = MagicMock()
        cb_view.data = "view_doc:consent"
        cb_view.from_user = MagicMock(id=54321, username="u54321", full_name="Алексей")
        cb_view.answer = AsyncMock()
        cb_view.message = MagicMock()
        cb_view.message.edit_text = AsyncMock()
        cb_view.message.answer_document = AsyncMock()
        await cb_view_doc(cb_view, bot=bot)
        cb_view.message.answer_document.assert_awaited_once()

        # 2. Подписание ПЭП
        cb_acc = MagicMock()
        cb_acc.data = "accept_consent"
        cb_acc.from_user = MagicMock(id=54321, username="u54321", full_name="Алексей", first_name="Алексей")
        cb_acc.answer = AsyncMock()
        cb_acc.message = MagicMock()
        cb_acc.message.edit_reply_markup = AsyncMock()
        cb_acc.message.answer = AsyncMock()
        state = AsyncMock()
        await cb_accept_consent(cb_acc, state=state, bot=bot)

        # Документ отправлен пользователю
        assert bot.send_document.await_args_list[0].kwargs["chat_id"] == 54321

        # 3. Повторное скачивание даже если файл с диска удалён
        user = await get_user(54321)
        Path(user.consent_pdf_path).unlink(missing_ok=True)
        cb_dl = MagicMock()
        cb_dl.data = "my_consent_pdf"
        cb_dl.from_user = MagicMock(id=54321, username="u54321", full_name="Алексей", first_name="Алексей")
        cb_dl.answer = AsyncMock()
        cb_dl.message = MagicMock()
        cb_dl.message.answer_document = AsyncMock()
        await cb_my_consent_pdf(cb_dl, bot=bot)
        cb_dl.message.answer_document.assert_awaited_once()

    asyncio.run(_run())

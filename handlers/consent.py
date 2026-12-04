import asyncio
import logging
from datetime import datetime, timezone
from pathlib import Path

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, FSInputFile, InlineKeyboardButton, InlineKeyboardMarkup, Message

from config import settings
from database.repository import ensure_user, get_total_tasks, get_user
from services.consent_service import deliver_signed_consent, generate_consent_pdf
from texts.course_texts import (
    WELCOME_MSG_1,
    build_consent_doc_summary_text,
    build_consent_screen_text,
    build_privacy_doc_summary_text,
    build_welcome_msg_2,
    build_welcome_msg_3,
)

logger = logging.getLogger(__name__)
router = Router(name="consent")


def consent_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="✅ Принимаю условия и даю согласие", callback_data="accept_consent")],
            [InlineKeyboardButton(text="📄 Согласие на обработку данных (152-ФЗ)", callback_data="view_doc:consent")],
            [InlineKeyboardButton(text="🔒 Политика конфиденциальности", callback_data="view_doc:privacy")],
        ]
    )


def doc_back_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="✅ Принимаю условия и даю согласие", callback_data="accept_consent")],
            [InlineKeyboardButton(text="◀️ Назад к экрану согласия", callback_data="back_to_consent")],
        ]
    )


async def send_consent_prompt(message: Message, first_name: str) -> None:
    text = build_consent_screen_text(first_name=first_name, operator_title=settings.format_operator_title())
    await message.answer(text, reply_markup=consent_keyboard(), parse_mode="HTML")


async def send_welcome_sequence(message: Message, user_id: int) -> None:
    from handlers.course import main_menu_keyboard

    user = await get_user(user_id)
    total_tasks = await get_total_tasks()
    current_task = user.current_task if user else 1
    status = user.status if user else "active"
    pending_advance = bool(user.pending_advance) if user else False
    consent_given = bool(user.consent_given) if user else True

    await message.answer(WELCOME_MSG_1)
    await message.answer(build_welcome_msg_2())
    await message.answer(
        build_welcome_msg_3(settings.admin_mention),
        reply_markup=main_menu_keyboard(
            task=current_task,
            total_tasks=total_tasks,
            status=status,
            pending_advance=pending_advance,
            consent_given=consent_given,
        ),
    )


@router.callback_query(F.data == "accept_consent")
async def cb_accept_consent(callback: CallbackQuery, state: FSMContext, bot: Bot) -> None:
    await state.clear()
    tg_user = callback.from_user
    user_id = tg_user.id
    username = tg_user.username
    full_name = tg_user.full_name or tg_user.first_name or "Пользователь"

    existing = await get_user(user_id)
    if existing and existing.consent_given:
        await callback.answer("Согласие уже подписано 🤍")
        if callback.message:
            try:
                await callback.message.edit_reply_markup(reply_markup=None)
            except Exception:
                pass
            await send_welcome_sequence(callback.message, user_id)
        return

    await ensure_user(user_id=user_id, username=username, full_name=full_name)
    await callback.answer("Подписываем документ ПЭП...")

    if callback.message:
        try:
            await callback.message.edit_reply_markup(reply_markup=None)
        except Exception:
            pass

    now_utc = datetime.now(timezone.utc)
    bot_username = None
    try:
        me = await bot.get_me()
        bot_username = me.username
    except Exception:
        pass

    pdf_path = await deliver_signed_consent(
        bot=bot,
        telegram_id=user_id,
        username=username,
        full_name=full_name,
        signed_at=now_utc,
        bot_username=bot_username,
    )
    if not pdf_path and callback.message:
        await callback.message.answer(
            "✅ Согласие зафиксировано! (Не удалось сразу прикрепить PDF — его можно скачать позже в главном меню.)"
        )

    if callback.message:
        await send_welcome_sequence(callback.message, user_id)


@router.callback_query(F.data.startswith("view_doc:"))
async def cb_view_doc(callback: CallbackQuery, bot: Bot) -> None:
    await callback.answer()
    doc_type = callback.data.split(":", 1)[1]

    if doc_type == "consent":
        doc_text = build_consent_doc_summary_text(
            operator_title=settings.format_operator_title(),
            operator_details=settings.format_operator_details(),
        )
    else:
        doc_text = build_privacy_doc_summary_text(
            operator_title=settings.format_operator_title(),
            admin_mention=settings.admin_mention,
        )

    if callback.message:
        try:
            await callback.message.edit_text(doc_text, reply_markup=doc_back_keyboard(), parse_mode="HTML")
        except Exception:
            await callback.message.answer(doc_text, reply_markup=doc_back_keyboard(), parse_mode="HTML")

        if doc_type == "consent":
            try:
                bot_username = None
                try:
                    me = await bot.get_me()
                    bot_username = me.username
                except Exception:
                    pass
                pdf_path = await asyncio.to_thread(
                    generate_consent_pdf,
                    full_name=callback.from_user.full_name or "Пользователь",
                    telegram_id=callback.from_user.id,
                    username=callback.from_user.username,
                    signed=False,
                    bot_username=bot_username,
                )
                await callback.message.answer_document(
                    document=FSInputFile(str(pdf_path), filename="Согласие_152ФЗ_Бланк.pdf"),
                    caption="📄 <b>Официальный бланк документа 152-ФЗ для ознакомления</b> 🤍",
                    parse_mode="HTML",
                )
            except Exception as exc:
                logger.warning(f"Не удалось отправить бланк 152-ФЗ пользователю {callback.from_user.id}: {exc}")


@router.callback_query(F.data == "back_to_consent")
async def cb_back_to_consent(callback: CallbackQuery) -> None:
    await callback.answer()
    first_name = callback.from_user.first_name or "друг"
    text = build_consent_screen_text(first_name=first_name, operator_title=settings.format_operator_title())
    if callback.message:
        try:
            await callback.message.edit_text(text, reply_markup=consent_keyboard(), parse_mode="HTML")
        except Exception:
            await callback.message.answer(text, reply_markup=consent_keyboard(), parse_mode="HTML")


@router.callback_query(F.data == "my_consent_pdf")
async def cb_my_consent_pdf(callback: CallbackQuery, bot: Bot) -> None:
    user = await get_user(callback.from_user.id)
    if not user or not user.consent_given:
        await callback.answer("Сначала подпиши согласие 152-ФЗ", show_alert=True)
        if callback.message:
            await send_consent_prompt(callback.message, callback.from_user.first_name or "друг")
        return

    await callback.answer("Отправляю подписанный документ...")
    pdf_path = Path(user.consent_pdf_path) if user.consent_pdf_path else None
    if not pdf_path or not pdf_path.exists():
        signed_at = user.consent_given_at or datetime.now(timezone.utc)
        if signed_at.tzinfo is None:
            signed_at = signed_at.replace(tzinfo=timezone.utc)
        bot_username = None
        try:
            me = await bot.get_me()
            bot_username = me.username
        except Exception:
            pass
        pdf_path = await asyncio.to_thread(
            generate_consent_pdf,
            full_name=user.full_name or callback.from_user.full_name or "Пользователь",
            telegram_id=user.user_id,
            username=user.username or callback.from_user.username,
            signed=True,
            signed_at=signed_at,
            bot_username=bot_username,
        )

    if callback.message:
        await callback.message.answer_document(
            document=FSInputFile(str(pdf_path), filename=f"Согласие_152ФЗ_ПЭП_{user.user_id}.pdf"),
            caption="📄 <b>Твоё подписанное согласие (152-ФЗ и 63-ФЗ)</b> с синим штампом ПЭП.",
            parse_mode="HTML",
        )

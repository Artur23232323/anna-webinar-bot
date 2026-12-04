"""
Модуль юридического сопровождения и генерации документов 152-ФЗ и 63-ФЗ (ПЭП).
- Формирование официального Согласия на обработку персональных данных и Соглашения о ПЭП
- Генерация PDF с синим официальным штампом простой электронной подписи (ПЭП)
- Отправка заверенного документа пользователю в Telegram и сохранение в БД
"""

import asyncio
import hashlib
import html
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional
from zoneinfo import ZoneInfo

try:
    MSK_TZ = ZoneInfo("Europe/Moscow")
except Exception:
    MSK_TZ = timezone(timedelta(hours=3))

from aiogram import Bot
from aiogram.types import FSInputFile
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from config import settings
from database.engine import get_data_root
from database.repository import mark_consent_signed

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
FONTS_DIR = PROJECT_ROOT / "assets" / "fonts"

_FONTS_REGISTERED = False
_FONT_REGULAR = "Helvetica"
_FONT_BOLD = "Helvetica-Bold"


def _ensure_fonts_registered() -> tuple[str, str]:
    """Регистрирует кириллические шрифты NotoSans в ReportLab."""
    global _FONTS_REGISTERED, _FONT_REGULAR, _FONT_BOLD
    if _FONTS_REGISTERED:
        return _FONT_REGULAR, _FONT_BOLD

    reg_path = FONTS_DIR / "NotoSans-Regular.ttf"
    bold_path = FONTS_DIR / "NotoSans-Bold.ttf"

    if reg_path.exists():
        pdfmetrics.registerFont(TTFont("NotoSans", str(reg_path)))
        _FONT_REGULAR = "NotoSans"
    if bold_path.exists():
        pdfmetrics.registerFont(TTFont("NotoSans-Bold", str(bold_path)))
        _FONT_BOLD = "NotoSans-Bold"
    elif _FONT_REGULAR == "NotoSans":
        _FONT_BOLD = "NotoSans"

    _FONTS_REGISTERED = True
    return _FONT_REGULAR, _FONT_BOLD


def compute_signature_hash(telegram_id: int, full_name: str, signed_at: datetime) -> str:
    """Генерирует уникальный 32-символьный цифровой хэш ПЭП (SHA-256)."""
    seed = f"PEP_152FZ_{telegram_id}_{full_name}_{signed_at.isoformat()}_AMARK"
    return hashlib.sha256(seed.encode("utf-8")).hexdigest()[:32].upper()


def _get_consents_dir() -> Path:
    consents_dir = get_data_root() / "consents"
    consents_dir.mkdir(parents=True, exist_ok=True)
    return consents_dir


def generate_consent_pdf(
    full_name: str,
    telegram_id: Optional[int] = None,
    username: Optional[str] = None,
    signed: bool = False,
    signed_at: Optional[datetime] = None,
    bot_username: Optional[str] = None,
) -> Path:
    """
    Генерирует PDF-документ согласия по 152-ФЗ и 63-ФЗ.
    - signed=False: бланк для ознакомления до подписания
    - signed=True: заверенный экземпляр с синим штампом ПЭП
    """
    font_reg, font_bold = _ensure_fonts_registered()
    consents_dir = _get_consents_dir()

    user_label = f"tg_{telegram_id}" if telegram_id else "blank"
    timestamp_label = (signed_at or datetime.now(timezone.utc)).strftime("%Y%m%d_%H%M%S")
    file_prefix = "Signed_Consent_152FZ" if signed else "Consent_152FZ_Agreement"
    output_path = consents_dir / f"{file_prefix}_{user_label}_{timestamp_label}.pdf"

    doc = SimpleDocTemplate(
        str(output_path),
        pagesize=A4,
        leftMargin=36,
        rightMargin=36,
        topMargin=36,
        bottomMargin=36,
    )

    title_style = ParagraphStyle(
        "DocTitle",
        fontName=font_bold,
        fontSize=12,
        leading=16,
        alignment=1,
        textColor=colors.HexColor("#1A202C"),
    )
    subtitle_style = ParagraphStyle(
        "DocSubtitle",
        fontName=font_bold,
        fontSize=10,
        leading=14,
        alignment=1,
        textColor=colors.HexColor("#4A5568"),
    )
    section_style = ParagraphStyle(
        "DocSection",
        fontName=font_bold,
        fontSize=9,
        leading=13,
        textColor=colors.HexColor("#1A202C"),
    )
    body_style = ParagraphStyle(
        "DocBody",
        fontName=font_reg,
        fontSize=8.5,
        leading=12,
        alignment=4,
        textColor=colors.HexColor("#2D3748"),
    )

    eff_name = html.escape(full_name.strip() if full_name else "Пользователь")
    safe_uname = html.escape(username.strip().lstrip("@")) if username else ""
    user_line = eff_name
    if safe_uname:
        user_line += f" (@{safe_uname})"
    if telegram_id:
        user_line += f", идентификатор Telegram ID: {telegram_id}"

    op_title = html.escape(settings.format_operator_title())
    op_details_raw = settings.format_operator_details()
    op_details = f" ({html.escape(op_details_raw)})" if op_details_raw else ""
    contact_mention = html.escape(settings.admin_mention)
    bot_ref = f"@{html.escape(bot_username.lstrip('@'))}" if bot_username else "Telegram-бот Анны Маркечко"

    story = [
        Paragraph(
            "СОГЛАСИЕ НА ОБРАБОТКУ ПЕРСОНАЛЬНЫХ ДАННЫХ<br/>"
            "И СОГЛАШЕНИЕ ОБ ИСПОЛЬЗОВАНИИ ПРОСТОЙ ЭЛЕКТРОННОЙ ПОДПИСИ",
            title_style,
        ),
        Spacer(1, 6),
        Paragraph(
            "в соответствии с Федеральным законом № 152-ФЗ «О персональных данных»<br/>"
            "и Федеральным законом № 63-ФЗ «Об электронной подписи»",
            subtitle_style,
        ),
        Spacer(1, 12),
        Paragraph(
            f"<b>Оператор персональных данных:</b> {op_title}{op_details}.<br/>"
            f"<b>Субъект персональных данных:</b> {user_line}.",
            body_style,
        ),
        Spacer(1, 10),
    ]

    sections = [
        (
            "1. Предмет согласия",
            "Настоящим Субъект персональных данных свободно, своей волей и в своем интересе предоставляет "
            "Оператору право осуществлять обработку своих персональных данных с целью прохождения практических заданий, "
            "отправки текстовых ответов и получения персональной обратной связи от Анны Маркечко в сервисе "
            f"{bot_ref}.",
        ),
        (
            "2. Перечень обрабатываемых данных",
            "Обработке подлежат: имя и фамилия профиля в Telegram; идентификатор пользователя Telegram ID; "
            "имя пользователя (@username); текстовые ответы на задания программы и описание трудностей в продажах, "
            "направленные Субъектом через интерфейс бота.",
        ),
        (
            "3. Действия и способы обработки",
            "Оператор осуществляет: сбор, запись, систематизацию, накопление, хранение, уточнение (обновление, изменение), "
            "извлечение, использование, блокирование, удаление и уничтожение персональных данных. Персональные данные и "
            "тексты ответов не передаются третьим лицам в рекламных или маркетинговых целях.",
        ),
        (
            "4. Срок действия и порядок отзыва",
            "Согласие вступает в силу с момента его подписания и действует до достижения целей обработки либо до момента "
            "его отзыва. Субъект вправе отозвать согласие в любое время, направив обращение Оператору через официальный "
            f"Telegram-аккаунт {contact_mention}"
            + (f" или по адресу {html.escape(settings.OPERATOR_EMAIL.strip())}." if settings.OPERATOR_EMAIL.strip() else "."),
        ),
        (
            "5. Соглашение об использовании простой электронной подписи (ПЭП)",
            "5.1. На основании ст. 5, 6, 9 Федерального закона от 06.04.2011 № 63-ФЗ «Об электронной подписи» Стороны "
            "признают простую электронную подпись (ПЭП) юридическим аналогом собственноручной подписи на бумажном носителе.<br/>"
            "5.2. Ключом простой электронной подписи Субъекта является его уникальный верифицированный идентификатор "
            "Telegram ID и авторизованная пользовательская сессия в мессенджере Telegram. Нажатие интерактивной кнопки "
            "«✅ Принимаю условия и даю согласие» является актом формирования и наложения подписи Субъекта.",
        ),
        (
            "6. Условие об однократности использования подписи",
            "<b>6.1. Субъект персональных данных выражает прямое согласие на использование простой электронной "
            "подписи строго единожды.</b> Однократное нажатие подтверждает принятие условий в полном объёме на весь "
            "период взаимодействия с ботом.<br/>"
            "6.2. Факт, дата и точное время наложения подписи фиксируются Оператором в базе данных и удостоверяются "
            "формированием электронного штампа с уникальным криптографическим хэшем транзакции.",
        ),
    ]

    for sec_title, sec_text in sections:
        story.append(Paragraph(sec_title, section_style))
        story.append(Spacer(1, 3))
        story.append(Paragraph(sec_text, body_style))
        story.append(Spacer(1, 6))

    story.append(Spacer(1, 6))

    if signed:
        sign_dt = signed_at or datetime.now(timezone.utc)
        sign_msk = sign_dt.astimezone(MSK_TZ).strftime("%d.%m.%Y в %H:%M:%S")
        sig_hash = compute_signature_hash(telegram_id or 0, full_name or "Пользователь", sign_dt)
        op_stamp_line = f"{op_title}" + (f" ({html.escape(op_details_raw)})" if op_details_raw else "")

        stamp_data = [
            [
                Paragraph(
                    "<b>ДОКУМЕНТ ПОДПИСАН ПРОСТОЙ ЭЛЕКТРОННОЙ ПОДПИСЬЮ (ПЭП)</b>",
                    ParagraphStyle(
                        "StampTitle",
                        fontName=font_bold,
                        fontSize=9,
                        leading=12,
                        alignment=1,
                        textColor=colors.HexColor("#0F3460"),
                    ),
                )
            ],
            [
                Paragraph(
                    f"<b>Субъект подписи:</b> {eff_name} "
                    + (f"(@{safe_uname}) " if safe_uname else "")
                    + f"| <b>Telegram ID:</b> {telegram_id or '—'}<br/>"
                    f"<b>Дата и время подписания:</b> {sign_msk} (МСК) | <b>Статус:</b> Использована единожды (63-ФЗ)<br/>"
                    f"<b>Оператор персональных данных:</b> {op_stamp_line}<br/>"
                    f"<b>Уникальный цифровой хэш (SHA-256):</b> {sig_hash}",
                    ParagraphStyle(
                        "StampBody",
                        fontName=font_reg,
                        fontSize=7.5,
                        leading=11,
                        textColor=colors.HexColor("#0F3460"),
                    ),
                )
            ],
        ]

        stamp_table = Table(stamp_data, colWidths=[523])
        stamp_table.setStyle(
            TableStyle(
                [
                    ("BOX", (0, 0), (-1, -1), 1.5, colors.HexColor("#0F3460")),
                    ("LINEBELOW", (0, 0), (-1, 0), 0.75, colors.HexColor("#0F3460")),
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EBF3FB")),
                    ("BACKGROUND", (0, 1), (-1, 1), colors.HexColor("#F7FAFC")),
                    ("PADDING", (0, 0), (-1, -1), 6),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        story.append(stamp_table)
    else:
        blank_data = [
            [
                Paragraph(
                    f"<b>От Оператора:</b><br/>{op_title}<br/>_________________ / {html.escape(settings.OPERATOR_NAME)} /",
                    body_style,
                ),
                Paragraph(
                    "<b>От Субъекта персональных данных:</b><br/>Простая электронная подпись (ПЭП Telegram)<br/>"
                    "_________________ / _________________ /",
                    body_style,
                ),
            ]
        ]
        blank_table = Table(blank_data, colWidths=[260, 263])
        blank_table.setStyle(
            TableStyle(
                [
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("PADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        story.append(blank_table)

    doc.build(story)
    return output_path


async def deliver_signed_consent(
    bot: Bot,
    telegram_id: int,
    username: Optional[str],
    full_name: str,
    signed_at: datetime,
    bot_username: Optional[str] = None,
) -> Optional[Path]:
    """
    Генерирует заверенный PDF с синим штампом ПЭП, сохраняет факт подписания в БД,
    отправляет подписанный PDF пользователю и (опционально) администратору.
    """
    try:
        pdf_path = await asyncio.to_thread(
            generate_consent_pdf,
            full_name=full_name,
            telegram_id=telegram_id,
            username=username,
            signed=True,
            signed_at=signed_at,
            bot_username=bot_username,
        )

        sig_hash = compute_signature_hash(telegram_id, full_name or "Пользователь", signed_at)
        sign_msk = signed_at.astimezone(MSK_TZ).strftime("%d.%m.%Y в %H:%M:%S")

        await mark_consent_signed(
            user_id=telegram_id,
            full_name=full_name,
            username=username,
            signed_at=signed_at,
            consent_hash=sig_hash,
            pdf_path=str(pdf_path),
        )

        safe_name = html.escape(full_name or "Пользователь")
        uname_str = f"@{html.escape(username)}" if username else "не указан"

        user_caption = (
            "📄 <b>Твоё подписанное согласие (152-ФЗ и 63-ФЗ)</b> ✍️\n\n"
            f"👤 <b>Подписант:</b> {safe_name}\n"
            f"🕒 <b>Дата и время:</b> {sign_msk} (МСК)\n"
            f"🔐 <b>Хэш ПЭП:</b> <code>{sig_hash}</code>\n\n"
            "<i>Документ заверен синим штампом простой электронной подписи. Сохрани его для себя.</i>"
        )

        await bot.send_document(
            chat_id=telegram_id,
            document=FSInputFile(str(pdf_path), filename=f"Согласие_152ФЗ_ПЭП_{telegram_id}.pdf"),
            caption=user_caption,
            parse_mode="HTML",
        )

        if settings.SEND_SIGNED_CONSENT_TO_ADMIN and settings.ADMIN_ID and settings.ADMIN_ID != telegram_id:
            admin_caption = (
                "📄 <b>Новая электронная подпись (152-ФЗ и 63-ФЗ)</b> ✍️\n\n"
                f"👤 <b>Пользователь:</b> {safe_name} ({uname_str})\n"
                f"🆔 <b>Telegram ID:</b> <code>{telegram_id}</code>\n"
                f"🕒 <b>Дата и время:</b> {sign_msk} (МСК)\n"
                f"🔐 <b>Хэш транзакции:</b> <code>{sig_hash}</code>"
            )
            try:
                await bot.send_document(
                    chat_id=settings.ADMIN_ID,
                    document=FSInputFile(str(pdf_path), filename=f"Подпись_152ФЗ_{telegram_id}.pdf"),
                    caption=admin_caption,
                    parse_mode="HTML",
                )
            except Exception as adm_err:
                logger.warning(f"Не удалось отправить копию согласия админу {settings.ADMIN_ID}: {adm_err}")

        return pdf_path
    except Exception as exc:
        logger.exception(f"Ошибка при формировании и отправке согласия 152-ФЗ для {telegram_id}: {exc}")
        return None

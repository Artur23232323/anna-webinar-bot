import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.types import BotCommand

from config import settings
from database.engine import init_db
from handlers import consent_router, course_router
from services.fsm_storage import SQLiteFSMStorage
from texts.course_texts import BOT_DESCRIPTION

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(name)s - %(message)s",
)
logger = logging.getLogger(__name__)


async def on_startup(bot: Bot) -> None:
    await init_db()
    try:
        await bot.set_my_commands(
            [
                BotCommand(command="start", description="🚀 Старт и вводное сообщение"),
                BotCommand(command="menu", description="📋 Главное меню"),
            ]
        )
    except Exception as exc:
        logger.warning(f"Не удалось обновить команды бота: {exc}")

    try:
        await bot.set_my_description(BOT_DESCRIPTION)
    except Exception as exc:
        logger.warning(f"Не удалось обновить описание бота: {exc}")

    logger.info("✅ Бот Анны Маркечко готов к работе!")


async def main() -> None:
    token = settings.BOT_TOKEN.get_secret_value().strip()
    if not token or token == "your_bot_token_here":
        raise RuntimeError("BOT_TOKEN не задан. Укажите токен в файле .env или переменных окружения.")

    bot = Bot(
        token=token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
        request_timeout=60,
    )
    dp = Dispatcher(storage=SQLiteFSMStorage())
    dp.startup.register(on_startup)
    dp.include_router(consent_router)
    dp.include_router(course_router)

    await dp.start_polling(bot)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        logger.info("Бот остановлен.")

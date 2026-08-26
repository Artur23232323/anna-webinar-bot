import asyncio
import logging
import sqlite3
import os
from aiogram import Bot, Dispatcher, types
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton

# =========================================================
# 1. НАСТРОЙКИ
# =========================================================
BOT_TOKEN = "7849034936:AAGp2DKjMebX3zX2hMkiR1t7zUUJhHXANx4"
ADMIN_ID = 181009441  # 🔥 ID клиентки (Анны)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

storage = MemoryStorage()
bot = Bot(token=BOT_TOKEN, request_timeout=60)
dp = Dispatcher(storage=storage)

# =========================================================
# 2. FSM ДЛЯ ПРИЁМА ДОМАШНИХ ЗАДАНИЙ И ДОПОЛНЕНИЙ
# =========================================================
class HomeworkStates(StatesGroup):
    waiting_homework = State()
    adding_homework = State()

# =========================================================
# 3. БАЗА ДАННЫХ (С АВТО-ВОССТАНОВЛЕНИЕМ)
# =========================================================
DB_PATH = "webinar.db"

def init_db():
    try:
        if not os.path.exists(DB_PATH):
            logger.info("Файл БД не найден. Создаём новый.")
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                current_task INTEGER DEFAULT 1,
                status TEXT DEFAULT 'active'
            )
        ''')
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS course_content (
                task INTEGER PRIMARY KEY,
                text TEXT,
                voice_file_id TEXT,
                video_file_id TEXT,
                photo_file_id TEXT,
                motivation_text TEXT,
                final_link TEXT
            )
        ''')
        cursor.execute("SELECT COUNT(*) FROM course_content")
        if cursor.fetchone()[0] == 0:
            tasks = [
                (1,
                 "<b>Задание 1. Знакомство с собой как с экспертом</b>\n\n"
                 "Эссе-самопрезентация\n\n"
                 "Пропишите свое позиционирование по структуре:\n\n"
                 "1. Кто я? — Имя, возраст, город, четкая ниша (без «я помогаю всем»)\n"
                 "2. Что важно знать обо мне как о человеке? — Ваши ценности, ваш стиль, ваша энергия\n"
                 "3. Что я решаю? — Какие запросы, для кого я, кому ко мне обращаться, за что мне платят\n"
                 "4. Мои кейсы — Какие результаты получают клиенты (или если вы сами — кейс вашего продукта)\n"
                 "5. Мои сильные стороны — Чем я отличаюсь от других, почему выбирают меня\n\n"
                 "<b>Зачем это делать:</b>\n"
                 "Чтобы вы сами себе стали понятны. Когда вы прописываете это текстом — вы структурируете хаос в голове. "
                 "Вы перестаёте быть «экспертом без лица» и превращаетесь в человека с четкой позицией. Это база, на которой строится всё остальное.\n\n"
                 "Теория — это одно. А произнести это вслух перед живыми людьми — совсем другое. Вы услышите себя со стороны, "
                 "поймёте, где звучите уверенно, а где «плывёте». Вы получите обратную связь от меня и участников. И сразу увидите свои слепые зоны.",
                 None, None, None,
                 "🔥 Отличный старт! Ты сделала первый шаг к себе настоящей. Продолжай в том же духе!",
                 None
                ),
                (2,
                 "<b>Задание 2. Распаковка продукта</b>\n\n"
                 "Ответьте на вопросы:\n\n"
                 "1. Из чего состоит мой продукт?\n"
                 "2. Для кого он? Кто моя целевая аудитория?\n"
                 "3. Какие проблемы и задачи решает мой продукт?\n"
                 "4. Что получает клиент? Какой результат?\n"
                 "5. В чем уникальность моего продукта перед другими?\n\n"
                 "<b>Зачем это делать:</b>\n"
                 "Вы перестаёте продавать «воздух». Вы начинаете видеть свой продукт как ценность, которую можно описать простыми словами. "
                 "Это даёт вам уверенность, потому что вы точно знаете, что продаёте и кому это нужно.",
                 None, None, None,
                 "💪 Ты уже на полпути! Ты — молодец, что не останавливаешься! Продолжай в том же духе!",
                 None
                ),
                (3,
                 "<b>Задание 3. Продажа разным клиентам</b>\n\n"
                 "Продать продукт разным типам клиентов\n\n"
                 "Пропишите пошагово, как вы продадите свой продукт четырём разным типам клиентов:\n\n"
                 "1. Клиент от боли — у него проблема, он хочет избавиться от неё (страх, дискомфорт). Ваша задача — показать, что вы решаете эту боль.\n"
                 "2. Клиент к результату — он хочет больше, лучше, выше. Ваша задача — показать, что вы даёте ему этот рост.\n"
                 "3. Рациональный клиент — ему нужны факты, цифры, гарантии. Ваша задача — говорить на языке логики.\n"
                 "4. Эмоциональный клиент — ему важно чувствовать, доверять. Ваша задача — говорить на языке ценностей и эмоций.\n\n"
                 "<b>Зачем это делать:</b>\n"
                 "Клиенты разные. Если вы продаёте одинаково всем — вы теряете 75% аудитории. Это задание учит вас переключаться между типами клиентов и говорить на их языке. "
                 "Вы перестаёте быть «одноразовым продавцом» и становитесь гибким коммуникатором.",
                 None, None, None,
                 "🎉 Ты прошла все задания! Ты — супер! Ты готова к финальному созвону!",
                 None
                )
            ]
            cursor.executemany('''
                INSERT INTO course_content (task, text, voice_file_id, video_file_id, photo_file_id, motivation_text, final_link)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            ''', tasks)
            conn.commit()
        conn.close()
        logger.info("База данных успешно инициализирована.")
    except Exception as e:
        logger.error(f"Критическая ошибка при инициализации БД: {e}")

def ensure_tables():
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute("SELECT 1 FROM users LIMIT 1")
        cursor.execute("PRAGMA table_info(users)")
        columns = [row[1] for row in cursor.fetchall()]
        if "current_task" not in columns:
            logger.warning("Колонка 'current_task' отсутствует. Пересоздаю БД.")
            conn.close()
            if os.path.exists(DB_PATH):
                os.remove(DB_PATH)
            init_db()
            return
        cursor.execute("SELECT 1 FROM course_content LIMIT 1")
        conn.close()
        logger.info("Таблицы существуют, БД работает.")
    except sqlite3.OperationalError as e:
        if "no such table" in str(e) or "no such column" in str(e):
            logger.warning(f"Ошибка структуры БД: {e}. Пересоздаю БД.")
            if os.path.exists(DB_PATH):
                os.remove(DB_PATH)
            init_db()
        else:
            raise
    except Exception as e:
        logger.error(f"Неожиданная ошибка при проверке БД: {e}")
        if os.path.exists(DB_PATH):
            os.remove(DB_PATH)
        init_db()

def safe_db_operation(func):
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except sqlite3.OperationalError as e:
            if "no such column" in str(e) or "no such table" in str(e):
                logger.warning(f"Ошибка структуры БД: {e}. Пересоздаю БД.")
                if os.path.exists(DB_PATH):
                    os.remove(DB_PATH)
                init_db()
                ensure_tables()
                return func(*args, **kwargs)
            else:
                raise
        except Exception as e:
            logger.error(f"Ошибка в {func.__name__}: {e}")
            return None
    return wrapper

init_db()
ensure_tables()

# =========================================================
# 4. ФУНКЦИИ РАБОТЫ С БД
# =========================================================
@safe_db_operation
def register_user(user_id: int, username: str):
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute(
        "INSERT OR IGNORE INTO users (user_id, username, current_task, status) VALUES (?, ?, 1, 'active')",
        (user_id, username)
    )
    conn.commit()
    conn.close()

@safe_db_operation
def get_user_progress(user_id: int):
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute("SELECT current_task, status FROM users WHERE user_id = ?", (user_id,))
    row = cursor.fetchone()
    conn.close()
    return row if row else None

@safe_db_operation
def update_user_task(user_id: int, task: int):
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute("UPDATE users SET current_task = ? WHERE user_id = ?", (task, user_id))
    conn.commit()
    conn.close()

@safe_db_operation
def reset_user(user_id: int):
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute("UPDATE users SET current_task = 1, status = 'active' WHERE user_id = ?", (user_id,))
    conn.commit()
    conn.close()

@safe_db_operation
def get_task_content(task: int):
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute(
        "SELECT text, voice_file_id, video_file_id, photo_file_id, motivation_text, final_link FROM course_content WHERE task = ?",
        (task,)
    )
    row = cursor.fetchone()
    conn.close()
    return row if row else None

@safe_db_operation
def get_total_tasks():
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*) FROM course_content")
    count = cursor.fetchone()[0]
    conn.close()
    return count

# =========================================================
# 5. УВЕДОМЛЕНИЕ АДМИНИСТРАТОРУ
# =========================================================
async def notify_admin(user_id: int, username: str, task: int, total_tasks: int, action: str):
    try:
        if action == "task_completed":
            text = f"📊 Клиент @{username} (ID: {user_id}) завершил задание {task} из {total_tasks}."
        elif action == "course_finished":
            text = f"🎉 Клиент @{username} (ID: {user_id}) завершил все задания!"
        else:
            text = f"ℹ️ Клиент @{username} (ID: {user_id}) выполнил действие: {action}."
        await bot.send_message(chat_id=ADMIN_ID, text=text)
    except Exception as e:
        logger.error(f"Не удалось отправить уведомление админу: {e}")

# =========================================================
# 6. КЛАВИАТУРЫ
# =========================================================
def main_menu_keyboard(task: int, total_tasks: int, status: str):
    if status == "finished":
        button_text = "🎉 Пройти заново"
    elif task == 1:
        button_text = "🚀 Начать курс"
    elif task == 2:
        button_text = "📚 Продолжить курс"
    elif task == 3:
        button_text = "🔥 Последнее задание"
    else:
        button_text = "📚 Продолжить курс"

    buttons = [
        [InlineKeyboardButton(text=button_text, callback_data="start_course")],
        [InlineKeyboardButton(text="📊 Мой прогресс", callback_data="show_progress")],
        [InlineKeyboardButton(text="🔄 Сбросить прогресс", callback_data="reset_course")],
        [InlineKeyboardButton(text="📩 Связаться", callback_data="contact")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=buttons)

def task_menu_keyboard():
    buttons = [
        [InlineKeyboardButton(text="📤 Сдать домашнее задание", callback_data="submit_homework")],
        [InlineKeyboardButton(text="📋 Главное меню", callback_data="main_menu")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=buttons)

def after_homework_keyboard(task: int, total_tasks: int):
    buttons = []
    if task < total_tasks:
        buttons.append([InlineKeyboardButton(text="➡️ Следующее задание", callback_data="next_task")])
    else:
        buttons.append([InlineKeyboardButton(text="🎉 Завершить курс", callback_data="finish_course")])
    buttons.append([InlineKeyboardButton(text="🔄 Дополнить ДЗ", callback_data="add_homework")])
    buttons.append([InlineKeyboardButton(text="📋 Главное меню", callback_data="main_menu")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)

def confirm_reset_keyboard():
    buttons = [
        [InlineKeyboardButton(text="✅ Да, сбросить", callback_data="confirm_reset")],
        [InlineKeyboardButton(text="❌ Отмена", callback_data="main_menu")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=buttons)

# =========================================================
# 7. ОТПРАВКА КОНТЕНТА ЗАДАНИЯ (РАЗБИТИЕ НА 2 СООБЩЕНИЯ)
# =========================================================
async def send_task(message: Message, task: int):
    content = get_task_content(task)
    if not content:
        await message.answer("❌ Контент не найден. Пожалуйста, обратитесь к администратору.")
        return
    full_text, voice_id, video_id, photo_id, mot, link = content

    # Разбиваем текст на две части: до "Зачем это делать:" и после
    if "<b>Зачем это делать:</b>" in full_text:
        parts = full_text.split("<b>Зачем это делать:</b>", 1)
        task_part = parts[0].strip()
        explanation_part = "<b>Зачем это делать:</b>" + parts[1].strip()
    elif "Зачем это делать:" in full_text:
        parts = full_text.split("Зачем это делать:", 1)
        task_part = parts[0].strip()
        explanation_part = "Зачем это делать:" + parts[1].strip()
    else:
        await message.answer(full_text, parse_mode="HTML")
        await message.answer(
            "📤 Теперь сдай домашнее задание, нажав кнопку ниже.",
            reply_markup=task_menu_keyboard()
        )
        return

    await message.answer(task_part, parse_mode="HTML")
    await message.answer(explanation_part, parse_mode="HTML")

    await message.answer(
        "📤 Теперь сдай домашнее задание, нажав кнопку ниже.",
        reply_markup=task_menu_keyboard()
    )

# =========================================================
# 8. ОБРАБОТЧИКИ
# =========================================================
@dp.message(Command("start"))
async def cmd_start(message: Message):
    user_id = message.from_user.id
    username = message.from_user.username or "unknown"
    register_user(user_id, username)
    progress = get_user_progress(user_id)
    if progress:
        current_task, status = progress
    else:
        current_task, status = 1, "active"
    total_tasks = get_total_tasks()

    await message.answer(
        "Добро пожаловать! 🤗\n\n"
        "Этот бот создан для того, чтобы ты могла лучше узнать себя как эксперта, "
        "познакомиться со своим продуктом и начать продавать его увереннее и круче 💲"
    )
    await message.answer(
        "Здесь тебя ждут 3 задания. Они помогут тебе:\n"
        "— Увидеть свои сильные стороны, о которых ты даже не догадывалась\n"
        "— Понять, в чём ценность твоего продукта для клиентов\n"
        "— Научиться говорить о себе ясно, без воды и страха\n"
        "— Подготовиться к живому созвону, где мы всё это закрепим\n\n"
        "Как это будет работать:\n\n"
        "У тебя есть время на выполнение всех заданий. Не откладывай, не ленись — подойди к этому качественно. "
        "Потому что именно от этой глубинной работы зависит, как легко и уверенно ты будешь продавать дальше.\n\n"
        "Каждое задание — это шаг к тому, чтобы перестать быть «экспертом без лица» и начать звучать так, "
        "чтобы клиенты слышали и хотели работать с тобой."
    )
    await message.answer(
        "После того как ты выполнишь все задания, мы встретимся на созвоне-фасилитации. Что это такое?\n\n"
        "Это живая встреча, где я слушаю, как ты презентуешь себя и свой продукт, даю обратную связь, "
        "подсвечиваю ошибки в речи, помогаю убрать шум и найти те самые сильные формулировки, которые попадают прямо в клиента.\n\n"
        "Ты не просто делаешь упражнения — ты проживаешь продажу в безопасной среде, получаешь честную обратную связь "
        "и уходишь с готовыми инструментами.\n\n"
        "✨ Если у тебя возникнут вопросы по заданиям — пиши мне, я помогу @proany 😉\n\n"
        "А теперь — вперёд. Первое задание уже ждёт тебя. Сделай этот шаг к себе и своим продажам!",
        reply_markup=main_menu_keyboard(current_task, total_tasks, status)
    )

@dp.callback_query(lambda c: c.data == "start_course")
async def start_course(callback: CallbackQuery):
    await callback.answer()
    user_id = callback.from_user.id
    progress = get_user_progress(user_id)
    if not progress:
        await callback.message.edit_text("❌ Ошибка: пользователь не найден.")
        return
    current_task, status = progress
    if status == "finished":
        await callback.message.edit_text(
            "🎉 Ты уже прошла весь курс! Хочешь пройти заново? Нажми «Сбросить прогресс» в главном меню."
        )
        return
    await callback.message.delete()
    await send_task(callback.message, current_task)

@dp.callback_query(lambda c: c.data == "next_task")
async def next_task(callback: CallbackQuery):
    await callback.answer()
    user_id = callback.from_user.id
    progress = get_user_progress(user_id)
    if not progress:
        await callback.message.edit_text("❌ Пользователь не найден. Напиши /start")
        return
    current_task, status = progress
    if status == "finished":
        await callback.message.edit_text("🎉 Ты уже всё прошла! Нажми «Сбросить прогресс» в главном меню.")
        return
    total = get_total_tasks()
    next_task = current_task + 1
    if next_task > total:
        update_user_task(user_id, total)
        await callback.message.edit_text(
            "🎉 Поздравляю! Ты выполнила все задания!\n\n"
            "Встречаемся на созвоне 🔥\n\n"
            "Финальный созвон-фасилитация — живая встреча, где я слушаю, как ты презентуешь себя и свой продукт, "
            "даю обратную связь, подсвечиваю ошибки в речи, помогаю убрать шум и найти те самые сильные формулировки, "
            "которые попадают прямо в клиента.\n\n"
            "Ты не просто делаешь упражнения — ты проживаешь продажу в безопасной среде, получаешь честную обратную связь "
            "и уходишь с готовыми инструментами.\n\n"
            "✨ Если у тебя возникнут вопросы по заданиям — пиши мне, я помогу @proany 😉\n\n"
            "А теперь — вперёд. Ты сделала шаг к себе (и к своим уверенным продажам)!"
        )
        await notify_admin(user_id, callback.from_user.username or "unknown", total, total, "course_finished")
        await callback.answer()
        return
    update_user_task(user_id, next_task)
    await notify_admin(user_id, callback.from_user.username or "unknown", next_task, total, "task_completed")
    await callback.message.delete()
    await send_task(callback.message, next_task)

@dp.callback_query(lambda c: c.data == "finish_course")
async def finish_course(callback: CallbackQuery):
    await callback.answer()
    user_id = callback.from_user.id
    total = get_total_tasks()
    update_user_task(user_id, total)
    await notify_admin(user_id, callback.from_user.username or "unknown", total, total, "course_finished")
    await callback.message.edit_text(
        "🎉 Поздравляю! Ты выполнила все задания!\n\n"
        "Встречаемся на созвоне 🔥\n\n"
        "Финальный созвон-фасилитация — живая встреча, где я слушаю, как ты презентуешь себя и свой продукт, "
        "даю обратную связь, подсвечиваю ошибки в речи, помогаю убрать шум и найти те самые сильные формулировки, "
        "которые попадают прямо в клиента.\n\n"
        "Ты не просто делаешь упражнения — ты проживаешь продажу в безопасной среде, получаешь честную обратную связь "
        "и уходишь с готовыми инструментами.\n\n"
        "✨ Если у тебя возникнут вопросы по заданиям — пиши мне, я помогу @proany 😉\n\n"
        "А теперь — вперёд. Ты сделала шаг к себе (и к своим уверенным продажам)!"
    )
    await callback.message.answer("📋 Главное меню", reply_markup=main_menu_keyboard(total, total, "finished"))

@dp.callback_query(lambda c: c.data == "show_progress")
async def show_progress(callback: CallbackQuery):
    await callback.answer()
    user_id = callback.from_user.id
    progress = get_user_progress(user_id)
    if not progress:
        await callback.message.edit_text("❌ Ты ещё не начала курс. Напиши /start")
        return
    current_task, status = progress
    total = get_total_tasks()
    if status == "finished":
        text = f"🎉 Ты выполнила все задания ({total})!"
    else:
        text = f"📊 Твой прогресс: задание {current_task} из {total}"
    await callback.message.edit_text(
        text,
        reply_markup=main_menu_keyboard(current_task, total, status)
    )

@dp.callback_query(lambda c: c.data == "reset_course")
async def reset_course_confirm(callback: CallbackQuery):
    await callback.answer()
    await callback.message.edit_text(
        "⚠️ Ты уверена, что хочешь сбросить прогресс? Все данные будут удалены.",
        reply_markup=confirm_reset_keyboard()
    )

@dp.callback_query(lambda c: c.data == "confirm_reset")
async def confirm_reset(callback: CallbackQuery):
    await callback.answer()
    user_id = callback.from_user.id
    reset_user(user_id)
    await callback.message.edit_text(
        "🔄 Прогресс сброшен. Теперь ты можешь пройти курс заново.",
        reply_markup=main_menu_keyboard(1, get_total_tasks(), "active")
    )

@dp.callback_query(lambda c: c.data == "main_menu")
async def main_menu(callback: CallbackQuery):
    await callback.answer()
    user_id = callback.from_user.id
    progress = get_user_progress(user_id)
    if progress:
        current_task, status = progress
    else:
        current_task, status = 1, "active"
    total_tasks = get_total_tasks()
    await callback.message.edit_text(
        "🧠 Главное меню",
        reply_markup=main_menu_keyboard(current_task, total_tasks, status)
    )

@dp.callback_query(lambda c: c.data == "contact")
async def contact(callback: CallbackQuery):
    await callback.answer()
    await callback.message.edit_text(
        "📩 <b>Связь с организатором</b>\n\n"
        "По всем вопросам пиши:\n"
        "📱 Telegram: @proany\n\n"
        "Отвечаю в течение 24 часов!",
        parse_mode="HTML",
        reply_markup=main_menu_keyboard(
            *get_user_progress(callback.from_user.id) or (1, "active"),
            get_total_tasks()
        )
    )

# =========================================================
# 9. СДАЧА ДОМАШНЕГО ЗАДАНИЯ И ДОПОЛНЕНИЙ (ТОЛЬКО ТЕКСТ)
# =========================================================
@dp.callback_query(lambda c: c.data == "submit_homework")
async def submit_homework(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    logger.info(f"Кнопка 'Сдать ДЗ' нажата пользователем {callback.from_user.id}")
    await state.update_data(homework_msg_id=callback.message.message_id)
    await state.set_state(HomeworkStates.waiting_homework)
    await callback.message.edit_text(
        "📤 Отправь своё домашнее задание.\n\n"
        "Пожалуйста, отправь только текст. Фото, файлы, голосовые и видео не принимаются."
    )

@dp.callback_query(lambda c: c.data == "add_homework")
async def add_homework(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    logger.info(f"Кнопка 'Дополнить ДЗ' нажата пользователем {callback.from_user.id}")
    await state.update_data(homework_msg_id=callback.message.message_id)
    await state.set_state(HomeworkStates.adding_homework)
    await callback.message.edit_text(
        "📤 Отправь дополнение к своему домашнему заданию.\n\n"
        "Пожалуйста, отправь только текст. Фото, файлы, голосовые и видео не принимаются."
    )

@dp.message(StateFilter(HomeworkStates.waiting_homework, HomeworkStates.adding_homework))
async def receive_homework(message: Message, state: FSMContext):
    logger.info(f"receive_homework вызван для пользователя {message.from_user.id}, состояние: {await state.get_state()}")
    user_id = message.from_user.id
    username = message.from_user.username or "unknown"
    current_state = await state.get_state()
    data = await state.get_data()
    homework_msg_id = data.get("homework_msg_id")

    if not message.text:
        await message.answer(
            "❌ Пожалуйста, отправь только текст. Фото, файлы, голосовые и видео не принимаются."
        )
        return

    # Дополнение
    if current_state == HomeworkStates.adding_homework:
        try:
            await bot.send_message(
                chat_id=ADMIN_ID,
                text=f"📩 Дополнение к домашнему заданию от @{username} (ID: {user_id}):\n\n{message.text}"
            )
            await message.answer("✅ Дополнение отправлено Анне!")
        except Exception as e:
            await message.answer("❌ Не удалось отправить дополнение. Попробуй позже.")
            logger.error(f"Ошибка при отправке дополнения: {e}")

        if homework_msg_id:
            try:
                await bot.edit_message_text(
                    chat_id=user_id,
                    message_id=homework_msg_id,
                    text="✅ Дополнение к ДЗ отправлено!"
                )
            except Exception as e:
                logger.warning(f"Не удалось отредактировать сообщение: {e}")

        await state.clear()
        progress = get_user_progress(user_id)
        total_tasks = get_total_tasks()
        if progress:
            current_task, status = progress
            await message.answer(
                "📋 Ты можешь продолжить или отправить ещё дополнения.",
                reply_markup=after_homework_keyboard(current_task, total_tasks)
            )
        return

    # Основное ДЗ
    try:
        await bot.send_message(
            chat_id=ADMIN_ID,
            text=f"📩 Домашнее задание от @{username} (ID: {user_id}):\n\n{message.text}"
        )
        await message.answer("✅ Домашнее задание отправлено Анне!")
    except Exception as e:
        await message.answer("❌ Не удалось отправить задание. Попробуй позже.")
        logger.error(f"Ошибка при отправке ДЗ: {e}")

    if homework_msg_id:
        try:
            await bot.edit_message_text(
                chat_id=user_id,
                message_id=homework_msg_id,
                text="✅ Домашнее задание сдано!"
            )
        except Exception as e:
            logger.warning(f"Не удалось отредактировать сообщение: {e}")

    await state.clear()

    # Отдельное сообщение о проверке
    await message.answer(
        "📌 Сейчас Анна проверяет твою домашку, а обратную связь ты получишь на общем созвоне."
    )

    progress = get_user_progress(user_id)
    total_tasks = get_total_tasks()
    if progress:
        current_task, status = progress
        content = get_task_content(current_task)
        if content and content[4]:
            await message.answer(f"💬 {content[4]}")
        else:
            await message.answer("💬 Отличная работа! Продолжай в том же духе!")

        # Если это последнее задание, отправляем пояснение перед кнопкой
        if current_task >= total_tasks:
            await message.answer(
                "🎉 Поздравляю! Ты выполнила все задания.\n"
                "Нажми на кнопку «Завершить курс» и получи финальное сообщение программы."
            )

        await message.answer(
            "📋 Теперь ты можешь перейти к следующему заданию или дополнить текущее.",
            reply_markup=after_homework_keyboard(current_task, total_tasks)
        )
    else:
        await message.answer("❌ Ошибка: пользователь не найден.")

# =========================================================
# 10. ЗАПУСК БОТА
# =========================================================
async def main():
    logger.info("✅ Бот запущен!")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
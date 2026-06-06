import asyncio
import sqlite3
from datetime import datetime, timedelta
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import (
    Message, ReplyKeyboardMarkup, KeyboardButton,
    InlineKeyboardMarkup, InlineKeyboardButton, CallbackQuery
)
from aiogram.client.session.aiohttp import AiohttpSession
import os
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")
PROXY_URL = os.getenv("all_proxy")
DB_NAME = "tasks_bot.db"


BTN_ADD = " Добавить задачу"
BTN_LIST = "📋 Список задач"
BTN_DONE = "✅ Выполнить"
BTN_REMIND = "⏰ Напомнить"
BTN_CLEAR = "🗑 Очистить список"
BTN_HELP = "❓ Помощь"

main_menu = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text=BTN_ADD), KeyboardButton(text=BTN_LIST)],
        [KeyboardButton(text=BTN_DONE), KeyboardButton(text=BTN_REMIND)],
        [KeyboardButton(text=BTN_CLEAR), KeyboardButton(text=BTN_HELP)]
    ],
    resize_keyboard=True
)


def init_db():
    with sqlite3.connect(DB_NAME) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id INTEGER NOT NULL,
                text TEXT NOT NULL,
                done INTEGER DEFAULT 0,
                remind_at INTEGER DEFAULT NULL
            )
        """)
        conn.commit()

def add_task(chat_id: int, text: str) -> int:
    with sqlite3.connect(DB_NAME) as conn:
        cur = conn.execute(
            "INSERT INTO tasks (chat_id, text) VALUES (?, ?)", (chat_id, text)
        )
        conn.commit()
        return cur.lastrowid

def get_tasks(chat_id: int) -> list:
    with sqlite3.connect(DB_NAME) as conn:
        return conn.execute(
            "SELECT id, text, done FROM tasks WHERE chat_id = ?", (chat_id,)
        ).fetchall()

def mark_done(task_id: int, chat_id: int) -> bool:
    with sqlite3.connect(DB_NAME) as conn:
        cur = conn.execute(
            "UPDATE tasks SET done = 1 WHERE id = ? AND chat_id = ? AND done = 0",
            (task_id, chat_id)
        )
        conn.commit()
        return cur.rowcount > 0

def set_remind(task_id: int, chat_id: int, minutes: int) -> bool:
    remind_at = int((datetime.now() + timedelta(minutes=minutes)).timestamp())
    with sqlite3.connect(DB_NAME) as conn:
        cur = conn.execute(
            "UPDATE tasks SET remind_at = ? WHERE id = ? AND chat_id = ? AND done = 0",
            (remind_at, task_id, chat_id)
        )
        conn.commit()
        return cur.rowcount > 0

def get_due_reminders() -> list:
    now = int(datetime.now().timestamp())
    with sqlite3.connect(DB_NAME) as conn:
        return conn.execute(
            "SELECT id, chat_id, text FROM tasks "
            "WHERE remind_at IS NOT NULL AND remind_at <= ? AND done = 0",
            (now,)
        ).fetchall()

def clear_reminders(task_ids: list):
    if not task_ids:
        return
    placeholders = ",".join("?" for _ in task_ids)
    with sqlite3.connect(DB_NAME) as conn:
        conn.execute(
            f"UPDATE tasks SET remind_at = NULL WHERE id IN ({placeholders})",
            task_ids
        )
        conn.commit()


def clear_all_tasks(chat_id: int) -> int:
    with sqlite3.connect(DB_NAME) as conn:
        cur = conn.execute("DELETE FROM tasks WHERE chat_id = ?", (chat_id,))
        conn.commit()
        return cur.rowcount


dp = Dispatcher()


@dp.message(Command("start"))
async def cmd_start(message: Message):
    await message.answer(
        "👋 Привет! Я бот-список дел.\n\n"
        "Используй кнопки ниже или команды:\n"
        "/add <текст> — добавить задачу\n"
        "/list — посмотреть список\n"
        "/done <id> — отметить выполненной\n"
        "/remind <id> <минуты> — напомнить через N минут\n"
        "/clear — удалить все задачи",
        reply_markup=main_menu
    )

@dp.message(Command("add"))
async def cmd_add(message: Message):
    args = message.text.split(maxsplit=1)
    if len(args) < 2:
        return await message.answer("⚠️ Напишите задачу. Пример: /add Купить молоко")
    task_id = add_task(message.chat.id, args[1])
    await message.answer(f"✅ Задача добавлена! ID: {task_id}")

@dp.message(Command("list"))
async def cmd_list(message: Message):
    tasks = get_tasks(message.chat.id)
    if not tasks:
        return await message.answer("📭 Список пуст")
    result = "📋 Ваши задачи:\n"
    for t_id, t_text, done in tasks:
        status = "✅" if done else "⬜"
        result += f"{status} {t_id} — {t_text}\n"
    await message.answer(result)

@dp.message(Command("done"))
async def cmd_done(message: Message):
    args = message.text.split(maxsplit=1)
    if len(args) < 2 or not args[1].isdigit():
        return await message.answer("⚠️ Используйте: /done <id> (например, /done 1)")
    if mark_done(int(args[1]), message.chat.id):
        await message.answer(f"🎉 Задача {args[1]} выполнена!")
    else:
        await message.answer("❌ Задача не найдена или уже выполнена")

@dp.message(Command("remind"))
async def cmd_remind(message: Message):
    args = message.text.split(maxsplit=2)
    if len(args) < 3 or not args[1].isdigit() or not args[2].isdigit():
        return await message.answer(
            "️ Используйте: /remind <id> <минуты> (например, /remind 1 30)"
        )
    task_id, minutes = int(args[1]), int(args[2])
    if set_remind(task_id, message.chat.id, minutes):
        await message.answer(
            f"⏰ Напоминание установлено через {minutes} мин. для задачи {task_id}"
        )
    else:
        await message.answer("❌ Не удалось установить напоминание. Проверьте ID.")

@dp.message(Command("clear"))
async def cmd_clear(message: Message):
    await ask_clear_confirmation(message)


async def ask_clear_confirmation(message: Message):
    tasks = get_tasks(message.chat.id)
    if not tasks:
        return await message.answer("📭 Список и так пуст, удалять нечего.")

    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="✅ Да, удалить всё", callback_data="confirm_clear"),
            InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_clear")
        ]
    ])
    await message.answer(
        f"⚠️ Вы уверены, что хотите удалить все задачи? ({len(tasks)} шт.)\n"
        f"Это действие нельзя отменить.",
        reply_markup=keyboard
    )


@dp.callback_query(F.data.in_(["confirm_clear", "cancel_clear"]))
async def callback_clear_confirm(callback: CallbackQuery):
    if callback.data == "confirm_clear":
        count = clear_all_tasks(callback.from_user.id)
        await callback.message.edit_text(f" Удалено задач: {count}\nСписок очищен.")
        await callback.answer("Список очищен!")
    else:
        await callback.message.edit_text("❌ Удаление отменено.")
        await callback.answer("Отменено")


@dp.message()
async def button_handler(message: Message):
    text = message.text.strip()


    if text == BTN_ADD:
        await message.answer("📝 Напишите задачу, которую нужно добавить:")
        return

    if text == BTN_LIST:
        tasks = get_tasks(message.chat.id)
        if not tasks:
            return await message.answer("📭 Список пуст")
        result = "📋 Ваши задачи:\n"
        for t_id, t_text, done in tasks:
            status = "✅" if done else ""
            result += f"{status} {t_id} — {t_text}\n"
        await message.answer(result)
        return

    if text == BTN_DONE:
        await message.answer(" Напишите ID задачи для выполнения (например: 1)")
        return

    if text == BTN_REMIND:
        await message.answer(
            " Напишите ID задачи и время в минутах (например: 1 30)"
        )
        return


    if text == BTN_CLEAR:
        await ask_clear_confirmation(message)
        return

    if text == BTN_HELP:
        await message.answer(
            "📖 Как пользоваться:\n\n"
            "• Нажмите кнопку, затем следуйте подсказкам\n"
            "• Или используйте команды: /add, /list, /done, /remind, /clear\n\n"
            "Пример напоминания:\n"
            "1. Добавьте задачу\n"
            "2. Нажмите '⏰ Напомнить'\n"
            "3. Напишите: 1 30 (ID задачи и минуты)"
        )
        return


    if text.isdigit():
        task_id = int(text)
        if mark_done(task_id, message.chat.id):
            await message.answer(f"🎉 Задача {task_id} выполнена!")
        else:
            await message.answer(" Задача не найдена или уже выполнена")
        return


    if " " in text:
        parts = text.split()
        if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
            task_id, minutes = int(parts[0]), int(parts[1])
            if set_remind(task_id, message.chat.id, minutes):
                await message.answer(
                    f"⏰ Напоминание установлено через {minutes} мин. для задачи {task_id}"
                )
            else:
                await message.answer("❌ Не удалось установить напоминание. Проверьте ID.")
            return


    task_id = add_task(message.chat.id, text)
    await message.answer(f"✅ Задача добавлена! ID: {task_id}")


async def check_reminders(bot: Bot):
    while True:
        due_tasks = get_due_reminders()
        if due_tasks:
            for task_id, chat_id, task_text in due_tasks:
                try:
                    await bot.send_message(
                        chat_id,
                        f"🔔 Напоминание: {task_text}\n(ID задачи: {task_id})"
                    )
                except Exception as e:
                    print(f"Ошибка отправки напоминания {task_id}: {e}")
            clear_reminders([t[0] for t in due_tasks])
        await asyncio.sleep(30)


async def main():
    init_db()

    session = AiohttpSession(proxy=PROXY_URL)
    bot = Bot(token=BOT_TOKEN, session=session)

    print("🚀 Бот запущен через прокси 127.0.0.1:2080...")
    print("📝 Откройте бота в Telegram и напишите /start")

    asyncio.create_task(check_reminders(bot))
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
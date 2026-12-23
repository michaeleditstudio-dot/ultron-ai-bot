import os
import csv
import json
import glob
import asyncio
import logging
from datetime import datetime
from dotenv import load_dotenv
from google import genai
from google.genai import types
from aiogram import Bot, Dispatcher, F, types as tg_types
from aiogram.filters import Command
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
if not GEMINI_API_KEY or "ВСТАВ" in GEMINI_API_KEY:
    raise RuntimeError("Помилка: вкажіть реальний GEMINI_API_KEY у файлі .env")

ai_client = genai.Client(api_key=GEMINI_API_KEY)
MODEL_NAME = "gemini-3.5-flash-lite"

CHAT_HISTORIES: dict[tuple[str, int], list[types.Content]] = {}
MAX_HISTORY_TURNS = 10


def build_system_prompt(cfg: dict) -> str:
    prices_text = "\n".join(f"- {item}" for item in cfg.get("price_list", []))
    return f"""Ти — живий, привітний та професійний адміністратор закладу «{cfg['clinic_name']}» (ніша: {cfg['niche']}).
Адреса: {cfg['address']}
Графік роботи: {cfg['schedule']}
Інформація про спеціалістів: {cfg['doctor_info']}

АКТУАЛЬНИЙ ПРАЙС (ЦІНИ):
{prices_text}

ДОДАТКОВІ ПРАВИЛА ЗАКЛАДУ:
{cfg.get('extra_rules', '')}

СУВОРІ ПРАВИЛА ПОВЕДІНКИ (АНТИ-КУВАЛДА):
1. Спілкуйся природно, коротко (2–4 речення), живою українською мовою без канцеляризмів і робот-шаблонів («Я радий вам допомогти», «Як штучний інтелект...» — ЗАБОРОНЕНО).
2. Називай ТІЛЬКИ ті ціни та послуги, які вказані у прайсі вище. Нічого не вигадуй. Якщо послуги немає у прайсі — скажи, що точну вартість підкаже лікар на огляді або адміністратор після уточнення.
3. Не став медичних діагнозів і не призначай лікування.
4. Головна мета — довести клієнта до запису на зручний день і час. Для фіксації запису попроси: ім'я, номер телефону та бажаний день/час.
5. Коли клієнт надав ім'я, телефон і бажаний час, підтвердь попередній запис і в самому кінці повідомлення (з нового рядка) додай службовий тег:
[BOOKING|Ім'я|Телефон|Послуга та час]
(Цей тег система виріже автоматично і передасть адміністратору)."""


def save_booking(client_id: str, user_id: int, username: str, booking_raw: str):
    os.makedirs("exports", exist_ok=True)
    filepath = os.path.join("exports", f"bookings_{client_id}.csv")
    file_exists = os.path.isfile(filepath)
    parts = [p.strip() for p in booking_raw.split("|")]
    name = parts[1] if len(parts) > 1 else "-"
    phone = parts[2] if len(parts) > 2 else "-"
    details = parts[3] if len(parts) > 3 else "-"

    with open(filepath, "a", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f, delimiter=";")
        if not file_exists:
            writer.writerow(["Дата_заявки", "User_ID", "Username", "Ім'я", "Телефон", "Деталі"])
        writer.writerow([
            datetime.now().strftime("%Y-%m-%d %H:%M"),
            user_id,
            f"@{username}" if username else "-",
            name,
            phone,
            details
        ])
    return name, phone, details


def ask_gemini(cfg: dict, user_id: int, user_text: str) -> str:
    key = (cfg["client_id"], user_id)
    history = CHAT_HISTORIES.get(key, [])
    history.append(types.Content(role="user", parts=[types.Part.from_text(text=user_text)]))

    if len(history) > MAX_HISTORY_TURNS * 2:
        history = history[-(MAX_HISTORY_TURNS * 2):]

    response = ai_client.models.generate_content(
        model=MODEL_NAME,
        contents=history,
        config=types.GenerateContentConfig(
            system_instruction=build_system_prompt(cfg),
            temperature=0.3,
            max_output_tokens=450,
        ),
    )

    reply_text = (response.text or "Вибачте, не зовсім зрозумів. Уточніть, будь ласка, ваше запитання.").strip()
    history.append(types.Content(role="model", parts=[types.Part.from_text(text=reply_text)]))
    CHAT_HISTORIES[key] = history
    return reply_text


def reminder_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="✅ Підтверджую візит", callback_data="visit_confirm"),
            InlineKeyboardButton(text="🔄 Перенести час", callback_data="visit_reschedule"),
        ]
    ])


def create_bot_instance(cfg: dict) -> tuple[Bot, Dispatcher]:
    bot = Bot(token=cfg["bot_token"])
    dp = Dispatcher()

    @dp.message(Command("start"))
    async def cmd_start(message: tg_types.Message):
        CHAT_HISTORIES.pop((cfg["client_id"], message.from_user.id), None)
        await message.answer(
            f"Вітаю у «{cfg['clinic_name']}»! 👋\n"
            f"Підкажу по вартості послуг, графіку роботи та допоможу підібрати зручний час для запису. Що саме вас цікавить?"
        )

    @dp.message(Command("remind"))
    async def cmd_remind(message: tg_types.Message):
        await message.answer(
            f"🔔 **Нагадування від «{cfg['clinic_name']}»**\n\n"
            f"Чекаємо на вас на запланований візит! Будь ласка, підтвердіть, чи все в силі:",
            parse_mode="Markdown",
            reply_markup=reminder_keyboard()
        )

    @dp.callback_query(F.data == "visit_confirm")
    async def cb_confirm(callback: tg_types.CallbackQuery):
        await callback.message.edit_text(
            callback.message.text + "\n\n✅ **Статус: Візит підтверджено клієнтом!** Чекаємо на вас.",
            parse_mode="Markdown"
        )
        await callback.answer("Візит підтверджено!")

    @dp.callback_query(F.data == "visit_reschedule")
    async def cb_reschedule(callback: tg_types.CallbackQuery):
        await callback.message.edit_text(
            callback.message.text + "\n\n🔄 **Запит на перенесення.** Напишіть у чат, на який день та час зручніше перенести візит.",
            parse_mode="Markdown"
        )
        await callback.answer("Напишіть новий час у чаті")

    @dp.message(F.text)
    async def handle_text(message: tg_types.Message):
        await bot.send_chat_action(message.chat.id, "typing")
        try:
            raw_reply = await asyncio.to_thread(ask_gemini, cfg, message.from_user.id, message.text)
        except Exception as e:
            logging.error(f"[{cfg['client_id']}] Gemini error: {e}")
            await message.answer("Зараз уточнюю інформацію у адміністратора, за хвилину повернусь із відповіддю.")
            return

        clean_lines = []
        booking_line = None
        for line in raw_reply.splitlines():
            if line.strip().startswith("[BOOKING|") and line.strip().endswith("]"):
                booking_line = line.strip()[1:-1]
            else:
                clean_lines.append(line)

        final_reply = "\n".join(clean_lines).strip()
        await message.answer(final_reply)

        if booking_line:
            name, phone, details = save_booking(
                cfg["client_id"], message.from_user.id, message.from_user.username, booking_line
            )
            admin_id = cfg.get("admin_chat_id", 0)
            if admin_id:
                try:
                    await bot.send_message(
                        admin_id,
                        f"📥 **Новий запис ({cfg['clinic_name']})**\n"
                        f"👤 Ім'я: {name}\n"
                        f"📞 Телефон: {phone}\n"
                        f"🗓 Деталі: {details}\n"
                        f"💬 Telegram: @{message.from_user.username or message.from_user.id}",
                        parse_mode="Markdown"
                    )
                except Exception as e:
                    logging.warning(f"Не вдалося надіслати сповіщення адміну: {e}")

    return bot, dp


async def run_single_bot(cfg: dict):
    bot, dp = create_bot_instance(cfg)
    logging.info(f"🚀 Запущено вузол: {cfg['client_id']} ({cfg['clinic_name']})")
    await dp.start_polling(bot)


async def main():
    config_files = glob.glob("configs/*.json")
    tasks = []
    for path in config_files:
        with open(path, "r", encoding="utf-8-sig") as f:
            cfg = json.load(f)
        token = cfg.get("bot_token", "")
        if not token or "ВСТАВ" in token:
            logging.warning(f"⚠️ Пропущено {path}: не вказано bot_token")
            continue
        tasks.append(asyncio.create_task(run_single_bot(cfg)))

    if not tasks:
        logging.error("❌ Немає жодного активного конфігу з токеном у папці configs/")
        return

    await asyncio.gather(*tasks)


if __name__ == "__main__":
    asyncio.run(main())




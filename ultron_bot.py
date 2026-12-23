import os
import csv
import asyncio
import logging
from datetime import datetime
from zoneinfo import ZoneInfo
from dotenv import load_dotenv
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import CommandStart, Command
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, ReplyKeyboardMarkup, KeyboardButton, ReplyKeyboardRemove, FSInputFile, WebAppInfo
from google import genai
import openpyxl

load_dotenv("D:/Jarvis_System/cloud_bot/.env")
BOT_TOKEN = os.getenv("ULTRON_BOT_TOKEN", "").strip()
GEMINI_KEY = os.getenv("GEMINI_API_KEY", "").strip()
ADMIN_ID = int(os.getenv("ADMIN_ID", "0").strip() or 0)

CSV_PATH = "D:/Jarvis_System/cloud_bot/configs/ultron_prices.csv"
LEADS_XLSX = "D:/Jarvis_System/cloud_bot/exports/ultron_leads.xlsx"
KYIV_TZ = ZoneInfo("Europe/Kyiv")

logging.basicConfig(level=logging.INFO, format="%(asctime)s [ULTRON] %(message)s")

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()
ai_client = genai.Client(api_key=GEMINI_KEY) if GEMINI_KEY else None

paused_users = set()
awaiting_lead = set()

def load_prices() -> list[dict]:
    if not os.path.exists(CSV_PATH):
        return []
    with open(CSV_PATH, "r", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))

def format_prices_text() -> str:
    rows = load_prices()
    if not rows:
        return "Прайс тимчасово оновлюється. Натисніть «Написати керівнику»."
    lines = ["💼 <b>Тарифи та утримання Ultron AI:</b>\n"]
    for r in rows:
        lines.append(f"🔹 <b>{r.get('service','')}</b> — <b>{r.get('price','')}</b>\n<i>{r.get('details','')}</i>\n")
    return "\n".join(lines)

def main_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="👋 Хто ми і що робимо", callback_data="u_about")],
        [InlineKeyboardButton(text="💳 Тарифи та утримання", callback_data="u_prices")],
        [InlineKeyboardButton(text="🧮 Калькулятор вигоди", web_app=WebAppInfo(url="https://.github.io//calc.html"))],
        [InlineKeyboardButton(text="🚀 Спробувати 7 днів за $0", callback_data="u_trial")],
        [InlineKeyboardButton(text="👨‍💻 Написати керівнику", callback_data="u_handoff")]
    ])

def save_lead_excel(user: types.User, details: str):
    os.makedirs(os.path.dirname(LEADS_XLSX), exist_ok=True)
    if os.path.exists(LEADS_XLSX):
        wb = openpyxl.load_workbook(LEADS_XLSX)
        ws = wb.active
    else:
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Заявки Ultron"
        ws.append(["Дата та час", "Telegram ID", "Юзернейм", "Ім'я", "Заявка / Контакт"])
    now_str = datetime.now(KYIV_TZ).strftime("%Y-%m-%d %H:%M:%S")
    ws.append([now_str, user.id, f"@{user.username}" if user.username else "-", user.full_name, details])
    wb.save(LEADS_XLSX)

async def trigger_handoff(user: types.User, reason: str, chat_id: int):
    paused_users.add(user.id)
    awaiting_lead.discard(user.id)
    await bot.send_message(
        chat_id,
        "👨‍💻 <b>Підключаю керівника проєкту до діалогу.</b>\nAI-помічник поставлений на паузу. Очікуйте відповідь найближчим часом!",
        parse_mode="HTML"
    )
    if ADMIN_ID:
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="▶️ Повернути AI-бота в діалог", callback_data=f"resume_{user.id}")]
        ])
        uname = f"@{user.username}" if user.username else f"ID: {user.id}"
        await bot.send_message(
            ADMIN_ID,
            f"🚨 <b>[HANDOFF — ULTRON]</b>\nКлієнт: {user.full_name} ({uname})\nПричина: {reason}",
            parse_mode="HTML",
            reply_markup=kb
        )

@dp.message(CommandStart())
async def cmd_start(message: types.Message):
    paused_users.discard(message.from_user.id)
    awaiting_lead.discard(message.from_user.id)
    text = (
        "Вітаю! Я <b>Ultron AI</b> — ваш цифровий адміністратор 24/7 для бізнесу.\n\n"
        "Оберіть кнопку нижче, щоб дізнатися хто ми, чим корисні, або просто напишіть своє запитання:"
    )
    await message.answer(text, parse_mode="HTML", reply_markup=main_kb())

@dp.message(Command("export"))
async def cmd_export(message: types.Message):
    if message.from_user.id != ADMIN_ID:
        return
    if not os.path.exists(LEADS_XLSX):
        await message.answer("📭 Заявок у Excel поки немає.")
        return
    await message.answer_document(FSInputFile, WebAppInfo(LEADS_XLSX), caption="📊 Актуальна база заявок Ultron AI")

@dp.callback_query(F.data == "u_about")
async def cb_about(call: types.CallbackQuery):
    awaiting_lead.discard(call.from_user.id)
    await call.answer()
    text = (
        "👋 <b>Хто ми і що ми робимо:</b>\n\n"
        "Ми — українська команда розробників зі Львова (працюємо офіційно на ФОП, з рахунком та актами).\n\n"
        "<b>Що ми створюємо:</b>\n"
        "Розумних AI-адміністраторів для стоматологій, медцентрів, б'юті-студій та СТО, які замінюють рутину в месенджерах (Telegram, Viber, Сайт).\n\n"
        "<b>Як це допомагає вашому бізнесу:</b>\n"
        "• <b>Жодного втраченого клієнта:</b> бот відповідає за 3 секунди ввечері, у вихідні та коли адміністратор зайнятий.\n"
        "• <b>Суворо по вашому прайсу (3 рівні захисту):</b> бот не вигадує цін і не ставить діагнозів — бере цифри з вашої бази, а нестандартні питання миттєво передає живому адміну.\n"
        "• <b>Повний порядок у записах:</b> сам підбирає вільний час, записує клієнта в таблицю/CRM, нагадує про візит і відсікає спам."
    )
    kb_c = ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="📱 Надіслати мій номер", request_contact=True)],[KeyboardButton(text="⬅️ Назад")]], resize_keyboard=True, one_time_keyboard=True); await call.message.answer("🚀 <b>Тест 7 днів за 0$:</b>\nНатисніть кнопку внизу або напишіть телефон / нік:", parse_mode="HTML", reply_markup=kb_c); return; await call.message.answer(text, parse_mode="HTML", reply_markup=main_kb())

@dp.callback_query(F.data == "u_prices")
async def cb_prices(call: types.CallbackQuery):
    awaiting_lead.discard(call.from_user.id)
    await call.answer()
    kb_c = ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="📱 Надіслати мій номер", request_contact=True)],[KeyboardButton(text="⬅️ Назад")]], resize_keyboard=True, one_time_keyboard=True); await call.message.answer("🚀 <b>Тест 7 днів за 0$:</b>\nНатисніть кнопку внизу або напишіть телефон / нік:", parse_mode="HTML", reply_markup=kb_c); return; await call.message.answer(format_prices_text(), parse_mode="HTML", reply_markup=main_kb())

@dp.callback_query(F.data == "u_trial")
async def cb_trial(call: types.CallbackQuery):
    await call.answer()
    awaiting_lead.add(call.from_user.id)
    kb_c = ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="📱 Надіслати мій номер", request_contact=True)],[KeyboardButton(text="⬅️ Назад")]], resize_keyboard=True, one_time_keyboard=True); await call.message.answer("🚀 <b>Тест 7 днів за 0$:</b>\nНатисніть кнопку внизу або напишіть телефон / нік:", parse_mode="HTML", reply_markup=kb_c); return; await call.message.answer(
        "🚀 <b>Запуск безкоштовного тесту на 7 днів ($0):</b>\n\n"
        "Напишіть одним повідомленням <b>назву вашого закладу, сферу та номер телефону (або нік)</b> — ми налаштуємо бота під ваш прайс і запустимо тест.",
        parse_mode="HTML"
    )

@dp.callback_query(F.data == "u_handoff")
async def cb_handoff(call: types.CallbackQuery):
    await call.answer()
    await trigger_handoff(call.from_user, "Клієнт натиснув кнопку зв'язку з керівником", call.message.chat.id)

@dp.callback_query(F.data.startswith("resume_"))
async def cb_resume(call: types.CallbackQuery):
    if call.from_user.id != ADMIN_ID:
        return
    uid = int(call.data.split("_")[1])
    paused_users.discard(uid)
    await call.answer("AI-бота повернуто!")
    await call.message.edit_text(call.message.text + "\n\n✅ <b>AI-бот знову активний для цього клієнта.</b>", parse_mode="HTML")

@dp.message(F.contact)
async def on_c(m: types.Message):
    awaiting_lead.discard(m.from_user.id); save_lead_excel(m.from_user, m.contact.phone_number)
    if ADMIN_ID: await bot.send_message(ADMIN_ID, f"🔥 ЗАЯВКА (ULTRON): {m.from_user.full_name} — {m.contact.phone_number}")
    await m.answer("✅ Отримав! Зв'яжуся найближчим часом.", reply_markup=ReplyKeyboardRemove()); await m.answer("Меню:", reply_markup=main_kb())

@dp.message(F.text == "⬅️ Назад")
async def on_b(m: types.Message):
    awaiting_lead.discard(m.from_user.id); await m.answer("Меню:", reply_markup=ReplyKeyboardRemove()); await m.answer("Оберіть розділ:", reply_markup=main_kb())

@dp.message(F.text)
async def handle_text(message: types.Message):
    uid = message.from_user.id
    user_text = message.text.strip()

    if uid in awaiting_lead:
        awaiting_lead.discard(uid)
        save_lead_excel(message.from_user, user_text)
        await message.answer(
            "✅ <b>Заявку прийнято!</b> Керівник проєкту зв'яжеться з вами найближчим часом для запуску тесту.",
            parse_mode="HTML",
            reply_markup=main_kb()
        )
        if ADMIN_ID:
            uname = f"@{message.from_user.username}" if message.from_user.username else f"ID: {uid}"
            await bot.send_message(
                ADMIN_ID,
                f"🔥 <b>НОВА ЗАЯВКА НА ТЕСТ (ULTRON):</b>\nВід: {message.from_user.full_name} ({uname})\nДані: {user_text}",
                parse_mode="HTML"
            )
        return

    if uid in paused_users:
        return

    if not ai_client:
        await trigger_handoff(message.from_user, "Не налаштовано GEMINI_API_KEY", message.chat.id)
        return

    prices_context = "\n".join([f"- {r.get('service')}: {r.get('price')} ({r.get('details')})" for r in load_prices()])
    sys_prompt = (
        "Ти — B2B-консультант проєкту Ultron AI (українська команда розробників зі Львова, офіційний ФОП; робимо AI-адміністраторів для стоматологій, б'юті-студій, медцентрів, СТО). "
        "Відповідай просто, ділово, стисло, українською мовою, без води. "
        "Базуй усі цифри, тарифи та умови ВИКЛЮЧНО на цьому прайсі:\n"
        f"{prices_context}\n\n"
        "ПРАВИЛА:\n"
        "1. Нічого не вигадуй поза прайсом. Не обіцяй знижок чи функцій, яких немає в списку.\n"
        "2. Якщо клієнт хоче обговорити індивідуальну розробку, поторгуватися, покликати людину або ставить питання поза прайсом — напиши ТІЛЬКИ тег [HANDOFF] без жодного іншого тексту."
    )

    try:
        resp = ai_client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=f"{sys_prompt}\n\nПитання клієнта: {user_text}"
        )
        reply = (resp.text or "").strip()
        if "[HANDOFF]" in reply or not reply:
            await trigger_handoff(message.from_user, f"Питання поза прайсом: {user_text}", message.chat.id)
        else:
            await message.answer(reply, reply_markup=main_kb())
    except Exception as e:
        logging.error(f"Gemini error: {e}")
        await trigger_handoff(message.from_user, "Технічний фолбек AI", message.chat.id)

async def main():
    logging.info("🚀 Ultron B2B (Оновлене меню + Excel) запущено!")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())



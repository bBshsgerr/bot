import asyncio
import os
import json
import time
import random
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

from aiogram import Bot, Dispatcher, types
from aiogram.contrib.fsm_storage.memory import MemoryStorage
from aiogram.dispatcher import FSMContext
from aiogram.dispatcher.filters.state import State, StatesGroup
from aiogram.types import (
    ChatPermissions, InlineKeyboardMarkup, InlineKeyboardButton, LabeledPrice
)


def run_dummy_server():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"Bot is alive")

        def do_HEAD(self):
            self.send_response(200)
            self.end_headers()

        def log_message(self, *args):
            pass

    port = int(os.environ.get("PORT", 8080))
    server = HTTPServer(('0.0.0.0', port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()


# ============================================================
# БОТ: XTR, админ, наказания, тег, 🎰 777
# ============================================================
TOKEN = os.environ.get("BOT_TOKEN_2") or os.environ.get("BOT_TOKEN")
ADMIN_ID = int(os.environ.get("ADMIN_ID", 8716054749))

BALANCES_FILE = "balances.json"
PENDING_FILE = "pending_payments.json"
LOCKS_FILE = "locks.json"
TAGS_FILE = "tags.json"

JACKPOT_COOLDOWN = 60
JACKPOT_REWARD = 100

bot = Bot(token=TOKEN)
storage = MemoryStorage()
dp = Dispatcher(bot, storage=storage)

balances = {}
pending_payments = {}
active_locks = {}
tags = {}
jackpot_last = {}


def log(*args):
    print(f"[{time.strftime('%H:%M:%S')}]", *args, flush=True)


def load_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save_json(path, data):
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception as e:
        log(f"save {path} fail:", e)


balances = load_json(BALANCES_FILE, {})
pending_payments = load_json(PENDING_FILE, {})
active_locks = load_json(LOCKS_FILE, {})
tags = load_json(TAGS_FILE, {})


def save_balances(): save_json(BALANCES_FILE, balances)
def save_pending(): save_json(PENDING_FILE, pending_payments)
def save_locks(): save_json(LOCKS_FILE, active_locks)
def save_tags(): save_json(TAGS_FILE, tags)


class TagCreate(StatesGroup):
    value = State()


ACTIONS = {
    "mute_15": {"price": 20,  "seconds": 900,  "action": "МУТ 15 МИН",  "emoji": "🔇", "tag": "#мут15"},
    "mute_30": {"price": 40,  "seconds": 1800, "action": "МУТ 30 МИН",  "emoji": "🔇", "tag": "#мут30"},
    "mute_60": {"price": 70,  "seconds": 3600, "action": "МУТ 1 ЧАС",   "emoji": "🤫", "tag": "#мут60"},
    "ban_15":  {"price": 35,  "seconds": 900,  "action": "БАН 15 МИН", "emoji": "🚪", "tag": "#бан15"},
    "ban_30":  {"price": 50,  "seconds": 1800, "action": "БАН 30 МИН", "emoji": "🚪", "tag": "#бан30"},
    "ban_60":  {"price": 75,  "seconds": 3600, "action": "БАН 1 ЧАС",  "emoji": "💨", "tag": "#бан60"},
    "unmute":  {"price": 50,  "seconds": 0,    "action": "РАЗМУТ",     "emoji": "🔊", "tag": "#размут", "special": "unmute"},
    "unban":   {"price": 75,  "seconds": 0,    "action": "РАЗБАН",     "emoji": "🔓", "tag": "#разбан", "special": "unban"},
    "avatar":  {"price": 130, "seconds": 0,    "action": "СМЕНИТЬ АВАТАРКУ ЧАТА", "emoji": "🖼", "tag": "#аватар", "special": "avatar"},
    "title":   {"price": 140, "seconds": 0,    "action": "СМЕНИТЬ НАЗВАНИЕ ЧАТА", "emoji": "✏️", "tag": "#название", "special": "title"},
    "lock_15": {"price": 70,  "seconds": 900,  "action": "БЛОК ЧАТА 15 МИН", "emoji": "🔒", "tag": "#блок15", "special": "lock"},
    "lock_30": {"price": 100, "seconds": 1800, "action": "БЛОК ЧАТА 30 МИН", "emoji": "🔒", "tag": "#блок30", "special": "lock"},
    "lock_60": {"price": 150, "seconds": 3600, "action": "БЛОК ЧАТА 1 ЧАС",  "emoji": "🔒", "tag": "#блок60", "special": "lock"},
    "tag":     {"price": 1,   "seconds": 0,    "action": "КУПИТЬ ТЕГ", "emoji": "🏷", "tag": "#тег", "special": "tag"},
}


async def notify_admin(text: str):
    try:
        await bot.send_message(ADMIN_ID, text)
    except Exception as e:
        log("notify_admin fail:", e)


@dp.message_handler(commands=["gadmin"])
async def gadmin(message: types.Message):
    if message.from_user.id != ADMIN_ID:
        await message.answer("❌ Ты не админ.")
        return
    args = message.text.split()
    if len(args) < 2:
        await message.answer("❌ Формат: /gadmin <ID> [кол-во]")
        return
    target_id = args[1]
    amount = int(args[2]) if len(args) >= 3 and args[2].lstrip('-').isdigit() else 1000
    balances[target_id] = balances.get(target_id, 0) + amount
    save_balances()
    await message.answer(f"✅ Начислено {amount} ★ пользователю {target_id}")
    await notify_admin(f"⭐ /gadmin: начислено {amount} ★ пользователю {target_id}")


@dp.message_handler(commands=['start'])
async def cmd_start(message: types.Message):
    uid = str(message.from_user.id)
    if uid not in balances:
        balances[uid] = 0
        save_balances()
    buttons = []
    for key, data in ACTIONS.items():
        buttons.append([InlineKeyboardButton(
            text=f"{data['emoji']} {data['action']} — {data['price']} ★",
            callback_data=key
        )])
    markup = InlineKeyboardMarkup(inline_keyboard=buttons)
    await message.answer(
        f"ДАРОВА\nУ тя баланс: {balances.get(uid, 0)} ★\n\nВыбирай кнопку.",
        reply_markup=markup
    )


@dp.callback_query_handler(lambda c: c.data in ACTIONS, state="*")
async def buy_action(call: types.CallbackQuery):
    key = call.data
    data = ACTIONS[key]
    chat_id = call.message.chat.id
    uid = str(call.from_user.id)
    price = data["price"]

    if balances.get(uid, 0) >= price:
        balances[uid] -= price
        save_balances()
        await call.answer(f"✅ Списано {price} ★ с баланса", show_alert=True)
        await after_payment(uid, chat_id, key, price)
        return

    await bot.send_invoice(
        chat_id=chat_id,
        title=data['action'],
        description=f"Тег: {data['tag']}",
        payload=f"action:{key}:{chat_id}:{uid}",
        provider_token="",
        currency="XTR",
        prices=[LabeledPrice(label=data['action'], amount=price)],
        start_parameter="buy_action"
    )
    await call.answer()


@dp.pre_checkout_query_handler(lambda q: True)
async def pre_checkout(query: types.PreCheckoutQuery):
    await bot.answer_pre_checkout_query(query.id, ok=True)


@dp.message_handler(content_types=types.ContentType.SUCCESSFUL_PAYMENT)
async def successful_payment(message: types.Message):
    payload = message.successful_payment.invoice_payload
    amount = message.successful_payment.total_amount
    uid = str(message.from_user.id)

    try:
        _, key, chat_id_str, uid_str = payload.split(":")
    except Exception as e:
        log("payload parse fail:", e)
        await message.answer("❌ Ошибка платежа.")
        return

    await message.answer(f"✅ Оплачено {amount} ★ (XTR)")
    await notify_admin(
        f"💳 ЛОГ ОПЛАТЫ XTR\n"
        f"Пользователь: {message.from_user.first_name} (@{message.from_user.username or '—'}, id={uid})\n"
        f"Чат: {chat_id_str}\n"
        f"Действие: {key} за {amount} ★"
    )
    await after_payment(uid_str, int(chat_id_str), key, amount)


async def after_payment(uid: str, chat_id: int, key: str, amount: int):
    data = ACTIONS[key]
    special = data.get("special")
    chat_id_str = str(chat_id)

    if special == "lock":
        until = time.time() + data["seconds"]
        active_locks[chat_id_str] = {"until": until, "tag": data["tag"]}
        save_locks()
        try:
            await bot.set_chat_permissions(
                chat_id,
                ChatPermissions(
                    can_send_messages=False, can_send_media_messages=False,
                    can_send_other_messages=False, can_add_web_page_previews=False
                )
            )
            await bot.send_message(chat_id, f"🔒 {data['action']}. {data['tag']}")
        except Exception as e:
            log("lock fail:", e)
        return

    if special == "tag":
        pending_payments[f"tag:{uid}"] = "tag"
        save_pending()
        await bot.send_message(chat_id, "🏷 Введи свой тег (до 16 символов):")
        await TagCreate.value.set()
        return

    if special == "avatar":
        pending_payments[f"avatar:{chat_id_str}:{uid}"] = "avatar"
        save_pending()
        await bot.send_message(chat_id, "🖼 Пришли фото для аватарки чата.")
        return

    if special == "title":
        pending_payments[f"title:{chat_id_str}:{uid}"] = "title"
        save_pending()
        await bot.send_message(chat_id, "✏️ Напиши новое название чата.")
        return

    pending_payments[f"{chat_id_str}:{uid}"] = key
    save_pending()
    await bot.send_message(chat_id, "📌 Сделай РЕПЛАЙ на сообщение цели.")


# --- 🎰 СЛОТ ---
@dp.message_handler(content_types=types.ContentType.DICE)
async def slot_handler(message: types.Message):
    dice = message.dice
    if dice.emoji != "🎰":
        return

    if dice.value == 64:  # 777
        uid = str(message.from_user.id)
        chat_id = str(message.chat.id)
        key = f"{chat_id}:{uid}"
        now = time.time()

        if now - jackpot_last.get(key, 0) >= JACKPOT_COOLDOWN:
            jackpot_last[key] = now
            balances[uid] = balances.get(uid, 0) + JACKPOT_REWARD
            save_balances()
            await message.reply(
                f"🎰 {message.from_user.mention} выбил 777 и получает приз! +{JACKPOT_REWARD} ★"
            )
            await notify_admin(
                f"🎰 ЛОГ 777 (слот)\n"
                f"Пользователь: {message.from_user.first_name} (@{message.from_user.username or '—'}, id={uid})\n"
                f"Чат: {chat_id}\n"
                f"Начислено: {JACKPOT_REWARD} ★"
            )


# --- ТЕКСТ: наказания по реплаю ---
@dp.message_handler(content_types=types.ContentType.TEXT)
async def handle_all(message: types.Message, state: FSMContext):
    if message.text and message.text.startswith('/'):
        return

    chat_id = str(message.chat.id)
    uid = str(message.from_user.id)
    key_reply = f"{chat_id}:{uid}"

    if message.reply_to_message and message.reply_to_message.from_user and key_reply in pending_payments:
        action_key = pending_payments.pop(key_reply)
        save_pending()
        data = ACTIONS[action_key]
        target = message.reply_to_message.from_user
        special = data.get("special")

        try:
            if special == "unmute":
                await bot.restrict_chat_member(
                    message.chat.id, target.id,
                    permissions=ChatPermissions(
                        can_send_messages=True, can_send_media_messages=True,
                        can_send_other_messages=True, can_add_web_page_previews=True
                    )
                )
                await message.answer(f"🔊 {target.first_name} размучен. {data['tag']}")
            elif special == "unban":
                await bot.unban_chat_member(message.chat.id, target.id)
                await message.answer(f"🔓 {target.first_name} разбанен. {data['tag']}")
            elif data["action"].startswith("МУТ"):
                until = int(time.time()) + data["seconds"]
                await bot.restrict_chat_member(
                    message.chat.id, target.id,
                    permissions=ChatPermissions(can_send_messages=False),
                    until_date=until
                )
                await message.answer(f"{data['emoji']} {target.first_name} {data['action']}. {data['tag']}")
            elif data["action"].startswith("БАН"):
                until = int(time.time()) + data["seconds"]
                await bot.ban_chat_member(message.chat.id, target.id, until_date=until)
                await message.answer(f"{data['emoji']} {target.first_name} {data['action']}. {data['tag']}")
        except Exception as e:
            log("punish error:", e)
            await message.answer(f"❌ Ошибка: {e}")
        return


@dp.message_handler(state=TagCreate.value)
async def tag_value(message: types.Message, state: FSMContext):
    uid = str(message.from_user.id)
    value = (message.text or "").strip()
    if not value or len(value) > 16:
        await message.answer("❌ Тег 1–16 символов. Ещё раз:")
        return
    tags[uid] = value
    save_tags()
    await state.finish()
    await message.answer(f"✅ Тег сохранён: «{value}»")
    await notify_admin(f"🏷 ЛОГ ТЕГА\nПользователь: id={uid}\nТег: «{value}»")


@dp.message_handler(commands=["me"])
async def cmd_me(message: types.Message):
    uid = str(message.from_user.id)
    await message.answer(f"👤 Профиль:\nID: {uid}\nБаланс: {balances.get(uid, 0)} ★\nТег: {tags.get(uid, '—')}")


@dp.message_handler(content_types=types.ContentType.PHOTO)
async def photo_handler(message: types.Message):
    chat_id = str(message.chat.id)
    uid = str(message.from_user.id)
    k = f"avatar:{chat_id}:{uid}"
    if k in pending_payments:
        pending_payments.pop(k)
        save_pending()
        photo = message.photo[-1]
        file = await bot.get_file(photo.file_id)
        file_path = f"avatar_{chat_id}.jpg"
        await bot.download_file(file.file_path, file_path)
        with open(file_path, "rb") as f:
            await bot.set_chat_photo(message.chat.id, photo=types.InputFile(f))
        await message.answer("🖼 Аватарка изменена. #аватар")
        await notify_admin(f"🖼 ЛОГ АВАТАРКИ\nЧат: {chat_id}\nПользователь: id={uid}")


@dp.message_handler(lambda m: m.text and not m.text.startswith('/') and not m.text.isdigit())
async def title_handler(message: types.Message):
    chat_id = str(message.chat.id)
    uid = str(message.from_user.id)
    k = f"title:{chat_id}:{uid}"
    if k in pending_payments:
        pending_payments.pop(k)
        save_pending()
        await bot.set_chat_title(message.chat.id, message.text[:255])
        await message.answer("✏️ Название чата изменено. #название")
        await notify_admin(f"✏️ ЛОГ НАЗВАНИЯ\nЧат: {chat_id}\nНовое: {message.text[:255]}")


async def timer_loop():
    while True:
        try:
            now = time.time()
            for chat_id, lock in list(active_locks.items()):
                if now >= lock["until"]:
                    try:
                        await bot.set_chat_permissions(
                            int(chat_id),
                            ChatPermissions(
                                can_send_messages=True, can_send_media_messages=True,
                                can_send_other_messages=True, can_add_web_page_previews=True
                            )
                        )
                        await bot.send_message(int(chat_id), f"🔓 Блокировка чата снята. {lock.get('tag','')}")
                    except Exception as e:
                        log("unlock fail:", e)
                    del active_locks[chat_id]
                    save_locks()
        except Exception as e:
            log("timer error:", e)
        await asyncio.sleep(1)


async def main():
    log("Bot starting...")
    asyncio.create_task(timer_loop())
    await dp.start_polling()


if __name__ == '__main__':
    run_dummy_server()
    asyncio.run(main())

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


# --- Фейковый веб-сервер для Render ---
def run_dummy_server():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"Bots are alive")

        def do_HEAD(self):
            self.send_response(200)
            self.end_headers()

        def log_message(self, *args):
            pass

    port = int(os.environ.get("PORT", 8080))
    server = HTTPServer(('0.0.0.0', port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()


# ============================================================
# БОТ 1: случайные фразы
# ============================================================
bot1 = Bot(token=os.environ["BOT_TOKEN_1"])
dp1 = Dispatcher(bot1)

PHRASES = [
    "ГОЙДА",
    "ZOV",
    "SVO",
    "Я ПАТРИОТ СУКА",
]


@dp1.message_handler(content_types=types.ContentType.TEXT)
async def bot1_reply(message: types.Message):
    if message.text and message.text.startswith('/'):
        return
    await message.reply(random.choice(PHRASES))


# ============================================================
# БОТ 2: звёзды, ивенты, наказания, теги
# ============================================================
TOKEN = os.environ["BOT_TOKEN_2"]
ADMIN_ID = int(os.environ.get("ADMIN_ID", 8716054749))
DATA_FILE = "balances.json"
EVENTS_FILE = "events.json"
PENDING_FILE = "pending_events.json"
PENDING_ACTIONS_FILE = "pending_actions.json"
LOCKS_FILE = "locks.json"
TAGS_FILE = "tags.json"

bot = Bot(token=TOKEN)
storage = MemoryStorage()
dp = Dispatcher(bot, storage=storage)

balances = {}
active_events = {}
pending_actions = {}
pending_events = {}
active_locks = {}
tags = {}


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


def load_data():
    global balances, active_events, pending_events, pending_actions, active_locks, tags
    balances = load_json(DATA_FILE, {})
    active_events = load_json(EVENTS_FILE, {})
    pending_events = load_json(PENDING_FILE, {})
    pending_actions = load_json(PENDING_ACTIONS_FILE, {})
    active_locks = load_json(LOCKS_FILE, {})
    tags = load_json(TAGS_FILE, {})


def save_balances():
    save_json(DATA_FILE, balances)


def save_events():
    save_json(EVENTS_FILE, active_events)


def save_pending():
    save_json(PENDING_FILE, pending_events)


def save_pending_actions():
    save_json(PENDING_ACTIONS_FILE, pending_actions)


def save_locks():
    save_json(LOCKS_FILE, active_locks)


def save_tags():
    save_json(TAGS_FILE, tags)


load_data()


class EventCreate(StatesGroup):
    name = State()
    cost = State()
    duration = State()


class TagCreate(StatesGroup):
    value = State()


# --- ЦЕНЫ И ДЕЙСТВИЯ (1 звезда = 1 Telegram Star) ---
ACTIONS = {
    # Муты
    "mute_15": {"price": 20,  "seconds": 900,  "action": "МУТ 15 МИН",  "emoji": "🔇", "tag": "#мут15"},
    "mute_30": {"price": 40,  "seconds": 1800, "action": "МУТ 30 МИН",  "emoji": "🔇", "tag": "#мут30"},
    "mute_60": {"price": 70,  "seconds": 3600, "action": "МУТ 1 ЧАС",   "emoji": "🤫", "tag": "#мут60"},

    # Баны
    "ban_15":  {"price": 35,  "seconds": 900,  "action": "БАН 15 МИН", "emoji": "🚪", "tag": "#бан15"},
    "ban_30":  {"price": 50,  "seconds": 1800, "action": "БАН 30 МИН", "emoji": "🚪", "tag": "#бан30"},
    "ban_60":  {"price": 75,  "seconds": 3600, "action": "БАН 1 ЧАС",  "emoji": "💨", "tag": "#бан60"},

    # Размут / разбан
    "unmute":  {"price": 50,  "seconds": 0,    "action": "РАЗМУТ",     "emoji": "🔊", "tag": "#размут", "special": "unmute"},
    "unban":   {"price": 75,  "seconds": 0,    "action": "РАЗБАН",     "emoji": "🔓", "tag": "#разбан", "special": "unban"},

    # Настройки чата
    "avatar":  {"price": 130, "seconds": 0,    "action": "СМЕНИТЬ АВАТАРКУ ЧАТА", "emoji": "🖼", "tag": "#аватар", "special": "avatar"},
    "title":   {"price": 140, "seconds": 0,    "action": "СМЕНИТЬ НАЗВАНИЕ ЧАТА", "emoji": "✏️", "tag": "#название", "special": "title"},

    # Блокировка чата
    "lock_15": {"price": 70,  "seconds": 900,  "action": "БЛОК ЧАТА 15 МИН", "emoji": "🔒", "tag": "#блок15", "special": "lock"},
    "lock_30": {"price": 100, "seconds": 1800, "action": "БЛОК ЧАТА 30 МИН", "emoji": "🔒", "tag": "#блок30", "special": "lock"},
    "lock_60": {"price": 150, "seconds": 3600, "action": "БЛОК ЧАТА 1 ЧАС",  "emoji": "🔒", "tag": "#блок60", "special": "lock"},

    # Тег
    "tag":     {"price": 1,   "seconds": 0,    "action": "КУПИТЬ ТЕГ", "emoji": "🏷", "tag": "#тег", "special": "tag"},
}


def mention(event):
    if event.get("leader_username"):
        return f"@{event['leader_username']}"
    return event.get("leader_name") or "кто-то"


async def notify_admin(text: str):
    try:
        await bot.send_message(ADMIN_ID, text)
    except Exception as e:
        log("notify_admin fail:", e)


# --- КОМАНДА ДЛЯ АДМИНА (НАЧИСЛЕНИЕ) ---
@dp.message_handler(commands=["givestars"])
async def give_stars(message: types.Message):
    if message.from_user.id != ADMIN_ID:
        await message.answer(f"❌ Ты не админ. Твой ID: {message.from_user.id}")
        return

    args = message.text.split()
    if len(args) != 3:
        await message.answer("❌ Формат: /givestars <ID> <кол-во звёзд>")
        return

    try:
        target_id = args[1]
        amount = int(args[2])
        if amount <= 0:
            raise ValueError
    except (IndexError, ValueError):
        await message.answer("❌ Ошибка формата.")
        return

    balances[target_id] = balances.get(target_id, 0) + amount
    save_balances()
    await message.answer(f"✅ Начислено {amount} ★ пользователю {target_id}")


# --- СТАРТ / МАГАЗИН ---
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
    buttons.append([InlineKeyboardButton(text="💳 Пополнить баланс", callback_data="topup")])

    markup = InlineKeyboardMarkup(inline_keyboard=buttons)

    await message.answer(
        f"ДАРОВА\nУ тя бабок: {balances.get(uid, 0)} ★\n\n"
        f"Выбирай наказание, тег или пополни баланс.",
        reply_markup=markup
    )


# --- ПОПОЛНЕНИЕ ЧЕРЕЗ XTR ---
class TopupStates(StatesGroup):
    amount = State()


@dp.callback_query_handler(lambda c: c.data == "topup", state="*")
async def cb_topup(call: types.CallbackQuery, state: FSMContext):
    await TopupStates.amount.set()
    await call.message.answer("💳 Сколько звёзд купить? Введи число (например 100).")
    await call.answer()


@dp.message_handler(state=TopupStates.amount)
async def topup_amount(message: types.Message, state: FSMContext):
    try:
        amount = int(message.text)
        if amount <= 0:
            raise ValueError
    except Exception:
        await message.answer("❌ Нужно положительное число. Ещё раз:")
        return
    await state.finish()

    await bot.send_invoice(
        chat_id=message.chat.id,
        title=f"Пополнение {amount} ★",
        description=f"Покупка {amount} звёзд для наказаний",
        payload=f"topup:{amount}",
        provider_token="",
        currency="XTR",
        prices=[LabeledPrice(label=f"{amount} звёзд", amount=amount)],
        start_parameter="topup"
    )


@dp.pre_checkout_query_handler(lambda q: True)
async def pre_checkout(query: types.PreCheckoutQuery):
    await bot.answer_pre_checkout_query(query.id, ok=True)


@dp.message_handler(content_types=types.ContentType.SUCCESSFUL_PAYMENT)
async def successful_payment(message: types.Message):
    uid = str(message.from_user.id)
    amount = message.successful_payment.total_amount
    balances[uid] = balances.get(uid, 0) + amount
    save_balances()
    await message.answer(f"✅ Оплачено {amount} ★. Баланс: {balances[uid]} ★")
    await notify_admin(
        f"💳 ЛОГ ПОПОЛНЕНИЯ\n"
        f"Пользователь: {message.from_user.first_name} (@{message.from_user.username or '—'}, id={uid})\n"
        f"Сумма: {amount} ★"
    )


# --- СОЗДАНИЕ ИВЕНТА ---
@dp.message_handler(commands=['event'])
async def cmd_event(message: types.Message):
    if message.from_user.id != ADMIN_ID:
        return
    if message.chat.type != "private":
        await message.answer("❌ Создавать ивент можно только в личке с ботом.")
        return

    await EventCreate.name.set()
    await message.answer("🎮 Создание ивента.\n\nШаг 1/3: Введи НАЗВАНИЕ ивента.")


@dp.message_handler(state=EventCreate.name)
async def ev_name(message: types.Message, state: FSMContext):
    name = (message.text or "").strip()
    if not name:
        await message.answer("❌ Пустое название. Введи ещё раз:")
        return
    await state.update_data(name=name)
    await message.answer(f"✅ Название: {name}\n\nШаг 2/3: Стоимость ВХОДА в ★ (число).")
    await EventCreate.cost.set()


@dp.message_handler(state=EventCreate.cost)
async def ev_cost(message: types.Message, state: FSMContext):
    try:
        cost = int(message.text)
        if cost <= 0:
            raise ValueError
    except (ValueError, TypeError):
        await message.answer("❌ Нужно положительное число. Ещё раз:")
        return
    await state.update_data(cost=cost)
    await message.answer(f"✅ Вход: {cost} ★\n\nШаг 3/3: Время удержания в СЕКУНДАХ (например 60).")
    await EventCreate.duration.set()


@dp.message_handler(state=EventCreate.duration)
async def ev_duration(message: types.Message, state: FSMContext):
    try:
        duration = int(message.text)
        if duration <= 0:
            raise ValueError
    except (ValueError, TypeError):
        await message.answer("❌ Нужно положительное число секунд. Ещё раз:")
        return

    data = await state.get_data()
    name, cost = data.get("name"), data.get("cost")
    await state.finish()

    pending_events[str(ADMIN_ID)] = {
        "name": name,
        "cost": cost,
        "duration": duration,
    }
    save_pending()

    await message.answer(
        f"🎉 Ивент «{name}» готов!\n\n"
        f"💰 Вход: {cost} ★\n"
        f"⏱ Время: {duration} сек\n\n"
        f"Теперь отправь /start_event в НУЖНОЙ ГРУППЕ."
    )


@dp.message_handler(commands=['start_event'])
async def cmd_start_event(message: types.Message):
    if message.from_user.id != ADMIN_ID:
        return
    if message.chat.type not in ("group", "supergroup"):
        await message.answer("❌ Запускать ивент можно только в группе.")
        return

    chat_id = str(message.chat.id)
    if chat_id in active_events:
        await message.answer("❌ В этом чате уже идёт ивент.")
        return

    pending = pending_events.get(str(ADMIN_ID))
    if not pending:
        await message.answer("❌ Нет готового ивента. Создай его в ЛС через /event.")
        return

    active_events[chat_id] = {
        "name": pending["name"],
        "cost": pending["cost"],
        "duration": pending["duration"],
        "leader_id": None,
        "leader_name": None,
        "leader_username": None,
        "start_time": 0,
        "warning_sent": False,
    }
    save_events()
    pending_events.pop(str(ADMIN_ID), None)
    save_pending()

    markup = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🛑 Остановить ивент", callback_data="stop_event")]
    ])
    await message.answer(
        f"🔥 ИВЕНТ «{pending['name']}» ЗАПУЩЕН! 🔥\n\n"
        f"💰 Вход: {pending['cost']} ★\n"
        f"⏱ Удерживай лидерство {pending['duration']} сек.\n\n"
        f"Пишите в чат, чтобы перехватить лидерство!",
        reply_markup=markup
    )


@dp.message_handler(commands=['stop_event'])
async def cmd_stop_event(message: types.Message):
    if message.from_user.id != ADMIN_ID:
        return
    chat_id = str(message.chat.id)
    if chat_id in active_events:
        del active_events[chat_id]
        save_events()
        await message.answer("🛑 Ивент остановлен.")
    else:
        await message.answer("❌ Нет активного ивента.")


@dp.callback_query_handler(lambda c: c.data == "stop_event", state="*")
async def cb_stop_event(call: types.CallbackQuery):
    if call.from_user.id != ADMIN_ID:
        await call.answer("❌ Только админ.", show_alert=True)
        return
    chat_id = str(call.message.chat.id)
    if chat_id in active_events:
        del active_events[chat_id]
        save_events()
        await call.message.edit_text("🛑 Ивент остановлен.")
    else:
        await call.answer("❌ Уже не активен.", show_alert=True)


# --- ПОКУПКА ТЕГА (FSM) ---
@dp.callback_query_handler(lambda c: c.data == "tag", state="*")
async def cb_buy_tag(call: types.CallbackQuery, state: FSMContext):
    uid = str(call.from_user.id)
    bal = balances.get(uid, 0)
    if bal < 1:
        await call.answer("❌ Не хватает ★ (нужно 1)", show_alert=True)
        return

    balances[uid] = bal - 1
    save_balances()

    await call.message.edit_text("🏷 Введи свой тег (до 16 символов):")
    await TagCreate.value.set()
    await call.answer()


@dp.message_handler(state=TagCreate.value)
async def tag_value(message: types.Message, state: FSMContext):
    uid = str(message.from_user.id)
    value = (message.text or "").strip()
    if not value or len(value) > 16:
        await message.answer("❌ Тег должен быть 1–16 символов. Ещё раз:")
        return

    tags[uid] = value
    save_tags()
    await state.finish()

    await message.answer(f"✅ Тег сохранён: «{value}» (#тег)\nОн виден в сообщениях бота и в /me.")

    await notify_admin(
        f"🏷 ЛОГ ПОКУПКИ ТЕГА\n"
        f"Пользователь: {message.from_user.first_name} (@{message.from_user.username or '—'}, id={uid})\n"
        f"Купил тег: «{value}» за 1 ★"
    )


@dp.message_handler(commands=["me"])
async def cmd_me(message: types.Message):
    uid = str(message.from_user.id)
    tag = tags.get(uid, "—")
    await message.answer(
        f"👤 Твой профиль:\n"
        f"ID: {uid}\n"
        f"Баланс: {balances.get(uid, 0)} ★\n"
        f"Тег: {tag}"
    )


# --- ОБРАБОТКА СООБЩЕНИЙ ---
@dp.message_handler(content_types=types.ContentType.TEXT)
async def handle_all_messages(message: types.Message, state: FSMContext):
    if message.text and message.text.startswith('/'):
        return

    chat_id = message.chat.id
    user_id = message.from_user.id
    user_name = message.from_user.first_name or message.from_user.username or str(user_id)

    # --- Наказания (реплай) ---
    if message.reply_to_message and message.reply_to_message.from_user:
        key = f"{chat_id}:{user_id}"
        if key in pending_actions:
            action_data = pending_actions.pop(key)
            save_pending_actions()
            target = message.reply_to_message.from_user
            special = action_data.get("special")

            try:
                if special == "unmute":
                    await bot.restrict_chat_member(
                        chat_id, target.id,
                        permissions=ChatPermissions(
                            can_send_messages=True,
                            can_send_media_messages=True,
                            can_send_other_messages=True,
                            can_add_web_page_previews=True
                        )
                    )
                    await message.answer(f"🔊 {target.first_name} размучен. {action_data['tag']}")

                elif special == "unban":
                    await bot.unban_chat_member(chat_id, target.id)
                    await message.answer(f"🔓 {target.first_name} разбанен. {action_data['tag']}")

                elif action_data["action"].startswith("МУТ"):
                    until = int(time.time()) + action_data["seconds"]
                    await bot.restrict_chat_member(
                        chat_id, target.id,
                        permissions=ChatPermissions(can_send_messages=False),
                        until_date=until
                    )
                    await message.answer(f"{action_data['emoji']} {target.first_name} {action_data['action']}. {action_data['tag']}")

                elif action_data["action"].startswith("БАН"):
                    until = int(time.time()) + action_data["seconds"]
                    await bot.ban_chat_member(chat_id, target.id, until_date=until)
                    await message.answer(f"{action_data['emoji']} {target.first_name} {action_data['action']}. {action_data['tag']}")

            except Exception as e:
                log("punish error:", e)
                await message.answer(f"❌ Ошибка при наказании: {e}")

            return

    event = active_events.get(str(chat_id))
    if not event:
        return

    if event["leader_id"] != user_id:
        event["leader_id"] = user_id
        event["leader_name"] = user_name
        event["leader_username"] = message.from_user.username
        event["start_time"] = time.time()
        event["warning_sent"] = False
        save_events()
        await message.answer(f"💥 {mention(event)} СТАНОВИТСЯ ЛИДЕРОМ!")


# --- ФОТО ДЛЯ АВАТАРКИ ---
@dp.message_handler(content_types=types.ContentType.PHOTO)
async def photo_handler(message: types.Message):
    chat_id = message.chat.id
    user_id = message.from_user.id
    key = f"{chat_id}:{user_id}"

    if key in pending_actions:
        action_data = pending_actions.pop(key)
        save_pending_actions()

        if action_data.get("special") == "avatar":
            photo = message.photo[-1]
            file = await bot.get_file(photo.file_id)
            file_path = f"avatar_{chat_id}.jpg"
            await bot.download_file(file.file_path, file_path)
            with open(file_path, "rb") as f:
                await bot.set_chat_photo(chat_id, photo=types.InputFile(f))
            await message.answer(f"🖼 Аватарка чата изменена. {action_data['tag']}")
            await notify_admin(
                f"🖼 ЛОГ СМЕНЫ АВАТАРКИ\n"
                f"Чат: {chat_id}\n"
                f"Купил: {message.from_user.first_name} (@{message.from_user.username or '—'})\n"
                f"Цена: {action_data['price']} ★"
            )


# --- ТЕКСТ ДЛЯ НАЗВАНИЯ ЧАТА ---
@dp.message_handler(lambda m: m.text and not m.text.startswith('/') and not m.text.isdigit())
async def title_handler(message: types.Message):
    chat_id = message.chat.id
    user_id = message.from_user.id
    key = f"{chat_id}:{user_id}"

    if key in pending_actions:
        action_data = pending_actions.pop(key)
        save_pending_actions()

        if action_data.get("special") == "title":
            await bot.set_chat_title(chat_id, message.text[:255])
            await message.answer(f"✏️ Название чата изменено. {action_data['tag']}")
            await notify_admin(
                f"✏️ ЛОГ СМЕНЫ НАЗВАНИЯ\n"
                f"Чат: {chat_id}\n"
                f"Купил: {message.from_user.first_name} (@{message.from_user.username or '—'})\n"
                f"Новое название: {message.text[:255]}\n"
                f"Цена: {action_data['price']} ★"
            )


# --- ФОНОВЫЙ ТАЙМЕР ---
async def event_timer_loop():
    log("Timer loop started")
    while True:
        try:
            now = time.time()
            changed = False

            for chat_id, event in list(active_events.items()):
                if not event.get("leader_id"):
                    continue
                elapsed = now - event["start_time"]
                remaining = event["duration"] - elapsed

                if remaining <= 0:
                    winner_id = str(event["leader_id"])
                    prize = event["cost"]
                    balances[winner_id] = balances.get(winner_id, 0) + prize
                    save_balances()

                    text = (
                        f"🏆 ПОБЕДА! 🏆\n"
                        f"{mention(event)} удержал лидерство {event['duration']} сек!\n"
                        f"Награда: {prize} ★ зачислена на баланс!"
                    )
                    try:
                        await bot.send_message(int(chat_id), text)
                    except Exception as e:
                        log("send win fail:", e)

                    del active_events[chat_id]
                    changed = True
                    continue

                if not event.get("warning_sent") and remaining <= 15:
                    event["warning_sent"] = True
                    changed = True
                    try:
                        await bot.send_message(
                            int(chat_id),
                            f"⏳ Осталось {int(remaining)} секунд, лидирует {mention(event)}!"
                        )
                    except Exception as e:
                        log("send warn fail:", e)

            if changed:
                save_events()

            # Лок чата
            for chat_id, lock in list(active_locks.items()):
                if now >= lock["until"]:
                    try:
                        await bot.set_chat_permissions(
                            int(chat_id),
                            ChatPermissions(
                                can_send_messages=True,
                                can_send_media_messages=True,
                                can_send_other_messages=True,
                                can_add_web_page_previews=True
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


# --- CALLBACK МАГАЗИНА ---
@dp.callback_query_handler(lambda c: c.data in ACTIONS and c.data != "tag", state="*")
async def buy_action(call: types.CallbackQuery):
    uid = str(call.from_user.id)
    chat_id = str(call.message.chat.id)
    key = f"{chat_id}:{uid}"
    data = ACTIONS[call.data]
    bal = balances.get(uid, 0)

    if bal < data["price"]:
        await call.answer(f"❌ Не хватает ★. Нужно {data['price']}, у тебя {bal}", show_alert=True)
        return

    balances[uid] = bal - data["price"]
    save_balances()

    pending_actions[key] = dict(data)
    save_pending_actions()

    hint = "Реплай на сообщение цели (мут/бан/размут/разбан)."
    if data.get("special") == "avatar":
        hint = "Пришли фото для аватарки."
    elif data.get("special") == "title":
        hint = "Напиши новое название чата."
    elif data.get("special") == "lock":
        hint = "Блокировка чата применена."

    await call.message.edit_text(
        f"✅ Куплено: {data['action']} ({data['price']} ★)\n"
        f"Тег: {data['tag']}\n\n{hint}"
    )

    await notify_admin(
        f"🛒 ЛОГ ПОКУПКИ\n"
        f"Пользователь: {call.from_user.first_name} (@{call.from_user.username or '—'}, id={uid})\n"
        f"Чат: {chat_id}\n"
        f"Купил: {data['action']} за {data['price']} ★"
    )

    if data.get("special") == "lock":
        until = time.time() + data["seconds"]
        active_locks[chat_id] = {"until": until, "tag": data["tag"]}
        save_locks()
        try:
            await bot.set_chat_permissions(
                int(chat_id),
                ChatPermissions(
                    can_send_messages=False,
                    can_send_media_messages=False,
                    can_send_other_messages=False,
                    can_add_web_page_previews=False
                )
            )
            await bot.send_message(int(chat_id), f"🔒 {data['action']}. {data['tag']}")
        except Exception as e:
            log("lock fail:", e)


# ============================================================
# ЗАПУСК ОБОИХ БОТОВ
# ============================================================
async def main():
    log("Bots starting...")
    asyncio.create_task(event_timer_loop())
    await asyncio.gather(
        dp1.start_polling(),
        dp.start_polling(),
    )


if __name__ == '__main__':
    run_dummy_server()
    asyncio.run(main())

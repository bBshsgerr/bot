import asyncio
import json
import time
import os
import random
from aiogram import Bot, Dispatcher, types
from aiogram.contrib.fsm_storage.memory import MemoryStorage
from aiogram.dispatcher import FSMContext
from aiogram.dispatcher.filters.state import State, StatesGroup
from aiogram.types import ChatPermissions, InlineKeyboardMarkup, InlineKeyboardButton

# --- НАСТРОЙКИ ---
TOKEN = os.environ.get("BOT_TOKEN", "")
ADMIN_ID = 8716054749
DATA_FILE = "balances.json"
EVENTS_FILE = "events.json"
PENDING_FILE = "pending_events.json"
PENDING_ACTIONS_FILE = "pending_actions.json"
CHANCE_FILE = "chance.json"

bot = Bot(token=TOKEN)
storage = MemoryStorage()
dp = Dispatcher(bot, storage=storage)

balances = {}
active_events = {}
pending_actions = {}
pending_events = {}
drop_percent = 0.2  # Шанс дропа по умолчанию (0.2% = 1 к 500)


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
    global balances, active_events, pending_events, pending_actions, drop_percent
    balances = load_json(DATA_FILE, {})
    active_events = load_json(EVENTS_FILE, {})
    pending_events = load_json(PENDING_FILE, {})
    pending_actions = load_json(PENDING_ACTIONS_FILE, {})
    drop_percent = load_json(CHANCE_FILE, 0.2)


def save_balances():
    save_json(DATA_FILE, balances)


def save_events():
    save_json(EVENTS_FILE, active_events)


def save_pending():
    save_json(PENDING_FILE, pending_events)


def save_pending_actions():
    save_json(PENDING_ACTIONS_FILE, pending_actions)


def save_chance():
    save_json(CHANCE_FILE, drop_percent)


load_data()


class EventCreate(StatesGroup):
    name = State()
    cost = State()
    duration = State()


ACTIONS = {
    "mute_30": {"price": 100, "seconds": 1800, "action": "ВЫРУБИТЬ", "emoji": "🔇"},
    "mute_60": {"price": 200, "seconds": 3600, "action": "ВЫРУБИТЬ НА ЧАС", "emoji": "🤫"},
    "ban_30":  {"price": 150, "seconds": 1800, "action": "ВЫШВЫРНУТЬ НА 30 МИН", "emoji": "🚪"},
    "ban_60":  {"price": 300, "seconds": 3600, "action": "ВЫШВЫРНУТЬ НА ЧАС", "emoji": "💨"},
    "ban_perm": {"price": 1500, "seconds": 0, "action": "ВЫШВЫРНУТЬ НА ПОМОЙКУ", "emoji": "💀"},
}


def mention(event):
    if event.get("leader_username"):
        return f"@{event['leader_username']}"
    return event.get("leader_name") or "кто-то"


# --- КОМАНДА ДЛЯ АДМИНА (НАЧИСЛЕНИЕ) ---
@dp.message_handler(commands=["givestars"])
async def give_stars(message: types.Message):
    log("give_stars called")

    if message.from_user.id != ADMIN_ID:
        await message.answer(f"❌ Ты не админ. Твой ID: {message.from_user.id}, а нужен: {ADMIN_ID}")
        return

    args = message.text.split()
    if len(args) != 3:
        await message.answer(
            "❌ Формат: /givestars <ID пользователя> <количество звёзд>\n"
            "Пример: /givestars 123456 100"
        )
        return

    try:
        target_id = args[1]
        amount = int(args[2])
        if amount <= 0:
            raise ValueError
    except (IndexError, ValueError):
        await message.answer("❌ Ошибка формата. Используй: /givestars <ID> <число>")
        return

    balances[target_id] = balances.get(target_id, 0) + amount
    save_balances()
    await message.answer(f"✅ Начислено {amount} ★ пользователю {target_id}")
    log("givestars success:", target_id, amount)


# --- КОМАНДА ДЛЯ АДМИНА (СМЕНА ШАНСА) ---
@dp.message_handler(commands=['setchance'])
async def set_chance(message: types.Message):
    if message.from_user.id != ADMIN_ID:
        return
    
    args = message.text.split()
    if len(args) != 2:
        await message.answer("❌ Формат: /setchance <процент>\nПример: /setchance 0.5 (полпроцента)")
        return
    
    try:
        new_percent = float(args[1])
        if new_percent <= 0 or new_percent > 100:
            raise ValueError
    except ValueError:
        await message.answer("❌ Нужно число от 0.01 до 100.")
        return
    
    global drop_percent
    drop_percent = new_percent
    save_chance()
    
    await message.answer(f"✅ Шанс дропа: {drop_percent}%. (Примерно 1 к {round(100 / drop_percent)}).")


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
            text=f"{data['emoji']} {data['action']} ({data['price']} ★)",
            callback_data=key
        )])
    markup = InlineKeyboardMarkup(inline_keyboard=buttons)

    await message.answer(
        f"ДАРОВА\nу тя бабок: {balances.get(uid, 0)} ★\n\nхош кого-то наказать? Жми кнопку.",
        reply_markup=markup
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
    await message.answer(f"✅ Название: {name}\n\nШаг 2/3: Размер ПРИЗА в ★ (число).")
    await EventCreate.cost.set()


@dp.message_handler(state=EventCreate.cost)
async def ev_cost(message: types.Message, state: FSMContext):
    try:
        cost = int(message.text)
        if cost < 0:
            raise ValueError
    except (ValueError, TypeError):
        await message.answer("❌ Нужно положительное число (или 0). Ещё раз:")
        return
    await state.update_data(cost=cost)
    await message.answer(f"✅ Приз: {cost} ★\n\nШаг 3/3: Время удержания в СЕКУНДАХ (например 60).")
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
        f"💰 Приз: {cost} ★\n"
        f"⏱ Время: {duration} сек\n\n"
        f"Теперь отправь /start_event в НУЖНОЙ ГРУППЕ."
    )


# --- ЗАПУСК ИВЕНТА В ГРУППЕ ---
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

    try:
        me = await bot.get_me()
        member = await bot.get_chat_member(chat_id, me.id)
        if member.status not in ("administrator", "creator"):
            await message.answer("❌ Бот не админ в этой группе. Дай ему права.")
            return
    except Exception as e:
        log("get_chat_member fail:", e)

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
        f"💰 Приз: {pending['cost']} ★\n"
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
        await message.answer("❌ В этом чате нет активного ивента.")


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


# --- ОБРАБОТКА СООБЩЕНИЙ ---
@dp.message_handler(content_types=types.ContentType.TEXT)
async def handle_all_messages(message: types.Message):
    if message.text and message.text.startswith('/'):
        return

    chat_id = message.chat.id
    user_id = message.from_user.id
    user_name = message.from_user.first_name or message.from_user.username or str(user_id)

    # --- РАНДОМНЫЙ ДРОП 500 ЗВЕЗД (ПРОЦЕНТЫ) ---
    if user_id != ADMIN_ID:
        if random.random() < (drop_percent / 100):
            uid_str = str(user_id)
            balances[uid_str] = balances.get(uid_str, 0) + 500
            save_balances()
            
            try:
                await message.answer(
                    f"🎰 <b>ДЖЕКПОТ!</b> 🎰\n"
                    f"@{message.from_user.username or message.from_user.first_name} "
                    f"получает 500 ★ просто за то, что писал в чате!",
                    parse_mode="HTML"
                )
            except Exception as e:
                log("drop error:", e)

    # --- НАКАЗАНИЯ (РЕПЛАЙ) ---
    if message.reply_to_message and message.reply_to_message.from_user:
        buyer_id = str(user_id)
        if buyer_id in pending_actions:
            action_data = pending_actions[buyer_id]
            target = message.reply_to_message.from_user
            try:
                if action_data["seconds"] == 0:
                    await bot.kick_chat_member(chat_id=chat_id, user_id=target.id)
                    await message.answer(f"💀 Бан навсегда для {target.first_name}")
                else:
                    until = int(time.time()) + action_data["seconds"]
                    await bot.restrict_chat_member(
                        chat_id=chat_id,
                        user_id=target.id,
                        permissions=ChatPermissions(
                            can_send_messages=False,
                            can_send_media_messages=False,
                            can_send_other_messages=False,
                            can_add_web_page_previews=False
                        ),
                        until_date=until
                    )
                    await message.answer(f"{action_data['emoji']} {action_data['action']} для {target.first_name}")
            except Exception as e:
                log("punish error:", e)
                await message.answer(f"Ошибка при наказании: {e}")
            del pending_actions[buyer_id]
            save_pending_actions()
            return

    # --- ИВЕНТЫ (ЛИДЕРСТВО, БЕЗ СПИСАНИЯ) ---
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

        text = f"💥 {mention(event)} СТАНОВИТСЯ ЛИДЕРОМ!"
            
        try:
            await bot.send_message(chat_id, text)
        except Exception as e:
            log("send leader fail:", e)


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
                    text = f"⏳ Осталось {int(remaining)} секунд, лидирует {mention(event)}!"
                    try:
                        await bot.send_message(int(chat_id), text)
                    except Exception as e:
                        log("send warn fail:", e)

            if changed:
                save_events()
        except Exception as e:
            log("timer error:", e)
        await asyncio.sleep(1)


# --- CALLBACK МАГАЗИНА ---
@dp.callback_query_handler(lambda c: c.data in ACTIONS, state="*")
async def buy_action(call: types.CallbackQuery):
    uid = str(call.from_user.id)
    data = ACTIONS[call.data]
    current_bal = balances.get(uid, 0)

    if current_bal < data["price"]:
        await call.answer(f"❌ Не хватает звёзд! Нужно {data['price']}, у тебя {current_bal}", show_alert=True)
        return

    balances[uid] = current_bal - data["price"]
    save_balances()

    pending_actions[uid] = data
    save_pending_actions()

    await call.message.edit_text(
        f"✅ Оплачено {data['price']} ★\n\nТеперь сделай РЕПЛАЙ (ответ) на сообщение того, кого хочешь наказать."
    )


# --- ЗАПУСК ---
async def main():
    log("Bot starting...")
    asyncio.create_task(event_timer_loop())
    await dp.start_polling()


if __name__ == '__main__':
    # Фейковый веб-сервер для Render
    from http.server import BaseHTTPRequestHandler, HTTPServer
    import threading

    def run_dummy_server():
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"Bot is alive")
                
        port = int(os.environ.get("PORT", 8080))
        server = HTTPServer(('0.0.0.0', port), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()

    run_dummy_server()
    
    asyncio.run(main())
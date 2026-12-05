"""Wave Subs Telegram storefront and manual order register."""
import json
import logging
import os
import re
import time
from secrets import token_urlsafe
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit

from store import BASE_URL, MANAGER, ORDER_BOT, VARIANTS, api_json, catalog, database

TOKEN = os.getenv("TELEGRAM_ORDER_BOT_TOKEN", "").strip()
MANAGER_USERNAME = os.getenv("TELEGRAM_MANAGER_USERNAME", "").strip().lstrip("@")
DEMO_PRICES = os.getenv("TELEGRAM_ORDER_DEMO", "0") == "1"
USERNAME = re.compile(r"[A-Za-z0-9_]{5,32}")
STAGES = {"new": "Новая", "working": "В работе", "done": "Выполнена", "canceled": "Отменена"}
ACTIONS = {"new": [("Взять в работу", "working"), ("Отменить", "canceled")],
           "working": [("Отметить выполненной", "done"), ("Отменить", "canceled")]}
LOG = logging.getLogger(__name__)


def mini_app_url():
    if os.getenv("TELEGRAM_MINI_APP") != "1":
        return ""
    domain = os.getenv("RAILWAY_PUBLIC_DOMAIN", "").strip()
    url = os.getenv("TELEGRAM_MINI_APP_URL", "").strip() or (f"https://{domain}" if domain else BASE_URL)
    parsed = urlsplit(url)
    return url if parsed.scheme == "https" and parsed.hostname and not parsed.username and not parsed.password else ""


MINI_APP_URL = mini_app_url()


def init_requests():
    with database() as connection:
        connection.executescript("""
            CREATE TABLE IF NOT EXISTS telegram_requests (
                id INTEGER PRIMARY KEY,
                chat_id INTEGER NOT NULL,
                username TEXT NOT NULL,
                buyer_name TEXT NOT NULL,
                product_id TEXT NOT NULL,
                product_name TEXT NOT NULL,
                variant TEXT NOT NULL,
                price INTEGER NOT NULL,
                request_key TEXT NOT NULL,
                stage TEXT NOT NULL DEFAULT 'new',
                buyer_notified INTEGER NOT NULL DEFAULT 1,
                buyer_notify_after INTEGER NOT NULL DEFAULT 0,
                manager_notified INTEGER NOT NULL DEFAULT 0,
                notify_after INTEGER NOT NULL DEFAULT 0,
                notify_attempts INTEGER NOT NULL DEFAULT 0,
                created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE (chat_id, request_key)
            );
            CREATE UNIQUE INDEX IF NOT EXISTS telegram_requests_open
            ON telegram_requests (chat_id, product_id, variant)
            WHERE stage IN ('new', 'working');
            CREATE TABLE IF NOT EXISTS telegram_request_settings (
                name TEXT PRIMARY KEY, value INTEGER NOT NULL
            );
        """)
        connection.execute("BEGIN IMMEDIATE")
        columns = {row["name"] for row in connection.execute("PRAGMA table_info(telegram_requests)")}
        if "buyer_notified" not in columns:
            connection.execute("ALTER TABLE telegram_requests ADD buyer_notified INTEGER NOT NULL DEFAULT 1")
        if "buyer_notify_after" not in columns:
            connection.execute("ALTER TABLE telegram_requests ADD buyer_notify_after INTEGER NOT NULL DEFAULT 0")


def api(method, **payload):
    return api_json(f"https://api.telegram.org/bot{TOKEN}/{method}", payload, timeout=25)["result"]


def callback(text, data):
    return {"text": text, "callback_data": data}


def external(text, url):
    return {"text": text, "url": url}


def keyboard(*rows):
    return {"inline_keyboard": list(rows)}


def send(chat, text, buttons=None):
    options = {"chat_id": chat, "text": text, "link_preview_options": {"is_disabled": True}}
    if buttons:
        options["reply_markup"] = buttons
    return api("sendMessage", **options)


def show(chat, message_id, text, buttons):
    if message_id is None:
        return send(chat, text, buttons)
    try:
        return api("editMessageText", chat_id=chat, message_id=message_id, text=text,
                   reply_markup=buttons or keyboard(),
                   link_preview_options={"is_disabled": True})
    except HTTPError as error:
        if error.code == 400:
            body = json.load(error)
            if "message is not modified" in body.get("description", "").lower():
                return
        raise


def send_catalog(chat, message_id=None):
    items = catalog(DEMO_PRICES)
    if not items:
        return show(chat, message_id, "В каталоге пока нет доступных подписок.", keyboard())
    choices = [[callback(f"{item['name']} · {rubles(item['price'])}", f"pick:{item['id']}")]
               for item in items]
    choices.append([callback("Мои заявки", "mine")])
    if chat == MANAGER:
        choices.append([callback("Реестр заявок", "manager")])
    intro = ("Демо · цены примерные\n\n" if DEMO_PRICES else "") + "Wave Subs · подписки на 1 месяц\nВыбери сервис:"
    return show(chat, message_id, intro, keyboard(*choices))


def rubles(price):
    return f"{price:,}".replace(",", " ") + " ₽"


def find_product(product_id):
    return next((product for product in catalog(DEMO_PRICES) if product["id"] == product_id), None)


def select_account(chat, message_id, product):
    options = [[callback(VARIANTS[variant], f"variant:{product['id']}:{variant}")]
               for variant in product["variants"]]
    options.append([callback("В каталог", "catalog")])
    return show(chat, message_id, f"{product['name']} · 1 месяц · {rubles(product['price'])}\n"
                                 "Куда подключить подписку?", keyboard(*options))


def confirm(chat, message_id, product, variant):
    if product is None or variant not in product["variants"]:
        return show(chat, message_id, "Этот вариант сейчас недоступен.",
                    keyboard([callback("В каталог", "catalog")]))
    key = token_urlsafe(9)
    text = (f"{product['name']} · 1 месяц\n{VARIANTS[variant]} · {rubles(product['price'])}\n\n"
            "После отправки заявки с тобой свяжется менеджер.")
    return show(chat, message_id, text, keyboard(
        [callback("Отправить заявку", f"send:{product['id']}:{variant}:{product['price']}:{key}")],
        [callback("Выбрать другой сервис", "catalog")]))


def order_card(order):
    return (f"Заявка #{order['id']} · {order['product_name']}\n"
            f"{VARIANTS[order['variant']]} · 1 месяц · {rubles(order['price'])}\n"
            f"Статус: {STAGES[order['stage']]}")


def create_request(chat, user, product, variant, offered_price, key, *, from_mini_app=False):
    buyer = " ".join(filter(None, (user.get("first_name"), user.get("last_name"))))
    username = user.get("username") or ""
    with database() as connection:
        existing = connection.execute(
            "SELECT * FROM telegram_requests WHERE chat_id=? AND request_key=?", (chat, key)).fetchone()
        if existing:
            return existing
        if not product or variant not in product["variants"] or str(product["price"]) != offered_price:
            return None
        connection.execute("""
            INSERT INTO telegram_requests
                (chat_id, username, buyer_name, product_id, product_name, variant, price, request_key, buyer_notified)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING
        """, (chat, username, buyer, product["id"], product["name"], variant, product["price"], key, int(not from_mini_app)))
        return connection.execute("""
            SELECT * FROM telegram_requests WHERE chat_id=? AND
                (request_key=? OR (product_id=? AND variant=? AND stage IN ('new','working')))
            ORDER BY (request_key=?) DESC LIMIT 1
        """, (chat, key, product["id"], variant, key)).fetchone()


def manager_card(order):
    handle = f"@{order['username']}" if USERNAME.fullmatch(order["username"]) else "username не указан"
    prefix = "Тестовый режим\n" if DEMO_PRICES else ""
    return (f"{prefix}{order_card(order)}\n\nПокупатель: {order['buyer_name'] or 'Telegram'}\n"
            f"{handle} · Telegram ID {order['chat_id']}")


def manager_buttons(order):
    rows = []
    if USERNAME.fullmatch(order["username"]):
        rows.append([external("Открыть профиль покупателя", f"https://t.me/{order['username']}")])
    else:
        rows.append([external("Открыть профиль покупателя", f"tg://user?id={order['chat_id']}")])
    rows.extend([callback(label, f"stage:{order['id']}:{stage}")] for
                label, stage in ACTIONS.get(order["stage"], []))
    return keyboard(*rows)


def get_order(number):
    with database() as connection:
        return connection.execute("SELECT * FROM telegram_requests WHERE id=?", (number,)).fetchone()


def order_list(chat, manager=False, message_id=None):
    with database() as connection:
        if manager:
            rows = connection.execute("""SELECT * FROM telegram_requests ORDER BY
                (stage IN ('new','working')) DESC, id DESC LIMIT 12""").fetchall()
        else:
            rows = connection.execute("""SELECT * FROM telegram_requests WHERE chat_id=?
                ORDER BY id DESC LIMIT 12""", (chat,)).fetchall()
    if manager:
        text = "Заявки Wave Subs" if rows else "Заявок пока нет."
        buttons = keyboard(*[[callback(f"#{row['id']} · {row['product_name']} · {STAGES[row['stage']]}",
                                      f"order:{row['id']}")] for row in rows])
    else:
        text = "\n\n".join(map(order_card, rows)) or "У тебя пока нет заявок."
        buttons = keyboard([callback("В каталог", "catalog")])
    return show(chat, message_id, text, buttons)


def change_stage(number, stage):
    with database() as connection:
        order = connection.execute("SELECT * FROM telegram_requests WHERE id=?", (number,)).fetchone()
        if order and stage in {next_stage for _, next_stage in ACTIONS.get(order["stage"], [])}:
            connection.execute("UPDATE telegram_requests SET stage=? WHERE id=? AND stage=?",
                               (stage, number, order["stage"]))
            return connection.execute("SELECT * FROM telegram_requests WHERE id=?", (number,)).fetchone()
        return order


def deliver_notifications(now):
    with database() as connection:
        rows = connection.execute("""SELECT * FROM telegram_requests
            WHERE manager_notified=0 AND notify_after<=? ORDER BY id LIMIT 8""", (now,)).fetchall()
    for order in rows:
        try:
            send(MANAGER, manager_card(order), manager_buttons(order))
        except HTTPError as error:
            retry = min(300, 5 * 2 ** min(order["notify_attempts"], 6))
            if error.code == 429:
                try:
                    retry = max(retry, int(json.load(error).get("parameters", {}).get("retry_after", 0)))
                except (ValueError, TypeError):
                    pass
            defer_notification(order["id"], now + retry)
            if error.code == 429:
                break
        except (URLError, TimeoutError):
            defer_notification(order["id"], now + 30)
        else:
            with database() as connection:
                connection.execute("UPDATE telegram_requests SET manager_notified=1 WHERE id=?", (order["id"],))


def deliver_buyer_notifications(now):
    with database() as connection:
        rows = connection.execute("""SELECT * FROM telegram_requests
            WHERE buyer_notified=0 AND buyer_notify_after<=? ORDER BY id LIMIT 8""", (now,)).fetchall()
    for order in rows:
        try:
            send(order["chat_id"], order_card(order) + "\n\nЗаявка принята. Скоро с тобой свяжется менеджер.",
                 buyer_buttons())
        except (URLError, TimeoutError) as error:
            retry = 300 if isinstance(error, HTTPError) and error.code == 403 else 60
            with database() as connection:
                connection.execute("UPDATE telegram_requests SET buyer_notify_after=? WHERE id=?",
                                   (now + retry, order["id"]))
        else:
            with database() as connection:
                connection.execute("UPDATE telegram_requests SET buyer_notified=1 WHERE id=?", (order["id"],))


def defer_notification(number, retry_at):
    with database() as connection:
        connection.execute("""UPDATE telegram_requests SET notify_attempts=notify_attempts+1, notify_after=?
                               WHERE id=?""", (retry_at, number))
    LOG.warning("Уведомление менеджеру отложено для заявки #%s.", number)


def buyer_buttons():
    return keyboard([external("Написать менеджеру", f"https://t.me/{MANAGER_USERNAME}")],
                    [callback("Мои заявки", "mine")])


def open_mini_app(chat):
    rows = [[{"text": "Открыть Wave Subs", "web_app": {"url": MINI_APP_URL}}],
            [callback("Мои заявки", "mine")]]
    if chat == MANAGER:
        rows.append([callback("Реестр заявок", "manager")])
    return send(chat, "Wave Subs · подписки. Открой приложение, чтобы выбрать сервис и оставить заявку.",
                keyboard(*rows))


def handle_message(chat, message):
    text = message.get("text", "").strip().split(maxsplit=1)
    if not text:
        return
    command = text[0].split("@", 1)[0]
    if command == "/start":
        payload = re.fullmatch(r"ws_([a-z0-9-]+)_(own|new)", text[1]) if len(text) > 1 else None
        if payload and payload[2] in VARIANTS:
            return confirm(chat, None, find_product(payload[1]), payload[2])
        return open_mini_app(chat) if MINI_APP_URL else send_catalog(chat)
    if command == "/status":
        return order_list(chat)
    if command in ("/help", "/paysupport"):
        return send(chat, "Если нужно уточнить детали заявки, напиши менеджеру.", buyer_buttons())
    if command == "/requests" and chat == MANAGER:
        return order_list(chat, manager=True)


def handle_callback(chat, message_id, user, data):
    if data == "catalog":
        return send_catalog(chat, message_id)
    if data == "mine":
        return order_list(chat, message_id=message_id)

    parts = data.split(":")
    if len(parts) == 2 and parts[0] == "pick":
        product = find_product(parts[1])
        return select_account(chat, message_id, product) if product else send_catalog(chat, message_id)
    if len(parts) == 3 and parts[0] == "variant":
        return confirm(chat, message_id, find_product(parts[1]), parts[2])
    if len(parts) == 5 and parts[0] == "send" and re.fullmatch(r"[A-Za-z0-9_-]{12}", parts[4]):
        order = create_request(chat, user, find_product(parts[1]), parts[2], parts[3], parts[4])
        if order is None:
            return show(chat, message_id, "Цена или доступность изменились. Проверь подписку в каталоге.",
                        keyboard([callback("В каталог", "catalog")]))
        open_request = order["stage"] in ("new", "working")
        note = "\n\nЗаявка принята. Скоро с тобой свяжется менеджер." if open_request else ""
        return show(chat, message_id, order_card(order) + note, buyer_buttons())

    if chat != MANAGER:
        return
    if data == "manager":
        return order_list(chat, manager=True, message_id=message_id)
    if len(parts) == 3 and parts[0] == "stage" and re.fullmatch(r"[0-9]{1,18}", parts[1]):
        order = change_stage(int(parts[1]), parts[2])
    elif len(parts) == 2 and parts[0] == "order" and re.fullmatch(r"[0-9]{1,18}", parts[1]):
        order = get_order(int(parts[1]))
    else:
        return
    if order:
        return show(chat, message_id, manager_card(order), manager_buttons(order))


def dispatch(update):
    query = update.get("callback_query")
    message = query.get("message", {}) if query else update.get("message", {})
    chat = message.get("chat", {})
    if chat.get("type") != "private":
        return
    if query:
        user = query.get("from", {})
        if user.get("id") != chat["id"]:
            return
        # A stale callback can still be handled if Telegram has expired its spinner.
        try:
            api("answerCallbackQuery", callback_query_id=query["id"])
        except HTTPError as error:
            if error.code != 400:
                raise
        return handle_callback(chat["id"], message["message_id"], user, query.get("data") or "")
    if isinstance(message.get("text"), str):
        return handle_message(chat["id"], message)


def main():
    if not TOKEN or not USERNAME.fullmatch(ORDER_BOT) or MANAGER <= 0 or not USERNAME.fullmatch(MANAGER_USERNAME):
        raise SystemExit("Укажите токен и публичное имя бота, Telegram ID и @username менеджера.")
    if not catalog(DEMO_PRICES):
        raise SystemExit("Укажите цены услуг в .env или включите TELEGRAM_ORDER_DEMO=1.")
    account = api("getMe")
    if account.get("username", "").lower() != ORDER_BOT.lower():
        raise SystemExit("Токен относится к другому боту. Сверьте TELEGRAM_ORDER_BOT_USERNAME.")
    init_requests()
    if MINI_APP_URL:
        try:
            api("setChatMenuButton", menu_button={
                "type": "web_app", "text": "Wave Subs", "web_app": {"url": MINI_APP_URL},
            })
        except (URLError, TimeoutError):
            LOG.warning("Кнопку меню не удалось обновить. Mini App доступен из /start.")
    LOG.info("Telegram-бот @%s запущен%s.", ORDER_BOT, " в режиме Mini App" if MINI_APP_URL else "")
    with database() as connection:
        saved = connection.execute("SELECT value FROM telegram_request_settings WHERE name='offset'").fetchone()
    offset = saved["value"] if saved else 0
    while True:
        try:
            now = int(time.time())
            deliver_notifications(now)
            deliver_buyer_notifications(now)
            updates = api("getUpdates", offset=offset, timeout=8,
                          allowed_updates=["message", "callback_query"])
            for update in updates:
                try:
                    dispatch(update)
                except HTTPError as error:
                    if error.code not in (400, 403):
                        raise
                    LOG.warning("Отклонено Telegram-обновление %s, код %s.", update["update_id"], error.code)
                offset = update["update_id"] + 1
                with database() as connection:
                    connection.execute("INSERT OR REPLACE INTO telegram_request_settings VALUES ('offset',?)",
                                       (offset,))
        except (URLError, TimeoutError):
            LOG.warning("Временная ошибка Telegram. Повтор через 5 секунд.")
            time.sleep(5)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()

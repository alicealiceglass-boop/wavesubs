"""One continuously running Telegram worker handles messages and scheduled orders."""
import logging
import re
import time
from datetime import date, timedelta
from urllib.error import HTTPError, URLError

import payments
from store import (BASE_URL, DEMO, HELP, MANAGER, PRODUCTS, STATES, TEST_PAYMENTS, TOKEN,
                   VARIANTS, api_json, database, find_order, init, product_title, today, validate_live)

LOG = logging.getLogger(__name__)


def telegram(method, **payload):
    result = api_json(f"https://api.telegram.org/bot{TOKEN}/{method}", payload, timeout=20)
    if not result["ok"]:
        raise RuntimeError("Telegram отклонил запрос")
    return result["result"]


def send(chat, text):
    return telegram("sendMessage", chat_id=chat, text=text,
                    link_preview_options={"is_disabled": True})


def card(order):
    test = "[Тестовый режим]\n" if TEST_PAYMENTS or DEMO else ""
    return (f"{test}Заказ #{order['id']} · {product_title(order)}\n"
            f"{VARIANTS[order['variant']]} · {order['amount']} ₽\n"
            f"Контакт: {order['contact']}\n{STATES[order['status']]}\n"
            f"Дата окончания: {order['expires'] or 'ещё не указана'}")


def dispatch(chat, command):
    parts = command.split()
    if not parts:
        return
    action = parts[0].split("@", 1)[0]
    if action == "/start":
        token = parts[1] if len(parts) == 2 else ""
        if re.fullmatch(r"[\w-]{32}", token):
            with database() as connection:
                result = connection.execute("""UPDATE orders SET telegram_id=?, bind_key=NULL
                    WHERE bind_key=? AND telegram_id IS NULL AND status IN ('paid','active')""",
                                            (chat, token))
                linked = result.rowcount
            if linked:
                return send(chat, "Заказ привязан. Здесь придут статус активации и напоминание о продлении. /status")
            return send(chat, "Ссылка уже использована или истекла. Проверьте /status.")
        if chat == MANAGER:
            return send(chat, "Уведомления подключены. /orders — заказы, /order НОМЕР — карточка, "
                              "/done НОМЕР ГГГГ-ММ-ДД — активация.")
        return send(chat, "Здесь можно получать статус заказа и напоминание. Для привязки откройте "
                          "кнопку Telegram на странице оплаченного заказа.")
    if action == "/status":
        with database() as connection:
            rows = connection.execute("""SELECT * FROM orders WHERE telegram_id=?
                                        ORDER BY id DESC LIMIT 10""", (chat,)).fetchall()
        return send(chat, "\n".join(f"#{row['id']} · {product_title(row)} · {STATES[row['status']]}" +
                                    (f" · до {row['expires']}" if row["expires"] else "")
                                    for row in rows) or "Здесь пока нет привязанных заказов.")
    if action == "/help":
        return send(chat, f"Поддержка магазина: {HELP}")
    if chat != MANAGER:
        return
    if action == "/orders":
        with database() as connection:
            rows = connection.execute("""SELECT * FROM orders WHERE status IN ('paid','active')
                                        ORDER BY status='paid' DESC, id DESC LIMIT 10""").fetchall()
        return send(chat, "\n\n".join(map(card, rows)) or "Оплаченных заказов пока нет.")
    if action == "/order" and len(parts) == 2:
        order = find_order("id", parts[1])
        return send(chat, card(order) if order else "Заказ не найден.")
    if action == "/done":
        try:
            _, number, end = parts
            expiry = date.fromisoformat(end)
            if expiry <= today():
                raise ValueError
        except ValueError:
            return send(chat, "Укажите будущую дату. Пример: /done 42 2027-01-31")
        with database() as connection:
            result = connection.execute("""UPDATE orders SET status='active', expires=?
                                           WHERE id=? AND status='paid'""",
                                        (expiry.isoformat(), number))
        return send(chat, "Дата записана." if result.rowcount else "Нужен оплаченный заказ без активации.")


def deliver(order, flag, recipient, message):
    try:
        send(recipient, message)
    except HTTPError as exc:
        if exc.code != 403 or flag == "notified":
            LOG.warning("Не удалось отправить уведомление по заказу #%s", order["id"])
            return
        # A buyer can block the bot. Suppress retries for that message.
    except (URLError, TimeoutError, RuntimeError):
        return
    with database() as connection:
        connection.execute(f"UPDATE orders SET {flag}=1 WHERE id=?", (order["id"],))


def tick():
    due = (today() + timedelta(days=3)).isoformat()
    with database() as connection:
        pending = connection.execute("""SELECT payment_id FROM orders WHERE status='pending'
              AND payment_id IS NOT NULL ORDER BY COALESCE(
              (SELECT value FROM settings WHERE key='payment:'||orders.id),0), id LIMIT 10""").fetchall()
        rows = connection.execute("""SELECT * FROM orders WHERE status IN ('paid','active')
                      AND (notified=0 OR (status='active' AND telegram_id IS NOT NULL
                           AND (activation_notified=0 OR (reminded=0 AND expires<=?))))
                      ORDER BY id""", (due,)).fetchall()
    for row in pending:
        payment_id = row["payment_id"]
        try:
            payments.reconcile(payment_id)
        except (URLError, TimeoutError):
            LOG.warning("ЮKassa недоступна, проверка повторится.")
        with database() as connection:
            connection.execute("""INSERT OR REPLACE INTO settings
               SELECT 'payment:'||id, unixepoch() FROM orders WHERE payment_id=? AND status='pending'""",
                               (payment_id,))
    for row in rows:
        if not row["notified"]:
            deliver(row, "notified", MANAGER, card(row) +
                    f"\n\nПосле активации: /done {row['id']} ГГГГ-ММ-ДД")
        if row["status"] != "active" or not row["telegram_id"]:
            continue
        name = PRODUCTS[row["product_id"]]["name"]
        if not row["activation_notified"]:
            deliver(row, "activation_notified", row["telegram_id"],
                    f"Заказ #{row['id']} активирован. {name} действует до {row['expires']}.")
        if not row["reminded"] and row["expires"] <= due:
            expired = row["expires"] < today().isoformat()
            detail = "закончилась" if expired else "заканчивается"
            deliver(row, "reminded", row["telegram_id"],
                    f"Подписка {name} {detail} {row['expires']}. "
                    f"Продление: {BASE_URL}/?product={row['product_id']}")


def main():
    if DEMO:
        raise SystemExit("Для Telegram заполните .env, используйте DEMO=0 и тестовый магазин ЮKassa.")
    validate_live()
    init()
    with database() as connection:
        saved = connection.execute("SELECT value FROM settings WHERE key='telegram_offset'").fetchone()
    offset = saved["value"] if saved else 0
    last_tick = -60
    while True:
        try:
            if time.monotonic() - last_tick >= 15:
                tick()
                last_tick = time.monotonic()
            for update in telegram("getUpdates", offset=offset, timeout=10, allowed_updates=["message"]):
                msg = update.get("message", {})
                chat = msg.get("chat", {})
                if chat.get("type") == "private" and isinstance(msg.get("text"), str):
                    try:
                        dispatch(chat["id"], msg["text"])
                    except HTTPError as exc:
                        if exc.code != 403:
                            raise
                offset = update["update_id"] + 1
                with database() as connection:
                    connection.execute("INSERT OR REPLACE INTO settings VALUES ('telegram_offset',?)",
                                       (offset,))
        except (URLError, TimeoutError, RuntimeError):
            LOG.warning("Ошибка Telegram API. Повторяем через 5 секунд.")
            time.sleep(5)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()

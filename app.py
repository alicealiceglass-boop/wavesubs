"""Run a local demo or serve an independent HTTPS shop behind a reverse proxy."""
import json
import logging
import os
import re
import sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import URLError
from urllib.parse import urlsplit

import payments
import request_bot
from mini_auth import telegram_user
from store import (BASE_URL, DEMO, HELP, ORDER_BOT, ROOT, SHOP_ID, SHOP_KEY, STATES,
                   USERNAME, VARIANTS, catalog, find_order, init, product_title)

MINI_APP = os.getenv("TELEGRAM_MINI_APP", "0") == "1"

ASSETS = {"/": ("index.html", "text/html; charset=utf-8"),
          "/style.css": ("style.css", "text/css; charset=utf-8"),
          "/shop.js": ("shop.js", "text/javascript; charset=utf-8"),
          "/brand-icons.js": ("brand-icons.js", "text/javascript; charset=utf-8"),
          "/wave.js": ("wave.js", "text/javascript; charset=utf-8")}


class Shop(BaseHTTPRequestHandler):
    def log_message(self, *_):
        # Order URLs carry a private access key.
        pass

    def send_data(self, status, body, mime):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; script-src 'self' https://telegram.org; "
                         "img-src 'self' data:; base-uri 'none'; frame-ancestors https://web.telegram.org")
        self.end_headers()
        self.wfile.write(body)

    def json(self, status, body):
        self.send_data(status, json.dumps(body, ensure_ascii=False).encode(), "application/json")

    def do_GET(self):
        path = urlsplit(self.path).path
        if path in ASSETS or re.fullmatch(r"/order/[\w-]{32}", path):
            filename, mime = ASSETS.get(path, ASSETS["/"])
            return self.send_data(200, (ROOT / "web" / filename).read_bytes(), mime)
        if path == "/api/catalog":
            preview = DEMO or (MINI_APP and request_bot.DEMO_PRICES)
            return self.json(200, {"products": catalog(preview), "preview": preview, "mock": DEMO,
                                   "support": HELP, "order_bot": ORDER_BOT if not DEMO else "",
                                   "mini_app": MINI_APP})
        if path == "/health":
            return self.json(200, {"ok": True})
        if re.fullmatch(r"/api/order/[\w-]{32}", path):
            order = find_order("access_key", path.rsplit("/", 1)[1])
            if order:
                return self.json(200, self.public_order(order))
        self.json(404, {"error": "Заказ не найден."})

    @staticmethod
    def public_order(order):
        link = None
        if not DEMO and order["status"] in {"paid", "active"} and order["bind_key"]:
            link = f"https://t.me/{USERNAME}?start={order['bind_key']}"
        return {"number": order["id"], "product": product_title(order), "variant": VARIANTS[order["variant"]],
                "amount": order["amount"], "status": order["status"],
                "label": STATES[order["status"]], "expires": order["expires"],
                "telegram": link, "linked": bool(order["telegram_id"])}

    def read_json(self):
        size = int(self.headers.get("Content-Length", "0"))
        if not 0 < size <= 16384 or self.headers.get_content_type() != "application/json":
            raise ValueError
        data = json.loads(self.rfile.read(size))
        if not isinstance(data, dict):
            raise ValueError
        return data

    def do_POST(self):
        path = urlsplit(self.path).path
        if path == "/api/checkout":
            return self.json(410, {"error": "Заявки принимаются в Telegram."})
        try:
            if path == "/api/telegram-requests" and MINI_APP:
                return self.create_telegram_request(self.read_json())
            if path == "/api/yookassa" and not DEMO and SHOP_ID and SHOP_KEY:
                data = self.read_json()
                obj = data.get("object")
                if isinstance(obj, dict) and data.get("event") in {"payment.succeeded", "payment.canceled"}:
                    payments.reconcile(obj.get("id"))
                return self.json(200, {})
            self.json(404, {"error": "Страница не найдена."})
        except (ValueError, TypeError):
            self.json(400, {"error": "Проверьте данные заказа."})
        except (URLError, TimeoutError):
            self.json(503, {"error": "ЮKassa временно недоступна. Попробуйте ещё раз."})
        except sqlite3.OperationalError:
            logging.warning("Не удалось записать заявку Mini App.")
            self.json(503, {"error": "Не удалось сохранить заявку. Попробуйте ещё раз."})

    def create_telegram_request(self, data):
        try:
            user = telegram_user(data.get("init_data"), request_bot.TOKEN)
        except ValueError:
            return self.json(401, {"error": "Сессия истекла. Закройте Wave Subs и снова откройте его в Telegram."})
        product_id = data.get("product_id")
        variant = data.get("variant")
        price = data.get("price")
        key = data.get("request_key")
        if (not isinstance(product_id, str) or not re.fullmatch(r"[a-z0-9-]{1,32}", product_id)
                or variant not in ("own", "new") or type(price) is not int
                or not isinstance(key, str) or not re.fullmatch(r"[a-f0-9-]{36}", key)):
            return self.json(400, {"error": "Проверьте параметры заявки."})
        order = request_bot.create_request(user["id"], user, request_bot.find_product(product_id),
                                           variant, str(price), key, from_mini_app=True)
        if order is None:
            return self.json(409, {"error": "Цена или доступность изменились. Обновите карточку подписки."})
        return self.json(200, {"number": order["id"], "product": order["product_name"],
                               "variant": VARIANTS[order["variant"]], "price": order["price"],
                               "status": request_bot.STAGES[order["stage"]],
                               "manager": request_bot.MANAGER_USERNAME})


def make_server():
    init()
    if MINI_APP:
        request_bot.init_requests()
    host = os.getenv("HOST", "127.0.0.1")
    port = int(os.getenv("PORT", "8000"))
    server = ThreadingHTTPServer((host, port), Shop)
    mode = " · Mini App" if MINI_APP else " · демо" if DEMO else ""
    logging.info("Магазин открыт на http://%s:%s%s", host, port, mode)
    return server


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if not DEMO and (not BASE_URL.startswith("https://") or not catalog(False)
                     or not re.fullmatch(r"[A-Za-z0-9_]{5,32}", ORDER_BOT)):
        raise SystemExit("Для витрины укажите HTTPS-адрес, цены и публичное имя бота для заявок.")
    with make_server() as server:
        server.serve_forever()

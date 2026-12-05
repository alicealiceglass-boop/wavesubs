"""Run a local demo or serve an independent HTTPS shop behind a reverse proxy."""
import json
import logging
import os
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import URLError
from urllib.parse import urlsplit

import payments
from store import (BASE_URL, DEMO, HELP, ORDER_BOT, ROOT, SHOP_ID, SHOP_KEY, STATES,
                   USERNAME, VARIANTS, catalog, find_order, init, product_title)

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
                         "default-src 'self'; img-src 'self' data:; base-uri 'none'; frame-ancestors 'none'")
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
            return self.json(200, {"products": catalog(DEMO), "preview": DEMO, "mock": DEMO,
                                   "support": HELP, "order_bot": ORDER_BOT if not DEMO else ""})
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


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if not DEMO and (not BASE_URL.startswith("https://") or not catalog(False)
                     or not re.fullmatch(r"[A-Za-z0-9_]{5,32}", ORDER_BOT)):
        raise SystemExit("Для витрины укажите HTTPS-адрес, цены и публичное имя бота для заявок.")
    init()
    host = os.getenv("HOST", "127.0.0.1")
    port = int(os.getenv("PORT", "8000"))
    server = ThreadingHTTPServer((host, port), Shop)
    logging.info("Магазин открыт на http://%s:%s%s", host, port, " · демо" if DEMO else "")
    server.serve_forever()

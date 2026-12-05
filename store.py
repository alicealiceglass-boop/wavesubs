"""Shared settings and order storage for the shop and Telegram worker."""
import json
import os
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
for line in (ROOT / ".env").read_text().splitlines() if (ROOT / ".env").exists() else ():
    if line.strip() and not line.lstrip().startswith("#"):
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())

DEMO = os.getenv("DEMO", "1") == "1"
BASE_URL = os.getenv("BASE_URL", "http://127.0.0.1:8000").rstrip("/")
SHOP_ID = os.getenv("YOOKASSA_SHOP_ID", "")
SHOP_KEY = os.getenv("YOOKASSA_SECRET_KEY", "")
TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
USERNAME = os.getenv("TELEGRAM_BOT_USERNAME", "").lstrip("@")
ORDER_BOT = os.getenv("TELEGRAM_ORDER_BOT_USERNAME", "").strip().lstrip("@")
MANAGER = int(os.getenv("TELEGRAM_MANAGER_ID", "0") or "0")
HELP = os.getenv("SUPPORT_CONTACT", "")
TEST_PAYMENTS = os.getenv("YOOKASSA_TEST", "1") == "1"
DATABASE = Path(os.getenv("ORDERS_DB") or ROOT / ("demo.sqlite3" if DEMO else ("test-orders.sqlite3" if TEST_PAYMENTS else "orders.sqlite3")))
VARIANTS = {"own": "Свой аккаунт", "new": "Новый аккаунт"}
DEFAULT_PRODUCT = "spotify"
PRODUCTS = {
    "spotify": {"name": "Spotify Premium", "category": "Музыка", "mark": "SP", "example": 499,
                "price_env": "PRICE_RUB", "variants": ("own", "new")},
    "apple-music": {"name": "Apple Music", "category": "Музыка", "mark": "AM", "example": 549,
                    "price_env": "PRICE_APPLE_MUSIC_RUB", "variants": ("own",)},
    "chatgpt": {"name": "ChatGPT Plus", "category": "ИИ", "mark": "AI", "example": 2490,
                "price_env": "PRICE_CHATGPT_RUB", "variants": ("own",)},
    "youtube": {"name": "YouTube Premium", "category": "Видео", "mark": "YT", "example": 699,
                "price_env": "PRICE_YOUTUBE_RUB", "variants": ("own",)},
    "deezer": {"name": "Deezer Premium", "category": "Музыка", "mark": "DZ", "example": 549,
               "price_env": "PRICE_DEEZER_RUB", "variants": ("own",)},
}


def catalog(preview):
    items = []
    for key, product in PRODUCTS.items():
        configured = os.getenv(product["price_env"])
        amount = int(configured) if configured else product["example"] if preview else 0
        if amount > 0:
            items.append({"id": key, "name": product["name"], "category": product["category"],
                          "mark": product["mark"], "price": amount, "variants": product["variants"]})
    return items


def product_title(order):
    return f"{PRODUCTS[order['product_id']]['name']} · 1 месяц"


STATES = {"pending": "Ожидает оплаты", "canceled": "Платёж отменён",
          "paid": "Оплачен · ожидает активации", "active": "Активирован"}


def today():
    return datetime.now(ZoneInfo("Europe/Moscow")).date()


@contextmanager
def database():
    connection = sqlite3.connect(DATABASE, timeout=15)
    connection.row_factory = sqlite3.Row
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def init():
    with database() as connection:
        connection.execute("PRAGMA journal_mode=WAL")
        connection.executescript("""
            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY,
                access_key TEXT UNIQUE NOT NULL, bind_key TEXT UNIQUE,
                checkout_key TEXT UNIQUE NOT NULL, variant TEXT NOT NULL,
                contact TEXT NOT NULL, amount INTEGER NOT NULL,
                product_id TEXT NOT NULL DEFAULT 'spotify',
                status TEXT NOT NULL DEFAULT 'pending',
                payment_id TEXT UNIQUE, payment_url TEXT, telegram_id INTEGER,
                expires TEXT, notified INTEGER NOT NULL DEFAULT 0,
                activation_notified INTEGER NOT NULL DEFAULT 0,
                reminded INTEGER NOT NULL DEFAULT 0,
                created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value INTEGER NOT NULL);
        """)
        connection.execute("BEGIN IMMEDIATE")
        columns = {column["name"] for column in connection.execute("PRAGMA table_info(orders)")}
        if "product_id" not in columns:
            connection.execute("ALTER TABLE orders ADD COLUMN product_id TEXT NOT NULL DEFAULT 'spotify'")


def find_order(field, value):
    if field not in {"id", "access_key", "payment_id", "checkout_key"}:
        raise ValueError("Unknown order field")
    with database() as connection:
        return connection.execute(f"SELECT * FROM orders WHERE {field}=?", (value,)).fetchone()


def api_json(url, payload=None, headers=None, timeout=15):
    request = Request(url, data=None if payload is None else json.dumps(payload).encode(),
                      headers={"Content-Type": "application/json", **(headers or {})})
    with urlopen(request, timeout=timeout) as response:
        return json.load(response)


def validate_live():
    if DEMO:
        return
    if (not BASE_URL.startswith("https://") or not catalog(TEST_PAYMENTS) or not SHOP_ID or not SHOP_KEY
            or not TOKEN or not re.fullmatch(r"[a-zA-Z0-9_]{5,32}", USERNAME)
            or MANAGER <= 0 or not HELP):
        raise SystemExit("Заполните .env по образцу. Для ЮKassa нужен публичный HTTPS-адрес.")

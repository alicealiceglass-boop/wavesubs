"""Start the HTTPS Mini App backend and one Telegram polling worker."""
import logging
import os
from pathlib import Path
from threading import Thread

os.environ["TELEGRAM_MINI_APP"] = "1"
os.environ["DEMO"] = "0"
os.environ.setdefault("HOST", "0.0.0.0")
if volume := os.getenv("RAILWAY_VOLUME_MOUNT_PATH"):
    os.environ.setdefault("ORDERS_DB", str(Path(volume) / "orders.sqlite3"))

from app import make_server
from request_bot import MINI_APP_URL, main

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if not MINI_APP_URL:
        raise SystemExit("Для Mini App нужен публичный HTTPS-домен Railway или TELEGRAM_MINI_APP_URL.")
    with make_server() as server:
        Thread(target=server.serve_forever, daemon=True).start()
        main()

"""Verify Telegram Mini App launch data before trusting a user identity."""
import hmac
import json
import re
import time
from urllib.parse import parse_qsl


def telegram_user(init_data, token):
    if not token or not isinstance(init_data, str) or not 1 <= len(init_data) <= 8192:
        raise ValueError("Invalid launch data")
    pairs = parse_qsl(init_data, keep_blank_values=True, strict_parsing=True, max_num_fields=40)
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("Duplicated launch field")
    received = data.pop("hash", "")
    if not re.fullmatch(r"[a-f0-9]{64}", received):
        raise ValueError("Invalid launch hash")
    check = "\n".join(f"{key}={value}" for key, value in sorted(data.items()))
    key = hmac.digest(b"WebAppData", token.encode(), "sha256")
    expected = hmac.digest(key, check.encode(), "sha256").hex()
    if not hmac.compare_digest(received, expected):
        raise ValueError("Launch signature mismatch")
    age = int(time.time()) - int(data.get("auth_date", "0"))
    if not -60 <= age <= 3600:
        raise ValueError("Expired launch data")
    user = json.loads(data.get("user", "null"))
    if not isinstance(user, dict) or type(user.get("id")) is not int or not 0 < user["id"] < 2**52:
        raise ValueError("Missing Telegram user")
    return user

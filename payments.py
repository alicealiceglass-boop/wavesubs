"""ЮKassa checkout and authenticated payment reconciliation."""
import base64
from uuid import UUID

from store import (BASE_URL, SHOP_ID, SHOP_KEY, TEST_PAYMENTS, api_json,
                   database, find_order, product_title)


def request(path, data=None, idempotence_key=None):
    auth = base64.b64encode(f"{SHOP_ID}:{SHOP_KEY}".encode()).decode()
    headers = {"Authorization": f"Basic {auth}"}
    if idempotence_key:
        headers["Idempotence-Key"] = idempotence_key
    return api_json(f"https://api.yookassa.ru/v3/payments{path}", data, headers)


def amount(order):
    return f"{order['amount']}.00"


def create(order):
    payment = request("", {
        "amount": {"value": amount(order), "currency": "RUB"},
        "capture": True,
        "confirmation": {"type": "redirect",
                         "return_url": f"{BASE_URL}/order/{order['access_key']}"},
        "description": f"{product_title(order)}, заказ #{order['id']}",
        "metadata": {"order_id": str(order["id"])},
    }, order["checkout_key"])
    payment_url = payment.get("confirmation", {}).get("confirmation_url")
    with database() as connection:
        connection.execute(
            "UPDATE orders SET payment_id=?, payment_url=? WHERE id=? AND payment_id IS NULL",
            (payment["id"], payment_url, order["id"]))
    return find_order("id", order["id"])


def reconcile(payment_id):
    try:
        UUID(payment_id)
    except (TypeError, ValueError, AttributeError):
        return
    order = find_order("payment_id", payment_id)
    if not order or order["status"] != "pending":
        return
    payment = request(f"/{payment_id}")
    if (payment.get("id") != payment_id or payment.get("test") is not TEST_PAYMENTS
            or payment.get("metadata", {}).get("order_id") != str(order["id"])
            or payment.get("amount") != {"value": amount(order), "currency": "RUB"}):
        return
    status = {"succeeded": "paid", "canceled": "canceled"}.get(payment.get("status"))
    if status:
        with database() as connection:
            connection.execute("UPDATE orders SET status=? WHERE id=? AND status='pending'",
                               (status, order["id"]))

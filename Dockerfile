FROM python:3.12-slim

WORKDIR /app
COPY store.py request_bot.py mini_app.py mini_auth.py app.py payments.py ./
COPY web/ web/

ENV DEMO=0 \
    ORDERS_DB=/data/orders.sqlite3

CMD ["python", "-u", "mini_app.py"]

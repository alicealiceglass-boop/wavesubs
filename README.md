# Wave Subs · Telegram Mini App

Wave Subs открывает существующую витрину внутри Telegram. В интерфейсе сохранены логотип, анимация волны, главная, каталог, фильтры и карточки подписок. Заявка оформляется в карточке. После сохранения появляется карточка с номером заявки, а бот отправляет подтверждение покупателю и уведомление менеджеру.

## Обновить существующий сервис на Railway

1. Обновите файлы в подключённом репозитории. В корне должны быть Dockerfile, mini_app.py и папка web. Если ранее в Settings → Custom Start Command была прописана команда для request_bot.py, замените её на `python -u mini_app.py`. В Dockerfile эта команда уже задана.
2. В Settings → Networking → Public Networking нажмите Generate Domain. Используйте публичный HTTPS-адрес этого сервиса. При необходимости задайте его полностью в Variables → `TELEGRAM_MINI_APP_URL`. Сервер слушает Railway `PORT` на `0.0.0.0`.
3. У сервиса оставьте одну реплику и том, подключённый к `/data`. В Variables должны быть `TELEGRAM_ORDER_BOT_TOKEN`, `TELEGRAM_ORDER_BOT_USERNAME`, `TELEGRAM_MANAGER_ID`, `TELEGRAM_MANAGER_USERNAME` и `ORDERS_DB=/data/orders.sqlite3`. Для теста задайте `TELEGRAM_ORDER_DEMO=1`. Для работы укажите реальные цены из `.env.example` и `TELEGRAM_ORDER_DEMO=0`. Используйте отдельную базу для тестовых заявок. Платёжные ключи для заявок не нужны.
4. Нажмите Deploy и дождитесь сообщения «Telegram-бот @… запущен в режиме Mini App» в логах. В Telegram отправьте боту `/start` и нажмите «Открыть Wave Subs». При старте бот также регистрирует кнопку меню. Кнопку Launch App в профиле можно дополнительно включить через BotFather → Main Mini App с тем же HTTPS-адресом. Для одного токена держите один запущенный процесс.

[Публичный домен Railway](https://docs.railway.com/networking/domains/working-with-domains) · [Кнопки Telegram Mini Apps](https://core.telegram.org/bots/webapps#launching-mini-apps-from-the-menu-button)

## Проверить заявку

С аккаунта менеджера сначала откройте бота, чтобы он мог присылать сообщения. С другого аккаунта откройте Mini App кнопкой из `/start`, выберите подписку и нажмите «Отправить заявку». На экране появится номер заявки. Менеджер получит карточку в Telegram, а запись появится в реестре `/requests`. Покупатель увидит её по `/status`. Если Telegram ещё ограничивает сообщения от бота, на карточке заявки есть кнопка запроса разрешения.

Заявки и отложенные уведомления сохраняются в SQLite. Реестр работает в боте. Оплату, проверку платежа и активацию менеджер ведёт вручную, внешняя CRM не подключена. Токен храните в Variables, вне репозитория.

Для визуального просмотра откройте `playback_demo.html`. Заявки в этом файле имитируются. `request_bot.py` можно запустить отдельно для прежнего меню в чате, если установлен отдельный токен или комбинированный сервис остановлен. Рабочий запуск Mini App — `mini_app.py`.

Иконки Spotify, YouTube, OpenAI и Deezer взяты из [Simple Icons](https://simpleicons.org/). Иконка Apple Music взята из [Wikimedia Commons](https://commons.wikimedia.org/wiki/File:Apple_Music_Icon.svg).

const byId = (id) => document.getElementById(id);
const currency = new Intl.NumberFormat("ru-RU", { style: "currency", currency: "RUB", maximumFractionDigits: 0 });
const standalone = location.protocol === "file:";
const telegramApp = window.Telegram?.WebApp;
if (telegramApp?.initData) {
  telegramApp.setHeaderColor?.("#061225");
  telegramApp.setBackgroundColor?.("#061225");
  telegramApp.expand?.();
  telegramApp.ready?.();
}
const orderKey = location.pathname.match(/^\/order\/([\w-]{32})$/)?.[1];

async function request(path, payload) {
  const options = payload ? {method: "POST", headers: {"Content-Type": "application/json"},
                             body: JSON.stringify(payload)} : undefined;
  const response = await fetch(path, options);
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "Повторите попытку чуть позже.");
  return data;
}

function link(id, url) {
  const element = byId(id);
  element.hidden = !url;
  if (url) element.href = url;
  else element.removeAttribute("href");
}

function showOrder(order) {
  byId("shop").hidden = true;
  byId("result").hidden = false;
  byId("order-title").textContent = `Заказ №${order.number}`;
  byId("status").textContent = order.label;
  const parts = [order.product, order.variant, currency.format(order.amount)];
  if (order.expires) parts.push(`Подписка до ${order.expires}`);
  if (order.linked) parts.push("Telegram подключён");
  byId("details").textContent = parts.join(" · ");
  link("telegram", order.telegram);
}

async function refreshOrder() {
  byId("shop").hidden = true;
  byId("result").hidden = false;
  try {
    const order = await request(`/api/order/${orderKey}`);
    showOrder(order);
    if (order.status !== "canceled" && (order.status !== "active" || !order.linked)) {
      setTimeout(refreshOrder, order.status === "pending" ? 4000 : 12000);
    }
  } catch {
    byId("status").textContent = "Не удалось проверить заказ. Обновите страницу.";
  }
}

const categories = [
  { id: "music", label: "Музыка", names: ["Музыка"] },
  { id: "ai", label: "Нейросети", names: ["ИИ"] },
  { id: "video", label: "Видео", names: ["Видео"] },
];
const descriptions = {
  spotify: "Подписка на музыку и подкасты в Spotify.",
  "apple-music": "Подписка на музыкальный каталог Apple Music.",
  chatgpt: "Доступ к платному тарифу ChatGPT Plus.",
  youtube: "Подписка на YouTube Premium для просмотра видео и прослушивания музыки.",
  deezer: "Подписка на музыку и персональные подборки Deezer.",
};
const navigation = new URLSearchParams(location.search);
const productId = navigation.get("product");
const categoryId = navigation.get("catalog");

function shopURL(suffix = "") {
  return `${standalone ? location.pathname : "/"}${suffix}`;
}

function categoryOf(product) {
  return categories.find((category) => category.names.includes(product.category));
}

function serviceIcon(product) {
  const icon = document.createElement("img");
  icon.className = "service-icon";
  icon.alt = "";
  icon.width = 44;
  icon.height = 44;
  if (BRAND_ICONS[product.id]) icon.src = BRAND_ICONS[product.id];
  else icon.hidden = true;
  return icon;
}

function productCard(product) {
  const card = document.createElement("a");
  card.className = `service service--${product.id}`;
  card.href = shopURL(`?product=${encodeURIComponent(product.id)}`);
  const info = document.createElement("span");
  info.className = "service-info";
  const title = document.createElement("span");
  title.className = "service-name";
  title.textContent = product.name;
  const meta = document.createElement("span");
  meta.className = "service-meta";
  meta.textContent = `${currency.format(product.price)} · 1 месяц`;
  info.append(title, meta);
  card.append(serviceIcon(product), info);
  return card;
}

function renderHome(products, availableCategories) {
  byId("home").hidden = false;
  byId("category-cards").replaceChildren(...availableCategories.map((category) => {
    const card = document.createElement("a");
    card.className = `category-card category-card--${category.id}`;
    card.href = shopURL(`?catalog=${category.id}`);
    const labels = document.createElement("span");
    labels.className = "category-labels";
    const title = document.createElement("strong");
    title.textContent = category.label;
    const items = products.filter((p) => categoryOf(p) === category);
    const subtitle = document.createElement("span");
    subtitle.textContent = items.map((item) => item.name).join(" · ");
    labels.append(title, subtitle);
    const icons = document.createElement("span");
    icons.className = "category-icons";
    icons.setAttribute("aria-hidden", "true");
    icons.append(...items.slice(0, 3).map(serviceIcon));
    card.append(labels, icons);
    return card;
  }));
  const featured = ["spotify", "chatgpt", "apple-music"].map((id) =>
    products.find((product) => product.id === id)
  ).filter(Boolean);
  for (const product of products) {
    if (featured.length === 3) break;
    if (!featured.includes(product)) featured.push(product);
  }
  byId("popular-products").replaceChildren(...featured.map(productCard));
  byId("launch-prices").replaceChildren(...featured.slice(0, 2).map((product) => {
    const item = document.createElement("a");
    item.className = "launch-item";
    item.href = shopURL(`?product=${encodeURIComponent(product.id)}`);
    const name = document.createElement("span");
    name.textContent = product.name;
    const price = document.createElement("strong");
    price.textContent = currency.format(product.price);
    item.append(name, price);
    return item;
  }));
  byId("launch").hidden = !featured.length;
  if (location.hash) document.getElementById(location.hash.slice(1))?.scrollIntoView();
}

function renderCatalog(products, availableCategories) {
  byId("catalog-view").hidden = false;
  document.title = "Каталог подписок — Wave Subs";
  const current = availableCategories.find((category) => category.id === categoryId);
  byId("category-filters").replaceChildren(...[{ id: "all", label: "Все" }, ...availableCategories].map((category) => {
    const filter = document.createElement("a");
    filter.href = shopURL(`?catalog=${category.id}`);
    filter.textContent = category.label;
    if (category.id === (current?.id || "all")) filter.setAttribute("aria-current", "page");
    return filter;
  }));
  const visible = current ? products.filter((product) => categoryOf(product) === current) : products;
  byId("products").replaceChildren(...visible.map(productCard));
}

function previewRequest(product, variant) {
  const dialog = byId("request-dialog");
  const account = variant === "new" ? "Новый аккаунт" : "Свой аккаунт";
  const price = currency.format(product.price);
  const delivery = byId("request-delivery");
  byId("request-dialog-label").textContent = "Предпросмотр Mini App";
  byId("request-title").textContent = product.name;
  byId("request-summary").textContent = `${account} · 1 месяц · ${price}`;
  byId("request-status").textContent = "Заявка принята · демо";
  byId("manager-order").textContent = "#WS-DEMO";
  byId("manager-product").textContent = product.name;
  byId("manager-variant").textContent = account;
  byId("manager-price").textContent = price;
  dialog.classList.add("request-accepted");
  delivery.hidden = false;
  dialog.showModal();
}

function showMiniAppReceipt(order) {
  const dialog = byId("request-dialog");
  byId("request-dialog-label").textContent = `Заявка #${order.number}`;
  byId("request-status").textContent = order.status;
  byId("request-title").textContent = order.product;
  byId("request-summary").textContent = `${order.variant} · 1 месяц · ${currency.format(order.price)}`;
  byId("request-delivery").hidden = true;
  const managerOK = /^[A-Za-z0-9_]{5,32}$/.test(order.manager);
  const managerURL = managerOK ? `https://t.me/${order.manager}` : null;
  link("request-manager", managerURL);
  byId("request-manager").onclick = (event) => {
    if (managerURL && telegramApp?.openTelegramLink) {
      event.preventDefault();
      telegramApp.openTelegramLink(managerURL);
    }
  };
  const notices = byId("request-notifications");
  notices.hidden = !(telegramApp?.isVersionAtLeast?.("6.9") && telegramApp?.requestWriteAccess
                     && ["Новая", "В работе"].includes(order.status));
  notices.onclick = () => telegramApp.requestWriteAccess((granted) => { if (granted) notices.hidden = true; });
  dialog.classList.add("request-accepted");
  dialog.showModal();
}

function setupMiniAppRequest(form, product, readVariant) {
  const submit = byId("request-submit");
  const error = byId("request-error");
  submit.hidden = false;
  byId("request-note").textContent = "После заявки менеджер свяжется с тобой в Telegram.";
  let pendingVariant;
  let requestKey;
  form.addEventListener("submit", async () => {
    if (submit.disabled) return;
    const variant = readVariant();
    if (variant !== pendingVariant || !requestKey) {
      requestKey = crypto.randomUUID();
      pendingVariant = variant;
    }
    error.hidden = true;
    submit.disabled = true;
    submit.textContent = "Отправляем…";
    try {
      const order = await request("/api/telegram-requests", {
        init_data: telegramApp.initData, product_id: product.id,
        variant, price: product.price, request_key: requestKey,
      });
      showMiniAppReceipt(order);
    } catch (failure) {
      error.textContent = failure.message;
      error.hidden = false;
    } finally {
      submit.disabled = false;
      submit.textContent = "Отправить заявку";
    }
  });
}

function renderProduct(product, config) {
  byId("product-view").hidden = false;
  document.title = `${product.name} — Wave Subs`;
  const category = categoryOf(product);
  if (category) byId("product-back").href = shopURL(`?catalog=${category.id}`);
  const logo = byId("product-logo");
  if (BRAND_ICONS[product.id]) logo.src = BRAND_ICONS[product.id];
  else logo.hidden = true;
  byId("product-category").textContent = category?.label || product.category;
  byId("product-name").textContent = product.name;
  byId("product-description").textContent = descriptions[product.id] || "Подписка на один месяц.";
  byId("price").textContent = currency.format(product.price);
  const newOption = byId("new-account");
  const supportsNew = product.variants.includes("new");
  newOption.hidden = !supportsNew;
  newOption.querySelector("input").disabled = !supportsNew;

  const form = byId("checkout");
  const readVariant = () => new FormData(form).get("variant");
  form.addEventListener("submit", (event) => event.preventDefault());
  const bot = config.order_bot || "";
  if (config.mini_app && telegramApp?.initData) {
    setupMiniAppRequest(form, product, readVariant);
  } else if (config.mini_app && /^[A-Za-z0-9_]{5,32}$/.test(bot)) {
    link("request-telegram", `https://t.me/${bot}`);
    byId("request-telegram").textContent = "Открыть Wave Subs в Telegram";
    byId("request-note").textContent = "Заявки принимаются в приложении Wave Subs внутри Telegram.";
  } else if (config.mock) {
    const preview = byId("request-preview");
    preview.hidden = false;
    preview.addEventListener("click", () => previewRequest(product, readVariant()));
    byId("request-note").textContent = "Демо повторяет оформление заявки внутри Mini App.";
  } else if (/^[A-Za-z0-9_]{5,32}$/.test(bot)) {
    const updateLink = () => {
      const start = `ws_${product.id}_${readVariant()}`;
      const valid = /^[A-Za-z0-9_-]{1,64}$/.test(start);
      link("request-telegram", valid ? `https://t.me/${bot}?start=${start}` : null);
    };
    form.addEventListener("change", updateLink);
    updateLink();
  } else {
    byId("request-note").textContent = "Приём заявок в Telegram пока не подключён.";
  }
}

function setSupport(contact) {
  if (!contact) return;
  const support = byId("support");
  if (/^@[a-z\d_]{5,32}$/i.test(contact)) support.href = `https://t.me/${contact.slice(1)}`;
  else if (/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(contact)) support.href = `mailto:${contact}`;
  else support.textContent = contact;
  support.hidden = false;
}

async function setup() {
  if (standalone) {
    document.querySelectorAll('a[href^="/"]').forEach((anchor) => {
      anchor.href = shopURL(anchor.getAttribute("href").slice(1));
    });
  }
  const config = standalone
    ? { products: JSON.parse(byId("demo-catalog").textContent), preview: true, mock: true }
    : await request("/api/catalog");
  byId("mode").hidden = !config.preview;
  setSupport(config.support);
  if (orderKey) return refreshOrder();
  const products = config.products;
  if (!products.length) throw new Error("Каталог временно недоступен.");
  const availableCategories = categories.filter((category) => products.some((p) => categoryOf(p) === category));
  byId("shop").hidden = false;
  if (productId) {
    const product = products.find((item) => item.id === productId);
    if (product) renderProduct(product, config);
    else {
      byId("catalog-error").textContent = "Эта подписка сейчас недоступна.";
      byId("catalog-error").hidden = false;
      renderCatalog(products, availableCategories);
    }
  } else if (categoryId !== null) renderCatalog(products, availableCategories);
  else renderHome(products, availableCategories);
  dispatchEvent(new Event("wave:view-ready"));
}

setup().catch(() => {
  byId("catalog-error").textContent = "Не удалось загрузить каталог. Обновите страницу.";
  byId("catalog-error").hidden = false;
});

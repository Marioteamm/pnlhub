"""
Система перекладів для бота.
Підтримувані мови: uk (українська), en (english), ru (русский)
"""
import logging

logger = logging.getLogger(__name__)


class _FormatKwargs(dict):
    """Безпечне підставляння: відсутній ключ → у лог + залишаємо {key} у тексті (не мовчки ігноруємо)."""

    def __missing__(self, key: str) -> str:
        logger.warning("i18n: відсутній аргумент format для плейсхолдера %r", key)
        return "{" + key + "}"


TEXTS = {

    # ── Вибір мови ────────────────────────────────────────────────────────────
    "choose_language": {
        "uk": "🌍 Оберіть мову / Choose language / Выберите язык:",
        "en": "🌍 Oберіть мову / Choose language / Выберите язык:",
        "ru": "🌍 Оберіть мову / Choose language / Выберите язык:",
    },
    "language_set": {
        "uk": "✅ Мову встановлено: Українська 🇺🇦",
        "en": "✅ Language set: English 🇬🇧",
        "ru": "✅ Язык установлен: Русский 🇷🇺",
    },

    # ── /start ────────────────────────────────────────────────────────────────
    "start_welcome": {
        "uk": (
            "👋 Привіт, *{name}*!\n"
            "━━━━━━━━━━━━━━━━━━\n"
            "📡 Біржі: {status}\n"
            "━━━━━━━━━━━━━━━━━━"
        ),
        "en": (
            "👋 Hello, *{name}*!\n"
            "━━━━━━━━━━━━━━━━━━\n"
            "📡 Exchanges: {status}\n"
            "━━━━━━━━━━━━━━━━━━"
        ),
        "ru": (
            "👋 Привет, *{name}*!\n"
            "━━━━━━━━━━━━━━━━━━\n"
            "📡 Биржи: {status}\n"
            "━━━━━━━━━━━━━━━━━━"
        ),
    },
    "status_connected":    {"uk": "✅ Підключено",    "en": "✅ Connected",    "ru": "✅ Подключено"},
    "status_disconnected": {"uk": "❌ Не підключено", "en": "❌ Not connected", "ru": "❌ Не подключено"},

    # ── Кнопки start ─────────────────────────────────────────────────────────
    "btn_connect":    {"uk": "🔗 Підключити MEXC",  "en": "🔗 Connect MEXC",  "ru": "🔗 Подключить MEXC"},
    "btn_my_trades":  {"uk": "📊 Мої угоди",        "en": "📊 My Trades",     "ru": "📊 Мои сделки"},
    "btn_download":   {"uk": "📥 Завантажити файл", "en": "📥 Download File", "ru": "📥 Скачать файл"},
    "btn_settings":   {"uk": "⚙️ Налаштування",     "en": "⚙️ Settings",      "ru": "⚙️ Настройки"},

    # ── /connect ──────────────────────────────────────────────────────────────
    "already_connected": {
        "uk": "⚠️ Ти вже підключений до MEXC!\nСпочатку використай /disconnect, потім /connect.",
        "en": "⚠️ You are already connected to MEXC!\nFirst use /disconnect, then /connect.",
        "ru": "⚠️ Ты уже подключён к MEXC!\nСначала используй /disconnect, потом /connect.",
    },
    "connect_ask_key": {
        "uk": (
            "🔐 *Підключення API*\n\n"
            "Крок 1/2: Надішли свій *API Key*\n\n"
            "📌 Як отримати:\n"
            "1. Відкрий свою біржу → Profile → API\n"
            "2. Create API Key\n"
            "3. Увімкни *Read* + *Trading information* ✅\n\n"
            "Введи /cancel щоб скасувати."
        ),
        "en": (
            "🔐 *Connect API*\n\n"
            "Step 1/2: Send your *API Key*\n\n"
            "📌 How to get it:\n"
            "1. Open your exchange → Profile → API\n"
            "2. Create API Key\n"
            "3. Enable *Read* + *Trading information* ✅\n\n"
            "Type /cancel to abort."
        ),
        "ru": (
            "🔐 *Подключение API*\n\n"
            "Шаг 1/2: Отправь свой *API Key*\n\n"
            "📌 Как получить:\n"
            "1. Открой свою биржу → Профиль → API\n"
            "2. Create API Key\n"
            "3. Включи *Read* + *Trading information* ✅\n\n"
            "Введи /cancel для отмены."
        ),
    },
    "connect_ask_secret": {
        "uk": "✅ API Key отримано!\n\nКрок 2/2: Надішли *API Secret*",
        "en": "✅ API Key received!\n\nStep 2/2: Send your *API Secret*",
        "ru": "✅ API Key получен!\n\nШаг 2/2: Отправь *API Secret*",
    },
    "connect_checking": {
        "uk": "🔄 Перевіряю з'єднання з MEXC...",
        "en": "🔄 Checking MEXC connection...",
        "ru": "🔄 Проверяю подключение к MEXC...",
    },
    "connect_success": {
        "uk": "✅ *Підключено успішно!*\n\nAPI ключі збережені та зашифровані 🔐",
        "en": "✅ *Connected successfully!*\n\nAPI keys saved and encrypted 🔐",
        "ru": "✅ *Подключено успешно!*\n\nAPI ключи сохранены и зашифрованы 🔐",
    },
    "connect_error": {
        "uk": "❌ *Помилка підключення:*\n{error}\n\nПеревір ключі та спробуй /connect знову.",
        "en": "❌ *Connection error:*\n{error}\n\nCheck your keys and try /connect again.",
        "ru": "❌ *Ошибка подключения:*\n{error}\n\nПроверь ключи и попробуй /connect снова.",
    },
    "connect_cancelled": {
        "uk": "❌ Підключення скасовано.\nВикористай /connect щоб спробувати знову.",
        "en": "❌ Connection cancelled.\nUse /connect to try again.",
        "ru": "❌ Подключение отменено.\nИспользуй /connect чтобы попробовать снова.",
    },
    "disconnect_success": {
        "uk": "✅ API ключі видалено.\nЩоб підключитись знову — /connect",
        "en": "✅ API keys removed.\nTo reconnect — /connect",
        "ru": "✅ API ключи удалены.\nЧтобы подключиться снова — /connect",
    },
    "not_connected": {
        "uk": "❌ Немає підключеної біржі.\nВикористай /connect щоб додати API.",
        "en": "❌ No exchange connected.\nUse /connect to add your API.",
        "ru": "❌ Нет подключённой биржи.\nИспользуй /connect чтобы добавить API.",
    },

    # ── /sync ─────────────────────────────────────────────────────────────────
    "sync_pick_prompt": {
        "uk": (
            "📅 *Обери період синхронізації*\n\n"
            "Підтягнемо *ф'ючерсні* угоди з бірж за останні 10, 20 або 30 днів. "
            "На MEXC додатково оновлюється трекер позицій."
        ),
        "en": (
            "📅 *Choose sync period*\n\n"
            "We'll pull *futures* trades from exchanges for the last 10, 20, or 30 days. "
            "MEXC also refreshes the position tracker."
        ),
        "ru": (
            "📅 *Выбери период синхронизации*\n\n"
            "Подтянем *фьючерсные* сделки за последние 10, 20 или 30 дней. "
            "Для MEXC также обновляется трекер позиций."
        ),
    },
    "sync_started": {
        "uk": "🔄 Синхронізую угоди та перевіряю позиції…",
        "en": "🔄 Syncing trades and checking positions…",
        "ru": "🔄 Синхронизирую сделки и проверяю позиции…",
    },
    "sync_started_with_period": {
        "uk": "📅 *Обрано:* останні *{days}* д.\n\n🔄 Синхронізую угоди та позиції…",
        "en": "📅 *Selected:* last *{days}* days\n\n🔄 Syncing trades and positions…",
        "ru": "📅 *Выбрано:* последние *{days}* дн.\n\n🔄 Синхронизирую сделки и позиции…",
    },
    "sync_period_ack": {
        "uk": "Період: {days} д.",
        "en": "Period: {days} d.",
        "ru": "Период: {days} дн.",
    },
    "sync_done": {
        "uk": (
            "✅ *Синхронізація завершена!*\n\n"
            "📅 Період: *останні {days} д.*\n\n"
            "📊 Нових записів: *{new}*\n📁 Всього в базі: *{total}*"
        ),
        "en": (
            "✅ *Sync complete!*\n\n"
            "📅 Period: *last {days} days*\n\n"
            "📊 New records: *{new}*\n📁 Total in DB: *{total}*"
        ),
        "ru": (
            "✅ *Синхронизация завершена!*\n\n"
            "📅 Период: *последние {days} дн.*\n\n"
            "📊 Новых записей: *{new}*\n📁 Всего в базе: *{total}*"
        ),
    },
    "sync_timeout": {
        "uk": (
            "⏱ *Таймаут синхронізації* (біржа довго не відповідає).\n\n"
            "Спробуй /sync за хвилину або перевір мережу / API ліміти."
        ),
        "en": (
            "⏱ *Sync timed out* (exchange took too long).\n\n"
            "Try /sync again in a minute or check your network / API limits."
        ),
        "ru": (
            "⏱ *Таймаут синхронизации* (биржа долго не отвечает).\n\n"
            "Попробуй /sync через минуту или проверь сеть / лимиты API."
        ),
    },
    "sync_failed": {
        "uk": (
            "❌ *Не вдалося синхронізувати*\n\n"
            "Спробуй ще раз через хвилину. Якщо повторюється — перевір API-ключі (лише Read) у `/exchanges`."
        ),
        "en": (
            "❌ *Sync failed*\n\n"
            "Try again in a minute. If it persists — check read-only API keys in `/exchanges`."
        ),
        "ru": (
            "❌ *Не удалось синхронизировать*\n\n"
            "Попробуй через минуту. Если повторяется — проверь API-ключи (только Read) в `/exchanges`."
        ),
    },
    "error_generic": {
        "uk": "❌ Щось пішло не так. Спробуй пізніше або напиши в підтримку через `/settings`.",
        "en": "❌ Something went wrong. Try again later or contact support via `/settings`.",
        "ru": "❌ Что-то пошло не так. Попробуй позже или напиши в поддержку через `/settings`.",
    },
    "error_download": {
        "uk": "❌ Не вдалося згенерувати файл. Спробуй `/download` ще раз.",
        "en": "❌ Could not generate the file. Try `/download` again.",
        "ru": "❌ Не удалось сгенерировать файл. Попробуй `/download` снова.",
    },
    "error_stats": {
        "uk": "❌ Не вдалося побудувати графік. Спробуй `/stats` пізніше.",
        "en": "❌ Could not build the chart. Try `/stats` later.",
        "ru": "❌ Не удалось построить график. Попробуй `/stats` позже.",
    },

    # ── /positions ────────────────────────────────────────────────────────────
    "no_positions": {
        "uk": "📭 Немає відкритих позицій",
        "en": "📭 No open positions",
        "ru": "📭 Нет открытых позиций",
    },
    "positions_header": {
        "uk": "📊 *Відкриті позиції ({count}) | {time} UTC*\n",
        "en": "📊 *Open Positions ({count}) | {time} UTC*\n",
        "ru": "📊 *Открытые позиции ({count}) | {time} UTC*\n",
    },
    "pos_unrealized":  {"uk": "Нереаліз PnL", "en": "Unrealized PnL", "ru": "Нереализ PnL"},
    "pos_realized":    {"uk": "Реаліз PnL",   "en": "Realized PnL",   "ru": "Реализ PnL"},
    "pos_volume":      {"uk": "Обсяг",         "en": "Volume",         "ru": "Объём"},
    "pos_margin":      {"uk": "Маржа",         "en": "Margin",         "ru": "Маржа"},
    "pos_liquidation": {"uk": "Ліквідація",    "en": "Liquidation",    "ru": "Ликвидация"},
    "pos_total_unrealized": {
        "uk": "Загальний нереаліз PnL",
        "en": "Total Unrealized PnL",
        "ru": "Общий нереализ PnL",
    },
    "pos_updates": {
        "uk": "🔄 _Оновлюється кожні 10 сек_",
        "en": "🔄 _Updates every 10 sec_",
        "ru": "🔄 _Обновляется каждые 10 сек_",
    },
    "pos_opened_msg": {
        "uk": "📈 *Нова позиція відкрита!*\n\n{exchange_icon} *{exchange_name}* | *{symbol}* | {type} {leverage}x\n🎯 Ціна входу: `{entry}`\n💵 Розмір: `{size_usdt:.2f}` USDT\n\n_Слідкую за PnL кожні 10 сек..._",
        "en": "📈 *New position opened!*\n\n{exchange_icon} *{exchange_name}* | *{symbol}* | {type} {leverage}x\n🎯 Entry price: `{entry}`\n💵 Size: `{size_usdt:.2f}` USDT\n\n_Tracking PnL every 10 sec..._",
        "ru": "📈 *Новая позиция открыта!*\n\n{exchange_icon} *{exchange_name}* | *{symbol}* | {type} {leverage}x\n🎯 Цена входа: `{entry}`\n💵 Размер: `{size_usdt:.2f}` USDT\n\n_Слежу за PnL каждые 10 сек..._",
    },
    "pos_closed_msg": {
        "uk": "{emoji} *Позиція закрита!*\n\n{exchange_icon} *{exchange_name}* | *{symbol}* | {type} {leverage}x\n💰 Реаліз PnL: `{pnl:+.4f}` USDT",
        "en": "{emoji} *Position closed!*\n\n{exchange_icon} *{exchange_name}* | *{symbol}* | {type} {leverage}x\n💰 Realized PnL: `{pnl:+.4f}` USDT",
        "ru": "{emoji} *Позиция закрыта!*\n\n{exchange_icon} *{exchange_name}* | *{symbol}* | {type} {leverage}x\n💰 Реализ PnL: `{pnl:+.4f}` USDT",
    },

    # ── /table ────────────────────────────────────────────────────────────────
    "no_trades": {
        "uk": "📭 Закритих угод ще немає.\n\nБот автоматично фіксує позиції коли вони закриваються. 📊",
        "en": "📭 No closed trades yet.\n\nThe bot automatically records positions when they close. 📊",
        "ru": "📭 Закрытых сделок ещё нет.\n\nБот автоматически фиксирует позиции когда они закрываются. 📊",
    },
    "table_header": {
        "uk": "📊 *Останні 10 угод:*\n",
        "en": "📊 *Last 10 trades:*\n",
        "ru": "📊 *Последние 10 сделок:*\n",
    },
    "table_footer": {
        "uk": "\n📥 /download — повний файл",
        "en": "\n📥 /download — full file",
        "ru": "\n📥 /download — полный файл",
    },

    # ── /download ─────────────────────────────────────────────────────────────
    "download_choose": {
        "uk": "📥 *Завантажити таблицю угод*\n\nВсього угод: *{count}*\n\nОберіть формат файлу:",
        "en": "📥 *Download trades table*\n\nTotal trades: *{count}*\n\nChoose file format:",
        "ru": "📥 *Скачать таблицу сделок*\n\nВсего сделок: *{count}*\n\nВыберите формат файла:",
    },
    "no_trades_download": {
        "uk": "📭 Немає угод для завантаження.",
        "en": "📭 No trades to download.",
        "ru": "📭 Нет сделок для скачивания.",
    },
    "generating_excel": {
        "uk": "⏳ Генерую Excel файл ({count} угод)...",
        "en": "⏳ Generating Excel file ({count} trades)...",
        "ru": "⏳ Генерирую Excel файл ({count} сделок)...",
    },
    "generating_pdf": {
        "uk": "⏳ Генерую PDF файл ({count} угод)...",
        "en": "⏳ Generating PDF file ({count} trades)...",
        "ru": "⏳ Генерирую PDF файл ({count} сделок)...",
    },
    "excel_caption": {
        "uk": "📊 *MEXC Trading Report — Excel*\nУгод: {count}\n• Всі угоди\n• Тижневий підсумок\n• Статистика по парах",
        "en": "📊 *MEXC Trading Report — Excel*\nTrades: {count}\n• All trades\n• Weekly summary\n• Stats by pair",
        "ru": "📊 *MEXC Trading Report — Excel*\nСделок: {count}\n• Все сделки\n• Недельный итог\n• Статистика по парам",
    },
    "pdf_caption": {
        "uk": "📄 *MEXC Trading Report — PDF*\nУгод: {count}\n• Зведена статистика\n• Таблиця всіх угод\n• Кольоровий PnL",
        "en": "📄 *MEXC Trading Report — PDF*\nTrades: {count}\n• Summary stats\n• All trades table\n• Color-coded PnL",
        "ru": "📄 *MEXC Trading Report — PDF*\nСделок: {count}\n• Сводная статистика\n• Таблица всех сделок\n• Цветной PnL",
    },

    # ── /summary ──────────────────────────────────────────────────────────────
    "no_weekly_trades": {
        "uk": "📭 За останні 7 днів угод не знайдено.",
        "en": "📭 No trades found in the last 7 days.",
        "ru": "📭 За последние 7 дней сделок не найдено.",
    },
    "summary_text": {
        "uk": (
            "📅 *Тижнева статистика (7 днів)*\n\n"
            "{emoji} *Загальний PnL:* `{pnl:+.4f}` USDT\n\n"
            "📊 *Угоди:*\n"
            "• Всього: {total}\n"
            "• ✅ Прибуткових: {wins}\n"
            "• ❌ Збиткових: {losses}\n"
            "• 🎯 Виграшів: {win_rate:.1f}%\n\n"
            "🏆 *Найкраща:* {best_pair} `{best_pnl:+.4f}` USDT\n"
            "💔 *Найгірша:* {worst_pair} `{worst_pnl:+.4f}` USDT\n\n"
            "📥 /download — завантажити файл"
        ),
        "en": (
            "📅 *Weekly Summary (7 days)*\n\n"
            "{emoji} *Total PnL:* `{pnl:+.4f}` USDT\n\n"
            "📊 *Trades:*\n"
            "• Total: {total}\n"
            "• ✅ Winning: {wins}\n"
            "• ❌ Losing: {losses}\n"
            "• 🎯 Win rate: {win_rate:.1f}%\n\n"
            "🏆 *Best trade:* {best_pair} `{best_pnl:+.4f}` USDT\n"
            "💔 *Worst trade:* {worst_pair} `{worst_pnl:+.4f}` USDT\n\n"
            "📥 /download — download file"
        ),
        "ru": (
            "📅 *Недельная статистика (7 дней)*\n\n"
            "{emoji} *Общий PnL:* `{pnl:+.4f}` USDT\n\n"
            "📊 *Сделки:*\n"
            "• Всего: {total}\n"
            "• ✅ Прибыльных: {wins}\n"
            "• ❌ Убыточных: {losses}\n"
            "• 🎯 Побед: {win_rate:.1f}%\n\n"
            "🏆 *Лучшая:* {best_pair} `{best_pnl:+.4f}` USDT\n"
            "💔 *Худшая:* {worst_pair} `{worst_pnl:+.4f}` USDT\n\n"
            "📥 /download — скачать файл"
        ),
    },

    # ── /settings ─────────────────────────────────────────────────────────────
    "settings_text": {
        "uk": "⚙️ *Налаштування*\n\nОберіть що хочете змінити:",
        "en": "⚙️ *Settings*\n\nChoose what you want to change:",
        "ru": "⚙️ *Настройки*\n\nВыберите что хотите изменить:",
    },
    "btn_change_language": {
        "uk": "🌍 Змінити мову",
        "en": "🌍 Change language",
        "ru": "🌍 Сменить язык",
    },
    "btn_change_api": {
        "uk": "🔑 Змінити API ключ",
        "en": "🔑 Change API key",
        "ru": "🔑 Сменить API ключ",
    },
    "btn_back": {
        "uk": "◀️ Назад",
        "en": "◀️ Back",
        "ru": "◀️ Назад",
    },
}


def t(key: str, lang: str, **kwargs) -> str:
    """Повертає переклад для заданого ключа і мови."""
    lang = lang or "en"
    translations = TEXTS.get(key, {})
    text = translations.get(lang) or translations.get("en") or f"[{key}]"
    if kwargs:
        try:
            text = text.format(**kwargs)
        except (KeyError, ValueError):
            pass
    return text


# ── Додаткові переклади для multi-exchange ────────────────────────────────────
EXTRA_TEXTS = {
    "choose_exchange": {
        "uk": (
            "🏦 *Підключення біржі*\n\n"
            "Після вибору з’явиться *інструкція з безпеки* і що вмикати на біржі (лише читання, без виводу).\n\n"
            "Оберіть біржу:"
        ),
        "en": (
            "🏦 *Connect Exchange*\n\n"
            "After you pick one, you’ll see *safety tips* and which permissions to enable (read-only, no withdrawals).\n\n"
            "Choose exchange:"
        ),
        "ru": (
            "🏦 *Подключение биржи*\n\n"
            "После выбора появится *инструкция по безопасности* и какие галочки ставить (только чтение, без вывода).\n\n"
            "Выберите биржу:"
        ),
    },
    "exchanges_header": {
        "uk": "🏦 *Підключені біржі:*\n",
        "en": "🏦 *Connected exchanges:*\n",
        "ru": "🏦 *Подключённые биржи:*\n",
    },
    "exchanges_manage": {
        "uk": "Оберіть біржу для управління:",
        "en": "Choose an exchange to manage:",
        "ru": "Выберите биржу для управления:",
    },
    "no_exchanges": {
        "uk": "📭 Немає підключених бірж.\n\nДодай першу біржу нижче:",
        "en": "📭 No exchanges connected.\n\nAdd your first exchange below:",
        "ru": "📭 Нет подключённых бирж.\n\nДобавь первую биржу ниже:",
    },
    "connect_checking_exchange": {
        "uk": "🔄 Перевіряю з'єднання з *{exchange}*...",
        "en": "🔄 Checking connection to *{exchange}*...",
        "ru": "🔄 Проверяю подключение к *{exchange}*...",
    },
    "connect_exchange_lost": {
        "uk": "❌ Сесію підключення втрачено. Натисни /connect і обери біржу знову.",
        "en": "❌ Connection session expired. Tap /connect and choose the exchange again.",
        "ru": "❌ Сессия подключения потеряна. Нажми /connect и выбери биржу снова.",
    },
    "connect_ask_key_exchange": {
        "uk": (
            "🔐 *Підключення {exchange}*\n\n"
            "{security}\n"
            "{guide}\n"
            "━━━━━━━━━━━━━━━━━━\n"
            "🔐 *Крок 1/2:* надішли свій *API Key* одним повідомленням.\n\n"
            "/cancel — скасувати"
        ),
        "en": (
            "🔐 *Connecting {exchange}*\n\n"
            "{security}\n"
            "{guide}\n"
            "━━━━━━━━━━━━━━━━━━\n"
            "🔐 *Step 1/2:* send your *API Key* in one message.\n\n"
            "/cancel — abort"
        ),
        "ru": (
            "🔐 *Подключение {exchange}*\n\n"
            "{security}\n"
            "{guide}\n"
            "━━━━━━━━━━━━━━━━━━\n"
            "🔐 *Шаг 1/2:* отправь свой *API Key* одним сообщением.\n\n"
            "/cancel — отмена"
        ),
    },
    "connect_security_block": {
        "uk": (
            "🔒 *Безпека API*\n"
            "• Ключі в боті *зашифровані*; ми *не виводимо* кошти й не торгуємо від твого імені.\n"
            "• Краще створи *окремий* ключ лише для цього бота.\n"
            "• *Вивід (Withdraw)* — завжди *ВИМКНЕНО*.\n"
            "• Увімкни лише *читання* (Read / View); *торгівлю та перекази* не вмикай.\n"
        ),
        "en": (
            "🔒 *API safety*\n"
            "• Keys are *encrypted* in the bot; we *cannot withdraw* or trade on your behalf.\n"
            "• Prefer a *dedicated* API key for this bot only.\n"
            "• *Withdrawals* — always *OFF*.\n"
            "• Enable only *read* (Read / View); do *not* enable trading or transfers.\n"
        ),
        "ru": (
            "🔒 *Безопасность API*\n"
            "• Ключи *зашифрованы*; мы *не выводим* средства и не торгуем за вас.\n"
            "• Лучше отдельный ключ только для этого бота.\n"
            "• *Вывод (Withdraw)* — всегда *ВЫКЛ*.\n"
            "• Включай только *чтение* (Read / View); *торговлю и переводы* не включай.\n"
        ),
    },
    "connect_guide_mexc": {
        "uk": (
            "📘 *MEXC — як створити ключ*\n"
            "1. [API Management](https://www.mexc.com/user/openapi) (або Профіль → API).\n"
            "2. *Create API* — задай назву.\n"
            "3. Дозволи: увімкни *читання* рахунку / *View*; для ф'ючерсів потрібен доступ до *contract / futures* (читання позицій та історії), як у формі біржі.\n"
            "4. *Withdraw* — вимкни. Торгівлю не вмикай.\n"
            "5. Збережи *Secret* — показується один раз.\n"
        ),
        "en": (
            "📘 *MEXC — create API key*\n"
            "1. [API Management](https://www.mexc.com/user/openapi) (Profile → API).\n"
            "2. *Create API* — set a label.\n"
            "3. Permissions: enable *read / view*; for futures the bot needs *contract (futures) read* (positions & history) as labeled on MEXC.\n"
            "4. *Withdraw* — OFF. Do not enable trading.\n"
            "5. Save *Secret* — shown only once.\n"
        ),
        "ru": (
            "📘 *MEXC — ключ API*\n"
            "1. [API Management](https://www.mexc.com/user/openapi) (Профиль → API).\n"
            "2. *Create API* — имя ключа.\n"
            "3. Права: *чтение / view*; для фьючерсов нужен доступ к *contract / futures* (позиции и история), как в форме биржи.\n"
            "4. *Withdraw* — выкл. Торговлю не включать.\n"
            "5. Сохрани *Secret* — показывается один раз.\n"
        ),
    },
    "connect_guide_binance": {
        "uk": (
            "📘 *Binance — як створити ключ*\n"
            "1. [API Management](https://www.binance.com/en/my/settings/api-management) (Акаунт → API Management).\n"
            "2. *Create API* → тип *System generated* (за потреби пройди 2FA).\n"
            "3. У *API restrictions*: увімкни *Enable Reading*.\n"
            "4. Для ф'ючерсів/PnL у боті потрібен доступ до *Futures* API (читання): увімкни *Futures* лише якщо біржа показує це окремо; *Withdrawals* — *вимкнено*.\n"
            "5. *Enable Spot & Margin Trading* — не вмикай, якщо хочеш мінімум прав (якщо перевірка не пройде — дозволь лише Read за документацією Binance).\n"
            "6. Обмеження по IP — бажано вказати IP сервера бота, якщо знаєш.\n"
        ),
        "en": (
            "📘 *Binance — create API key*\n"
            "1. [API Management](https://www.binance.com/en/my/settings/api-management) (Account → API).\n"
            "2. *Create API* → *System generated* (complete 2FA if asked).\n"
            "3. Under *API restrictions*: enable *Enable Reading*.\n"
            "4. For futures/PnL this bot needs *Futures* API access (read): enable *Futures* if shown separately; *Withdrawals* — *disabled*.\n"
            "5. Leave *Enable Spot & Margin Trading* off if you want minimal rights (if the test fails, follow Binance docs for read-only + balance read).\n"
            "6. IP restriction — recommended if you know the server IP.\n"
        ),
        "ru": (
            "📘 *Binance — ключ API*\n"
            "1. [API Management](https://www.binance.com/en/my/settings/api-management) (Аккаунт → API).\n"
            "2. *Create API* → *System generated* (2FA при необходимости).\n"
            "3. В *API restrictions*: *Enable Reading*.\n"
            "4. Для фьючерсов/PnL нужен доступ к *Futures* API (чтение): *Futures* — если отдельно; *Withdrawals* — *выкл*.\n"
            "5. *Enable Spot & Margin Trading* — не включай для минимума прав (если тест не пройдёт — см. документацию Binance).\n"
            "6. Ограничение по IP — желательно.\n"
        ),
    },
    "connect_guide_okx": {
        "uk": (
            "📘 *OKX — як створити ключ*\n"
            "1. [API](https://www.okx.com/account/my-api) (Акаунт → API).\n"
            "2. *Create API key* → *Trade* або *Third-party app* — обери режим з правами *Read only* / лише *Read*, якщо є.\n"
            "3. Права: *Read* (перегляд балансу, угод). *Trade* та *Withdraw* — *вимкни*.\n"
            "4. Запиши *Passphrase* — він задається при створенні й потрібен боту окремо від Secret.\n"
        ),
        "en": (
            "📘 *OKX — create API key*\n"
            "1. [API](https://www.okx.com/account/my-api) (Account → API).\n"
            "2. *Create API key* — pick a mode that allows *Read only* if available.\n"
            "3. Permissions: *Read* (balance, trades). *Trade* and *Withdraw* — *OFF*.\n"
            "4. Save *Passphrase* — set at creation; the bot needs it besides the Secret.\n"
        ),
        "ru": (
            "📘 *OKX — ключ API*\n"
            "1. [API](https://www.okx.com/account/my-api) (Аккаунт → API).\n"
            "2. *Create API key* — выбери режим с *Read only*, если есть.\n"
            "3. Права: *Read*. *Trade* и *Withdraw* — *выкл*.\n"
            "4. Сохрани *Passphrase* — задаётся при создании, нужен боту отдельно.\n"
        ),
    },
    "connect_guide_bingx": {
        "uk": (
            "📘 *BingX — як створити ключ*\n"
            "1. [API Management](https://bingx.com/en-us/account/api/) (Акаунт → API Management).\n"
            "2. *Create API*.\n"
            "3. Обери *Read-Only* / *Читання*, якщо біржа пропонує пресет.\n"
            "4. *Withdraw* та права на торгівлю — *не вмикай*.\n"
            "5. За бажанням прив'яжи IP.\n"
        ),
        "en": (
            "📘 *BingX — create API key*\n"
            "1. [API Management](https://bingx.com/en-us/account/api/) (Account → API).\n"
            "2. *Create API*.\n"
            "3. Choose *Read-Only* if offered.\n"
            "4. Do *not* enable *Withdraw* or trading permissions.\n"
            "5. Optional: bind IP.\n"
        ),
        "ru": (
            "📘 *BingX — ключ API*\n"
            "1. [API Management](https://bingx.com/en-us/account/api/) (Аккаунт → API).\n"
            "2. *Create API*.\n"
            "3. *Read-Only*, если есть пресет.\n"
            "4. *Withdraw* и торговлю — не включать.\n"
            "5. По желанию IP.\n"
        ),
    },
    "connect_guide_gate": {
        "uk": (
            "📘 *Gate.io — як створити ключ*\n"
            "1. Профіль на gate.io → *API Management* → *API Keys*.\n"
            "2. *Create API Key* — назва, за потреби IP whitelist.\n"
            "3. У списку прав увімкни лише *Read* / перегляд (Spot та/або Futures *read* залежно від форми).\n"
            "4. *Withdraw* — *вимкни*. Торгівлю не вмикай.\n"
        ),
        "en": (
            "📘 *Gate.io — create API key*\n"
            "1. Profile on gate.io → *API Management* → *API Keys*.\n"
            "2. *Create API Key* — label; optional IP whitelist.\n"
            "3. Enable only *Read* / view (Spot and/or Futures *read* per the form).\n"
            "4. *Withdraw* — *OFF*. Do not enable trading.\n"
        ),
        "ru": (
            "📘 *Gate.io — ключ API*\n"
            "1. Профиль на gate.io → *API Management* → *API Keys*.\n"
            "2. *Create API Key* — имя, при необходимости IP.\n"
            "3. Только *Read* / просмотр (Spot/Futures read по форме).\n"
            "4. *Withdraw* — *выкл*. Торговлю не включать.\n"
        ),
    },
    "connect_success_exchange": {
        "uk": "✅ *{exchange} підключено!*\n\nAPI ключі збережені та зашифровані 🔐\n\n/sync — синхронізувати угоди",
        "en": "✅ *{exchange} connected!*\n\nAPI keys saved and encrypted 🔐\n\n/sync — sync trades",
        "ru": "✅ *{exchange} подключён!*\n\nAPI ключи сохранены и зашифрованы 🔐\n\n/sync — синхронизировать",
    },
    "disconnect_exchange_success": {
        "uk": "✅ *{exchange}* відключено.",
        "en": "✅ *{exchange}* disconnected.",
        "ru": "✅ *{exchange}* отключён.",
    },
    "disconnect_btn": {
        "uk": "Відключити",
        "en": "Disconnect",
        "ru": "Отключить",
    },
    "btn_exchanges": {
        "uk": "🏦 Мої біржі",
        "en": "🏦 My Exchanges",
        "ru": "🏦 Мои биржи",
    },
    "sync_by_exchange": {
        "uk": "\n📡 По біржах:\n",
        "en": "\n📡 By exchange:\n",
        "ru": "\n📡 По биржам:\n",
    },
    "sync_positions_skipped": {
        "uk": "📭 _Відкриті позиції не встигли завантажитись (біржа відповіла довго). Натисни /positions._",
        "en": "📭 _Open positions timed out. Tap /positions._",
        "ru": "📭 _Открытые позиции не загрузились вовремя. Нажми /positions._",
    },
}

# Об'єднуємо TEXTS і EXTRA_TEXTS
TEXTS.update(EXTRA_TEXTS)


def t(key: str, lang: str, **kwargs) -> str:
    """Повертає переклад. Перевизначаємо функцію щоб EXTRA_TEXTS теж були доступні."""
    lang = lang or "en"
    # Підтримка default= для відсутніх ключів
    default = kwargs.pop('default', f"[{key}]")
    translations = TEXTS.get(key, {})
    text = translations.get(lang) or translations.get("en") or default
    if kwargs:
        try:
            text = text.format_map(_FormatKwargs(**kwargs))
        except (ValueError, TypeError) as e:
            logger.error("i18n: помилка format для ключа %r: %s", key, e)
    return text

# OKX passphrase
TEXTS["connect_ask_passphrase"] = {
    "uk": "🔑 OKX вимагає *Passphrase*\n\nКрок 3/3: Надішли свій *Passphrase* (встановлюється при створенні API ключа)\n\n/cancel — скасувати",
    "en": "🔑 OKX requires a *Passphrase*\n\nStep 3/3: Send your *Passphrase* (set when creating the API key)\n\n/cancel — abort",
    "ru": "🔑 OKX требует *Passphrase*\n\nШаг 3/3: Отправь свой *Passphrase* (задаётся при создании API ключа)\n\n/cancel — отмена",
}

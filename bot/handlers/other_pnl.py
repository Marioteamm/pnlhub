"""
Обробник «Інші PNL» — ручне додавання прибутків/збитків від будь-яких джерел.

Стани ConversationHandler:
  ASK_AMOUNT  → користувач вводить суму
  ASK_SOURCE  → користувач вводить джерело (звідки)
  ASK_NOTE    → користувач вводить нотатку (або пропускає)
"""
import logging
from datetime import datetime, timezone

from telegram import Update, InlineKeyboardMarkup, InlineKeyboardButton

logger = logging.getLogger(__name__)
from telegram.ext import (
    ContextTypes, ConversationHandler,
    CommandHandler, MessageHandler, CallbackQueryHandler, filters,
)

from bot.models.database import SessionLocal
from bot.models.schema import User
from bot.models.other_pnl_schema import OtherPnl
from bot.conversation_reset import drop_all_conversation_states_for_update

# ── Стани ────────────────────────────────────────────────────────────────────
ASK_AMOUNT = 10
ASK_SOURCE = 11
ASK_NOTE   = 12

DEV_FOOTER = "\n\n_👨‍💻 DEV: @DeepLish_"

# ── Хелпери ───────────────────────────────────────────────────────────────────
def _get_user(db, tg_id) -> User | None:
    return db.query(User).filter_by(telegram_id=tg_id).first()


def _lang(user: User | None) -> str:
    return user.lang if user else "en"


def _back_kb(lang: str) -> InlineKeyboardMarkup:
    lbl = {"uk": "◀️ Назад", "en": "◀️ Back", "ru": "◀️ Назад"}.get(lang, "◀️ Back")
    return InlineKeyboardMarkup([[InlineKeyboardButton(lbl, callback_data="go_start")]])


def _other_pnl_menu_kb(lang: str) -> InlineKeyboardMarkup:
    add   = {"uk": "➕ Додати PNL",   "en": "➕ Add PNL",     "ru": "➕ Добавить PNL"}.get(lang, "➕ Add PNL")
    view  = {"uk": "📋 Переглянути",  "en": "📋 View All",    "ru": "📋 Просмотреть"}.get(lang, "📋 View All")
    xl    = {"uk": "📊 Excel звіт",   "en": "📊 Excel report","ru": "📊 Excel отчёт"}.get(lang, "📊 Excel")
    pdf   = {"uk": "📄 PDF звіт",     "en": "📄 PDF report",  "ru": "📄 PDF отчёт"}.get(lang, "📄 PDF")
    clr   = {"uk": "🗑 Очистити",     "en": "🗑 Clear All",   "ru": "🗑 Очистить"}.get(lang, "🗑 Clear All")
    back  = {"uk": "◀️ Головна",      "en": "◀️ Main",        "ru": "◀️ Главная"}.get(lang, "◀️ Main")
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(add,  callback_data="opnl_add"),
         InlineKeyboardButton(view, callback_data="opnl_view")],
        [InlineKeyboardButton(xl,   callback_data="opnl_dl_excel"),
         InlineKeyboardButton(pdf,  callback_data="opnl_dl_pdf")],
        [InlineKeyboardButton(clr,  callback_data="opnl_clear_confirm")],
        [InlineKeyboardButton(back, callback_data="go_start")],
    ])


def _menu_text(user: User, db) -> str:
    lang    = _lang(user)
    records = db.query(OtherPnl).filter_by(user_id=user.id).all()
    total   = sum(float(r.amount) for r in records)
    count   = len(records)
    emoji   = "🟢" if total > 0 else "🔴" if total < 0 else "⚪"

    return {
        "uk": (
            f"💼  *ІНШІ PNL*\n\n"
            f"📝 Записів: *{count}*\n"
            f"{emoji} Загальний PNL: *{total:+.4f} USDT*\n\n"
            f"Тут зберігаються прибутки/збитки\nз інших джерел (спот, p2p, стейкінг тощо)"
            + DEV_FOOTER
        ),
        "en": (
            f"💼  *OTHER PNL*\n\n"
            f"📝 Records: *{count}*\n"
            f"{emoji} Total PNL: *{total:+.4f} USDT*\n\n"
            f"Store profits/losses from other sources\n(spot, p2p, staking, etc.)"
            + DEV_FOOTER
        ),
        "ru": (
            f"💼  *ДРУГИЕ PNL*\n\n"
            f"📝 Записей: *{count}*\n"
            f"{emoji} Общий PNL: *{total:+.4f} USDT*\n\n"
            f"Здесь хранятся прибыли/убытки\nиз других источников (спот, p2p, стейкинг и т.д.)"
            + DEV_FOOTER
        ),
    }.get(lang, "💼 *OTHER PNL*" + DEV_FOOTER)


# ── Показ меню (callback з головного меню) ────────────────────────────────────
async def other_pnl_menu(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if query:
        await query.answer()

    db = SessionLocal()
    try:
        user = _get_user(db, update.effective_user.id)
        lang = _lang(user)
        text = _menu_text(user, db)
        kb   = _other_pnl_menu_kb(lang)

        if query:
            await query.message.edit_text(text, parse_mode="Markdown", reply_markup=kb)
        else:
            await update.message.reply_text(text, parse_mode="Markdown", reply_markup=kb)
    finally:
        db.close()


# ── VIEW — перегляд всіх записів ──────────────────────────────────────────────
async def opnl_view(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    db = SessionLocal()
    try:
        user    = _get_user(db, update.effective_user.id)
        lang    = _lang(user)
        records = db.query(OtherPnl).filter_by(user_id=user.id)\
                    .order_by(OtherPnl.created_at.desc()).limit(20).all()

        if not records:
            no_rec = {"uk": "📭 Записів ще немає.",
                      "en": "📭 No records yet.",
                      "ru": "📭 Записей пока нет."}.get(lang, "📭 No records.")
            await query.message.edit_text(
                no_rec + DEV_FOOTER, parse_mode="Markdown",
                reply_markup=_other_pnl_menu_kb(lang)
            )
            return

        lines = []
        header = {"uk": "📋 *Останні записи (макс 20):*",
                  "en": "📋 *Last records (max 20):*",
                  "ru": "📋 *Последние записи (макс 20):*"}.get(lang, "📋 *Records:*")
        lines.append(header + "\n")

        total = 0.0
        for r in records:
            amt   = float(r.amount)
            total += amt
            emoji = "✅" if amt >= 0 else "❌"
            date  = r.created_at.strftime("%d.%m %H:%M") if r.created_at else "—"
            note  = f" | _{r.note}_" if r.note else ""
            lines.append(f"{emoji} *{r.source}* | `{amt:+.4f}` USDT{note}\n   🕐 {date}")

        emoji_total = "🟢" if total > 0 else "🔴" if total < 0 else "⚪"
        total_lbl = {"uk": "Разом", "en": "Total", "ru": "Итого"}.get(lang, "Total")
        lines.append(f"\n━━━━━━━━━━━━━━━━━━\n{emoji_total} *{total_lbl}: {total:+.4f} USDT*")

        await query.message.edit_text(
            "\n".join(lines) + DEV_FOOTER,
            parse_mode="Markdown",
            reply_markup=_other_pnl_menu_kb(lang)
        )
    finally:
        db.close()


# ── CLEAR ─────────────────────────────────────────────────────────────────────
async def opnl_clear_confirm(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    db = SessionLocal()
    try:
        user  = _get_user(db, update.effective_user.id)
        lang  = _lang(user)
        count = db.query(OtherPnl).filter_by(user_id=user.id).count()
        text  = {
            "uk": f"⚠️ *Видалити всі {count} записів Other PNL?*\n\nЦю дію не можна скасувати!",
            "en": f"⚠️ *Delete all {count} Other PNL records?*\n\nThis cannot be undone!",
            "ru": f"⚠️ *Удалить все {count} записей Other PNL?*\n\nЭто нельзя отменить!",
        }.get(lang, f"⚠️ Delete {count} records?")
        await query.message.edit_text(
            text, parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup([[
                InlineKeyboardButton("✅ Так", callback_data="opnl_clear_do"),
                InlineKeyboardButton("❌ Ні",  callback_data="go_other_pnl"),
            ]])
        )
    finally:
        db.close()


async def opnl_clear_do(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    db = SessionLocal()
    try:
        user    = _get_user(db, update.effective_user.id)
        lang    = _lang(user)
        deleted = db.query(OtherPnl).filter_by(user_id=user.id).delete()
        db.commit()
        text = {
            "uk": f"✅ *Видалено {deleted} записів.*",
            "en": f"✅ *Deleted {deleted} records.*",
            "ru": f"✅ *Удалено {deleted} записей.*",
        }.get(lang, f"✅ Deleted {deleted} records.")
        await query.message.edit_text(
            text + DEV_FOOTER, parse_mode="Markdown",
            reply_markup=_other_pnl_menu_kb(lang)
        )
    finally:
        db.close()


# ── DOWNLOAD ─────────────────────────────────────────────────────────────────
async def opnl_download(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """Генерує Excel/PDF з ТІЛЬКИ Other PNL записами."""
    query = update.callback_query
    await query.answer()
    fmt = "excel" if query.data == "opnl_dl_excel" else "pdf"

    db = SessionLocal()
    try:
        user    = _get_user(db, update.effective_user.id)
        lang    = _lang(user)
        records = db.query(OtherPnl).filter_by(user_id=user.id)                    .order_by(OtherPnl.created_at.desc()).all()

        if not records:
            no_rec = {"uk": "📭 Немає записів для завантаження.",
                      "en": "📭 No records to download.",
                      "ru": "📭 Нет записей для скачивания."}.get(lang, "📭 No records.")
            await query.message.reply_text(no_rec)
            return

        wait_text = {"uk": f"⏳ Генерую {'Excel' if fmt=='excel' else 'PDF'}...",
                     "en": f"⏳ Generating {'Excel' if fmt=='excel' else 'PDF'}...",
                     "ru": f"⏳ Генерирую {'Excel' if fmt=='excel' else 'PDF'}..."}.get(lang, "⏳...")
        msg = await query.message.reply_text(wait_text)

        # Генеруємо файл (trades=[]) — тільки Other PNL
        if fmt == "excel":
            from bot.services.excel_generator import generate_excel
            # Спеціальний Excel тільки для Other PNL
            from pathlib import Path
            import openpyxl
            from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
            from openpyxl.utils import get_column_letter
            from datetime import datetime as dt

            path = Path(f"data/exports/user_{user.telegram_id}_other_pnl.xlsx")
            path.parent.mkdir(parents=True, exist_ok=True)
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = "Other PNL"

            thin = Side(style='thin', color="CCCCCC")
            border = Border(left=thin, right=thin, top=thin, bottom=thin)

            # Заголовок
            ws.merge_cells("A1:D1")
            c = ws["A1"]
            c.value     = f"Other PNL Report — {user.username or user.telegram_id}"
            c.font      = Font(name="Calibri", bold=True, size=14, color="E8F4FD")
            c.fill      = PatternFill("solid", fgColor="1A1F2E")
            c.alignment = Alignment(horizontal="center", vertical="center")
            ws.row_dimensions[1].height = 24

            for col_i, (hdr, w) in enumerate([("Date",20),("Amount (USDT)",18),("Source",28),("Note",32)], 1):
                cell = ws.cell(row=2, column=col_i, value=hdr)
                cell.font      = Font(name="Calibri", bold=True, color="E8F4FD", size=10)
                cell.fill      = PatternFill("solid", fgColor="1A1F2E")
                cell.alignment = Alignment(horizontal="center", vertical="center")
                cell.border    = border
                ws.column_dimensions[get_column_letter(col_i)].width = w
            ws.row_dimensions[2].height = 18

            total_amt = 0.0
            for r_i, rec in enumerate(records, 3):
                amt = float(rec.amount)
                total_amt += amt
                bg     = "F2F7FF" if r_i % 2 == 0 else "FFFFFF"
                pnl_bg = "C6EFCE" if amt > 0 else ("FFC7CE" if amt < 0 else bg)
                pnl_fg = "276221" if amt > 0 else ("9C0006" if amt < 0 else "000000")
                d_str  = rec.created_at.strftime("%d.%m.%Y %H:%M") if rec.created_at else "-"

                for col_i, val in enumerate([d_str, round(amt,4), rec.source or "-", rec.note or ""], 1):
                    cell = ws.cell(row=r_i, column=col_i, value=val)
                    cell.font      = Font(name="Calibri", size=9,
                                          bold=(col_i==2), color=(pnl_fg if col_i==2 else "000000"))
                    cell.fill      = PatternFill("solid", fgColor=(pnl_bg if col_i==2 else bg))
                    cell.alignment = Alignment(horizontal="center" if col_i<=2 else "left", vertical="center")
                    cell.border    = border
                ws.row_dimensions[r_i].height = 16

            # Total
            tr = len(records) + 4
            t_bg = "C6EFCE" if total_amt > 0 else ("FFC7CE" if total_amt < 0 else "FFFFFF")
            t_fg = "276221" if total_amt > 0 else ("9C0006" if total_amt < 0 else "000000")
            ws.cell(tr,1, "TOTAL").font = Font(bold=True, name="Calibri")
            c2 = ws.cell(tr, 2, round(total_amt, 4))
            c2.font = Font(bold=True, name="Calibri", color=t_fg); c2.fill = PatternFill("solid", fgColor=t_bg)
            for ci in range(1,5):
                ws.cell(tr,ci).border = border

            wb.save(str(path))
            file_path = str(path)
            fname = f"other_pnl_{update.effective_user.id}.xlsx"
        else:
            from bot.services.pdf_generator import generate_pdf
            file_path = generate_pdf(user, [], other_pnl=records)
            fname = f"other_pnl_{update.effective_user.id}.pdf"

        caption = {
            "uk": f"💼 *Інші PNL* — {len(records)} записів",
            "en": f"💼 *Other PNL* — {len(records)} records",
            "ru": f"💼 *Другие PNL* — {len(records)} записей",
        }.get(lang, f"💼 Other PNL — {len(records)} records")

        with open(file_path, 'rb') as f:
            await query.message.reply_document(document=f, filename=fname,
                                               caption=caption, parse_mode="Markdown")
        await msg.delete()
    except Exception as e:
        from bot.errors import log_handler_error, friendly_message
        log_handler_error(logger, "opnl_download", e)
        await query.message.reply_text(friendly_message(lang, "error_download"))
    finally:
        db.close()


# ════════════════════════════════════════════════════════════════════════════════
# ConversationHandler — додавання нового запису
# ════════════════════════════════════════════════════════════════════════════════

async def opnl_add_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """Крок 0 — callback 'opnl_add'. Запитуємо суму."""
    query = update.callback_query
    await query.answer()

    drop_all_conversation_states_for_update(ctx.application, update)
    for _k in ("connecting_exchange", "api_key", "api_secret", "passphrase"):
        ctx.user_data.pop(_k, None)

    db = SessionLocal()
    try:
        user = _get_user(db, update.effective_user.id)
        lang = _lang(user)
    finally:
        db.close()

    cancel_kb = InlineKeyboardMarkup([[
        InlineKeyboardButton(
            {"uk": "❌ Скасувати", "en": "❌ Cancel", "ru": "❌ Отмена"}.get(lang, "❌ Cancel"),
            callback_data="opnl_cancel"
        )
    ]])

    text = {
        "uk": (
            "💼 *Додати Other PNL*\n\n"
            "Крок 1/3 — Введи *суму PNL* у USDT\n\n"
            "Приклади:\n"
            "`150.5`  → прибуток +150.5 USDT\n"
            "`-45.2`  → збиток −45.2 USDT"
        ),
        "en": (
            "💼 *Add Other PNL*\n\n"
            "Step 1/3 — Enter the *PNL amount* in USDT\n\n"
            "Examples:\n"
            "`150.5`  → profit +150.5 USDT\n"
            "`-45.2`  → loss −45.2 USDT"
        ),
        "ru": (
            "💼 *Добавить Other PNL*\n\n"
            "Шаг 1/3 — Введи *сумму PNL* в USDT\n\n"
            "Примеры:\n"
            "`150.5`  → прибыль +150.5 USDT\n"
            "`-45.2`  → убыток −45.2 USDT"
        ),
    }.get(lang, "💼 *Add Other PNL*\n\nStep 1/3 — Enter PNL amount in USDT:")

    await query.message.reply_text(text, parse_mode="Markdown", reply_markup=cancel_kb)
    return ASK_AMOUNT


async def opnl_got_amount(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """Крок 1 — отримали суму, запитуємо джерело."""
    db = SessionLocal()
    try:
        user = _get_user(db, update.effective_user.id)
        lang = _lang(user)
    finally:
        db.close()

    raw = update.message.text.strip().replace(",", ".")
    try:
        amount = float(raw)
    except ValueError:
        err = {
            "uk": "❌ Невірний формат. Введи число, наприклад `150.5` або `-45.2`:",
            "en": "❌ Invalid format. Enter a number, e.g. `150.5` or `-45.2`:",
            "ru": "❌ Неверный формат. Введи число, например `150.5` или `-45.2`:",
        }.get(lang, "❌ Invalid number. Try again:")
        await update.message.reply_text(err, parse_mode="Markdown")
        return ASK_AMOUNT

    ctx.user_data["opnl_amount"] = amount

    cancel_kb = InlineKeyboardMarkup([[
        InlineKeyboardButton(
            {"uk": "❌ Скасувати", "en": "❌ Cancel", "ru": "❌ Отмена"}.get(lang, "❌ Cancel"),
            callback_data="opnl_cancel"
        )
    ]])

    emoji = "✅" if amount >= 0 else "❌"
    text = {
        "uk": (
            f"{emoji} Сума: *{amount:+.4f} USDT*\n\n"
            "Крок 2/3 — Введи *джерело* PNL\n\n"
            "Наприклад: `Spot Binance`, `P2P`, `Стейкінг`, `Bybit Futures`"
        ),
        "en": (
            f"{emoji} Amount: *{amount:+.4f} USDT*\n\n"
            "Step 2/3 — Enter the *source* of this PNL\n\n"
            "E.g.: `Spot Binance`, `P2P`, `Staking`, `Bybit Futures`"
        ),
        "ru": (
            f"{emoji} Сумма: *{amount:+.4f} USDT*\n\n"
            "Шаг 2/3 — Введи *источник* PNL\n\n"
            "Например: `Spot Binance`, `P2P`, `Стейкинг`, `Bybit Futures`"
        ),
    }.get(lang, f"{emoji} Amount: *{amount:+.4f}*\n\nStep 2/3 — Enter source:")

    await update.message.reply_text(text, parse_mode="Markdown", reply_markup=cancel_kb)
    return ASK_SOURCE


async def opnl_got_source(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """Крок 2 — отримали джерело, запитуємо нотатку."""
    db = SessionLocal()
    try:
        user = _get_user(db, update.effective_user.id)
        lang = _lang(user)
    finally:
        db.close()

    source = update.message.text.strip()[:100]
    if not source:
        err = {"uk": "❌ Джерело не може бути порожнім. Спробуй ще раз:",
               "en": "❌ Source cannot be empty. Try again:",
               "ru": "❌ Источник не может быть пустым. Попробуй ещё раз:"}.get(lang, "❌ Try again:")
        await update.message.reply_text(err)
        return ASK_SOURCE

    ctx.user_data["opnl_source"] = source

    skip_kb = InlineKeyboardMarkup([[
        InlineKeyboardButton(
            {"uk": "⏭ Пропустити", "en": "⏭ Skip", "ru": "⏭ Пропустить"}.get(lang, "⏭ Skip"),
            callback_data="opnl_skip_note"
        ),
        InlineKeyboardButton(
            {"uk": "❌ Скасувати", "en": "❌ Cancel", "ru": "❌ Отмена"}.get(lang, "❌ Cancel"),
            callback_data="opnl_cancel"
        ),
    ]])

    text = {
        "uk": (
            f"✅ Джерело: *{source}*\n\n"
            "Крок 3/3 — Введи *нотатку* (необов'язково)\n\n"
            "Або натисни ⏭ Пропустити"
        ),
        "en": (
            f"✅ Source: *{source}*\n\n"
            "Step 3/3 — Enter a *note* (optional)\n\n"
            "Or press ⏭ Skip"
        ),
        "ru": (
            f"✅ Источник: *{source}*\n\n"
            "Шаг 3/3 — Введи *заметку* (необязательно)\n\n"
            "Или нажми ⏭ Пропустить"
        ),
    }.get(lang, f"✅ Source: *{source}*\n\nStep 3/3 — Enter a note or skip:")

    await update.message.reply_text(text, parse_mode="Markdown", reply_markup=skip_kb)
    return ASK_NOTE


async def opnl_got_note(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """Крок 3 — отримали нотатку, зберігаємо."""
    note = update.message.text.strip()[:300] if update.message.text else None
    return await _save_opnl(update, ctx, note=note)


async def opnl_skip_note(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """Крок 3 — пропустили нотатку."""
    query = update.callback_query
    await query.answer()
    return await _save_opnl(update, ctx, note=None, via_query=True)


async def _save_opnl(update: Update, ctx: ContextTypes.DEFAULT_TYPE,
                     note: str | None, via_query: bool = False):
    """Зберігаємо запис і показуємо підтвердження."""
    amount = ctx.user_data.pop("opnl_amount", None)
    source = ctx.user_data.pop("opnl_source", "—")

    db = SessionLocal()
    try:
        user = _get_user(db, update.effective_user.id)
        lang = _lang(user)

        if amount is None:
            err = {"uk": "❌ Помилка. Почни заново.",
                   "en": "❌ Error. Please start over.",
                   "ru": "❌ Ошибка. Начни заново."}.get(lang, "❌ Error.")
            if via_query:
                await update.callback_query.message.reply_text(err)
            else:
                await update.message.reply_text(err)
            return ConversationHandler.END

        record = OtherPnl(
            user_id    = user.id,
            amount     = amount,
            source     = source,
            note       = note or None,
            created_at = datetime.now(timezone.utc),
        )
        db.add(record)
        db.commit()

        emoji = "✅" if amount >= 0 else "❌"
        note_line = f"\n📝 _{note}_" if note else ""
        text = {
            "uk": (
                f"💾 *Збережено!*\n\n"
                f"{emoji} Сума: `{amount:+.4f}` USDT\n"
                f"📌 Джерело: *{source}*"
                f"{note_line}"
                + DEV_FOOTER
            ),
            "en": (
                f"💾 *Saved!*\n\n"
                f"{emoji} Amount: `{amount:+.4f}` USDT\n"
                f"📌 Source: *{source}*"
                f"{note_line}"
                + DEV_FOOTER
            ),
            "ru": (
                f"💾 *Сохранено!*\n\n"
                f"{emoji} Сумма: `{amount:+.4f}` USDT\n"
                f"📌 Источник: *{source}*"
                f"{note_line}"
                + DEV_FOOTER
            ),
        }.get(lang, f"💾 *Saved!*\n\n{emoji} `{amount:+.4f}` USDT | *{source}*" + DEV_FOOTER)

        kb = _other_pnl_menu_kb(lang)

        if via_query:
            await update.callback_query.message.reply_text(text, parse_mode="Markdown", reply_markup=kb)
        else:
            await update.message.reply_text(text, parse_mode="Markdown", reply_markup=kb)

    finally:
        db.close()

    return ConversationHandler.END


async def opnl_cancel(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """Скасування — очищаємо стан і повертаємось до меню."""
    ctx.user_data.pop("opnl_amount", None)
    ctx.user_data.pop("opnl_source", None)

    query = update.callback_query
    if query:
        await query.answer()

    db = SessionLocal()
    try:
        user = _get_user(db, update.effective_user.id)
        lang = _lang(user)
        text = {"uk": "❌ Скасовано.", "en": "❌ Cancelled.", "ru": "❌ Отменено."}.get(lang, "❌ Cancelled.")
        send = query.message.reply_text if query else update.message.reply_text
        await send(text, reply_markup=_other_pnl_menu_kb(lang))
    finally:
        db.close()

    return ConversationHandler.END


# ── Реєстрація ConversationHandler ───────────────────────────────────────────
def get_other_pnl_handler() -> ConversationHandler:
    return ConversationHandler(
        entry_points=[
            CallbackQueryHandler(opnl_add_start, pattern="^opnl_add$"),
        ],
        states={
            ASK_AMOUNT: [MessageHandler(filters.TEXT & ~filters.COMMAND, opnl_got_amount)],
            ASK_SOURCE: [MessageHandler(filters.TEXT & ~filters.COMMAND, opnl_got_source)],
            ASK_NOTE: [
                CallbackQueryHandler(opnl_skip_note, pattern="^opnl_skip_note$"),
                MessageHandler(filters.TEXT & ~filters.COMMAND, opnl_got_note),
            ],
        },
        fallbacks=[
            CallbackQueryHandler(opnl_cancel, pattern="^opnl_cancel$"),
            CommandHandler("start", opnl_cancel),
        ],
        per_message=False,
        allow_reentry=True,
    )

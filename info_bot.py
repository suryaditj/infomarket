import os
import time
import logging
import asyncio
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    ContextTypes,
)
from telegram.error import Conflict, NetworkError, TimedOut, TelegramError, BadRequest

from market_info import (
    get_all_market_info,
    get_session_wib_info,
    get_dxy_usoil_info,
    get_xau_24h_info,
    get_us_news_info,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("info_bot")

BOT_TOKEN = (
    os.getenv("INFO_BOT_TOKEN", "").strip()
    or os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
)

MAX_POLL_SECONDS = int(os.getenv("MAX_POLL_SECONDS", str(340 * 60)))


def home_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("🕒 Zona Sesi WIB", callback_data="view:sesi"),
            InlineKeyboardButton("🥇 XAU 24 Jam", callback_data="view:xau24"),
        ],
        [
            InlineKeyboardButton("📊 DXY & USOIL", callback_data="view:dxy"),
            InlineKeyboardButton("📰 Berita US", callback_data="view:berita"),
        ],
        [
            InlineKeyboardButton("⚡ Semua Info", callback_data="view:all"),
        ],
    ])


def detail_keyboard(current_key: str) -> InlineKeyboardMarkup:
    quick_buttons = [
        ("🕒 Sesi", "sesi"),
        ("🥇 XAU 24h", "xau24"),
        ("📊 DXY/Oil", "dxy"),
        ("📰 Berita", "berita"),
    ]

    row_1 = [
        InlineKeyboardButton(
            f"• {label} •" if key == current_key else label,
            callback_data=f"view:{key}",
        )
        for label, key in quick_buttons[:2]
    ]
    row_2 = [
        InlineKeyboardButton(
            f"• {label} •" if key == current_key else label,
            callback_data=f"view:{key}",
        )
        for label, key in quick_buttons[2:]
    ]
    row_3 = [
        InlineKeyboardButton("🔄 Refresh", callback_data=f"view:{current_key}"),
        InlineKeyboardButton("⚡ Semua Info", callback_data="view:all"),
    ]
    row_4 = [
        InlineKeyboardButton("🏠 Menu Utama", callback_data="view:menu"),
    ]

    return InlineKeyboardMarkup([row_1, row_2, row_3, row_4])


def build_menu_text() -> str:
    return (
        "⚡━━━━━━━━━━━━━━━━━━━━━━⚡\n"
        "📡 *MARKET INFO BOT (WIB)*\n"
        "⚡━━━━━━━━━━━━━━━━━━━━━━⚡\n"
        "Pilih tombol di bawah untuk melihat informasi pasar:\n\n"
        "• *Zona Sesi WIB* — Sesi & overlap market\n"
        "• *XAU 24 Jam* — High, low & range 24 jam\n"
        "• *DXY & USOIL* — Indeks Dolar, minyak WTI & dampak XAU/BTC\n"
        "• *Berita US* — Rilis data & libur bank AS\n"
        "• *Semua Info* — Ringkasan lengkap sekaligus\n"
        "⚡━━━━━━━━━━━━━━━━━━━━━━⚡"
    )


def build_info_payload(key: str) -> tuple[str, InlineKeyboardMarkup]:
    if key == "menu":
        return build_menu_text(), home_keyboard()
    if key == "sesi":
        return get_session_wib_info(), detail_keyboard("sesi")
    if key == "xau24":
        return get_xau_24h_info(), detail_keyboard("xau24")
    if key == "dxy":
        return get_dxy_usoil_info(), detail_keyboard("dxy")
    if key == "berita":
        return get_us_news_info(), detail_keyboard("berita")
    return get_all_market_info(), detail_keyboard("all")


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    await update.message.reply_text(
        build_menu_text(),
        parse_mode="Markdown",
        reply_markup=home_keyboard(),
    )


async def _send_new_info(target_message, key: str) -> None:
    payload, markup = build_info_payload(key)

    if len(payload) <= 4000:
        await target_message.reply_text(
            payload,
            parse_mode="Markdown",
            reply_markup=markup,
        )
    else:
        for i in range(0, len(payload), 3900):
            chunk = payload[i:i + 3900]
            is_last = (i + 3900) >= len(payload)
            await target_message.reply_text(
                chunk,
                parse_mode="Markdown",
                reply_markup=markup if is_last else None,
            )


async def cmd_info(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.message:
        await _send_new_info(update.message, "all")


async def cmd_sesi(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.message:
        await _send_new_info(update.message, "sesi")


async def cmd_dxy(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.message:
        await _send_new_info(update.message, "dxy")


async def cmd_xau24(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.message:
        await _send_new_info(update.message, "xau24")


async def cmd_berita(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.message:
        await _send_new_info(update.message, "berita")


async def on_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query or not query.message:
        return

    data = query.data or ""
    key = data.split(":", 1)[1] if ":" in data else "menu"
    payload, markup = build_info_payload(key)

    try:
        await query.answer("Memperbarui..." if key != "menu" else "Menu utama")
    except BadRequest:
        pass

    if len(payload) > 4000:
        await _send_new_info(query.message, key)
        return

    try:
        await query.edit_message_text(
            text=payload,
            parse_mode="Markdown",
            reply_markup=markup,
        )
    except BadRequest as exc:
        if "Message is not modified" in str(exc):
            pass
        else:
            await _send_new_info(query.message, key)


async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    err = context.error
    if isinstance(err, Conflict):
        logger.warning("Telegram Conflict (instance lain masih aktif): %s", err)
    elif isinstance(err, (NetworkError, TimedOut)):
        logger.warning("Gangguan jaringan sementara saat polling: %s", err)
    else:
        logger.exception("Error tidak terduga pada info_bot: %s", err)


async def run_polling_until_limit(app: Application) -> None:
    start_ts = time.monotonic()
    await app.initialize()
    await app.start()
    await app.updater.start_polling(
        poll_interval=0.5,
        timeout=30,
        drop_pending_updates=False,
        allowed_updates=Update.ALL_TYPES,
    )
    logger.info("Info Bot polling aktif (batas durasi sesi: %s detik).", MAX_POLL_SECONDS)

    try:
        while (time.monotonic() - start_ts) < MAX_POLL_SECONDS:
            await asyncio.sleep(15)
        logger.info("Batas durasi polling tercapai, menutup sesi dengan rapi untuk auto-restart.")
    finally:
        try:
            await app.updater.stop()
        except TelegramError as exc:
            logger.warning("Peringatan saat stop updater: %s", exc)
        await app.stop()
        await app.shutdown()


def main() -> None:
    if not BOT_TOKEN:
        raise RuntimeError("INFO_BOT_TOKEN (atau TELEGRAM_BOT_TOKEN) belum diisi.")

    app = (
        Application.builder()
        .token(BOT_TOKEN)
        .concurrent_updates(True)
        .build()
    )

    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("info", cmd_info))
    app.add_handler(CommandHandler("sesi", cmd_sesi))
    app.add_handler(CommandHandler("dxy", cmd_dxy))
    app.add_handler(CommandHandler("xau24", cmd_xau24))
    app.add_handler(CommandHandler("berita", cmd_berita))
    app.add_handler(CallbackQueryHandler(on_callback, pattern=r"^view:"))
    app.add_error_handler(on_error)

    asyncio.run(run_polling_until_limit(app))


if __name__ == "__main__":
    main()

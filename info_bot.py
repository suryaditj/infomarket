import asyncio
import logging
import os
import time
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.error import BadRequest, Conflict, NetworkError, TelegramError, TimedOut
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
)

from market_info import ambil_info_by_key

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
            InlineKeyboardButton("💵 Cek DXY", callback_data="view:DXY"),
            InlineKeyboardButton("🛢️ Cek USOIL", callback_data="view:USOIL"),
        ],
        [
            InlineKeyboardButton("📊 XAU 24 Jam", callback_data="view:XAU_24H"),
            InlineKeyboardButton("🕒 Sesi XAUUSD", callback_data="view:SESI_XAU"),
        ],
        [
            InlineKeyboardButton("📰 Berita US", callback_data="view:NEWS_US"),
            InlineKeyboardButton("🏦 Bank Holiday", callback_data="view:BANK_HOLIDAY"),
        ],
        [
            InlineKeyboardButton("🏆 Cek Winrate", callback_data="view:WINRATE"),
            InlineKeyboardButton("⚡ Semua Info", callback_data="view:ALL"),
        ],
    ])


def detail_keyboard(current_key: str) -> InlineKeyboardMarkup:
    cur = (current_key or "ALL").upper()
    row_1 = [
        InlineKeyboardButton("💵 DXY" if cur != "DXY" else "• 💵 DXY •", callback_data="view:DXY"),
        InlineKeyboardButton("🛢️ USOIL" if cur != "USOIL" else "• 🛢️ USOIL •", callback_data="view:USOIL"),
        InlineKeyboardButton("📊 XAU 24h" if cur != "XAU_24H" else "• 📊 XAU 24h •", callback_data="view:XAU_24H"),
    ]
    row_2 = [
        InlineKeyboardButton("🕒 Sesi" if cur != "SESI_XAU" else "• 🕒 Sesi •", callback_data="view:SESI_XAU"),
        InlineKeyboardButton("📰 Berita US" if cur != "NEWS_US" else "• 📰 Berita US •", callback_data="view:NEWS_US"),
        InlineKeyboardButton("🏦 Holiday" if cur != "BANK_HOLIDAY" else "• 🏦 Holiday •", callback_data="view:BANK_HOLIDAY"),
    ]
    row_3 = [
        InlineKeyboardButton("🏆 Winrate" if cur != "WINRATE" else "• 🏆 Winrate •", callback_data="view:WINRATE"),
        InlineKeyboardButton("🔄 Refresh", callback_data=f"view:{cur}"),
    ]
    row_4 = [
        InlineKeyboardButton("⚡ Semua Info", callback_data="view:ALL"),
        InlineKeyboardButton("🏠 Menu Utama", callback_data="view:MENU"),
    ]
    return InlineKeyboardMarkup([row_1, row_2, row_3, row_4])


def build_menu_text() -> str:
    return (
        "⚡━━━━━━━━━━━━━━━━━━━━━━⚡\n"
        "     📡 *MARKET INFO BOT (WIB)*\n"
        "⚡━━━━━━━━━━━━━━━━━━━━━━⚡\n\n"
        "Pilih tombol di bawah untuk cek info pasar:\n"
        "• *DXY & USOIL* + dampak ke XAUUSD & BTCUSD\n"
        "• *XAU 24 Jam* & *Sesi XAUUSD* (WIB)\n"
        "• *Berita US* & *Bank Holiday US*\n"
        "• *Winrate* & *Semua Info*\n\n"
        "⚡━━━━━━━━━━━━━━━━━━━━━━⚡"
    )


def build_payload(key: str) -> tuple[str, InlineKeyboardMarkup]:
    upper_key = (key or "MENU").upper()
    if upper_key == "MENU":
        return build_menu_text(), home_keyboard()
    return ambil_info_by_key(upper_key), detail_keyboard(upper_key)


async def _send_new_message(target_message, key: str) -> None:
    payload, markup = build_payload(key)
    if len(payload) <= 4000:
        await target_message.reply_text(
            payload,
            parse_mode="Markdown",
            reply_markup=markup,
        )
        return

    for i in range(0, len(payload), 3900):
        chunk = payload[i : i + 3900]
        is_last = (i + 3900) >= len(payload)
        await target_message.reply_text(
            chunk,
            parse_mode="Markdown",
            reply_markup=markup if is_last else None,
        )


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.message:
        await update.message.reply_text(
            build_menu_text(),
            parse_mode="Markdown",
            reply_markup=home_keyboard(),
        )


async def cmd_dxy(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.message:
        await _send_new_message(update.message, "DXY")


async def cmd_usoil(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.message:
        await _send_new_message(update.message, "USOIL")


async def cmd_xau24(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.message:
        await _send_new_message(update.message, "XAU_24H")


async def cmd_sesi(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.message:
        await _send_new_message(update.message, "SESI_XAU")


async def cmd_berita(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.message:
        await _send_new_message(update.message, "NEWS_US")


async def cmd_holiday(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.message:
        await _send_new_message(update.message, "BANK_HOLIDAY")


async def cmd_winrate(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.message:
        await _send_new_message(update.message, "WINRATE")


async def cmd_info(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.message:
        await _send_new_message(update.message, "ALL")


async def on_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query or not query.message:
        return

    data = query.data or "view:MENU"
    key = data.split(":", 1)[1] if ":" in data else "MENU"
    payload, markup = build_payload(key)

    try:
        await query.answer("Memperbarui..." if key.upper() != "MENU" else "Menu utama")
    except BadRequest:
        pass

    if len(payload) > 4000:
        await _send_new_message(query.message, key)
        return

    try:
        await query.edit_message_text(
            text=payload,
            parse_mode="Markdown",
            reply_markup=markup,
        )
    except BadRequest as exc:
        if "Message is not modified" not in str(exc):
            await _send_new_message(query.message, key)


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
    app.add_handler(CommandHandler("dxy", cmd_dxy))
    app.add_handler(CommandHandler("usoil", cmd_usoil))
    app.add_handler(CommandHandler("xau24", cmd_xau24))
    app.add_handler(CommandHandler("sesi", cmd_sesi))
    app.add_handler(CommandHandler("berita", cmd_berita))
    app.add_handler(CommandHandler("holiday", cmd_holiday))
    app.add_handler(CommandHandler("winrate", cmd_winrate))
    app.add_handler(CommandHandler("info", cmd_info))
    app.add_handler(CallbackQueryHandler(on_callback, pattern=r"^view:"))
    app.add_error_handler(on_error)

    asyncio.run(run_polling_until_limit(app))


if __name__ == "__main__":
    main()

import os
import logging
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo
import requests

logger = logging.getLogger(__name__)

WIB = ZoneInfo("Asia/Jakarta")

# TickerLayer: header x-api-key + rute /<feed>/snapshot/<symbol>
TICKERLAYER_API_KEY = os.getenv("TICKERLAYER_API_KEY", "").strip()
TICKERLAYER_BASE_URL = os.getenv(
    "TICKERLAYER_BASE_URL",
    "https://api.tickerlayer.com",
).strip().rstrip("/")

# OilPriceAPI: endpoint /v1/prices/latest?by_code=... + header Authorization: Token <KEY>
OILPRICEAPI_KEY = (
    os.getenv("OILPRICEAPI_KEY", "").strip()
    or os.getenv("OIL_API_KEY", "").strip()
)
OILPRICEAPI_URL = os.getenv(
    "OILPRICEAPI_URL",
    "https://api.oilpriceapi.com/v1/prices/latest",
).strip()
OILPRICEAPI_CODE = os.getenv(
    "OILPRICEAPI_CODE",
    "BRENT_CRUDE_USD",
).strip().upper()

REQUEST_TIMEOUT = 15


def now_wib() -> datetime:
    return datetime.now(WIB)


def format_wib_clock(dt: datetime | None = None) -> str:
    current = dt or now_wib()
    return current.strftime("%d %b %Y • %H:%M WIB")


def _fmt_num(val, decimals: int = 2) -> str:
    if val is None or val == "":
        return "N/A"
    try:
        return f"{float(val):.{decimals}f}"
    except (ValueError, TypeError):
        return str(val)


def _to_float_or_none(val) -> float | None:
    if val is None or val == "":
        return None
    try:
        return float(val)
    except (ValueError, TypeError):
        return None


def _direction_label(change_val: float | None, pct_val: float | None) -> str:
    metric = change_val if change_val is not None else pct_val
    if metric is None:
        return "UNKNOWN"
    if metric > 0:
        return "UP"
    if metric < 0:
        return "DOWN"
    return "FLAT"


# ============================================================
# 1. ZONA SESI TRADING (WIB)
# ============================================================

def get_session_wib_info(dt: datetime | None = None) -> str:
    """
    Menghitung status sesi trading utama dalam waktu WIB (UTC+7).
    Catatan: Jam sesi NY/London bergeser sekitar 1 jam saat DST AS/Eropa berlaku.
    """
    current = dt.astimezone(WIB) if dt else now_wib()
    t = current.time()

    sessions = [
        ("Sydney", time(4, 0), time(13, 0)),
        ("Tokyo", time(6, 0), time(15, 0)),
        ("London", time(14, 0), time(23, 0)),
        ("New York", time(19, 0), time(4, 0)),
    ]

    active = []
    for name, start, end in sessions:
        if start <= end:
            is_open = start <= t < end
        else:
            is_open = (t >= start) or (t < end)
        if is_open:
            active.append(name)

    overlaps = []
    if time(6, 0) <= t < time(13, 0):
        overlaps.append("Sydney–Tokyo (06:00–13:00 WIB)")
    if time(14, 0) <= t < time(15, 0):
        overlaps.append("Tokyo–London (14:00–15:00 WIB)")
    if (t >= time(19, 0)) or (t < time(23, 0)):
        overlaps.append("London–New York (19:00–23:00 WIB)")

    active_text = ", ".join(active) if active else "Transisi / Low Volume"
    overlap_text = ", ".join(overlaps) if overlaps else "Tidak ada overlap utama saat ini"

    lines = [
        "⚡━━━━━━━━━━━━━━━━━━━━━━⚡",
        "🕒 *ZONA SESI MARKET (WIB)*",
        "⚡━━━━━━━━━━━━━━━━━━━━━━⚡",
        f"📍 Waktu Saat Ini : *{format_wib_clock(current)}*",
        f"🟢 Sesi Aktif     : *{active_text}*",
        f"🔥 Overlap        : *{overlap_text}*",
        "",
        "• *Sydney*   : `04:00 – 13:00 WIB`",
        "• *Tokyo*    : `06:00 – 15:00 WIB`",
        "• *London*   : `14:00 – 23:00 WIB`",
        "• *New York* : `19:00 – 04:00 WIB`",
        "",
        "_Catatan: Jam sesi London & NY dapat bergeser ±1 jam saat DST aktif._",
        f"_{current.strftime('%H:%M')} WIB_",
        "⚡━━━━━━━━━━━━━━━━━━━━━━⚡",
    ]
    return "\n".join(lines)


# ============================================================
# 2. DATA HARGA (DXY & XAUUSD VIA TICKERLAYER, USOIL VIA OILPRICEAPI)
# ============================================================

def _fetch_tickerlayer_snapshot(feed: str, symbol: str) -> dict | None:
    """
    Mengambil snapshot TickerLayer memakai header x-api-key dan endpoint
    /<feed>/snapshot/<symbol>.
    """
    if not TICKERLAYER_API_KEY:
        return None

    clean_base = TICKERLAYER_BASE_URL
    if clean_base.endswith("/api"):
        clean_base = clean_base[:-4]

    url = f"{clean_base}/{feed.strip('/')}/snapshot/{symbol.strip()}"
    headers = {"x-api-key": TICKERLAYER_API_KEY}

    try:
        resp = requests.get(url, headers=headers, timeout=REQUEST_TIMEOUT)
        resp.raise_for_status()
        data = resp.json()
        return data if isinstance(data, dict) else None
    except Exception as exc:
        logger.debug("TickerLayer snapshot gagal untuk %s/%s: %s", feed, symbol, exc)
        return None


def _fetch_tickerlayer_symbol(symbol: str, preferred_feeds: list[str]) -> dict | None:
    for feed in preferred_feeds:
        raw = _fetch_tickerlayer_snapshot(feed, symbol)
        if isinstance(raw, dict):
            return raw
    return None


def _fetch_oilpriceapi_quote() -> dict | None:
    """
    Mengambil harga minyak dari OilPriceAPI (/v1/prices/latest?by_code=...)
    memakai header Authorization: Token <API_KEY>.
    """
    if not OILPRICEAPI_KEY:
        return None

    headers = {
        "Authorization": f"Token {OILPRICEAPI_KEY}",
        "Content-Type": "application/json",
    }
    params = {"by_code": OILPRICEAPI_CODE} if OILPRICEAPI_CODE else None

    try:
        resp = requests.get(
            OILPRICEAPI_URL,
            headers=headers,
            params=params,
            timeout=REQUEST_TIMEOUT,
        )
        resp.raise_for_status()

        payload = resp.json()
        if not isinstance(payload, dict):
            return None

        data = payload.get("data")
        if isinstance(data, dict):
            return {
                "symbol": data.get("code") or OILPRICEAPI_CODE or "OIL",
                "price": data.get("price"),
                "currency": data.get("currency") or "USD",
                "unit": data.get("unit") or "",
                "as_of": data.get("as_of") or data.get("created_at"),
                "change": data.get("change"),
                "change_pct": data.get("change_percent") or data.get("pct_change"),
                "high": data.get("high") or data.get("high_24h"),
                "low": data.get("low") or data.get("low_24h"),
            }
        if isinstance(data, list) and data and isinstance(data[0], dict):
            first = data[0]
            return {
                "symbol": first.get("code") or OILPRICEAPI_CODE or "OIL",
                "price": first.get("price"),
                "currency": first.get("currency") or "USD",
                "unit": first.get("unit") or "",
                "as_of": first.get("as_of") or first.get("created_at"),
                "change": first.get("change"),
                "change_pct": first.get("change_percent") or first.get("pct_change"),
                "high": first.get("high") or first.get("high_24h"),
                "low": first.get("low") or first.get("low_24h"),
            }
    except Exception as exc:
        logger.debug("OilPriceAPI fetch gagal: %s", exc)

    return None


def _extract_price_fields(raw: dict | None, symbol: str) -> dict:
    """
    Mengekstrak harga terakhir, perubahan, high/low, mata uang, unit, dan waktu
    dari respons snapshot TickerLayer maupun payload OilPriceAPI.
    """
    if not isinstance(raw, dict):
        return {
            "symbol": symbol,
            "price": None,
            "change": None,
            "change_pct": None,
            "high_24h": None,
            "low_24h": None,
            "currency": "USD",
            "unit": "",
            "as_of": "",
        }

    nested = raw.get("snapshot") or raw.get("quote") or raw.get("quotes") or raw.get("data") or raw
    item = None

    if isinstance(nested, dict):
        for key in (symbol, symbol.replace("/", ""), symbol.upper()):
            if key in nested and isinstance(nested[key], dict):
                item = nested[key]
                break
        if item is None and all(
            k not in nested for k in ("price", "last", "rate", "close", "bid", "ask")
        ):
            first_val = next(iter(nested.values()), None)
            if isinstance(first_val, dict):
                item = first_val
    elif isinstance(nested, list) and nested and isinstance(nested[0], dict):
        item = nested[0]

    target = item if isinstance(item, dict) else raw

    price = (
        target.get("price")
        or target.get("last")
        or target.get("rate")
        or target.get("close")
        or target.get("mid")
    )
    if price is None:
        bid = _to_float_or_none(target.get("bid"))
        ask = _to_float_or_none(target.get("ask"))
        if bid is not None and ask is not None:
            price = (bid + ask) / 2.0
        else:
            price = target.get("bid") or target.get("ask")

    change = target.get("change") or target.get("diff")
    change_pct = (
        target.get("change_percent")
        or target.get("pct_change")
        or target.get("change_pct")
        or target.get("percent_change")
    )
    high_24h = target.get("high") or target.get("high_24h") or target.get("day_high")
    low_24h = target.get("low") or target.get("low_24h") or target.get("day_low")

    return {
        "symbol": raw.get("symbol") or target.get("symbol") or target.get("code") or symbol,
        "price": price,
        "change": change,
        "change_pct": change_pct,
        "high_24h": high_24h,
        "low_24h": low_24h,
        "currency": target.get("currency") or raw.get("currency") or "USD",
        "unit": target.get("unit") or raw.get("unit") or "",
        "as_of": target.get("as_of") or target.get("created_at") or target.get("timestamp") or "",
    }


def build_dxy_usoil_impact_summary(dxy: dict, usoil: dict) -> list[str]:
    """
    Ringkasan dampak DXY & USOIL ke XAUUSD dan BTCUSD dengan bahasa sederhana.
    """
    dxy_dir = _direction_label(
        _to_float_or_none(dxy.get("change")),
        _to_float_or_none(dxy.get("change_pct")),
    )
    oil_dir = _direction_label(
        _to_float_or_none(usoil.get("change")),
        _to_float_or_none(usoil.get("change_pct")),
    )

    if dxy_dir == "UP":
        xau_note = "DXY naik → XAUUSD cenderung tertekan turun"
        btc_note = "DXY naik → BTCUSD cenderung melambat / tertekan"
    elif dxy_dir == "DOWN":
        xau_note = "DXY turun → XAUUSD cenderung mendapat dorongan naik"
        btc_note = "DXY turun → BTCUSD cenderung lebih leluasa naik"
    elif dxy_dir == "FLAT":
        xau_note = "DXY datar → XAUUSD mengikuti struktur chart"
        btc_note = "DXY datar → BTCUSD mengikuti sentimen kripto"
    else:
        xau_note = "DXY naik = XAUUSD cenderung turun; DXY turun = cenderung naik"
        btc_note = "DXY naik = BTCUSD cenderung tertekan; DXY turun = cenderung naik"

    if oil_dir == "UP":
        oil_note = "USOIL naik → rawan volatilitas (isu inflasi/suku bunga & safe haven); cek konfirmasi chart."
    elif oil_dir == "DOWN":
        oil_note = "USOIL turun → tekanan inflasi energi mereda; arah XAU & BTC lebih banyak ikut DXY/chart."
    elif oil_dir == "FLAT":
        oil_note = "USOIL relatif stabil → fokus utama tetap pada DXY dan level teknikal chart."
    else:
        oil_note = "USOIL naik tajam bisa memicu volatilitas/inflasi; jika stabil/turun, fokus ke DXY & chart."

    return [
        "🎯 *Dampak ke XAUUSD & BTCUSD:*",
        f"• *XAUUSD* : {xau_note}.",
        f"• *BTCUSD* : {btc_note}.",
        f"• *USOIL*  : {oil_note}",
    ]


def get_dxy_usoil_info() -> str:
    dxy_raw = _fetch_tickerlayer_symbol("DXY", ["indices", "forex", "commodities"])
    usoil_raw = _fetch_oilpriceapi_quote()

    dxy = _extract_price_fields(dxy_raw, "DXY")
    usoil = _extract_price_fields(usoil_raw, OILPRICEAPI_CODE or "OIL")

    oil_code_label = usoil["symbol"] or OILPRICEAPI_CODE or "OIL"
    oil_meta_parts = [p for p in (usoil.get("currency"), usoil.get("unit")) if p]
    oil_meta_text = f" ({' / '.join(oil_meta_parts)})" if oil_meta_parts else ""
    oil_as_of_line = (
        f"• Update  : `{usoil['as_of']}`"
        if usoil.get("as_of")
        else None
    )

    sources_active = []
    if dxy["price"] is not None:
        sources_active.append("DXY: TickerLayer")
    if usoil["price"] is not None:
        sources_active.append(f"OIL: OilPriceAPI ({oil_code_label})")

    status_note = (
        "Sumber aktif: " + " | ".join(sources_active)
        if sources_active
        else "Isi TICKERLAYER_API_KEY (untuk DXY) dan OILPRICEAPI_KEY (untuk OIL) agar data live tampil."
    )

    usoil_lines = [
        f"🛢️ *USOIL — {oil_code_label}{oil_meta_text}*",
        f"• Harga : *${_fmt_num(usoil['price'], 2)}* | Δ *{_fmt_num(usoil['change'], 2)}* ({_fmt_num(usoil['change_pct'], 2)}%)",
    ]
    if oil_as_of_line:
        usoil_lines.append(oil_as_of_line)

    lines = [
        "⚡━━━━━━━━━━━━━━━━━━━━━━⚡",
        "📊 *INFO DXY & USOIL*",
        "⚡━━━━━━━━━━━━━━━━━━━━━━⚡",
        "💵 *DXY (US Dollar Index)*",
        f"• Harga : *{_fmt_num(dxy['price'], 2)}* | Δ *{_fmt_num(dxy['change'], 2)}* ({_fmt_num(dxy['change_pct'], 2)}%)",
        "",
        *usoil_lines,
        "",
        *build_dxy_usoil_impact_summary(dxy, usoil),
        "",
        f"ℹ️ _{status_note}_",
        f"_{now_wib().strftime('%H:%M')} WIB_",
        "⚡━━━━━━━━━━━━━━━━━━━━━━⚡",
    ]
    return "\n".join(lines)


def get_xau_24h_info() -> str:
    xau_raw = _fetch_tickerlayer_symbol("XAUUSD", ["commodities", "forex"])
    xau = _extract_price_fields(xau_raw, "XAUUSD")

    high_val = xau["high_24h"]
    low_val = xau["low_24h"]
    range_text = "N/A"

    high_f = _to_float_or_none(high_val)
    low_f = _to_float_or_none(low_val)
    if high_f is not None and low_f is not None:
        range_text = f"{(high_f - low_f):.2f} USD"

    has_live = xau["price"] is not None or high_val is not None or low_val is not None
    status_note = (
        "Ringkasan 24 jam XAUUSD via TickerLayer"
        if has_live
        else "Data 24 jam XAUUSD belum tersedia (cek TICKERLAYER_API_KEY atau chart MT5)."
    )

    lines = [
        "⚡━━━━━━━━━━━━━━━━━━━━━━⚡",
        "🥇 *XAUUSD — RINGKASAN 24 JAM*",
        "⚡━━━━━━━━━━━━━━━━━━━━━━⚡",
        f"• Harga Terakhir : *${_fmt_num(xau['price'], 2)}*",
        f"• High 24 Jam    : *${_fmt_num(high_val, 2)}*",
        f"• Low 24 Jam     : *${_fmt_num(low_val, 2)}*",
        f"• Range 24 Jam   : *{range_text}*",
        f"• Perubahan      : *{_fmt_num(xau['change'], 2)}* ({_fmt_num(xau['change_pct'], 2)}%)",
        "",
        f"ℹ️ _{status_note}_",
        f"_{now_wib().strftime('%H:%M')} WIB_",
        "⚡━━━━━━━━━━━━━━━━━━━━━━⚡",
    ]
    return "\n".join(lines)


# ============================================================
# 3. BERITA US & JADWAL LIBUR BANK US (WIB)
# ============================================================

def _us_federal_holidays_wib(year: int) -> list[tuple[datetime, str]]:
    fixed = [
        (datetime(year, 1, 1, tzinfo=WIB), "New Year's Day"),
        (datetime(year, 6, 19, tzinfo=WIB), "Juneteenth National Independence Day"),
        (datetime(year, 7, 4, tzinfo=WIB), "Independence Day"),
        (datetime(year, 11, 11, tzinfo=WIB), "Veterans Day"),
        (datetime(year, 12, 25, tzinfo=WIB), "Christmas Day"),
    ]

    def nth_weekday(y: int, month: int, weekday: int, n: int) -> datetime:
        first = datetime(y, month, 1, tzinfo=WIB)
        offset = (weekday - first.weekday()) % 7
        day = 1 + offset + (n - 1) * 7
        return datetime(y, month, day, tzinfo=WIB)

    def last_weekday(y: int, month: int, weekday: int) -> datetime:
        if month == 12:
            next_m = datetime(y + 1, 1, 1, tzinfo=WIB)
        else:
            next_m = datetime(y, month + 1, 1, tzinfo=WIB)
        cur = next_m - timedelta(days=1)
        while cur.weekday() != weekday:
            cur -= timedelta(days=1)
        return cur

    floating = [
        (nth_weekday(year, 1, 0, 3), "Martin Luther King, Jr. Day"),
        (nth_weekday(year, 2, 0, 3), "Washington's Birthday (Presidents' Day)"),
        (last_weekday(year, 5, 0), "Memorial Day"),
        (nth_weekday(year, 9, 0, 1), "Labor Day"),
        (nth_weekday(year, 10, 0, 2), "Columbus Day"),
        (nth_weekday(year, 11, 3, 4), "Thanksgiving Day"),
    ]

    return sorted(fixed + floating, key=lambda x: x[0])


def get_us_news_info() -> str:
    current = now_wib()
    holidays = _us_federal_holidays_wib(current.year) + _us_federal_holidays_wib(current.year + 1)

    upcoming = [
        (dt, name) for dt, name in holidays
        if dt.date() >= current.date()
    ][:3]

    holiday_lines = [
        f"• *{dt.strftime('%d %b %Y')}* — {name}"
        for dt, name in upcoming
    ]

    lines = [
        "⚡━━━━━━━━━━━━━━━━━━━━━━⚡",
        "📰 *BERITA US & LIBUR BANK (WIB)*",
        "⚡━━━━━━━━━━━━━━━━━━━━━━⚡",
        "📌 *Jam Rilis Berita High-Impact US (Acuan WIB):*",
        "• `19:30 WIB` : CPI, PPI, Retail Sales, Jobless Claims, NFP (Jumat)",
        "• `20:45 / 21:00 WIB` : PMI / ISM Manufacturing & Services",
        "• `01:00 / 02:00 WIB` : FOMC Rate Decision / Minutes",
        "",
        "🏦 *Jadwal Libur Bank US Terdekat:*",
        *(holiday_lines or ["• Tidak ada jadwal libur terdekat."]),
        "",
        "_Tips: Perhatikan volatilitas & spread menjelang rilis data US._",
        f"_{current.strftime('%H:%M')} WIB_",
        "⚡━━━━━━━━━━━━━━━━━━━━━━⚡",
    ]
    return "\n".join(lines)


# ============================================================
# 4. RINGKASAN LENGKAP SEMUA INFO
# ============================================================

def get_all_market_info() -> str:
    parts = [
        get_session_wib_info(),
        "",
        get_dxy_usoil_info(),
        "",
        get_xau_24h_info(),
        "",
        get_us_news_info(),
    ]
    return "\n".join(parts)

import json
import os
import re
from datetime import datetime, timedelta, timezone
import xml.etree.ElementTree as ET
import requests

WIB_TZ = timezone(timedelta(hours=7))

OILPRICE_API_KEY = (os.environ.get("OILPRICE_API_KEY") or "").strip()
NEWS_US_FEED_URL = (os.environ.get("NEWS_US_FEED_URL") or "").strip()
DEFAULT_NEWS_US_URL = (
    os.environ.get("DEFAULT_NEWS_US_URL")
    or "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
).strip()

INFO_REQ_TIMEOUT_SECONDS = int(os.environ.get("INFO_REQ_TIMEOUT_SECONDS", "10"))
WINRATE_LEDGER_FILE = os.environ.get("WINRATE_LEDGER_FILE", "winrate_ledger.json")
FOOTER_TEKS = "_prime call_ v1™"

HARI_ID = {
    0: "Senin",
    1: "Selasa",
    2: "Rabu",
    3: "Kamis",
    4: "Jumat",
    5: "Sabtu",
    6: "Minggu",
}

BULAN_SINGKAT_ID = {
    1: "Jan",
    2: "Feb",
    3: "Mar",
    4: "Apr",
    5: "Mei",
    6: "Jun",
    7: "Jul",
    8: "Agu",
    9: "Sep",
    10: "Okt",
    11: "Nov",
    12: "Des",
}

JADWAL_BANK_HOLIDAY_US = {
    2026: [
        ("2026-01-01", "New Year's Day"),
        ("2026-01-19", "Martin Luther King Jr. Day"),
        ("2026-02-16", "Presidents' Day"),
        ("2026-05-25", "Memorial Day"),
        ("2026-06-19", "Juneteenth National Independence Day"),
        ("2026-07-04", "Independence Day"),
        ("2026-09-07", "Labor Day"),
        ("2026-10-12", "Columbus Day"),
        ("2026-11-11", "Veterans Day"),
        ("2026-11-26", "Thanksgiving Day"),
        ("2026-12-25", "Christmas Day"),
    ],
    2027: [
        ("2027-01-01", "New Year's Day"),
        ("2027-01-18", "Martin Luther King Jr. Day"),
        ("2027-02-15", "Presidents' Day"),
        ("2027-05-31", "Memorial Day"),
        ("2027-06-18", "Juneteenth National Independence Day (Observed)"),
        ("2027-07-05", "Independence Day (Observed)"),
        ("2027-09-06", "Labor Day"),
        ("2027-10-11", "Columbus Day"),
        ("2027-11-11", "Veterans Day"),
        ("2027-11-25", "Thanksgiving Day"),
        ("2027-12-24", "Christmas Day (Observed)"),
    ],
}

ISTILAH_EN_ID = {
    "Non-Farm Employment Change": "Perubahan Pekerjaan Non-Pertanian (NFP)",
    "Unemployment Rate": "Tingkat Pengangguran",
    "CPI m/m": "Inflasi CPI Bulanan (m/m)",
    "CPI y/y": "Inflasi CPI Tahunan (y/y)",
    "Core CPI m/m": "Inflasi Inti CPI Bulanan",
    "Core PCE Price Index m/m": "Indeks Harga PCE Inti Bulanan",
    "Prelim GDP q/q": "PDB Awal Kuartalan (q/q)",
    "Advance GDP q/q": "PDB Lanjutan Kuartalan (q/q)",
    "FOMC Statement": "Pernyataan Suku Bunga The Fed (FOMC)",
    "Federal Funds Rate": "Keputusan Suku Bunga Acuan The Fed",
    "Fed Chair Powell Speaks": "Pidato Ketua The Fed (Powell)",
    "Initial Jobless Claims": "Klaim Tunjangan Pengangguran Awal",
    "Retail Sales m/m": "Penjualan Ritel Bulanan",
    "ISM Manufacturing PMI": "Indeks Manufaktur ISM",
    "ISM Services PMI": "Indeks Jasa ISM",
    "High": "Tinggi",
    "Medium": "Sedang",
    "Low": "Rendah",
}

YAHOO_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        " (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json",
}


def now_wib() -> datetime:
    return datetime.now(WIB_TZ)


def _to_float_aman(val):
    if val is None:
        return None
    try:
        cleaned = str(val).replace("%", "").replace(",", "").strip()
        if not cleaned:
            return None
        return float(cleaned)
    except (TypeError, ValueError):
        return None


def format_tanggal_id(dt_obj: datetime) -> str:
    hari = HARI_ID.get(dt_obj.weekday(), "")
    bulan = BULAN_SINGKAT_ID.get(dt_obj.month, "")
    return f"{hari}, {dt_obj.day} {bulan} {dt_obj.year}"


def format_tanggal_jam_wib(dt_obj: datetime) -> str:
    return f"{format_tanggal_id(dt_obj)} pukul {dt_obj.strftime('%H:%M')} WIB"


def tempel_footer_dengan_update(teks: str) -> str:
    bersih = (teks or "").strip()
    waktu_wib = now_wib().strftime("%H:%M WIB")
    garis = "⚡━━━━━━━━━━━━━━━━━━━━━━⚡"
    bersih = re.sub(r"\n*\s*Update\s+\d{2}:\d{2}\s+WIB\s*\n*", "\n\n", bersih).strip()
    if bersih.endswith(garis):
        bersih = bersih[: -len(garis)].rstrip()
    return f"{bersih}\n\nUpdate {waktu_wib}\n{garis}\n\n{FOOTER_TEKS}"


def parse_ke_wib_datetime(raw_waktu):
    teks = (raw_waktu or "").strip()
    if not teks or teks == "-":
        return None

    iso_candidate = teks.replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(iso_candidate)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone(timedelta(hours=-5)))
        return dt.astimezone(WIB_TZ)
    except ValueError:
        pass

    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%m-%d-%Y %I:%M%p"):
        try:
            dt = datetime.strptime(teks, fmt).replace(
                tzinfo=timezone(timedelta(hours=-5))
            )
            return dt.astimezone(WIB_TZ)
        except ValueError:
            continue

    return None


def _ambil_referensi_wti_yahoo():
    endpoints = [
        "https://query1.finance.yahoo.com/v8/finance/chart/CL=F?interval=1d&range=5d",
        "https://query2.finance.yahoo.com/v8/finance/chart/CL=F?interval=1d&range=5d",
    ]
    for url in endpoints:
        try:
            res = requests.get(
                url, headers=YAHOO_HEADERS, timeout=INFO_REQ_TIMEOUT_SECONDS
            )
            res.raise_for_status()
            payload = res.json()
            result_list = payload.get("chart", {}).get("result") or []
            if not result_list:
                continue
            meta = result_list[0].get("meta") or {}
            prev_f = _to_float_aman(
                meta.get("chartPreviousClose") or meta.get("previousClose")
            )
            quotes = (
                result_list[0].get("indicators", {}).get("quote", [{}])[0].get("close")
                or []
            )
            valid_closes = [float(c) for c in quotes if c is not None]
            if prev_f is None and len(valid_closes) >= 2:
                prev_f = valid_closes[-2]
            last_yahoo = _to_float_aman(meta.get("regularMarketPrice")) or (
                valid_closes[-1] if valid_closes else None
            )
            return prev_f, last_yahoo
        except Exception:
            continue
    return None, None


def ambil_ringkasan_xauusd_24jam() -> str:
    simbol_list = ["XAUUSD=X", "GC=F"]
    endpoints_tmpl = [
        "https://query1.finance.yahoo.com/v8/finance/chart/{sym}?interval=1h&range=2d",
        "https://query2.finance.yahoo.com/v8/finance/chart/{sym}?interval=1h&range=2d",
    ]

    last_err = None
    for sym in simbol_list:
        for tmpl in endpoints_tmpl:
            url = tmpl.format(sym=sym)
            try:
                res = requests.get(
                    url, headers=YAHOO_HEADERS, timeout=INFO_REQ_TIMEOUT_SECONDS
                )
                res.raise_for_status()
                payload = res.json()
                result_list = payload.get("chart", {}).get("result") or []
                if not result_list:
                    last_err = f"Data {sym} kosong."
                    continue

                meta = result_list[0].get("meta") or {}
                quotes = (
                    result_list[0].get("indicators", {}).get("quote", [{}])[0] or {}
                )
                closes = [
                    float(c) for c in (quotes.get("close") or []) if c is not None
                ]

                harga_kini = _to_float_aman(meta.get("regularMarketPrice"))
                if harga_kini is None and closes:
                    harga_kini = closes[-1]

                if len(closes) >= 25:
                    harga_24j_lalu = closes[-25]
                elif len(closes) >= 2:
                    harga_24j_lalu = closes[0]
                else:
                    harga_24j_lalu = _to_float_aman(
                        meta.get("chartPreviousClose") or meta.get("previousClose")
                    )

                if harga_kini is None:
                    last_err = f"Harga {sym} tidak ditemukan."
                    continue

                arah_teks = "Datar"
                badge = "➖"
                ubah_teks = "-"
                catatan = (
                    "Pergerakan 24 jam XAUUSD relatif datar, pantau batas range dan"
                    " konfirmasi struktur sebelum entry."
                )

                if harga_24j_lalu is not None and harga_24j_lalu != 0:
                    selisih = harga_kini - harga_24j_lalu
                    persen = (selisih / harga_24j_lalu) * 100.0
                    ubah_teks = f"{selisih:+.2f} ({persen:+.2f}%)"
                    if selisih > 0:
                        arah_teks = "Naik"
                        badge = "🟢"
                        catatan = (
                            "XAUUSD mencatatkan kenaikan dalam 24 jam terakhir, perhatikan"
                            " reaksi harga pada area resistance/supply terdekat dan"
                            " likuiditas pasar saat ini."
                        )
                    elif selisih < 0:
                        arah_teks = "Turun"
                        badge = "🔴"
                        catatan = (
                            "XAUUSD mencatatkan penurunan dalam 24 jam terakhir, perhatikan"
                            " reaksi harga pada area support/demand terdekat dan potensi"
                            " pantulan/kelanjutan tren."
                        )

                ts = meta.get("regularMarketTime")
                if isinstance(ts, (int, float)):
                    waktu_tampil = datetime.fromtimestamp(ts, tz=WIB_TZ).strftime(
                        "%Y-%m-%d %H:%M WIB"
                    )
                else:
                    waktu_tampil = now_wib().strftime("%Y-%m-%d %H:%M WIB")

                return tempel_footer_dengan_update(
                    "⚡━━━━━━━━━━━━━━━━━━━━━━⚡\n"
                    "     📊 *RINGKASAN 24 JAM — XAUUSD*\n"
                    "⚡━━━━━━━━━━━━━━━━━━━━━━⚡\n\n"
                    f"{badge} *Arah 24 Jam* : {arah_teks}\n"
                    f"💰 *Harga Terkini* : {harga_kini:.2f}\n"
                    f"📈 *Perubahan 24 Jam* : {ubah_teks}\n"
                    f"🕒 *Update* : {waktu_tampil}\n\n"
                    "📌 *Catatan Kondisi* :\n"
                    f"• {catatan}\n\n"
                    "⚡━━━━━━━━━━━━━━━━━━━━━━⚡"
                )
            except Exception as e:
                last_err = e

    return tempel_footer_dengan_update(
        "⚡━━━━━━━━━━━━━━━━━━━━━━⚡\n"
        "     📊 *RINGKASAN 24 JAM — XAUUSD*\n"
        "⚡━━━━━━━━━━━━━━━━━━━━━━⚡\n\n"
        f"⚠️ Gagal mengambil ringkasan 24 jam XAUUSD: {last_err}\n\n"
        "⚡━━━━━━━━━━━━━━━━━━━━━━⚡"
    )


def ambil_sesi_zona_waktu_xauusd() -> str:
    sekarang_wib = now_wib()
    jam_menit = sekarang_wib.strftime("%H:%M")
    hari_inggris = sekarang_wib.strftime("%A")

    if hari_inggris == "Saturday":
        status_sesi = (
            f"Sesi Asia Aktif ({jam_menit} WIB — Sabtu / Penutupan Akhir Pekan)"
        )
    elif hari_inggris == "Sunday":
        if jam_menit < "06:00":
            status_sesi = "Penutupan Akhir Pekan (Minggu Pagi)"
        else:
            status_sesi = "Sesi Asia / Awal Pembukaan Mingguan (Minggu)"
    else:
        if "19:00" <= jam_menit <= "23:00":
            status_sesi = "Overlap London–New York Aktif (Likuiditas Puncak)"
        elif "06:00" <= jam_menit < "14:00":
            status_sesi = "Sesi Asia Aktif"
        elif "14:00" <= jam_menit < "19:00":
            status_sesi = "Sesi London Aktif"
        elif "23:00" < jam_menit <= "23:59" or "00:00" <= jam_menit < "04:00":
            status_sesi = "Sesi New York Aktif"
        else:
            status_sesi = "Transisi Sesi Asia–London Aktif"

    return tempel_footer_dengan_update(
        "⚡━━━━━━━━━━━━━━━━━━━━━━⚡\n"
        "     🕒 *SESI ZONA WAKTU — XAUUSD*\n"
        "⚡━━━━━━━━━━━━━━━━━━━━━━⚡\n\n"
        f"🕒 *Waktu Saat Ini* : {sekarang_wib.strftime('%Y-%m-%d %H:%M WIB')}\n"
        f"📍 *Status Sesi* : {status_sesi}\n\n"
        "📌 *Jadwal Sesi (WIB)* :\n"
        "• *Sesi Asia* : 06.00 – 15.00 WIB (range awal / rawan fakeout tipis)\n"
        "• *Sesi London* : 14.00 – 23.00 WIB (volatilitas mulai naik / breakout awal)\n"
        "• *Overlap London–NY* : 19.00 – 23.00 WIB (likuiditas puncak & pergerakan paling agresif)\n"
        "• *Sesi New York* : 19.00 – 04.00 WIB (momentum lanjutan / reaksi data & DXY AS)\n\n"
        "⚡━━━━━━━━━━━━━━━━━━━━━━⚡"
    )


def dampak_dxy_ke_pairs(perubahan_float, persen_float) -> str:
    abs_pct = abs(persen_float) if persen_float is not None else 0.0
    arah = 0
    if perubahan_float is not None:
        if perubahan_float > 0:
            arah = 1
        elif perubahan_float < 0:
            arah = -1
    elif persen_float is not None:
        if persen_float > 0:
            arah = 1
        elif persen_float < 0:
            arah = -1

    if arah == 0 or abs_pct < 0.15:
        return (
            "Pergerakan DXY tergolong datar/tipis, tekanan makro ke XAUUSD dan"
            " BTCUSD relatif netral, utamakan struktur chart masing-masing pair."
        )
    if arah > 0 and abs_pct >= 0.50:
        return (
            "DXY menguat cukup kuat, XAUUSD berpotensi mendapat tekanan turun dan"
            " BTCUSD rawan tertahan atau terkoreksi bila likuiditas USD mengetat."
        )
    if arah > 0:
        return (
            "DXY menguat moderat, XAUUSD cenderung menghadapi hambatan naik dan"
            " BTCUSD perlu waspada pada area supply/resistance terdekat."
        )
    if arah < 0 and abs_pct >= 0.50:
        return (
            "DXY melemah cukup kuat, XAUUSD berpeluang mendapat dorongan naik dan"
            " BTCUSD sering diuntungkan oleh melemahnya dolar AS."
        )
    return (
        "DXY melemah moderat, XAUUSD berpeluang bertahan/memantul naik dan"
        " BTCUSD mendapat ruang gerak positif selama struktur tetap terjaga."
    )


def dampak_usoil_ke_pairs(perubahan_float, persen_float) -> str:
    abs_pct = abs(persen_float) if persen_float is not None else 0.0
    arah = 0
    if perubahan_float is not None:
        if perubahan_float > 0:
            arah = 1
        elif perubahan_float < 0:
            arah = -1
    elif persen_float is not None:
        if persen_float > 0:
            arah = 1
        elif persen_float < 0:
            arah = -1

    if arah == 0 or abs_pct < 0.40:
        return (
            "Pergerakan WTI (USOIL) tergolong tenang, efek ke XAUUSD dan BTCUSD"
            " belum dominan, ikuti konfirmasi SNR/SND/BOS di chart utama."
        )
    if arah > 0 and abs_pct >= 1.50:
        return (
            "USOIL melonjak tajam, potensi kekhawatiran inflasi energi bisa"
            " memicu volatilitas tinggi pada XAUUSD dan pergerakan berhati-hati di"
            " BTCUSD."
        )
    if arah > 0:
        return (
            "USOIL naik moderat, perhatikan sentimen inflasi dan selera risiko"
            " pasar sebelum mengambil posisi agresif di XAUUSD maupun BTCUSD."
        )
    if arah < 0 and abs_pct >= 1.50:
        return (
            "USOIL turun cukup dalam, tekanan inflasi dari sisi energi cenderung"
            " mereda dan volatilitas makro dapat memicu ayunan pada XAUUSD serta"
            " BTCUSD."
        )
    return (
        "USOIL melemah moderat, dampak langsung ke XAUUSD dan BTCUSD bersifat"
        " terbatas, tetap pantau reaksi harga di level kunci."
    )


def ambil_info_dxy() -> str:
    endpoints = [
        "https://query1.finance.yahoo.com/v8/finance/chart/DX-Y.NYB?interval=1d&range=5d",
        "https://query2.finance.yahoo.com/v8/finance/chart/DX-Y.NYB?interval=1d&range=5d",
    ]

    last_err = None
    for url in endpoints:
        try:
            res = requests.get(
                url, headers=YAHOO_HEADERS, timeout=INFO_REQ_TIMEOUT_SECONDS
            )
            res.raise_for_status()
            payload = res.json()
            result_list = payload.get("chart", {}).get("result") or []
            if not result_list:
                last_err = "Data DXY kosong dari server."
                continue

            meta = result_list[0].get("meta") or {}
            harga_f = _to_float_aman(meta.get("regularMarketPrice"))
            prev_f = _to_float_aman(
                meta.get("chartPreviousClose") or meta.get("previousClose")
            )

            if prev_f is None:
                quotes = (
                    result_list[0].get("indicators", {}).get("quote", [{}])[0].get("close")
                    or []
                )
                valid_closes = [c for c in quotes if c is not None]
                if len(valid_closes) >= 2:
                    if harga_f is None:
                        harga_f = float(valid_closes[-1])
                    prev_f = float(valid_closes[-2])

            if harga_f is None:
                last_err = "Harga DXY tidak ditemukan di respons."
                continue

            ubah_f = None
            persen_f = None
            if prev_f is not None and prev_f != 0:
                ubah_f = round(harga_f - prev_f, 3)
                persen_f = round((ubah_f / prev_f) * 100.0, 2)

            arah = "➖"
            if ubah_f is not None:
                if ubah_f > 0:
                    arah = "🟢"
                elif ubah_f < 0:
                    arah = "🔴"

            ts = meta.get("regularMarketTime")
            if isinstance(ts, (int, float)):
                waktu_tampil = datetime.fromtimestamp(ts, tz=WIB_TZ).strftime(
                    "%Y-%m-%d %H:%M WIB"
                )
            else:
                waktu_tampil = now_wib().strftime("%Y-%m-%d %H:%M WIB")

            ubah_tampil = f"{ubah_f:+.3f}" if ubah_f is not None else "-"
            persen_tampil = f"{persen_f:+.2f}%" if persen_f is not None else "-"
            dampak = dampak_dxy_ke_pairs(ubah_f, persen_f)

            return tempel_footer_dengan_update(
                "⚡━━━━━━━━━━━━━━━━━━━━━━⚡\n"
                "     💵 *INFO MARKET — DXY*\n"
                "⚡━━━━━━━━━━━━━━━━━━━━━━⚡\n\n"
                f"{arah} *Simbol* : US Dollar Index (`DXY`)\n"
                f"💰 *Harga* : {harga_f:.2f}\n"
                f"📊 *Perubahan* : {ubah_tampil} ({persen_tampil})\n"
                f"🕒 *Update* : {waktu_tampil}\n\n"
                "📌 *Dampak ke XAUUSD & BTCUSD* :\n"
                f"• {dampak}\n\n"
                "⚡━━━━━━━━━━━━━━━━━━━━━━⚡"
            )
        except Exception as e:
            last_err = e

    return tempel_footer_dengan_update(
        "⚡━━━━━━━━━━━━━━━━━━━━━━⚡\n"
        "     💵 *INFO MARKET — DXY*\n"
        "⚡━━━━━━━━━━━━━━━━━━━━━━⚡\n\n"
        f"⚠️ Gagal mengambil data DXY: {last_err}\n\n"
        "⚡━━━━━━━━━━━━━━━━━━━━━━⚡"
    )


def ambil_info_usoil_oilprice() -> str:
    if not OILPRICE_API_KEY:
        return tempel_footer_dengan_update(
            "⚡━━━━━━━━━━━━━━━━━━━━━━⚡\n"
            "     🛢️ *INFO MARKET — USOIL*\n"
            "⚡━━━━━━━━━━━━━━━━━━━━━━⚡\n\n"
            "ℹ️ `OILPRICE_API_KEY` belum diatur di environment/secrets.\n\n"
            "⚡━━━━━━━━━━━━━━━━━━━━━━⚡"
        )

    try:
        res = requests.get(
            "https://api.oilpriceapi.com/v1/prices/latest",
            params={"by_code": "WTI_USD"},
            headers={
                "Authorization": f"Token {OILPRICE_API_KEY}",
                "Content-Type": "application/json",
            },
            timeout=INFO_REQ_TIMEOUT_SECONDS,
        )
        res.raise_for_status()
        payload = res.json()

        if isinstance(payload, dict) and str(payload.get("status", "")).lower() == "error":
            msg = payload.get("message") or "Gagal ambil data WTI_USD dari OilPriceAPI."
            return tempel_footer_dengan_update(
                "⚡━━━━━━━━━━━━━━━━━━━━━━⚡\n"
                "     🛢️ *INFO MARKET — USOIL*\n"
                "⚡━━━━━━━━━━━━━━━━━━━━━━⚡\n\n"
                f"⚠️ {msg}\n\n"
                "⚡━━━━━━━━━━━━━━━━━━━━━━⚡"
            )

        data_obj = payload.get("data") if isinstance(payload, dict) else {}
        if not isinstance(data_obj, dict):
            data_obj = {}

        nama = data_obj.get("name") or "WTI Crude Oil"
        kode = data_obj.get("code") or "WTI_USD"
        harga_raw = data_obj.get("price")
        ubah_raw = data_obj.get("change_24h") or data_obj.get("change")
        persen_raw = (
            data_obj.get("change_24h_percent")
            or data_obj.get("percent_change")
            or data_obj.get("change_percent")
        )
        waktu_raw = (
            data_obj.get("created_at")
            or data_obj.get("updated_at")
            or data_obj.get("timestamp")
        )

        harga_f = _to_float_aman(harga_raw)
        ubah_f = _to_float_aman(ubah_raw)
        persen_f = _to_float_aman(persen_raw)

        if (ubah_f is None or persen_f is None) and harga_f is not None:
            prev_ref, _ = _ambil_referensi_wti_yahoo()
            if prev_ref is not None and prev_ref != 0:
                if ubah_f is None:
                    ubah_f = round(harga_f - prev_ref, 2)
                if persen_f is None:
                    persen_f = round(((harga_f - prev_ref) / prev_ref) * 100.0, 2)

        if persen_f is None and ubah_f is not None and harga_f is not None:
            dasar = harga_f - ubah_f
            if dasar != 0:
                persen_f = round((ubah_f / dasar) * 100.0, 2)

        arah = "➖"
        if ubah_f is not None:
            if ubah_f > 0:
                arah = "🟢"
            elif ubah_f < 0:
                arah = "🔴"
        elif persen_f is not None:
            if persen_f > 0:
                arah = "🟢"
            elif persen_f < 0:
                arah = "🔴"

        harga_tampil = (
            f"{harga_f:.2f}"
            if harga_f is not None
            else (str(harga_raw) if harga_raw is not None else "-")
        )
        ubah_tampil = (
            f"{ubah_f:+.2f}"
            if ubah_f is not None
            else (str(ubah_raw) if ubah_raw is not None else "-")
        )
        persen_tampil = (
            f"{persen_f:+.2f}%"
            if persen_f is not None
            else (str(persen_raw) if persen_raw is not None else "-")
        )

        dt_wib = parse_ke_wib_datetime(str(waktu_raw)) if waktu_raw else None
        waktu_tampil = (
            dt_wib.strftime("%Y-%m-%d %H:%M WIB")
            if dt_wib
            else (
                str(waktu_raw)
                if waktu_raw is not None
                else now_wib().strftime("%Y-%m-%d %H:%M WIB")
            )
        )
        dampak = dampak_usoil_ke_pairs(ubah_f, persen_f)

        return tempel_footer_dengan_update(
            "⚡━━━━━━━━━━━━━━━━━━━━━━⚡\n"
            "     🛢️ *INFO MARKET — USOIL*\n"
            "⚡━━━━━━━━━━━━━━━━━━━━━━⚡\n\n"
            f"{arah} *Simbol* : {nama} (`{kode}`)\n"
            f"💰 *Harga* : {harga_tampil}\n"
            f"📊 *Perubahan* : {ubah_tampil} ({persen_tampil})\n"
            f"🕒 *Update* : {waktu_tampil}\n\n"
            "📌 *Dampak ke XAUUSD & BTCUSD* :\n"
            f"• {dampak}\n\n"
            "⚡━━━━━━━━━━━━━━━━━━━━━━⚡"
        )
    except Exception as e:
        return tempel_footer_dengan_update(
            "⚡━━━━━━━━━━━━━━━━━━━━━━⚡\n"
            "     🛢️ *INFO MARKET — USOIL*\n"
            "⚡━━━━━━━━━━━━━━━━━━━━━━⚡\n\n"
            f"⚠️ Gagal mengambil data OilPriceAPI WTI_USD: {e}\n\n"
            "⚡━━━━━━━━━━━━━━━━━━━━━━⚡"
        )


def terjemahkan_istilah_us(teks: str) -> str:
    hasil = teks or "-"
    for en, id_str in ISTILAH_EN_ID.items():
        hasil = hasil.replace(en, id_str)
    return hasil


def format_dampak_badge(dampak_raw: str) -> str:
    low = (dampak_raw or "").strip().lower()
    if low in ("high", "tinggi"):
        return "Tinggi 🔴"
    if low in ("medium", "sedang"):
        return "Sedang 🟡"
    if low in ("low", "rendah"):
        return "Rendah ⚪"
    label = terjemahkan_istilah_us(dampak_raw) if dampak_raw else "-"
    return f"{label} ⚪"


def ambil_berita_ekonomi_us_tanpa_ai() -> str:
    url = NEWS_US_FEED_URL or DEFAULT_NEWS_US_URL
    headers = {"User-Agent": "Mozilla/5.0"}
    sekarang_wib = now_wib()

    try:
        res = requests.get(
            url, headers=headers, timeout=INFO_REQ_TIMEOUT_SECONDS
        )
        res.raise_for_status()
        konten = res.text.strip()
    except Exception as e:
        return tempel_footer_dengan_update(
            "⚡━━━━━━━━━━━━━━━━━━━━━━⚡\n"
            "     📰 *BERITA & KALENDER EKONOMI US*\n"
            "⚡━━━━━━━━━━━━━━━━━━━━━━⚡\n\n"
            f"⚠️ Gagal mengambil feed berita US: {e}\n\n"
            "⚡━━━━━━━━━━━━━━━━━━━━━━⚡"
        )

    try:
        data = res.json()
        items = (
            data
            if isinstance(data, list)
            else data.get("events") or data.get("data") or []
        )

        event_mendatang = []
        for ev in items:
            if not isinstance(ev, dict):
                continue
            negara = str(ev.get("country") or ev.get("currency") or "").upper()
            if negara and negara not in ("USD", "US", "UNITED STATES"):
                continue

            dampak = str(ev.get("impact") or "").strip()
            if dampak.lower() not in ("high", "medium", "low", ""):
                continue

            judul_raw = str(ev.get("title") or ev.get("event") or "").strip()
            if not judul_raw:
                continue

            waktu_raw = str(ev.get("date") or ev.get("time") or "").strip()
            dt_wib = parse_ke_wib_datetime(waktu_raw)

            if dt_wib is None or dt_wib < sekarang_wib:
                continue

            judul_id = terjemahkan_istilah_us(judul_raw)
            dampak_badge = format_dampak_badge(dampak)
            prediksi = str(ev.get("forecast") or "").strip() or "-"
            lalu = str(ev.get("previous") or "").strip() or "-"

            blok = (
                f"  🕒 {dt_wib.strftime('%Y-%m-%d %H:%M')} WIB\n"
                f"• {judul_id} | Dampak: {dampak_badge}\n"
                f"Prediksi: {prediksi}, Lalu: {lalu}"
            )
            event_mendatang.append((dt_wib, blok))

        event_mendatang.sort(key=lambda x: x[0])

        if event_mendatang:
            ringkasan = "\n\n".join(b for _, b in event_mendatang[:8])
            return tempel_footer_dengan_update(
                "⚡━━━━━━━━━━━━━━━━━━━━━━⚡\n"
                "     📰 *BERITA & KALENDER EKONOMI US*\n"
                "⚡━━━━━━━━━━━━━━━━━━━━━━⚡\n\n"
                f"{ringkasan}\n\n"
                "⚡━━━━━━━━━━━━━━━━━━━━━━⚡"
            )

        return tempel_footer_dengan_update(
            "⚡━━━━━━━━━━━━━━━━━━━━━━⚡\n"
            "     📰 *BERITA & KALENDER EKONOMI US*\n"
            "⚡━━━━━━━━━━━━━━━━━━━━━━⚡\n\n"
            "ℹ️ Belum ada jadwal rilis ekonomi US mendatang yang tersedia di"
            f" feed (acuan: {sekarang_wib.strftime('%Y-%m-%d %H:%M')} WIB).\n\n"
            "⚡━━━━━━━━━━━━━━━━━━━━━━⚡"
        )
    except ValueError:
        pass

    try:
        root = ET.fromstring(konten)
        baris_rss = []
        for item in root.findall(".//item")[:8]:
            judul = (item.findtext("title") or "").strip()
            if judul:
                baris_rss.append(f"• {terjemahkan_istilah_us(judul)}")
        if baris_rss:
            return tempel_footer_dengan_update(
                "⚡━━━━━━━━━━━━━━━━━━━━━━⚡\n"
                "     📰 *BERITA & KALENDER EKONOMI US*\n"
                "⚡━━━━━━━━━━━━━━━━━━━━━━⚡\n\n"
                + "\n\n".join(baris_rss)
                + "\n\n⚡━━━━━━━━━━━━━━━━━━━━━━⚡"
            )
    except ET.ParseError:
        pass

    cuplikan = re.sub(r"\s+", " ", konten).strip()
    if len(cuplikan) > 1000:
        cuplikan = cuplikan[:1000] + "..."
    return tempel_footer_dengan_update(
        "⚡━━━━━━━━━━━━━━━━━━━━━━⚡\n"
        "     📰 *BERITA & KALENDER EKONOMI US*\n"
        "⚡━━━━━━━━━━━━━━━━━━━━━━⚡\n\n"
        f"{cuplikan}\n\n"
        "⚡━━━━━━━━━━━━━━━━━━━━━━⚡"
    )


def ambil_info_bank_holiday_us() -> str:
    sekarang_wib = now_wib()
    tahun_ini = sekarang_wib.year
    tgl_iso = sekarang_wib.strftime("%Y-%m-%d")

    daftar_tahun = JADWAL_BANK_HOLIDAY_US.get(tahun_ini) or (
        JADWAL_BANK_HOLIDAY_US.get(2026) or []
    )
    daftar_gabung = list(daftar_tahun)
    if tahun_ini + 1 in JADWAL_BANK_HOLIDAY_US:
        daftar_gabung.extend(JADWAL_BANK_HOLIDAY_US[tahun_ini + 1])

    libur_hari_ini = [nama for tgl, nama in daftar_tahun if tgl == tgl_iso]
    if libur_hari_ini:
        status_hari_ini = f"Libur Bank US ({', '.join(libur_hari_ini)})"
    else:
        status_hari_ini = "Normal (Bukan Libur Bank US)"

    libur_terdekat = None
    for tgl_str, nama_libur in daftar_gabung:
        try:
            dt_libur = datetime.strptime(tgl_str, "%Y-%m-%d").replace(tzinfo=WIB_TZ)
            if dt_libur.date() >= sekarang_wib.date():
                libur_terdekat = f"{format_tanggal_id(dt_libur)} — {nama_libur}"
                break
        except ValueError:
            continue

    teks_terdekat = libur_terdekat or "Belum ada jadwal lanjutan terdaftar"

    baris_kalender = []
    for tgl_str, nama_libur in daftar_tahun:
        try:
            dt_libur = datetime.strptime(tgl_str, "%Y-%m-%d").replace(tzinfo=WIB_TZ)
            baris_kalender.append(f"• {format_tanggal_id(dt_libur)} — {nama_libur}")
        except ValueError:
            baris_kalender.append(f"• {tgl_str} — {nama_libur}")

    kalender_teks = "\n".join(baris_kalender)

    return tempel_footer_dengan_update(
        "⚡━━━━━━━━━━━━━━━━━━━━━━⚡\n"
        f"     🏦 *JADWAL US BANK HOLIDAY {tahun_ini}*\n"
        "⚡━━━━━━━━━━━━━━━━━━━━━━⚡\n\n"
        f"📅 *Status Hari Ini* : {status_hari_ini}\n"
        f"📌 *Libur Terdekat* : {teks_terdekat}\n\n"
        f"🗓️ *Kalender Libur Bank US {tahun_ini}* :\n"
        f"{kalender_teks}\n\n"
        "💡 *Dampak ke XAUUSD & BTCUSD* :\n"
        "• 🥇 *XAUUSD* : Likuiditas sesi AS & overlap London–NY cenderung"
        " menipis, pergerakan rawan lebih lambat/terkotak atau lonjakan tipis"
        " akibat order kecil, *spread* bisa melebar, dan tren sering tertahan"
        " hingga hari kerja penuh berikutnya.\n"
        "• ₿ *BTCUSD* : Tetap jalan 24/7 saat bank AS libur, sering kali jadi"
        " pelampiasan likuiditas atau ayunan mendadak saat pasar tradisional"
        " sepi—waspada *liquidity sweep* dan *fake breakout* di sekitar area"
        " SNR/SND/FVG.\n\n"
        "⚡━━━━━━━━━━━━━━━━━━━━━━⚡"
    )


def load_winrate_ledger() -> dict:
    if os.path.exists(WINRATE_LEDGER_FILE):
        try:
            with open(WINRATE_LEDGER_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict) and isinstance(data.get("signals"), list):
                    return data
        except Exception:
            pass
    return {"signals": []}


def save_winrate_ledger(ledger: dict) -> None:
    with open(WINRATE_LEDGER_FILE, "w", encoding="utf-8") as f:
        json.dump(ledger, f, ensure_ascii=False, indent=2)


def _ambil_dt_sinyal_wib(item: dict, sekarang_wib: datetime) -> datetime:
    ts_val = item.get("created_ts")
    if isinstance(ts_val, (int, float)):
        return datetime.fromtimestamp(ts_val, tz=WIB_TZ)
    raw_wib = str(item.get("created_wib") or "").strip()
    if raw_wib:
        bersih = raw_wib.replace(" WIB", "").strip()
        for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S"):
            try:
                return datetime.strptime(bersih, fmt).replace(tzinfo=WIB_TZ)
            except ValueError:
                continue
    return sekarang_wib


def ambil_ringkasan_winrate() -> str:
    sekarang_wib = now_wib()
    ledger = load_winrate_ledger()
    sinyal_list = ledger.get("signals") or []

    total_tercatat = len(sinyal_list)
    tp1_count = 0
    tp2_count = 0
    tp3_count = 0
    sl_count = 0
    pending_count = 0

    per_pair = {
        "XAUUSD": {"total": 0, "tp": 0, "sl": 0, "pending": 0},
        "BTCUSD": {"total": 0, "tp": 0, "sl": 0, "pending": 0},
    }
    per_hari = {}
    dt_list = []

    for item in sinyal_list:
        dt_wib = _ambil_dt_sinyal_wib(item, sekarang_wib)
        dt_list.append(dt_wib)

        pair = str(item.get("pair") or "").upper()
        outcome = str(item.get("outcome") or "").upper()

        is_tp = outcome in ("TP1", "TP2", "TP3")
        is_sl = outcome == "SL"

        if outcome == "TP1":
            tp1_count += 1
        elif outcome == "TP2":
            tp2_count += 1
        elif outcome == "TP3":
            tp3_count += 1
        elif is_sl:
            sl_count += 1
        else:
            pending_count += 1

        if pair in per_pair:
            per_pair[pair]["total"] += 1
            if is_tp:
                per_pair[pair]["tp"] += 1
            elif is_sl:
                per_pair[pair]["sl"] += 1
            else:
                per_pair[pair]["pending"] += 1

        tgl_key = dt_wib.strftime("%Y-%m-%d")
        if tgl_key not in per_hari:
            per_hari[tgl_key] = {
                "dt": dt_wib,
                "total": 0,
                "XAUUSD": 0,
                "BTCUSD": 0,
                "tp": 0,
                "sl": 0,
                "pending": 0,
            }
        per_hari[tgl_key]["total"] += 1
        if pair in ("XAUUSD", "BTCUSD"):
            per_hari[tgl_key][pair] += 1
        if is_tp:
            per_hari[tgl_key]["tp"] += 1
        elif is_sl:
            per_hari[tgl_key]["sl"] += 1
        else:
            per_hari[tgl_key]["pending"] += 1

    total_tp = tp1_count + tp2_count + tp3_count
    total_selesai = total_tp + sl_count
    winrate_pct = (total_tp / total_selesai * 100.0) if total_selesai > 0 else 0.0

    update_rekap_teks = (
        f"{format_tanggal_id(sekarang_wib)} | {sekarang_wib.strftime('%H:%M WIB')}"
    )

    baris_pair = []
    for kode_pair, emoji_pair in [("XAUUSD", "🥇"), ("BTCUSD", "₿")]:
        p_data = per_pair[kode_pair]
        p_tot = p_data["total"]
        p_tp = p_data["tp"]
        p_sl = p_data["sl"]
        p_pending = p_data["pending"]
        p_selesai = p_tp + p_sl
        p_wr = (p_tp / p_selesai * 100.0) if p_selesai > 0 else 0.0
        baris_pair.append(
            f"• {emoji_pair} *{kode_pair}* : {p_wr:.1f}% | Total {p_tot} Entry •"
            f" {p_tp} TP • {p_sl} SL • {p_pending} Belum Ditandai"
        )

    if per_hari:
        baris_harian = []
        for tgl_key in sorted(per_hari.keys()):
            h_data = per_hari[tgl_key]
            tgl_label = format_tanggal_id(h_data["dt"])
            baris_harian.append(
                f"• {tgl_label} : {h_data['total']} entry (XAUUSD:"
                f" {h_data['XAUUSD']} • BTCUSD: {h_data['BTCUSD']}) •"
                f" {h_data['tp']} TP • {h_data['sl']} SL • {h_data['pending']} Belum"
                " Ditandai"
            )
        harian_teks = "\n".join(baris_harian)
    else:
        harian_teks = "• Belum ada rincian entry harian tercatat"

    if dt_list:
        dt_mulai = min(dt_list)
        ringkasan_total_teks = (
            f"Total {total_tercatat} entry tercatat dari"
            f" {format_tanggal_jam_wib(dt_mulai)} hingga"
            f" {format_tanggal_jam_wib(sekarang_wib)}."
        )
    else:
        ringkasan_total_teks = (
            f"Total {total_tercatat} entry tercatat hingga"
            f" {format_tanggal_jam_wib(sekarang_wib)}."
        )

    return tempel_footer_dengan_update(
        "⚡━━━━━━━━━━━━━━━━━━━━━━⚡\n"
        "  🏆  *RINGKASAN WINRATE*  🏆\n"
        "⚡━━━━━━━━━━━━━━━━━━━━━━⚡\n\n"
        f"🕒 *Update Rekap* : {update_rekap_teks}\n\n"
        f"📈 *Winrate Total* : {winrate_pct:.1f}%\n"
        f"• *Total Tercatat* : {total_tercatat} sinyal\n"
        f"• *Profit TP 1–3* : {total_tp} • TP1: {tp1_count} | TP2:"
        f" {tp2_count} | TP3: {tp3_count}\n"
        f"• *Lose (SL)* : {sl_count}\n"
        f"• *Belum Ditandai* : {pending_count} sinyal\n\n"
        "📊 *Rincian Per Pair* :\n"
        f"{baris_pair[0]}\n"
        f"{baris_pair[1]}\n\n"
        "🗓️ *Rincian Per Hari & Tanggal* :\n"
        f"{harian_teks}\n\n"
        "📌 *Ringkasan Total Entry* :\n"
        f"{ringkasan_total_teks}\n\n"
        "⚡━━━━━━━━━━━━━━━━━━━━━━⚡"
    )


def ambil_info_by_key(key: str) -> str:
    k = (key or "").strip().upper()
    if k in ("DXY",):
        return ambil_info_dxy()
    if k in ("USOIL", "OIL"):
        return ambil_info_usoil_oilprice()
    if k in ("XAU_24H", "XAU24", "XAU"):
        return ambil_ringkasan_xauusd_24jam()
    if k in ("SESI_XAU", "SESI"):
        return ambil_sesi_zona_waktu_xauusd()
    if k in ("NEWS_US", "BERITA", "NEWS"):
        return ambil_berita_ekonomi_us_tanpa_ai()
    if k in ("BANK_HOLIDAY", "HOLIDAY"):
        return ambil_info_bank_holiday_us()
    if k in ("WINRATE",):
        return ambil_ringkasan_winrate()
    return "\n\n".join([
        ambil_sesi_zona_waktu_xauusd(),
        ambil_ringkasan_xauusd_24jam(),
        ambil_info_dxy(),
        ambil_info_usoil_oilprice(),
        ambil_berita_ekonomi_us_tanpa_ai(),
        ambil_info_bank_holiday_us(),
        ambil_ringkasan_winrate(),
    ])

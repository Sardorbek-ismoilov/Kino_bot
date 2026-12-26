# -*- coding: utf-8 -*-
"""Foydali_bot 7.0 — Flask webhook + SQLite + pyTelegramBotAPI."""
import ast
import hashlib
import html
import json
import logging
import os
import random
import re
import string
import sys
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from io import BytesIO
from logging.handlers import RotatingFileHandler

import qrcode
import requests
import telebot
from flask import Flask, jsonify, request
from telebot import apihelper, types

import api
import database as D
import groups
import services as S
from cloud import CloudBackup

# ---------------- Sozlamalar ----------------
BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
OWNER_ID_RAW = os.getenv("OWNER_ID", "").strip()
BASE_URL = os.getenv("RENDER_EXTERNAL_URL", "").strip().rstrip("/")
if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN environment variable topilmadi.")
if not OWNER_ID_RAW.isdigit():
    raise RuntimeError("OWNER_ID raqam bo'lishi kerak.")
if not BASE_URL.startswith("https://"):
    raise RuntimeError("RENDER_EXTERNAL_URL HTTPS bo'lishi kerak.")
OWNER_ID = int(OWNER_ID_RAW)
_secret = os.getenv("WEBHOOK_SECRET", "").strip()
# Secret bo'lmasa ham webhook himoyasiz qolmaydi: tokendan hosil qilinadi.
if not re.fullmatch(r"[A-Za-z0-9_-]{1,256}", _secret):
    _secret = hashlib.sha256((_secret or "webhook:" + BOT_TOKEN).encode()).hexdigest()
WEBHOOK_SECRET = _secret
LOG_FILE = os.getenv("LOG_FILE", "logs/bot.log")


class SafeFormatter(logging.Formatter):
    """Token hech qachon logga tushmaydi."""
    def format(self, record):
        return super().format(record).replace(BOT_TOKEN, "<TOKEN>")


def setup_logging():
    os.makedirs(os.path.dirname(LOG_FILE) or ".", exist_ok=True)
    handlers = [logging.StreamHandler(), RotatingFileHandler(LOG_FILE, maxBytes=1_000_000, backupCount=3, encoding="utf-8")]
    for h in handlers:
        h.setFormatter(SafeFormatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=handlers, force=True)
    telebot.logger.handlers.clear()


setup_logging()
log = logging.getLogger("foydali_bot")

# ---------------- Tarmoq: qayta urinish ----------------
_local = threading.local()
_SAFE_TO_REPEAT = ("get", "set", "answer", "edit", "pin", "delete")


def send_request(method, url, **kwargs):
    session = getattr(_local, "session", None)
    if session is None:
        session = _local.session = requests.Session()
    return session.request(method, url, **kwargs)


def request_with_retry(method, url, **kwargs):
    name = url.rsplit("/", 1)[-1]
    repeatable = name.startswith(_SAFE_TO_REPEAT)
    for attempt in range(4):
        last = attempt == 3
        for item in (kwargs.get("files") or {}).values():
            stream = item[1] if isinstance(item, tuple) else item
            if hasattr(stream, "seek"):
                stream.seek(0)
        try:
            response = send_request(method, url, **kwargs)
        except requests.exceptions.ConnectTimeout:
            if last:
                raise
        except (requests.exceptions.ConnectionError, requests.exceptions.Timeout):
            # Xabar yetib borgan bo'lishi mumkin: ikki marta yubormaslik uchun takrorlanmaydi.
            if last or not repeatable:
                raise
        else:
            if response.status_code == 429 and not last:
                try:
                    wait = int(response.json()["parameters"]["retry_after"])
                except (ValueError, KeyError, TypeError):
                    wait = 2
                if wait <= 30:
                    time.sleep(wait)
                    continue
            if response.status_code >= 500 and repeatable and not last:
                time.sleep(2 ** attempt)
                continue
            return response
        time.sleep(2 ** attempt)


apihelper.CUSTOM_REQUEST_SENDER = request_with_retry
apihelper.CONNECT_TIMEOUT, apihelper.READ_TIMEOUT = 10, 25

app = Flask(__name__)
bot = telebot.TeleBot(BOT_TOKEN, threaded=False, parse_mode="HTML")
cloud = CloudBackup(bot, OWNER_ID)
states, quiz_sessions = {}, {}
_user_locks, _locks_guard = {}, threading.Lock()
groups.setup(sys.modules[__name__])
api.register(app, sys.modules[__name__])

# ---------------- Konstantalar ----------------
SECTIONS = {
    "movies": "🎬 Kinolar", "series": "📺 Seriallar", "cartoons": "🎨 Multfilmlar",
    "anime": "🦸 Anime", "games": "🎮 O‘yinlar", "books": "📚 Kitoblar",
    "news": "📰 Yangiliklar", "tech": "💻 IT va texnologiya", "facts": "💡 Qiziqarli faktlar",
    "logic": "🧠 Mantiqiy savollar", "dictionary": "📖 Lug‘at", "education": "🎓 Ta’lim",
}
LABEL_TO_KEY = {v: k for k, v in SECTIONS.items()}
QUIZ_CATEGORIES = ["Umumiy", "IT", "Kino", "Mantiq"]
SERVICE_NAMES = dict(SECTIONS, translate="🌍 Tarjimon", qr="🔗 QR-kod", decorate="✍️ Matn bezash",
                     password="🔐 Parol", calculator="🧮 Kalkulyator", quiz="🧩 Quiz", search="🔎 Qidiruv")
TOOL_PROMPTS = {
    "translate": "🌍 Tarjima formati: <code>uz-en: Salom</code>",
    "qr": "QR uchun matn yoki havola yuboring:",
    "decorate": "Bezatiladigan matnni yuboring:",
    "calculator": "Misol yuboring: <code>25*(4+2)</code>",
}
_LOW, _UP = string.ascii_lowercase, string.ascii_uppercase
MONO_MAP = str.maketrans(_LOW + _UP, "".join(chr(0x1D68A + i) for i in range(26)) + "".join(chr(0x1D670 + i) for i in range(26)))
MENU_BUTTONS = {"⭐ Sevimlilar", "ℹ️ Yordam", "🔎 Qidirish", "🎬 Kinolar", "📺 Seriallar", "🎨 Multfilmlar", "🦸 Anime", "👤 Profil", "🏠 Bosh menu",
                "⬅️ Bosh menyu", "💎 Premium", "📩 Bog‘lanish", "⚙️ Admin panel", "❌ Bekor qilish"}
EDIT_FIELDS = {"poster": "poster rasmini", "genre": "janrini (- bo‘shatadi)", "year": "yilini (- bo‘shatadi)",
               "title": "nomini", "description": "tavsifini (- bo‘shatadi)",
               "url": "havolasini (- bo‘shatadi)", "media": "rasm/video/hujjatini"}


# ---------------- Yordamchilar ----------------
def esc(value):
    return html.escape(str(value))


LINE = "━━━━━━━━━━━━━━"
# Telegram faqat 3 rangni qo'llaydi: ko'k (primary), yashil (success), qizil (danger).
_DANGER = ("delyes", "delcontent", "admin|delete", "unfav", "hist|", "ublock", "channel|remove", "epdel", "bc|no")
_SUCCESS = ("fav|", "watch|", "eps|", "ep|", "epadd", "epdone", "bc|yes", "uunblock", "admin|add", "admin|epadd")


def style_for(data):
    if data.startswith(_DANGER):
        return "danger"
    if data.startswith(_SUCCESS):
        return "success"
    return "primary"


def btn(text, data, style=None):
    return types.InlineKeyboardButton(text, callback_data=data, style=style or style_for(data))


HOME = ("🏠 Bosh menu", "menu|home")


def is_num(text):
    """Faqat oddiy 0-9 raqamlar va bazaga sig'adigan uzunlik ('²' yoki ulkan son emas)."""
    return bool(re.fullmatch(r"[0-9]{1,15}", text or ""))


def title_of(key):
    return f"<b>{SECTIONS.get(key, esc(key))}</b>\n{LINE}"


def local_time(stamp):
    """Bazadagi UTC vaqtni Toshkent vaqtida ko'rsatadi."""
    try:
        return (datetime.fromisoformat(stamp) + timedelta(hours=5)).strftime("%d.%m.%Y %H:%M")
    except (TypeError, ValueError):
        return "-"


def rows_of(items, size=2):
    """Qatorlarga bo'lish: yolg'iz qolgan oxirgi tugma oldingi qatorga qo'shiladi (maks. 3)."""
    rows = [items[i:i + size] for i in range(0, len(items), size)]
    if len(rows) > 1 and len(rows[-1]) == 1 and len(rows[-2]) == 2:
        rows[-2].extend(rows.pop())
    return rows


def grid(items, size=2):
    k = types.InlineKeyboardMarkup(row_width=3)
    for row in rows_of([btn(*item) for item in items], size):
        k.row(*row)
    return k


def safe(chat, text, **kw):
    try:
        return bot.send_message(chat, text, **kw)
    except Exception:
        log.exception("send_message failed (chat=%s)", chat)
        return None


def send_lines(chat, lines, **kw):
    """Telegramning 4096 belgilik chegarasidan oshmasdan yuboradi."""
    part = ""
    for line in lines:
        if part and len(part) + len(line) > 3800:
            safe(chat, part)
            part = ""
        part += line + "\n"
    safe(chat, part, **kw)


def ack(call, text=None, alert=False):
    try:
        bot.answer_callback_query(call.id, text, show_alert=alert)
    except Exception:
        log.warning("callback javobi eskirgan", exc_info=True)


def is_admin(uid):
    return uid == OWNER_ID or D.one("SELECT 1 x FROM admins WHERE user_id=?", (uid,)) is not None


def is_blocked(uid):
    return not is_admin(uid) and bool(D.value("SELECT blocked FROM users WHERE user_id=?", (uid,)))


def changed():
    """Muhim o'zgarish: backup keyingi tekshiruvda darhol yuboriladi."""
    cloud.dirty, cloud.last = True, 0.0


def log_admin(uid, action, detail=""):
    D.run("INSERT INTO admin_logs(admin_id,action,detail,created_at) VALUES(?,?,?,?)", (uid, action, detail[:500], D.now()))
    changed()


def event(uid, kind, cid=None, detail=""):
    D.run("INSERT INTO events(user_id,event,content_id,detail,created_at) VALUES(?,?,?,?,?)",
          (uid, kind, cid, detail[:300], D.now()))


def touch(u):
    with D.db() as c:
        cur = c.execute("UPDATE users SET username=?,first_name=?,last_seen=? WHERE user_id=?",
                        (u.username or "", u.first_name or "", D.now(), u.id))
        if not cur.rowcount:
            c.execute("INSERT INTO users(user_id,username,first_name,joined_at,last_seen) VALUES(?,?,?,?,?)",
                      (u.id, u.username or "", u.first_name or "", D.now(), D.now()))


def reward(chat, uid):
    for a in S.check_achievements(uid):
        safe(chat, f"🏅 <b>Yangi yutuq!</b>\n{a['icon']} {esc(a['title'])} — {esc(a['description'])}")


def use_service(chat, uid, name):
    S.track(uid, name)
    reward(chat, uid)


# ---------------- Klaviaturalar ----------------
def main_kb(uid, cancel=False):
    """Pastki menyu: doim ko'rinib turadi, tugmalar haqiqiy rangli."""
    def key(text, style):
        return types.KeyboardButton(text, style=style)
    k = types.ReplyKeyboardMarkup(resize_keyboard=True, is_persistent=True, row_width=3)
    k.row(key("🏠 Bosh menu", "primary"), key("👤 Profil", "primary"))
    k.row(key("🎬 Kinolar", "success"), key("📺 Seriallar", "success"))
    k.row(key("🎨 Multfilmlar", "success"), key("🦸 Anime", "success"))
    k.row(key("⭐ Sevimlilar", "danger"), key("ℹ️ Yordam", "primary"))
    last = [key("💎 Premium", "success"), key("📩 Bog‘lanish", "primary")]
    if is_admin(uid):
        last.append(key("⚙️ Admin panel", "danger"))
    k.row(*last)
    if cancel:
        k.row(key("❌ Bekor qilish", "danger"))
    return k


def back_kb(uid):
    return main_kb(uid, cancel=True)


def home_inline(uid):
    k = grid([("🧩 Quiz", "menu|quiz", "success"), ("🏆 Reyting", "menu|rating", "primary"),
              ("🎮 O‘yinlar", "section|games", "danger"), ("🔗 QR-kod", "tool|qr", "primary")])
    try:
        row = groups.add_buttons()
        row[0].text, row[1].text = "➕ Guruhga", "➕ Kanalga"  # 3 tasi bir qatorga sig'ishi uchun qisqa
    except Exception:
        log.warning("guruh tugmalari qo'shilmadi", exc_info=True)
        row = []
    if api.SITE_URL.startswith("https://"):
        row.insert(0, types.InlineKeyboardButton("🌐 Saytimiz", web_app=types.WebAppInfo(api.SITE_URL), style="success"))
    if row:
        k.row(*row)
    return k


def quiz_kb():
    return grid([("🌐 Umumiy", "quizcat|Umumiy"), ("💻 IT", "quizcat|IT"),
                 ("🎬 Kino", "quizcat|Kino"), ("🧠 Mantiq", "quizcat|Mantiq"), HOME])


def admin_kb():
    g, r, b = "success", "danger", "primary"
    return grid([
        ("➕ Kontent qo‘shish", "admin|add", g), ("🎞 Qism qo‘shish", "admin|epadd", g),
        ("🗂 Qo‘shilganlar", "admin|added", g), ("📝 Tahrirlash", "admin|edit", g),
        ("✏️ Kodni o‘zgartirish", "admin|editcode", g), ("🔎 Kod/nom qidirish", "admin|find", g),
        ("🗑 O‘chirish", "admin|delete", r), ("📊 Statistika", "admin|stats", b),
        ("👥 Foydalanuvchilar", "admin|users", b), ("📣 Xabar yuborish", "admin|broadcast", b),
        ("🏆 Reytinglar", "admin|rating", b), ("🩺 Baza holati", "admin|dbcheck", b),
        ("💾 Backup", "admin|backup", b), ("👥 Guruh va kanallar", "g|list", b),
        ("💎 Premium boshqaruvi", "admin|premium", b), ("📩 Murojaatlar", "admin|contacts", b),
        ("➕ Quiz savoli", "admin|addquestion", b), ("❓ Quiz savollari", "admin|questions", b),
        ("👮 Adminlar", "admin|admins", b), ("📜 Admin harakatlari", "admin|logs", b),
        (*HOME, b),
    ])


def content_kb(item, again=False):
    cid = item["id"]
    buttons = []
    if S.episode_count(cid):
        buttons.append(("📋 Qismlar", f"eps|{cid}"))
    if item.get("url"):
        buttons.append(("▶️ Tomosha qilish", f"watch|{cid}"))
    buttons += [("📊 Batafsil", f"detail|{cid}"), ("⭐ Sevimlilarga", f"fav|{cid}"),
                ("💔 Sevimlidan olish", f"unfav|{cid}")]
    if again:
        buttons.append(("🎲 Yana bittasi", "rand|all"))
    buttons.append(HOME)
    return grid(buttons)


# ---------------- Asosiy sahifalar ----------------
def home(chat, uid):
    name = D.value("SELECT first_name FROM users WHERE user_id=?", (uid,)) or "do‘stim"
    safe(chat, f"✨ <b>FOYDALI BOT</b> ✨\n{LINE}\nAssalomu alaykum, <b>{esc(name)}</b>! 👋\n"
               "<blockquote>🎬 Kino, serial, multfilm va anime\n🧩 Quiz va o‘yinlar\n🔗 QR-kod</blockquote>\n"
               "🔢 Kino <b>kodi</b> yoki <b>nomini</b> shu yerga yozing.", reply_markup=main_kb(uid))
    safe(chat, "👇 <b>Qo‘shimcha bo‘limlar</b>", reply_markup=home_inline(uid))


def help_text():
    return (f"ℹ️ <b>Yordam</b>\n{LINE}\n🔢 Kino topish: <b>kodini</b> yoki <b>nomini</b> yozing.\n"
            "🎬 Bo‘lim tugmasi: Yangi, Top va Tasodifiy ham shu yerda.\n"
            "🏠 Bosh menu: salomlashuvga qaytaradi.\n\n/start — bosh menu\n/id — Telegram ID\n"
            "/ping — holat\n/cancel — bekor qilish")


def premium_info(chat, uid):
    r = D.one("SELECT until_at FROM premium WHERE user_id=?", (uid,))
    status = "🟢 Faol — " + r["until_at"][:10] if r and r["until_at"] > D.now() else "⚪ Faol emas"
    safe(chat, "💎 <b>PREMIUM</b>\n\nPremium imkoniyatlar va obuna bo‘yicha admin bilan bog‘laning.\nHolat: " + status,
         reply_markup=grid([("📩 Bog‘lanish", "menu|contact"), HOME]))


def profile(chat, uid):
    p = S.profile(uid)
    awards = "\n".join(f"{a['icon']} {esc(a['title'])}" for a in p["achievements"]) or "Hali yo‘q"
    safe(chat, "👤 <b>Profil</b>\n"
         f"Ism: {esc(p['name'])}\n🆔 <code>{uid}</code>\n📅 A’zo: {p['joined']}\n"
         f"💎 Premium: {p['premium'] or 'Faol emas'}\n\n"
         f"📊 <b>Statistika</b>\n🛠 Ishlatilgan xizmatlar: {p['services']}\n🔎 Qidiruvlar: {p['searches']}\n"
         f"🧩 Quizlar: {p['quizzes']} (eng yaxshi: {p['best']}/10)\n⭐ Sevimlilar: {p['favorites']}\n"
         f"🪙 Ball: {p['points']}\n🎖 Daraja: {S.level(p['points'])}\n\n🏅 <b>Yutuqlar</b>\n{awards}",
         reply_markup=grid([("⭐ Sevimlilar", "menu|favorites"), ("🕘 Tarix", "menu|history"),
                            ("🏆 Reyting", "menu|rating"), ("🏠 Bosh menu", "menu|home")]))


def rating(chat):
    def table(rows, unit):
        return [f"{i}. {esc(r['first_name'] or 'Foydalanuvchi')} — {r['total']} {unit}"
                for i, r in enumerate(rows, 1)] or ["Hozircha natija yo‘q."]
    send_lines(chat, ["🏆 <b>TOP-10 (ball)</b>", *table(S.top_points(), "ball"), "",
                      "🔥 <b>Eng faol foydalanuvchilar</b>", *table(S.top_active(), "marta")],
               reply_markup=grid([("🧩 Quiz", "menu|quiz"), HOME]))


def show_history(chat, uid):
    used, searches = S.history(uid)
    lines = ["🕘 <b>Oxirgi ishlatilgan xizmatlar</b>"]
    lines += [f"• {SERVICE_NAMES.get(r['service'], esc(r['service']))} — {(r['created_at'] or '')[:10]}" for r in used] or ["Bo‘sh"]
    lines += ["", "🔎 <b>Qidiruv tarixi</b>"]
    lines += [f"• {esc(r['query'] or '')}" for r in searches] or ["Bo‘sh"]
    send_lines(chat, lines, reply_markup=grid([("🧹 Tarixni tozalash", "hist|clear"), ("🏠 Bosh menu", "menu|home")]))


def favorites_page(chat, uid, page=0):
    rows = S.favorites(uid)
    if not rows:
        return safe(chat, "⭐ Sevimlilar bo‘sh.", reply_markup=grid([("🆕 Yangi", "new|all"), HOME]))
    pages = (len(rows) - 1) // 8 + 1
    page = max(0, min(page, pages - 1))
    k = types.InlineKeyboardMarkup()
    for r in rows[page * 8:page * 8 + 8]:
        icon = SECTIONS.get(r["section"], "📄").split()[0]
        k.row(btn(f"{icon} {r['title'][:28]}", f"open|{r['id']}"), btn("❌ O‘chirish", f"unfav|{r['id']}"))
    nav = []
    if page > 0:
        nav.append(btn("⬅️ Oldingi", f"favpage|{page - 1}"))
    if page < pages - 1:
        nav.append(btn("Keyingi ➡️", f"favpage|{page + 1}"))
    nav.append(btn("🏠 Bosh menu", "menu|home"))
    k.row(*nav)
    safe(chat, f"⭐ <b>Sevimlilar</b> ({len(rows)}) — {page + 1}/{pages}", reply_markup=k)


# ---------------- Kontent ----------------
def content_by(column, val):
    assert column in ("id", "code")
    return D.one(f"SELECT * FROM content WHERE {column}=?", (val,))


def next_code():
    used = {r["code"] for r in D.all_rows("SELECT code FROM content WHERE code IS NOT NULL")}
    n = 1
    while n in used:
        n += 1
    return n


def send_media(chat, item, caption, kb):
    fid, mt = item.get("file_id") or "", item.get("media_type") or ""
    if not fid:
        return bot.send_message(chat, caption, reply_markup=kb)
    sender = {"photo": bot.send_photo, "video": bot.send_video}.get(mt, bot.send_document)
    if len(caption) > 1024:  # media izohi chegarasi
        sender(chat, fid)
        return bot.send_message(chat, caption, reply_markup=kb)
    return sender(chat, fid, caption=caption, reply_markup=kb)


def send_content(chat, item, uid, again=False):
    event(uid, "content_open", item["id"])
    icon = SECTIONS.get(item["section"], "📄").split()[0]
    info = [f"🔢 Kod: <code>{item.get('code') or item['id']}</code>",
            f"📂 {SECTIONS.get(item['section'], esc(item['section']))}"]
    count = S.episode_count(item["id"])
    if count:
        info.append(f"🎞 Qismlar: {count}")
    caption = f"{icon} <b>{esc(item.get('title') or 'Nomsiz')}</b>\n<blockquote>" + "\n".join(info) + "</blockquote>"
    if item.get("description"):
        caption += "\n" + esc(item["description"])
    try:
        send_media(chat, item, caption, content_kb(item, again))
    except Exception:
        log.exception("content send failed id=%s", item["id"])
        safe(chat, "Kontentni yuborishda xatolik.")


def show_list(chat, heading, rows, note=""):
    """Videolarni sochib yubormaydi: ro'yxat va kod tugmalari."""
    lines = [heading, LINE]
    for r in rows:
        icon = SECTIONS.get(r["section"], "📄").split()[0]
        views = f" · 👁 {r['views']}" if "views" in r else ""
        lines.append(f"{icon} <code>{r['code']}</code> — {esc(r['title'][:80])}{views}")
    lines.append("\n👇 Kerakli kodni bosing:")
    buttons = [(f"▶️ {r['code']}", f"open|{r['id']}") for r in rows] + [HOME]
    send_lines(chat, ([note] if note else []) + lines, reply_markup=grid(buttons, 3))


def ask_section(chat, uid, key):
    """Bo'lim tugmasi: nomi va kodlari bilan ro'yxat; kod yoki nom yozsa ham bo'ladi."""
    event(uid, "section_open", detail=key)
    use_service(chat, uid, key)
    catalog_page(chat, uid, key)


def catalog_page(chat, uid, key, page=0):
    if key not in S.CATALOG:
        return
    states[uid] = {"step": "search", "section": key}
    total = D.value("SELECT COUNT(*) FROM content WHERE section=?", (key,))
    pages = max(1, (total + 14) // 15)
    page = max(0, min(page, pages - 1))
    rows = D.all_rows("""SELECT x.*,(SELECT COUNT(*) FROM episodes e WHERE e.content_id=x.id) parts
        FROM content x WHERE section=? ORDER BY code LIMIT 15 OFFSET ?""", (key, page * 15))
    lines = [title_of(key), f"Jami: <b>{total}</b> · sahifa {page + 1}/{pages}", ""]
    for r in rows:
        parts = f" · {r['parts']} qism" if r["parts"] else ""
        lines.append(f"<code>{r['code']}</code> ┃ {esc(r['title'][:60])}{parts}")
    lines.append("\n✍️ <b>Kod</b> yoki <b>nom</b> yozing, yoki kodni bosing:" if rows else "Hozircha hech narsa qo‘shilmagan.")
    k = types.InlineKeyboardMarkup()
    for row in rows_of([btn(f"▶️ {r['code']}", f"open|{r['id']}", "success") for r in rows], 3):
        k.row(*row)
    nav = []
    if page > 0:
        nav.append(btn("⬅️ Oldingi", f"list|{key}|{page - 1}"))
    if page < pages - 1:
        nav.append(btn("Keyingi ➡️", f"list|{key}|{page + 1}"))
    if nav:
        k.row(*nav)
    k.row(btn("🆕 Yangi", f"new|{key}"), btn("🔥 Top", f"top|{key}"), btn("🎲 Tasodifiy", f"rand|{key}"))
    k.row(btn(*HOME))
    send_lines(chat, lines, reply_markup=k)


def ask_search(chat, uid):
    ask(chat, uid, "search", "🔎 <b>Qidiruv</b>\nKino, serial, multfilm yoki anime <b>kodi</b> yoki <b>nomini</b> yozing:")


def discover(chat, uid, kind, key):
    name = SECTIONS.get(key, "🎬 Barcha bo‘limlar")
    states.pop(uid, None)
    if kind == "rand":
        item = S.random_item(key)
        if item:
            return send_content(chat, item, uid, again=key == "all")
    else:
        rows = S.newest(key) if kind == "new" else S.most_viewed(key)
        if rows:
            heading = "🆕 <b>Yangi qo‘shilganlar</b>" if kind == "new" else "🔥 <b>Top ko‘rilganlar</b>"
            return show_list(chat, f"{heading} · {name}", rows)
    safe(chat, "Hozircha material yo‘q.", reply_markup=grid([HOME]))


def show_section(chat, uid, key):
    if key not in SECTIONS:
        return safe(chat, "Bo‘lim topilmadi.", reply_markup=main_kb(uid))
    if key in S.CATALOG:
        return ask_section(chat, uid, key)
    rows = D.all_rows("SELECT * FROM content WHERE section=? ORDER BY id DESC LIMIT 30", (key,))
    event(uid, "section_open", detail=key)
    use_service(chat, uid, key)
    if not rows:
        return safe(chat, f"{title_of(key)}\nHozircha material yo‘q.", reply_markup=grid([HOME]))
    if len(rows) == 1:
        return send_content(chat, rows[0], uid)
    show_list(chat, f"<b>{SECTIONS[key]}</b>", rows)


def search_content(chat, uid, q, section=None):
    q = q.strip()
    if not q:
        return safe(chat, "Qidiruv matni bo‘sh bo‘lmasin.", reply_markup=main_kb(uid))
    event(uid, "search", detail=q)
    S.add_search(uid, q)
    use_service(chat, uid, "search")
    rows, note = [], ""
    if is_num(q) and len(q) < 12:
        # Kodlar barcha bo'limlar uchun yagona.
        rows = D.all_rows("SELECT * FROM content WHERE code=?", (int(q),))
        if rows and section and rows[0]["section"] != section:
            note = f"ℹ️ Bu kod {SECTIONS.get(rows[0]['section'], 'boshqa')} bo‘limida ekan."
    if not rows:
        rows = S.find_by_name(q, section)
        if not rows and section:
            rows = S.find_by_name(q)
            note = "ℹ️ Bu bo‘limda yo‘q, boshqa bo‘limlardan topildi." if rows else ""
    if not rows:
        states[uid] = {"step": "search", "section": section}
        return safe(chat, "🔍 Hech narsa topilmadi. Boshqa kod yoki nom yozing.",
                    reply_markup=grid([("🆕 Yangi", f"new|{section or 'all'}"), HOME]))
    if len(rows) == 1:
        if note:
            safe(chat, note)
        return send_content(chat, rows[0], uid)
    show_list(chat, f"🔎 <b>Topildi: {len(rows)} ta</b>", rows, note)


# ---------------- Quiz ----------------
def quiz_start(chat, uid, cat):
    rows = S.quiz_pick(uid, cat)
    if len(rows) < 10:
        return safe(chat, f"Bu kategoriyada 10 ta savol yo‘q. Hozir: {len(rows)} ta.")
    quiz_sessions[uid] = {"items": rows, "i": 0, "score": 0, "cat": cat, "points": 0}
    use_service(chat, uid, "quiz")
    quiz_send(chat, uid)


def quiz_send(chat, uid):
    s = quiz_sessions.get(uid)
    if not s:
        return
    i = s["i"]
    if i >= 10:
        D.run("INSERT INTO quiz_results(user_id,category,score,total,created_at) VALUES(?,?,?,?,?)",
              (uid, s["cat"], s["score"], 10, D.now()))
        quiz_sessions.pop(uid, None)
        event(uid, "quiz_complete", detail=f"{s['score']}/10")
        total = S.total_points(uid)
        safe(chat, f"🏁 <b>Test yakunlandi!</b>\nNatija: <b>{s['score']}/10</b>\n"
                   f"🪙 Yangi ball: +{s['points']} (jami {total})\n🎖 {S.level(total)}",
             reply_markup=grid([("🔁 Qayta ishlash", f"quiz_restart|{s['cat']}"), ("🏆 TOP-10", "quiz_top"), HOME]))
        return reward(chat, uid)
    q = s["items"][i]
    S.mark_seen(uid, q["id"])
    k = types.InlineKeyboardMarkup()
    for x in "abcd":
        k.row(btn(f"{x.upper()}) {q[x]}"[:60], f"answer|{i}|{x}"))
    safe(chat, f"🧩 <b>{i + 1}/10-savol</b>\n\n{esc(q['question'])}", reply_markup=k)


def quiz_answer(call, chat, uid, index, letter):
    s = quiz_sessions.get(uid)
    if not s or s["i"] != index:
        return ack(call, "Savol muddati tugagan.")
    q = s["items"][index]
    correct = str(q["correct"]).strip().lower()
    ok = letter == correct
    if ok:
        s["score"] += 1
        if S.add_points(uid, S.POINTS_PER_QUESTION, f"q:{q['id']}", "Quiz javobi"):
            s["points"] += S.POINTS_PER_QUESTION
    s["i"] += 1
    ack(call, "✅ To‘g‘ri!" if ok else f"❌ Noto‘g‘ri. To‘g‘risi: {q[correct]}"[:190])
    try:
        bot.edit_message_reply_markup(chat, call.message.message_id, reply_markup=None)
    except Exception:
        log.info("quiz tugmalari olib tashlanmadi", exc_info=True)
    if q.get("explanation"):
        safe(chat, "💡 " + esc(q["explanation"]))
    quiz_send(chat, uid)


# ---------------- Vositalar ----------------
_BIN = {ast.Add: lambda a, b: a + b, ast.Sub: lambda a, b: a - b, ast.Mult: lambda a, b: a * b,
        ast.Div: lambda a, b: a / b, ast.FloorDiv: lambda a, b: a // b, ast.Mod: lambda a, b: a % b,
        ast.Pow: lambda a, b: a ** b}


def calc_node(n):
    if isinstance(n, ast.Expression):
        return calc_node(n.body)
    if isinstance(n, ast.Constant) and type(n.value) in (int, float):
        return n.value
    if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.UAdd, ast.USub)):
        v = calc_node(n.operand)
        return v if isinstance(n.op, ast.UAdd) else -v
    if isinstance(n, ast.BinOp) and type(n.op) in _BIN:
        a, b = calc_node(n.left), calc_node(n.right)
        if isinstance(n.op, ast.Pow) and abs(b) > 8:
            raise ValueError("Daraja juda katta.")
        v = _BIN[type(n.op)](a, b)
        if not isinstance(v, (int, float)) or abs(v) > 10 ** 15:
            raise ValueError("Natija juda katta.")
        return v
    raise ValueError("Faqat oddiy matematik amallar mumkin.")


def calculate(s):
    s = s.replace("×", "*").replace("÷", "/").replace(",", ".").strip()
    if len(s) > 100 or not re.fullmatch(r"[0-9+\-*/().% ]+", s):
        raise ValueError("Ifodada ruxsat etilmagan belgi bor.")
    try:
        return calc_node(ast.parse(s, mode="eval"))
    except SyntaxError:
        raise ValueError("Ifoda noto‘g‘ri yozilgan.") from None
    except ZeroDivisionError:
        raise ValueError("Nolga bo‘lib bo‘lmaydi.") from None


def translate(text):
    match = re.match(r"^\s*([a-z]{2,3})-([a-z]{2,3}):\s*(.+)$", text, re.I | re.S)
    if not match:
        raise ValueError("Format: uz-en: Salom")
    params = urllib.parse.urlencode({"q": match.group(3)[:450], "langpair": f"{match.group(1)}|{match.group(2)}".lower()})
    req = urllib.request.Request("https://api.mymemory.translated.net/get?" + params,
                                 headers={"User-Agent": "FoydaliBot/4.0"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=10) as res:
                data = json.loads(res.read().decode())
            break
        except (OSError, ValueError):
            log.warning("tarjima xizmati javob bermadi", exc_info=True)
            if attempt == 2:
                raise ValueError("Tarjima xizmati hozir javob bermayapti.") from None
            time.sleep(attempt + 1)
    if str(data.get("responseStatus", 200)) != "200":
        raise ValueError("Tarjima qilib bo‘lmadi. Til kodlarini tekshiring.")
    return html.unescape((data.get("responseData") or {}).get("translatedText") or "Tarjima topilmadi.")


def process_utility(m, s):
    uid, chat, t, step = m.from_user.id, m.chat.id, (m.text or "").strip(), s["step"]
    try:
        if step == "calculator":
            safe(chat, f"🧮 Natija: <code>{esc(calculate(t))}</code>", reply_markup=main_kb(uid))
        elif step == "decorate":
            part = t[:1500]
            safe(chat, f"✨ <b>Oddiy:</b>\n{esc(part)}\n\n<b>Monospace:</b>\n{esc(part.translate(MONO_MAP))}",
                 reply_markup=main_kb(uid))
        elif step == "qr":
            bio = BytesIO()
            try:
                qrcode.make(t[:1500]).save(bio, "PNG")
            except ValueError:
                raise ValueError("Matn QR uchun juda uzun.") from None
            bio.seek(0)
            bot.send_photo(chat, types.InputFile(bio, "qr.png"), caption="✅ QR-kod tayyor.", reply_markup=main_kb(uid))
        else:
            safe(chat, "🌍 " + esc(translate(t)), reply_markup=main_kb(uid))
    except ValueError as e:
        # Holat saqlanadi: foydalanuvchi qayta yuborishi mumkin.
        return safe(chat, f"❌ {esc(e)}\nQayta yuboring yoki /cancel.", reply_markup=back_kb(uid))
    states.pop(uid, None)
    use_service(chat, uid, step)


# ---------------- Admin ----------------
def admin_summary():
    counts = {r["section"]: r["n"] for r in D.all_rows("SELECT section,COUNT(*) n FROM content GROUP BY section")}
    return (f"🎬 Kinolar: {counts.get('movies', 0)}   📺 Seriallar: {counts.get('series', 0)}\n"
            f"🎨 Multfilmlar: {counts.get('cartoons', 0)}   🦸 Anime: {counts.get('anime', 0)}\n"
            f"👥 Foydalanuvchilar: {D.value('SELECT COUNT(*) FROM users')}")


def admin_home(chat, uid):
    if not is_admin(uid):
        return safe(chat, "⛔ Ruxsat yo‘q.")
    safe(chat, "⚙️ <b>FOYDALI_BOT 7.0 — ADMIN PANEL</b>\n━━━━━━━━━━━━━━\n" + admin_summary() +
         "\n\nKerakli bo‘limni tanlang:", reply_markup=admin_kb())


def admin_stats(chat):
    today = D.now()[:10] + "%"
    count = D.value
    lines = [
        "📊 <b>FOYDALI_BOT — GLOBAL STATISTIKA</b>", "",
        f"👥 Foydalanuvchilar: <b>{count('SELECT COUNT(*) FROM users')}</b>",
        f"🟢 Bugun faol: <b>{count('SELECT COUNT(*) FROM users WHERE last_seen LIKE ?', (today,))}</b>",
        f"📚 Barcha kontent: <b>{count('SELECT COUNT(*) FROM content')}</b>",
    ]
    for r in D.all_rows("SELECT section,COUNT(*) n FROM content GROUP BY section"):
        lines.append(f"{SECTIONS.get(r['section'], esc(r['section']))}: <b>{r['n']}</b>")
    for label, sql, args in [
        ("🔎 Qidiruvlar", "SELECT COUNT(*) FROM events WHERE event='search'", ()),
        ("📖 Kontent ochilishlari", "SELECT COUNT(*) FROM events WHERE event='content_open'", ()),
        ("▶️ Tomosha bosilishi", "SELECT COUNT(*) FROM events WHERE event='watch_click'", ()),
        ("🧩 Quiz savollari", "SELECT COUNT(*) FROM questions", ()),
        ("📝 Quiz urinishlari", "SELECT COUNT(*) FROM quiz_results", ()),
        ("💎 Faol Premium", "SELECT COUNT(*) FROM premium WHERE until_at>?", (D.now(),)),
        ("👮 Adminlar", "SELECT COUNT(*) FROM admins", ()),
    ]:
        lines.append(f"{label}: <b>{count(sql, args)}</b>")
    send_lines(chat, lines)


def added_page(chat, key, page=0):
    """Admin: nima, qachon va kim qo'shgani."""
    where, args = ("x.section=?", (key,)) if key in SECTIONS else ("1=1", ())
    total = D.value(f"SELECT COUNT(*) FROM content x WHERE {where}", args)
    pages = max(1, (total + 7) // 8)
    page = max(0, min(page, pages - 1))
    rows = D.all_rows(f"""SELECT x.*,u.username,u.first_name,
        (SELECT COUNT(*) FROM episodes e WHERE e.content_id=x.id) parts FROM content x
        LEFT JOIN users u ON u.user_id=x.created_by WHERE {where} ORDER BY x.id DESC LIMIT 8 OFFSET ?""",
                      (*args, page * 8))
    lines = [f"🗂 <b>Qo‘shilganlar</b> · {SECTIONS.get(key, 'Hammasi')}", f"Jami: {total} · sahifa {page + 1}/{pages}", LINE]
    for x in rows:
        icon = SECTIONS.get(x["section"], "📄").split()[0]
        if x["created_by"]:
            who = esc(x["first_name"] or "Admin") + (f" (@{esc(x['username'])})" if x["username"] else "")
            who += f" · <code>{x['created_by']}</code>"
        else:
            who = "noma’lum (eski yozuv)"
        parts = f"\n🎞 Qismlar: {x['parts']}" if x["parts"] else ""
        lines.append(f"{icon} <b>{esc(x['title'][:80])}</b> — kod <code>{x['code']}</code>\n"
                     f"🕒 {local_time(x['created_at'])}\n👤 {who}{parts}\n")
    if not rows:
        lines.append("Hali hech narsa yo‘q.")
    k = types.InlineKeyboardMarkup()
    nav = []
    if page > 0:
        nav.append(btn("⬅️ Oldingi", f"added|{key}|{page - 1}"))
    if page < pages - 1:
        nav.append(btn("Keyingi ➡️", f"added|{key}|{page + 1}"))
    if nav:
        k.row(*nav)
    filters = [("🌐 Hammasi", "all"), ("🎬 Kinolar", "movies"), ("📺 Seriallar", "series"),
               ("🎨 Multfilmlar", "cartoons"), ("🦸 Anime", "anime")]
    for row in rows_of([btn(a, f"added|{b}|0") for a, b in filters]):
        k.row(*row)
    k.row(btn("⚙️ Admin panel", "admin|home"), btn(*HOME))
    send_lines(chat, lines, reply_markup=k)


# ---------------- Qismlar ----------------
def show_episodes(chat, uid, cid, season=None, page=0):
    item = content_by("id", cid)
    if not item:
        return safe(chat, "Bu kontent o‘chirilgan.", reply_markup=grid([HOME]))
    found = S.seasons(cid)
    head = f"📺 <b>{esc(item['title'])}</b>\n{LINE}"
    manage = [("➕ Qism qo‘shish", f"epadd|{cid}")] if is_admin(uid) else []
    if not found:
        return safe(chat, head + "\nHozircha qismlar yo‘q.", reply_markup=grid(manage + [HOME]))
    if season is None and len(found) > 1:
        buttons = [(f"📁 {n}-fasl", f"eps|{cid}|{n}") for n in found]
        return safe(chat, head + "\nFaslni tanlang:", reply_markup=grid(buttons + manage + [HOME], 3))
    season = season if season in found else found[0]
    rows = S.episodes(cid, season)
    pages = (len(rows) + 23) // 24
    page = max(0, min(page, pages - 1))
    k = types.InlineKeyboardMarkup()
    for row in rows_of([btn(f"{r['episode']}-qism", f"ep|{r['id']}") for r in rows[page * 24:page * 24 + 24]], 3):
        k.row(*row)
    nav = []
    if page > 0:
        nav.append(btn("⬅️ Oldingi", f"eps|{cid}|{season}|{page - 1}"))
    if page < pages - 1:
        nav.append(btn("Keyingi ➡️", f"eps|{cid}|{season}|{page + 1}"))
    if nav:
        k.row(*nav)
    bottom = manage + ([("📁 Fasllar", f"eps|{cid}")] if len(found) > 1 else []) + [HOME]
    for row in rows_of([btn(*b) for b in bottom]):
        k.row(*row)
    safe(chat, f"{head}\n<b>{season}-fasl</b> · {len(rows)} ta qism. Tanlang:", reply_markup=k)


def send_episode(chat, uid, eid):
    ep = S.episode(eid)
    item = ep and content_by("id", ep["content_id"])
    if not item:
        return safe(chat, "Bu qism o‘chirilgan.", reply_markup=grid([HOME]))
    before, after = S.neighbours(ep)
    buttons = []
    if before:
        buttons.append(("⬅️ Oldingi", f"ep|{before['id']}"))
    if after:
        buttons.append(("Keyingi ➡️", f"ep|{after['id']}"))
    buttons.append(("📋 Qismlar", f"eps|{item['id']}|{ep['season']}"))
    if is_admin(uid):
        buttons.append(("🗑 Qismni o‘chirish", f"epdel|{eid}"))
    buttons.append(HOME)
    caption = f"📺 <b>{esc(item['title'])}</b>\n<blockquote>{ep['season']}-fasl · {ep['episode']}-qism</blockquote>"
    if ep["url"]:
        caption += f'\n▶️ <a href="{html.escape(ep["url"], quote=True)}">Tomosha qilish</a>'
    event(uid, "episode_open", item["id"], f"{ep['season']}x{ep['episode']}")
    try:
        send_media(chat, ep, caption, grid(buttons))
    except Exception:
        log.exception("episode send failed id=%s", eid)
        safe(chat, "Qismni yuborishda xatolik.")


def ask_season(chat, uid, item):
    known = ", ".join(str(n) for n in S.seasons(item["id"])) or "hali yo‘q"
    ask(chat, uid, "ep_season", f"📺 <b>{esc(item['title'])}</b>\nMavjud fasllar: {known}\n"
                                "Qaysi faslga qo‘shamiz? Raqam yuboring:", cid=item["id"])


def db_check(chat):
    result = D.value("PRAGMA integrity_check")
    names = D.all_rows("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")
    lines = ["🩺 <b>Baza holati</b>", f"Yaxlitlik: {'✅ ok' if result == 'ok' else '❌ ' + esc(result)}",
             f"Hajmi: {os.path.getsize(D.DB_PATH) // 1024} KB",
             f"Avto-backup: {'yoqilgan' if cloud.enabled and cloud.safe_to_upload else '⚠️ to‘xtagan'}", ""]
    lines += [f"• {n['name']}: {D.value('SELECT COUNT(*) FROM ' + n['name'])}" for n in names]
    send_lines(chat, lines)


def channel_connect(chat, uid, identifier):
    try:
        ch = bot.get_chat(identifier)
        member = bot.get_chat_member(ch.id, bot.get_me().id)
        if member.status not in ("administrator", "creator"):
            return safe(chat, "❌ Bot kanal administratori emas. Avval kanalga admin qilib qo‘shing.")
        if member.status != "creator" and getattr(member, "can_post_messages", True) is False:
            return safe(chat, "❌ Botda kanalga post yuborish ruxsati yo‘q.")
        with D.db() as c:
            old = c.execute("SELECT auto_post FROM channels WHERE chat_id=?", (str(ch.id),)).fetchone()
            c.execute("INSERT OR REPLACE INTO channels(chat_id,title,username,added_by,added_at,auto_post) VALUES(?,?,?,?,?,?)",
                      (str(ch.id), ch.title or "", ch.username or "", uid, D.now(), old["auto_post"] if old else 0))
        groups.upsert(ch, uid)
        log_admin(uid, "channel_connected", str(ch.id))
        safe(chat, f"✅ Kanal ulandi!\n<b>{esc(ch.title or '')}</b>\nID: <code>{ch.id}</code>\nUsername: @{esc(ch.username or '-')}")
    except Exception:
        log.exception("channel connect")
        safe(chat, "Kanalni ulab bo‘lmadi. Bot admin ekanini, kanal ID/username to‘g‘riligini va ruxsatlarini tekshiring.")


def publish_channel(item):
    channels = D.all_rows("SELECT * FROM channels WHERE auto_post=1")
    for ch in channels:
        try:
            text = (f"🎬 <b>YANGI KONTENT</b>\n\n<b>{esc(item['title'])}</b>\n🔢 Kod: <code>{item['code']}</code>"
                    f"\n\n{esc(item.get('description') or '')}")
            k = types.InlineKeyboardMarkup()
            url = item.get("url") or ""
            if url.startswith(("https://", "http://")):
                k.add(types.InlineKeyboardButton("▶️ Tomosha qilish", url=url))
            else:
                k.add(types.InlineKeyboardButton("🔎 Botda qidirish",
                                                 url=f"https://t.me/{bot.get_me().username}?start=code_{item['code']}"))
            send_media(ch["chat_id"], item, text, k)
            event(0, "channel_post", item["id"], str(ch["chat_id"]))
        except Exception:
            log.exception("channel auto post failed")


def channel_menu(chat):
    k = types.InlineKeyboardMarkup()
    k.row(btn("➕ Kanal ulash", "admin|channel_add"), btn("⚙️ Admin panel", "admin|home"))
    for r in D.all_rows("SELECT * FROM channels"):
        status = "🟢" if r["auto_post"] else "⚪"
        k.row(btn(f"{status} {(r['title'] or '')[:22]}", f"channel|toggle|{r['chat_id']}"),
              btn("❌ Uzish", f"channel|remove|{r['chat_id']}"))
    safe(chat, "📢 <b>Kanal boshqaruvi</b>\nBotni kanalga admin qiling, keyin @username yoki -100... ID yuboring.\n"
               "Kanal nomini bosib avtopostni yoqing (🟢) yoki o‘chiring (⚪).", reply_markup=k)


def add_content_prompt(chat, uid):
    states[uid] = {"step": "c_section"}
    safe(chat, "➕ <b>Yangi kontent</b>\nTurini tanlang:",
         reply_markup=grid([(label, f"csec|{key}") for key, label in SECTIONS.items()] + [HOME]))


def poster_from(m):
    """Video/hujjat muqovasi yoki rasmning o'zi (saytda poster bo'ladi)."""
    if m.content_type == "photo":
        return m.photo[-1].file_id
    source = m.video if m.content_type == "video" else m.document if m.content_type == "document" else None
    thumb = getattr(source, "thumbnail", None) if source else None
    return thumb.file_id if thumb else ""


def media_of(m):
    if m.content_type == "photo":
        return m.photo[-1].file_id, "photo"
    if m.content_type == "video":
        return m.video.file_id, "video"
    if m.content_type == "document":
        return m.document.file_id, "document"
    return None


def user_card(chat, target):
    u = D.one("SELECT * FROM users WHERE user_id=?", (target,))
    if not u:
        return safe(chat, "Foydalanuvchi topilmadi.")
    p = S.profile(target)
    block = ("✅ Blokdan chiqarish", f"uunblock|{target}") if u.get("blocked") else ("🚫 Bloklash", f"ublock|{target}")
    safe(chat, f"👤 {esc(p['name'])} @{esc(u.get('username') or '-')}\n🆔 <code>{target}</code>\n📅 {p['joined']}\n"
               f"🕒 Oxirgi faollik: {(u.get('last_seen') or '-')[:16]}\n🪙 Ball: {p['points']} | 🧩 Quiz: {p['quizzes']}\n"
               f"Holat: {'🚫 bloklangan' if u.get('blocked') else '✅ faol'}",
         reply_markup=grid([block, ("💎 Premium berish", f"uprem|{target}")]))


def broadcast(chat, from_chat, message_id):
    users = D.all_rows("SELECT user_id FROM users WHERE COALESCE(blocked,0)=0")
    sent = failed = 0
    for u in users:
        try:
            bot.copy_message(u["user_id"], from_chat, message_id)
            sent += 1
        except Exception:
            failed += 1
            log.info("broadcast yetmadi: %s", u["user_id"], exc_info=True)
        time.sleep(0.05)
    safe(chat, f"📣 Yuborildi: {sent}\nYetib bormadi: {failed}")


def admin_state(m, s):
    uid, chat, t, step = m.from_user.id, m.chat.id, (m.text or "").strip(), s["step"]
    if not is_admin(uid):
        states.pop(uid, None)
        return safe(chat, "Admin huquqi kerak.")
    if step == "c_section":
        safe(chat, "Yuqoridagi tugmalardan bo‘lim tanlang.")
    elif step == "c_title":
        if not t:
            return safe(chat, "Nom bo‘sh bo‘lmasin.")
        s.update(step="c_desc", title=t[:180])
        safe(chat, "Tavsif yuboring yoki - yozing:")
    elif step == "c_desc":
        suggested = next_code()
        s.update(step="c_code", description="" if t == "-" else t[:1000], suggested=suggested)
        safe(chat, f"🔢 Taklif qilinayotgan kod: <b>{suggested}</b>\nHA deb yuboring yoki boshqa BO‘SH raqam kiriting:")
    elif step == "c_code":
        if t.lower() in ("ha", "ok", "qabul", "yes"):
            code = s["suggested"]
        elif is_num(t) and 0 < int(t) < 10 ** 12:
            code = int(t)
        else:
            return safe(chat, "Musbat raqam kiriting yoki HA deb yuboring.")
        if content_by("code", code):
            return safe(chat, "❌ Bu kod band. Boshqa bo‘sh raqam kiriting.")
        s.update(step="c_url", code=code)
        safe(chat, "Tomosha qilish havolasini yuboring yoki /skip yozing:")
    elif step == "c_url":
        if t != "/skip" and not t.startswith(("https://", "http://")):
            return safe(chat, "Havola http:// yoki https:// bilan boshlansin yoki /skip.")
        s.update(step="c_media", url="" if t == "/skip" else t)
        safe(chat, "Rasm/video/hujjat yuboring yoki /done yozing:")
    elif step == "c_media":
        media = ("", "") if t == "/done" else media_of(m)
        if media is None:
            return safe(chat, "Media yuboring yoki /done yozing.")
        with D.db() as c:
            if c.execute("SELECT 1 FROM content WHERE code=?", (s["code"],)).fetchone():
                states.pop(uid, None)
                return safe(chat, "Kod band bo‘lib qoldi. Qaytadan kontent qo‘shing.", reply_markup=main_kb(uid))
            cid = c.execute("""INSERT INTO content(section,title,description,url,file_id,created_at,media_type,code,created_by)
                VALUES(?,?,?,?,?,?,?,?,?)""", (s["section"], s["title"], s["description"], s.get("url", ""),
                                               media[0], D.now(), media[1], s["code"], uid)).lastrowid
            c.execute("UPDATE content SET poster_id=? WHERE id=?", (poster_from(m), cid))
        row = content_by("id", cid)
        states.pop(uid, None)
        log_admin(uid, "content_added", f"{row['code']} {row['title']}")
        safe(chat, f"✅ Saqlandi!\n{esc(row['title'])}\n🔢 Kod: <code>{row['code']}</code>", reply_markup=main_kb(uid))
        publish_channel(row)
        if row["section"] in S.CATALOG:
            safe(chat, "Qismlari bo‘lsa, shu yerdan qo‘shing:",
                 reply_markup=grid([("➕ Qism qo‘shish", f"epadd|{row['id']}"), ("⚙️ Admin panel", "admin|home")]))
    elif step == "ep_season":
        if not is_num(t) or not 1 <= int(t) <= 99:
            return safe(chat, "Fasl raqamini yuboring (1–99).")
        s.update(step="ep_upload", season=int(t))
        safe(chat, f"🎞 <b>{t}-fasl</b>: videolarni <b>bittadan, tartib bilan</b> yuboring.\n"
                   "Raqam avtomatik beriladi. Boshqa raqam kerak bo‘lsa, video izohiga shu raqamni yozing.\n"
                   "Video o‘rniga havola ham yuborsa bo‘ladi.",
             reply_markup=grid([("✅ Tugatdim", f"epdone|{s['cid']}"), ("⚙️ Admin panel", "admin|home")]))
    elif step == "ep_upload":
        media = media_of(m)
        url = t if t.startswith(("https://", "http://")) else ""
        if (not media or media[1] == "photo") and not url:
            return safe(chat, "Video (yoki hujjat, havola) yuboring.")
        item = content_by("id", s["cid"])
        if not item:
            states.pop(uid, None)
            return safe(chat, "Bu kontent o‘chirilgan.", reply_markup=main_kb(uid))
        caption = (m.caption or "").strip()
        number = int(caption) if is_num(caption) and 0 < int(caption) < 10000 else None
        number = S.add_episode(item["id"], s["season"], number, *(media or ("", "")), url, uid)
        if number is None:
            return safe(chat, f"❌ {s['season']}-fasl {caption}-qism allaqachon bor. Avval uni o‘chiring.")
        log_admin(uid, "episode_added", f"{item['code']} {s['season']}x{number}")
        safe(chat, f"✅ <b>{s['season']}-fasl {number}-qism</b> saqlandi. Keyingisini yuboring.",
             reply_markup=grid([("✅ Tugatdim", f"epdone|{item['id']}"), ("⚙️ Admin panel", "admin|home")]))
    elif step in ("edit_find", "edit_code", "delete_find", "ep_find"):
        item = content_by("code", int(t)) if is_num(t) and len(t) < 13 else None
        if not item:
            return safe(chat, "Bu kod topilmadi. Kontentning raqamli kodini yuboring.")
        if step == "edit_code":
            s.update(step="edit_code_new", old=item["code"])
            return safe(chat, f"Yangi bo‘sh kodni kiriting. Hozirgi: {item['code']}")
        states.pop(uid, None)
        if step == "ep_find":
            if item["section"] not in S.CATALOG:
                return safe(chat, "Qism faqat kino, serial, multfilm va animega qo‘shiladi.")
            return ask_season(chat, uid, item)
        if step == "delete_find":
            return confirm_delete(chat, item)
        safe(chat, f"📝 <b>{esc(item['title'])}</b>\nNimani tahrirlaysiz?",
             reply_markup=grid([("Nomi", f"ed|{item['id']}|title"), ("Tavsifi", f"ed|{item['id']}|description"),
                                ("Havolasi", f"ed|{item['id']}|url"), ("Mediasi", f"ed|{item['id']}|media"),
                                ("🖼 Poster", f"ed|{item['id']}|poster"), ("Janri", f"ed|{item['id']}|genre"),
                                ("Yili", f"ed|{item['id']}|year")]))
    elif step == "edit_code_new":
        if not is_num(t) or not 0 < int(t) < 10 ** 12:
            return safe(chat, "Musbat raqam kiriting.")
        with D.db() as c:
            if c.execute("SELECT 1 FROM content WHERE code=?", (int(t),)).fetchone():
                return safe(chat, "Bu kod band.")
            c.execute("UPDATE content SET code=?,updated_at=? WHERE code=?", (int(t), D.now(), s["old"]))
        log_admin(uid, "content_code_changed", f"{s['old']} -> {t}")
        states.pop(uid, None)
        safe(chat, "✅ Kod o‘zgartirildi.", reply_markup=main_kb(uid))
    elif step == "edit_field":
        field, cid = s["field"], s["cid"]
        if field == "poster":
            if m.content_type != "photo":
                return safe(chat, "Posterni rasm sifatida yuboring.")
            D.run("UPDATE content SET poster_id=?,updated_at=? WHERE id=?", (m.photo[-1].file_id, D.now(), cid))
        elif field == "genre":
            D.run("UPDATE content SET genre=?,updated_at=? WHERE id=?", ("" if t == "-" else t[:40], D.now(), cid))
        elif field == "year":
            if t != "-" and not (is_num(t) and 1888 <= int(t) <= 2100):
                return safe(chat, "Yilni raqam bilan yozing (masalan 2025) yoki -")
            D.run("UPDATE content SET year=?,updated_at=? WHERE id=?", (None if t == "-" else int(t), D.now(), cid))
        elif field == "media":
            media = media_of(m)
            if not media:
                return safe(chat, "Rasm, video yoki hujjat yuboring.")
            D.run("UPDATE content SET file_id=?,media_type=?,updated_at=? WHERE id=?", (*media, D.now(), cid))
            if poster_from(m):
                D.run("UPDATE content SET poster_id=? WHERE id=?", (poster_from(m), cid))
        else:
            val = "" if t == "-" and field != "title" else t[:180 if field == "title" else 1000]
            if field == "title" and not val:
                return safe(chat, "Nom bo‘sh bo‘lmasin.")
            if field == "url" and val and not val.startswith(("https://", "http://")):
                return safe(chat, "Havola http:// yoki https:// bilan boshlansin.")
            assert field in ("title", "description", "url")
            D.run(f"UPDATE content SET {field}=?,updated_at=? WHERE id=?", (val, D.now(), cid))
        states.pop(uid, None)
        log_admin(uid, "content_edited", f"id={cid} {field}")
        safe(chat, "✅ Saqlandi.", reply_markup=main_kb(uid))
    elif step == "channel_add":
        states.pop(uid, None)
        channel_connect(chat, uid, t)
        safe(chat, "🏠 Bosh menu:", reply_markup=main_kb(uid))
    elif step == "premium_user":
        if not is_num(t):
            return safe(chat, "Foydalanuvchi Telegram ID sini kiriting.")
        s.update(step="premium_days", target=int(t))
        safe(chat, "Premium necha kunga berilsin? (masalan 30)")
    elif step == "premium_days":
        if not is_num(t) or not 1 <= int(t) <= 3650:
            return safe(chat, "1 dan 3650 gacha kun kiriting.")
        until = (datetime.utcnow() + timedelta(days=int(t))).isoformat(timespec="seconds")
        D.run("INSERT OR REPLACE INTO premium(user_id,until_at,granted_by,created_at) VALUES(?,?,?,?)",
              (s["target"], until, uid, D.now()))
        states.pop(uid, None)
        log_admin(uid, "premium_granted", f"{s['target']} {t} days")
        safe(chat, "💎 Premium berildi.", reply_markup=main_kb(uid))
    elif step == "user_find":
        if not is_num(t):
            return safe(chat, "Telegram ID raqamini yuboring.")
        states.pop(uid, None)
        user_card(chat, int(t))
    elif step == "broadcast":
        s.update(step="broadcast_confirm", from_chat=chat, message_id=m.message_id)
        safe(chat, "Shu xabar barcha foydalanuvchilarga yuborilsinmi?",
             reply_markup=grid([("✅ Yuborish", "bc|yes"), ("❌ Bekor qilish", "bc|no")]))
    elif step == "broadcast_confirm":
        safe(chat, "Tasdiqlash yoki bekor qilish tugmasini bosing.")
    elif step == "q_category":
        if t not in QUIZ_CATEGORIES:
            return safe(chat, "Kategoriya: Umumiy, IT, Kino yoki Mantiq.")
        s.update(step="q_text", category=t)
        safe(chat, "Savol matni:")
    elif step in ("q_text", "q_a", "q_b", "q_c", "q_d"):
        if not t:
            return safe(chat, "Matn bo‘sh bo‘lmasin.")
        key = {"q_text": "question"}.get(step, step[2:])
        nxt, prompt = {"q_text": ("q_a", "A javob:"), "q_a": ("q_b", "B javob:"), "q_b": ("q_c", "C javob:"),
                       "q_c": ("q_d", "D javob:"), "q_d": ("q_correct", "To‘g‘ri javob harfi: A/B/C/D")}[step]
        s.update({"step": nxt, key: t[:1000]})
        safe(chat, prompt)
    elif step == "q_correct":
        if t.lower() not in ("a", "b", "c", "d"):
            return safe(chat, "A, B, C yoki D kiriting.")
        s.update(step="q_exp", correct=t.lower())
        safe(chat, "Izoh yoki -:")
    elif step == "q_exp":
        D.run("INSERT INTO questions(category,question,a,b,c,d,correct,explanation) VALUES(?,?,?,?,?,?,?,?)",
              (s["category"], s["question"], s["a"], s["b"], s["c"], s["d"], s["correct"], "" if t == "-" else t[:1000]))
        states.pop(uid, None)
        log_admin(uid, "quiz_question_added", s["category"])
        safe(chat, "✅ Quiz savoli saqlandi.", reply_markup=main_kb(uid))
    else:
        states.pop(uid, None)


def confirm_delete(chat, item):
    safe(chat, f"🗑 <b>{esc(item['title'])}</b> (kod {item['code']}) o‘chirilsinmi?",
         reply_markup=grid([("✅ Ha, o‘chirish", f"delyes|{item['id']}"), ("❌ Yo‘q", "admin|home")]))


def ask(chat, uid, step, text, **extra):
    states[uid] = {"step": step, **extra}
    safe(chat, text, reply_markup=back_kb(uid))


def admin_callback(call, chat, uid, d):
    if not is_admin(uid):
        return ack(call, "Ruxsat yo‘q.", True)
    ack(call)
    prompts = {
        "admin|addquestion": ("q_category", "Quiz kategoriyasi: Umumiy, IT, Kino yoki Mantiq"),
        "admin|editcode": ("edit_code", "O‘zgartiriladigan hozirgi kodni yuboring:"),
        "admin|edit": ("edit_find", "Tahrirlanadigan kontent kodini yuboring:"),
        "admin|find": ("search", "Kontent nomi yoki kodini yuboring:"),
        "admin|channel_add": ("channel_add", "Kanal @username yoki -100... ID sini yuboring:"),
        "admin|premium": ("premium_user", "Premium beriladigan foydalanuvchi ID sini yuboring:"),
        "admin|broadcast": ("broadcast", "Barchaga yuboriladigan xabarni (matn yoki media) yuboring:"),
        "admin|epadd": ("ep_find", "🎞 Serial yoki anime <b>kodini</b> yuboring:"),
    }
    if d in prompts:
        ask(chat, uid, *prompts[d])
    elif d == "admin|home":
        states.pop(uid, None)
        admin_home(chat, uid)
    elif d == "admin|add":
        add_content_prompt(chat, uid)
    elif d == "admin|stats":
        admin_stats(chat)
    elif d in ("admin|added", "admin|contents", "admin|history"):
        states.pop(uid, None)
        added_page(chat, "all")
    elif d == "admin|rating":
        rating(chat)
    elif d == "admin|dbcheck":
        db_check(chat)
    elif d == "admin|backup":
        if uid != OWNER_ID:
            return safe(chat, "Backup faqat bot egasi uchun.")
        if not cloud.send(force=True):
            safe(chat, "❌ Backup yuborilmadi. /log ni tekshiring.")
    elif d == "admin|channels":
        groups.show_list(chat, uid)
    elif d == "admin|users":
        rows = D.all_rows("SELECT user_id,first_name,blocked FROM users ORDER BY last_seen DESC LIMIT 10")
        lines = [f"👥 Jami: {D.value('SELECT COUNT(*) FROM users')}", "Oxirgi faollar:"]
        lines += [f"{'🚫' if r['blocked'] else '•'} {esc(r['first_name'] or '-')} — <code>{r['user_id']}</code>" for r in rows]
        send_lines(chat, lines)
        ask(chat, uid, "user_find", "Boshqarish uchun foydalanuvchi ID sini yuboring:")
    elif d == "admin|contacts":
        rows = D.all_rows("SELECT * FROM contacts ORDER BY id DESC LIMIT 20")
        if not rows:
            return safe(chat, "Murojaatlar yo‘q.")
        send_lines(chat, [f"#{r['id']} | ID <code>{r['user_id']}</code> | {r['created_at']}\n{esc((r['message'] or '')[:800])}\n"
                          for r in rows])
    elif d == "admin|admins":
        ids = "\n".join(str(r["user_id"]) for r in D.all_rows("SELECT user_id FROM admins"))
        safe(chat, f"👮 Adminlar:\n{ids}\n\n/addadmin ID va /deladmin ID")
    elif d == "admin|logs":
        rows = D.all_rows("SELECT * FROM admin_logs ORDER BY id DESC LIMIT 20")
        send_lines(chat, ["📜 <b>Admin amallari</b>"] + [
            f"{r['created_at']} | {r['admin_id']} | {esc(r['action'])} | {esc((r['detail'] or '')[:120])}" for r in rows])
    elif d == "admin|delete":
        rows = D.all_rows("SELECT code,title FROM content ORDER BY id DESC LIMIT 20")
        if rows:
            safe(chat, "O‘chirish uchun kontentni tanlang:",
                 reply_markup=grid([(f"🗑 {r['code']} {(r['title'] or '')[:14]}", f"delcontent|{r['code']}") for r in rows]))
        ask(chat, uid, "delete_find", "Yoki o‘chiriladigan kontent kodini yuboring:")
    elif d == "admin|questions":
        rows = D.all_rows("SELECT category,COUNT(*) n FROM questions GROUP BY category")
        safe(chat, "❓ Quiz savollari\n" + "\n".join(f"{esc(r['category'])}: {r['n']}" for r in rows))


# ---------------- Xabar handlerlari ----------------
@bot.message_handler(commands=["start"])
def start(m):
    uid = m.from_user.id
    states.pop(uid, None)
    home(m.chat.id, uid)
    arg = (m.text or "").split(maxsplit=1)
    if len(arg) > 1 and arg[1] == "chats":
        return groups.show_list(m.chat.id, uid)
    if len(arg) > 1 and arg[1].startswith("code_"):
        code = arg[1][5:]
        item = content_by("code", int(code)) if is_num(code) and len(code) < 13 else None
        if item:
            send_content(m.chat.id, item, uid)


@bot.message_handler(commands=["id"])
def getid(m):
    bot.reply_to(m, f"🆔 ID: <code>{m.from_user.id}</code>")


@bot.message_handler(commands=["ping"])
def ping(m):
    bot.reply_to(m, "🏓 Pong! Bot ishlayapti.")


@bot.message_handler(commands=["help"])
def helpcmd(m):
    bot.reply_to(m, help_text())


@bot.message_handler(commands=["chats"])
def chats_command(m):
    states.pop(m.from_user.id, None)
    groups.show_list(m.chat.id, m.from_user.id)


@bot.message_handler(commands=["cancel"])
def cancel(m):
    states.pop(m.from_user.id, None)
    quiz_sessions.pop(m.from_user.id, None)
    safe(m.chat.id, "Bekor qilindi.", reply_markup=main_kb(m.from_user.id))


@bot.message_handler(commands=["addadmin", "deladmin"])
def manage_admin(m):
    if m.from_user.id != OWNER_ID:
        return bot.reply_to(m, "Faqat bot egasi.")
    p = (m.text or "").split()
    command = p[0].split("@")[0]
    if len(p) != 2 or not is_num(p[1]):
        return bot.reply_to(m, f"{command} ID")
    target = int(p[1])
    if command == "/addadmin":
        D.run("INSERT OR IGNORE INTO admins(user_id,added_at) VALUES(?,?)", (target, D.now()))
        log_admin(OWNER_ID, "admin_added", p[1])
        return bot.reply_to(m, "✅ Admin qo‘shildi.")
    if target == OWNER_ID:
        return bot.reply_to(m, "Bot egasini o‘chirib bo‘lmaydi.")
    D.run("DELETE FROM admins WHERE user_id=?", (target,))
    states.pop(target, None)
    log_admin(OWNER_ID, "admin_removed", p[1])
    bot.reply_to(m, "✅ Admin o‘chirildi.")


@bot.message_handler(commands=["reply"])
def reply_contact(m):
    if not is_admin(m.from_user.id):
        return
    p = (m.text or "").split(maxsplit=2)
    if len(p) < 3 or not is_num(p[1]):
        return bot.reply_to(m, "/reply USER_ID Javob matni")
    sent = safe(int(p[1]), "📩 <b>Admin javobi:</b>\n" + esc(p[2]))
    bot.reply_to(m, "Javob yuborildi." if sent else "❌ Yuborilmadi.")


@bot.message_handler(commands=["backup"])
def backup_command(m):
    if m.from_user.id == OWNER_ID and not cloud.send(force=True):
        safe(m.chat.id, "❌ Backup yuborilmadi.")


@bot.message_handler(commands=["log"])
def log_command(m):
    if m.from_user.id != OWNER_ID:
        return
    with open(LOG_FILE, "rb") as fh:
        bot.send_document(m.chat.id, fh, visible_file_name="bot.log.txt")


@bot.message_handler(content_types=["document"], func=lambda m: (m.caption or "").strip().startswith("/restore"))
def restore_command(m):
    if m.from_user.id != OWNER_ID:
        return
    path = None
    try:
        path = cloud.download(m.document.file_id)
        D.restore(path, OWNER_ID)
        states.clear()
        quiz_sessions.clear()
        cloud.safe_to_upload = True
        safe(m.chat.id, f"✅ Baza tiklandi.\nKontent: {D.value('SELECT COUNT(*) FROM content')}\n"
                        f"Foydalanuvchilar: {D.value('SELECT COUNT(*) FROM users')}")
        cloud.send(force=True)
    except ValueError as e:
        safe(m.chat.id, "❌ " + esc(e))
    except Exception:
        log.exception("restore failed")
        safe(m.chat.id, "❌ Tiklab bo‘lmadi. /log ni tekshiring.")
    finally:
        if path and os.path.exists(path):
            os.remove(path)


@bot.message_handler(commands=["restore"])
def restore_help(m):
    if m.from_user.id == OWNER_ID:
        safe(m.chat.id, "Baza faylini (.db) hujjat qilib yuboring va izohiga /restore yozing.")


def is_menu_press(m):
    return (m.text or "").strip() in MENU_BUTTONS


@bot.message_handler(func=lambda m: m.from_user.id in states and not is_menu_press(m),
                     content_types=["text", "photo", "video", "document", "audio", "voice", "animation", "video_note", "sticker"])
def state_handler(m):
    uid = m.from_user.id
    s = states.get(uid)
    if not s:
        return
    step = s["step"]
    if m.content_type != "text" and step not in ("c_media", "edit_field", "broadcast", "ep_upload", "g_post"):
        return safe(m.chat.id, "Matn yuboring yoki /cancel.")
    try:
        if step.startswith("g_"):
            groups.state(m, s)
        elif step in TOOL_PROMPTS:
            process_utility(m, s)
        elif step == "contact":
            send_contact(m)
        elif step == "search":
            # Qidiruv hamma uchun ochiq, admin tekshiruvidan o'tmaydi.
            states.pop(uid, None)
            search_content(m.chat.id, uid, m.text or "", s.get("section"))
        else:
            admin_state(m, s)
    except Exception:
        log.exception("state error step=%s", step)
        states.pop(uid, None)
        safe(m.chat.id, "Xatolik yuz berdi. Qaytadan urinib ko‘ring.", reply_markup=main_kb(uid))


def send_contact(m):
    uid, t = m.from_user.id, (m.text or "").strip()[:3000]
    states.pop(uid, None)
    with D.db() as c:
        cid = c.execute("INSERT INTO contacts(user_id,username,message,created_at) VALUES(?,?,?,?)",
                        (uid, m.from_user.username or "", t, D.now())).lastrowid
    changed()
    safe(m.chat.id, "✅ Murojaatingiz yuborildi. Admin javobini kuting.", reply_markup=main_kb(uid))
    safe(OWNER_ID, f"📩 <b>Yangi murojaat #{cid}</b>\nFoydalanuvchi: <code>{uid}</code> @{esc(m.from_user.username or '-')}"
                   f"\n\n{esc(t)}\n\nJavob: <code>/reply {uid} matn</code>")


@bot.message_handler(content_types=["text"])
def text_handler(m):
    uid, chat, t = m.from_user.id, m.chat.id, (m.text or "").strip()
    if t.startswith("/"):
        return
    states.pop(uid, None)
    if t in ("🏠 Bosh menu", "⬅️ Bosh menyu", "❌ Bekor qilish"):
        return home(chat, uid)
    if t == "🔎 Qidirish":
        return ask_search(chat, uid)
    if t == "⭐ Sevimlilar":
        return favorites_page(chat, uid)
    if t == "ℹ️ Yordam":
        return safe(chat, help_text(), reply_markup=grid([HOME]))
    if t == "👤 Profil":
        return profile(chat, uid)
    if t == "💎 Premium":
        return premium_info(chat, uid)
    if t == "📩 Bog‘lanish":
        return ask(chat, uid, "contact", "📩 Xabaringizni yozing. U bot egasiga yuboriladi.")
    if t == "⚙️ Admin panel":
        return admin_home(chat, uid)
    if t in LABEL_TO_KEY:
        return show_section(chat, uid, LABEL_TO_KEY[t])
    # Oddiy matn: kod yoki nom sifatida qidiriladi (guruhlarda javob bermaydi).
    if m.chat.type == "private" and t:
        search_content(chat, uid, t)


# ---------------- Callbacklar ----------------
@bot.callback_query_handler(func=lambda c: True)
def callbacks(call):
    try:
        handle_callback(call)
    except Exception:
        log.exception("callback failed data=%s", call.data)
        ack(call, "Xatolik yuz berdi.")


def handle_callback(call):
    uid = call.from_user.id
    chat = call.message.chat.id if call.message else uid
    d = call.data or ""
    kind, _, arg = d.partition("|")
    if call.message and call.message.chat.type != "private":
        return ack(call, "Bu tugma botning shaxsiy chatida ishlaydi.", True)
    if kind == "tool":
        ack(call)
        if arg == "password":
            alphabet = string.ascii_letters + string.digits + "!@#$%*?"
            pw = "".join(random.SystemRandom().choice(alphabet) for _ in range(18))
            safe(chat, f"🔐 Parol: <code>{esc(pw)}</code>", reply_markup=main_kb(uid))
            use_service(chat, uid, "password")
        elif arg in TOOL_PROMPTS:
            ask(chat, uid, arg, TOOL_PROMPTS[arg])
    elif kind == "menu":
        ack(call)
        states.pop(uid, None)
        if arg == "home":
            home(chat, uid)
        elif arg == "quiz":
            safe(chat, "🧩 Quiz kategoriyasini tanlang:", reply_markup=quiz_kb())
        elif arg == "search":
            ask_search(chat, uid)
        elif arg == "favorites":
            favorites_page(chat, uid)
        elif arg == "premium":
            premium_info(chat, uid)
        elif arg == "contact":
            ask(chat, uid, "contact", "📩 Xabaringizni yozing:")
        elif arg == "profile":
            profile(chat, uid)
        elif arg == "rating":
            rating(chat)
        elif arg == "history":
            show_history(chat, uid)
        elif arg == "help":
            safe(chat, help_text(), reply_markup=grid([HOME]))
    elif kind == "section":
        ack(call)
        show_section(chat, uid, arg)
    elif kind == "g":
        groups.callback(call, chat, uid, arg)
    elif kind == "list":
        ack(call)
        key, page = arg.split("|")
        catalog_page(chat, uid, key, int(page))
    elif kind in ("new", "top", "rand"):
        ack(call)
        discover(chat, uid, kind, arg)
    elif kind == "eps":
        ack(call)
        parts = [int(x) for x in arg.split("|")]
        show_episodes(chat, uid, *parts)
    elif kind == "ep":
        ack(call)
        send_episode(chat, uid, int(arg))
    elif kind in ("quizcat", "quiz_restart"):
        ack(call)
        quiz_start(chat, uid, arg)
    elif kind == "quiz_top":
        ack(call)
        rating(chat)
    elif kind == "answer":
        index, letter = arg.split("|")
        quiz_answer(call, chat, uid, int(index), letter)
    elif kind == "fav":
        added = S.add_favorite(uid, int(arg))
        ack(call, {True: "Sevimlilarga qo‘shildi ⭐", False: "Allaqachon sevimlilarda ⭐", None: "Kontent topilmadi."}[added])
        if added:
            event(uid, "favorite", int(arg))
            reward(chat, uid)
    elif kind == "unfav":
        ack(call, "O‘chirildi." if S.remove_favorite(uid, int(arg)) else "Sevimlilarda yo‘q.")
    elif kind == "favpage":
        ack(call)
        favorites_page(chat, uid, int(arg))
    elif kind in ("open", "watch", "detail"):
        ack(call)
        item = content_by("id", int(arg))
        if not item:
            return safe(chat, "Bu kontent o‘chirilgan.")
        if kind == "open":
            send_content(chat, item, uid)
        elif kind == "watch":
            event(uid, "watch_click", item["id"])
            if item["url"]:
                safe(chat, f'▶️ <a href="{html.escape(item["url"], quote=True)}">Tomosha qilish</a>')
            else:
                safe(chat, "Bu kontent uchun tomosha havolasi qo‘shilmagan.")
        else:
            safe(chat, f"📚 <b>{esc(item['title'])}</b>\n🔢 Kod: {item['code']}\n"
                       f"📂 {SECTIONS.get(item['section'], esc(item['section']))}\n📅 {local_time(item['created_at'])}\n\n"
                       f"{esc(item['description'] or '-')}")
    elif kind == "hist":
        ack(call)
        if arg == "clear":
            safe(chat, "Xizmat va qidiruv tarixi tozalansinmi?",
                 reply_markup=grid([("✅ Ha", "hist|yes"), ("❌ Yo‘q", "menu|home")]))
        elif arg == "yes":
            S.clear_history(uid)
            changed()
            safe(chat, "🧹 Tarix tozalandi.", reply_markup=main_kb(uid))
    elif kind in ("admin", "channel", "delcontent", "delyes", "ed", "ublock", "uunblock", "uprem", "bc",
                  "csec", "added", "epadd", "epdone", "epdel", "epdelyes"):
        privileged(call, chat, uid, d, kind, arg)
    else:
        ack(call)


def privileged(call, chat, uid, d, kind, arg):
    """Barcha boshqaruv tugmalari: huquq shu yerda bir joyda tekshiriladi."""
    if not is_admin(uid):
        return ack(call, "Ruxsat yo‘q.", True)
    if kind == "admin":
        return admin_callback(call, chat, uid, d)
    ack(call)
    if kind == "csec":
        if arg in SECTIONS:
            ask(chat, uid, "c_title", f"{title_of(arg)}\nKontent nomini yuboring:", section=arg)
    elif kind == "added":
        key, page = arg.split("|")
        added_page(chat, key, int(page))
    elif kind == "epadd":
        item = content_by("id", int(arg))
        ask_season(chat, uid, item) if item else safe(chat, "Kontent topilmadi.")
    elif kind == "epdone":
        states.pop(uid, None)
        safe(chat, f"✅ Tayyor. Jami qismlar: {S.episode_count(int(arg))}", reply_markup=main_kb(uid))
        show_episodes(chat, uid, int(arg))
    elif kind == "epdel":
        ep = S.episode(int(arg))
        if not ep:
            return safe(chat, "Qism topilmadi.")
        safe(chat, f"🗑 {ep['season']}-fasl {ep['episode']}-qism o‘chirilsinmi?",
             reply_markup=grid([("✅ Ha, o‘chirish", f"epdelyes|{arg}"), HOME]))
    elif kind == "epdelyes":
        ep = S.episode(int(arg))
        if not ep:
            return safe(chat, "Qism allaqachon o‘chirilgan.")
        D.run("DELETE FROM episodes WHERE id=?", (ep["id"],))
        log_admin(uid, "episode_deleted", f"content={ep['content_id']} {ep['season']}x{ep['episode']}")
        show_episodes(chat, uid, ep["content_id"], ep["season"])
    elif kind == "channel":
        action, cid = arg.split("|", 1)
        if action == "toggle":
            D.run("UPDATE channels SET auto_post=CASE auto_post WHEN 1 THEN 0 ELSE 1 END WHERE chat_id=?", (cid,))
        elif action == "remove":
            D.run("DELETE FROM channels WHERE chat_id=?", (cid,))
            safe(chat, "Kanal uzildi.")
        log_admin(uid, "channel_" + action, cid)
        channel_menu(chat)
    elif kind == "delcontent":
        item = content_by("code", int(arg))
        confirm_delete(chat, item) if item else safe(chat, "Kontent topilmadi.")
    elif kind == "delyes":
        item = content_by("id", int(arg))
        if not item:
            return safe(chat, "Kontent allaqachon o‘chirilgan.")
        D.backup("before-delete")
        with D.db() as c:
            c.execute("DELETE FROM content WHERE id=?", (item["id"],))
            c.execute("DELETE FROM favorites WHERE content_id=?", (item["id"],))
            c.execute("DELETE FROM episodes WHERE content_id=?", (item["id"],))
        log_admin(uid, "content_deleted", f"{item['code']} {item['title']}")
        safe(chat, f"🗑 {item['code']} kodli kontent o‘chirildi.", reply_markup=main_kb(uid))
    elif kind == "ed":
        cid, field = arg.split("|")
        if field in EDIT_FIELDS:
            ask(chat, uid, "edit_field", f"Kontentning yangi {EDIT_FIELDS[field]} yuboring:", cid=int(cid), field=field)
    elif kind in ("ublock", "uunblock"):
        target = int(arg)
        if kind == "ublock" and is_admin(target):
            return safe(chat, "Adminni bloklab bo‘lmaydi.")
        D.run("UPDATE users SET blocked=? WHERE user_id=?", (1 if kind == "ublock" else 0, target))
        log_admin(uid, kind, arg)
        user_card(chat, target)
    elif kind == "uprem":
        ask(chat, uid, "premium_days", "Premium necha kunga berilsin? (masalan 30)", target=int(arg))
    elif kind == "bc":
        s = states.get(uid)
        if not s or s["step"] != "broadcast_confirm":
            return safe(chat, "Yuboriladigan xabar topilmadi.")
        states.pop(uid, None)
        if arg != "yes":
            return safe(chat, "Bekor qilindi.", reply_markup=main_kb(uid))
        log_admin(uid, "broadcast", str(s["message_id"]))
        safe(chat, "📣 Yuborilmoqda...", reply_markup=main_kb(uid))
        threading.Thread(target=broadcast, args=(chat, s["from_chat"], s["message_id"]), daemon=True).start()


# ---------------- Web server ----------------
def first_seen(update_id):
    """Telegram bir xil yangilanishni qayta yuborsa, ikkinchi marta bajarilmaydi."""
    with D.db() as c:
        new = c.execute("INSERT OR IGNORE INTO processed_updates(update_id,created_at) VALUES(?,?)",
                        (update_id, D.now())).rowcount == 1
        if update_id % 500 == 0:
            cutoff = (datetime.utcnow() - timedelta(days=2)).isoformat(timespec="seconds")
            c.execute("DELETE FROM processed_updates WHERE created_at<?", (cutoff,))
    return new


def user_lock(uid):
    with _locks_guard:
        return _user_locks.setdefault(uid, threading.Lock())


@app.get("/")
def index():
    return "Foydali_bot 7.0 is running", 200


@app.get("/health")
def health():
    try:
        D.value("SELECT COUNT(*) FROM users")
    except Exception:
        log.exception("health check")
        return jsonify(status="error"), 500
    return jsonify(status="ok", bot="Foydali_bot", version="7.0", time=D.now()), 200


@app.post("/webhook")
def webhook():
    if request.headers.get("X-Telegram-Bot-Api-Secret-Token", "") != WEBHOOK_SECRET:
        return "forbidden", 403
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or "update_id" not in payload:
        return "empty", 400
    try:
        update = types.Update.de_json(payload)
        dispatch(update)
    except Exception:
        # 200: buzilgan yangilanish Telegram tomonidan cheksiz qayta yuborilmasin.
        log.exception("webhook error")
    return "ok", 200


def dispatch(update):
    """Shaxsiy chat va guruh/kanal yangilanishlari alohida yo'ldan ketadi."""
    call, message = update.callback_query, update.message
    if call or (message and message.chat.type == "private"):
        user = (call or message).from_user
        with user_lock(user.id):
            if first_seen(update.update_id):
                touch(user)
                if not is_blocked(user.id):
                    cloud.dirty = True
                    bot.process_new_updates([update])
        return
    for source, handler in ((message, groups.on_message),
                            (update.edited_message, lambda m: groups.on_message(m, edited=True)),
                            (update.channel_post, groups.on_channel_post),
                            (update.my_chat_member, groups.on_membership)):
        if source:
            with user_lock(source.chat.id):
                if first_seen(update.update_id):
                    handler(source)
            return


# ---------------- Ishga tushirish ----------------
def configure_webhook():
    url = BASE_URL + "/webhook"
    try:
        bot.set_webhook(url=url, drop_pending_updates=False, secret_token=WEBHOOK_SECRET,
                        allowed_updates=["message", "edited_message", "channel_post", "callback_query", "my_chat_member"])
        log.info("Webhook: %s", url)
        return True
    except Exception:
        log.exception("webhook o'rnatilmadi")
        return False


def keep_configuring():
    for delay in (5, 15, 60, 300):
        time.sleep(delay)
        if configure_webhook():
            return


def startup():
    fresh = D.prepare(OWNER_ID)
    result = cloud.restore_on_start()
    if result == "error":
        safe(OWNER_ID, "⚠️ Zaxirani tekshirib bo‘lmadi, avto-backup to‘xtatildi. /log ni ko‘ring yoki "
                       "oxirgi backup faylini /restore izohi bilan yuboring.")
    elif result == "none" and fresh:
        safe(OWNER_ID, "⚠️ Baza topilmadi: yangi bo‘sh baza yaratildi. Eski bazangiz bo‘lsa, "
                       ".db faylni /restore izohi bilan yuboring.")
    cloud.start_worker()
    groups.register_commands()
    if not configure_webhook():
        threading.Thread(target=keep_configuring, daemon=True).start()


startup()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "10000")), threaded=True)

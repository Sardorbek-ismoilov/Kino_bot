# -*- coding: utf-8 -*-
"""
Foydali_bot 3.1 — Telegram utility, learning and entertainment bot.
Flask webhook deployment for Render.
"""
import os
import re
import ast
import html
import json
import time
import random
import string
import logging
import sqlite3
import threading
import urllib.parse
import urllib.request
from io import BytesIO
from datetime import datetime

from flask import Flask, request, jsonify
import telebot
from telebot import types

# -------------------- CONFIG --------------------
BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
OWNER_ID_RAW = os.getenv("OWNER_ID", "").strip()
BASE_URL = os.getenv("RENDER_EXTERNAL_URL", "").strip().rstrip("/")
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "").strip()
DB_PATH = os.getenv("DB_PATH", "foydali_bot.db")

if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN environment variable topilmadi.")
if not OWNER_ID_RAW.isdigit():
    raise RuntimeError("OWNER_ID raqam bo'lishi kerak.")
OWNER_ID = int(OWNER_ID_RAW)
if not BASE_URL.startswith("https://"):
    raise RuntimeError("RENDER_EXTERNAL_URL HTTPS manzil bo'lishi kerak.")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s"
)
log = logging.getLogger("foydali_bot")

app = Flask(__name__)
bot = telebot.TeleBot(BOT_TOKEN, threaded=False, parse_mode="HTML")
db_lock = threading.RLock()
user_states = {}
quiz_sessions = {}

# -------------------- DATABASE --------------------
def db():
    conn = sqlite3.connect(DB_PATH, timeout=30, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn

def has_column(con, table, column):
    return any(row["name"] == column for row in con.execute(f"PRAGMA table_info({table})"))

def init_db():
    with db_lock, db() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS users(
            user_id INTEGER PRIMARY KEY, username TEXT, first_name TEXT,
            joined_at TEXT, last_seen TEXT, language TEXT DEFAULT 'uz'
        );
        CREATE TABLE IF NOT EXISTS admins(
            user_id INTEGER PRIMARY KEY, added_at TEXT
        );
        CREATE TABLE IF NOT EXISTS content(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            section TEXT NOT NULL, title TEXT NOT NULL, description TEXT DEFAULT '',
            url TEXT DEFAULT '', file_id TEXT DEFAULT '', created_at TEXT
        );
        CREATE TABLE IF NOT EXISTS questions(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            category TEXT DEFAULT 'Umumiy', question TEXT NOT NULL,
            a TEXT NOT NULL, b TEXT NOT NULL, c TEXT NOT NULL, d TEXT NOT NULL,
            correct TEXT NOT NULL, explanation TEXT DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS quiz_results(
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER,
            category TEXT, score INTEGER, total INTEGER, created_at TEXT
        );
        CREATE TABLE IF NOT EXISTS favorites(
            user_id INTEGER, content_id INTEGER,
            PRIMARY KEY(user_id, content_id)
        );
        """)
        # Old database compatibility: add media_type without deleting existing data.
        if not has_column(con, "content", "media_type"):
            con.execute("ALTER TABLE content ADD COLUMN media_type TEXT DEFAULT ''")
        con.execute(
            "INSERT OR IGNORE INTO admins(user_id, added_at) VALUES(?,?)",
            (OWNER_ID, datetime.utcnow().isoformat())
        )

init_db()

# -------------------- SECTIONS / MENUS --------------------
SECTIONS = {
    "movies": "🎬 Kinolar",
    "series": "📺 Seriallar",
    "cartoons": "🎨 Multfilmlar",
    "anime": "🦸 Anime",
    "games": "🎮 O‘yinlar",
    "books": "📚 Kitoblar",
    "news": "📰 Yangiliklar",
    "tech": "💻 IT va texnologiya",
    "facts": "💡 Qiziqarli faktlar",
    "logic": "🧠 Mantiqiy savollar",
    "dictionary": "📖 Lug‘at",
    "education": "🎓 Ta’lim",
}
LABEL_TO_KEY = {v: k for k, v in SECTIONS.items()}
BOTTOM_LABELS = ["🎬 Kinolar", "📺 Seriallar", "🎨 Multfilmlar", "🦸 Anime", "👤 Profil"]
UTILITY_KEYS = {"translate", "qr", "text", "password", "calculator"}

def is_admin(uid):
    with db_lock, db() as con:
        return con.execute("SELECT 1 FROM admins WHERE user_id=?", (uid,)).fetchone() is not None

def touch_user(user):
    now = datetime.utcnow().isoformat()
    with db_lock, db() as con:
        con.execute("""
        INSERT INTO users(user_id,username,first_name,joined_at,last_seen)
        VALUES(?,?,?,?,?)
        ON CONFLICT(user_id) DO UPDATE SET
        username=excluded.username, first_name=excluded.first_name,
        last_seen=excluded.last_seen
        """, (user.id, user.username or "", user.first_name or "", now, now))

def main_keyboard(uid):
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    kb.row(types.KeyboardButton("🎬 Kinolar"), types.KeyboardButton("📺 Seriallar"))
    kb.row(types.KeyboardButton("🎨 Multfilmlar"), types.KeyboardButton("🦸 Anime"))
    kb.row(types.KeyboardButton("👤 Profil"))
    return kb

def back_keyboard():
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    kb.add(types.KeyboardButton("⬅️ Bosh menyu"))
    return kb

def home_inline_keyboard(uid):
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.row(
        types.InlineKeyboardButton("🧩 Quiz", callback_data="menu|quiz"),
        types.InlineKeyboardButton("📚 Kitoblar", callback_data="section|books")
    )
    kb.row(
        types.InlineKeyboardButton("📰 Yangiliklar", callback_data="section|news"),
        types.InlineKeyboardButton("💻 IT va texnologiya", callback_data="section|tech")
    )
    kb.row(
        types.InlineKeyboardButton("🎮 O‘yinlar", callback_data="section|games"),
        types.InlineKeyboardButton("💡 Faktlar", callback_data="section|facts")
    )
    kb.row(
        types.InlineKeyboardButton("🧠 Mantiq", callback_data="section|logic"),
        types.InlineKeyboardButton("🎓 Ta’lim", callback_data="section|education")
    )
    kb.row(
        types.InlineKeyboardButton("📖 Lug‘at", callback_data="section|dictionary"),
        types.InlineKeyboardButton("🌍 Tarjimon", callback_data="tool|translate")
    )
    kb.row(
        types.InlineKeyboardButton("🔗 QR-kod", callback_data="tool|qr"),
        types.InlineKeyboardButton("✍️ Matn bezash", callback_data="tool|text")
    )
    kb.row(
        types.InlineKeyboardButton("🔐 Parol generatori", callback_data="tool|password"),
        types.InlineKeyboardButton("🧮 Kalkulyator", callback_data="tool|calculator")
    )
    kb.row(
        types.InlineKeyboardButton("⭐ Sevimlilar", callback_data="menu|favorites"),
        types.InlineKeyboardButton("🔎 Qidirish", callback_data="menu|search")
    )
    kb.row(types.InlineKeyboardButton("⚙️ Sozlamalar", callback_data="menu|settings"))
    if is_admin(uid):
        kb.row(types.InlineKeyboardButton("🛠 Admin panel", callback_data="admin|home"))
    return kb

def send_home(chat_id, uid, greeting=True):
    if greeting:
        msg = (
            "Assalomu alaykum! 👋\n\n"
            "Men <b>Foydali_bot 3.1</b> — bilim, ko‘ngilochar materiallar "
            "va kundalik foydali vositalar jamlangan botman.\n\n"
            "👇 Kerakli bo‘limni tanlang:"
        )
    else:
        msg = "🏠 <b>Bosh menyu</b>\nKerakli bo‘limni tanlang:"
    bot.send_message(
        chat_id, msg, reply_markup=main_keyboard(uid)
    )
    bot.send_message(chat_id, "✨ <b>Bo‘limlar va vositalar</b>",
                     reply_markup=home_inline_keyboard(uid))

def safe_send(chat_id, text, **kwargs):
    try:
        return bot.send_message(chat_id, text, **kwargs)
    except Exception:
        log.exception("send_message xatosi chat_id=%s", chat_id)
        return None

def section_key(label):
    return LABEL_TO_KEY.get(label)

# -------------------- SAFE CALCULATOR --------------------
_ALLOWED_BIN = (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow)
_ALLOWED_UNARY = (ast.UAdd, ast.USub)

def calc_node(node):
    if isinstance(node, ast.Expression):
        return calc_node(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _ALLOWED_BIN:
        left, right = calc_node(node.left), calc_node(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > 8:
            raise ValueError("Daraja juda katta.")
        value = {
            ast.Add: lambda: left + right, ast.Sub: lambda: left - right,
            ast.Mult: lambda: left * right, ast.Div: lambda: left / right,
            ast.FloorDiv: lambda: left // right, ast.Mod: lambda: left % right,
            ast.Pow: lambda: left ** right
        }[type(node.op)]()
        if not isinstance(value, (int, float)) or abs(value) > 10**15:
            raise ValueError("Natija juda katta.")
        return value
    if isinstance(node, ast.UnaryOp) and type(node.op) in _ALLOWED_UNARY:
        val = calc_node(node.operand)
        return val if isinstance(node.op, ast.UAdd) else -val
    raise ValueError("Faqat oddiy matematik amallar mumkin.")

def calculate(expression):
    expression = expression.replace("×", "*").replace("÷", "/").replace(",", ".").strip()
    if len(expression) > 100 or not re.fullmatch(r"[0-9+\-*/().% ]+", expression):
        raise ValueError("Ifodada ruxsat etilmagan belgi bor.")
    return calc_node(ast.parse(expression, mode="eval"))

# -------------------- QUIZ --------------------
QUIZ_CATEGORIES = ["Umumiy", "IT", "Kino", "Mantiq"]

def quiz_category_keyboard():
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.row(
        types.InlineKeyboardButton("🌐 Umumiy", callback_data="quizcat|Umumiy"),
        types.InlineKeyboardButton("💻 IT", callback_data="quizcat|IT")
    )
    kb.row(
        types.InlineKeyboardButton("🎬 Kino", callback_data="quizcat|Kino"),
        types.InlineKeyboardButton("🧠 Mantiq", callback_data="quizcat|Mantiq")
    )
    return kb

def start_quiz(chat_id, uid, category):
    with db_lock, db() as con:
        if category == "Umumiy":
            rows = con.execute(
                "SELECT * FROM questions WHERE category='Umumiy' ORDER BY RANDOM() LIMIT 100"
            ).fetchall()
        else:
            rows = con.execute(
                "SELECT * FROM questions WHERE category IN (?, 'Umumiy') ORDER BY RANDOM() LIMIT 100",
                (category,)
            ).fetchall()
    if len(rows) < 10:
        safe_send(chat_id, f"Bu kategoriyada hozircha 10 ta savol tayyor emas.\n"
                           f"Topilgan savollar: {len(rows)} ta.\nAdmin savollar qo‘shishi kerak.")
        return
    chosen = random.sample(rows, 10)
    quiz_sessions[uid] = {"items": [dict(x) for x in chosen], "index": 0,
                          "score": 0, "category": category}
    send_quiz_question(chat_id, uid)

def send_quiz_question(chat_id, uid):
    session = quiz_sessions.get(uid)
    if not session:
        return
    i = session["index"]
    if i >= len(session["items"]):
        score, category = session["score"], session["category"]
        with db_lock, db() as con:
            con.execute(
                "INSERT INTO quiz_results(user_id,category,score,total,created_at) VALUES(?,?,?,?,?)",
                (uid, category, score, 10, datetime.utcnow().isoformat())
            )
        quiz_sessions.pop(uid, None)
        kb = types.InlineKeyboardMarkup(row_width=2)
        kb.row(types.InlineKeyboardButton("🔁 Qayta ishlash", callback_data="quiz_restart|" + category),
               types.InlineKeyboardButton("🏆 TOP-10", callback_data="quiz_top"))
        bot.send_message(chat_id, f"🏁 <b>Test yakunlandi!</b>\n\nNatija: <b>{score}/10</b>",
                         reply_markup=kb)
        return
    q = session["items"][i]
    kb = types.InlineKeyboardMarkup(row_width=2)
    for letter in ("a", "b", "c", "d"):
        kb.add(types.InlineKeyboardButton(
            f"{letter.upper()}) {q[letter]}"[:60],
            callback_data=f"answer|{i}|{letter}"
        ))
    bot.send_message(chat_id, f"🧩 <b>{i+1}/10-savol</b>\n\n{html.escape(q['question'])}",
                     reply_markup=kb)

# -------------------- CONTENT --------------------
def send_content(chat_id, item):
    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton("⭐ Sevimlilarga qo‘shish",
                                       callback_data=f"fav|{item['id']}"))
    url = (item.get("url") or "").strip()
    if url.startswith(("https://", "http://")):
        kb.add(types.InlineKeyboardButton("🔗 Havolani ochish", url=url))
    caption = f"<b>{html.escape(item.get('title') or 'Nomsiz material')}</b>"
    if item.get("description"):
        caption += "\n\n" + html.escape(item["description"])
    file_id = item.get("file_id") or ""
    media_type = item.get("media_type") or ""
    try:
        if file_id:
            if media_type == "photo":
                bot.send_photo(chat_id, file_id, caption=caption, reply_markup=kb)
            elif media_type == "video":
                bot.send_video(chat_id, file_id, caption=caption, reply_markup=kb)
            else:
                bot.send_document(chat_id, file_id, caption=caption, reply_markup=kb)
        else:
            if url:
                caption += "\n\n" + html.escape(url)
            bot.send_message(chat_id, caption, reply_markup=kb, disable_web_page_preview=True)
    except Exception:
        log.exception("Kontent yuborish xatosi id=%s", item.get("id"))
        safe_send(chat_id, "Bu materialni yuborishda xatolik yuz berdi.")

def show_section(chat_id, uid, key):
    if key not in SECTIONS:
        safe_send(chat_id, "Bo‘lim topilmadi.")
        return
    with db_lock, db() as con:
        rows = con.execute(
            "SELECT * FROM content WHERE section=? ORDER BY id DESC LIMIT 20", (key,)
        ).fetchall()
    if not rows:
        bot.send_message(chat_id, f"<b>{SECTIONS[key]}</b>\n\nBu bo‘limda hozircha material yo‘q.",
                         reply_markup=main_keyboard(uid))
        return
    bot.send_message(chat_id, f"<b>{SECTIONS[key]}</b> — so‘nggi materiallar:")
    for row in rows:
        send_content(chat_id, dict(row))

def search_content(chat_id, query):
    query = query.strip()
    if not query:
        safe_send(chat_id, "Qidiruv matni bo‘sh bo‘lmasin.")
        return
    with db_lock, db() as con:
        rows = con.execute(
            "SELECT * FROM content WHERE title LIKE ? OR description LIKE ? ORDER BY id DESC LIMIT 20",
            (f"%{query}%", f"%{query}%")
        ).fetchall()
    if not rows:
        safe_send(chat_id, "🔍 Hech narsa topilmadi.")
    else:
        safe_send(chat_id, f"🔎 Topildi: {len(rows)} ta material.")
        for row in rows:
            send_content(chat_id, dict(row))

# -------------------- TOOLS --------------------
MONO_MAP = str.maketrans(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ",
    "𝚊𝚋𝚌𝚍𝚎𝚏𝚐𝚑𝚒𝚓𝚔𝚕𝚖𝚗𝚘𝚙𝚚𝚛𝚜𝚝𝚞𝚟𝚠𝚡𝚢𝚣𝙰𝙱𝙲𝙳𝙴𝙵𝙶𝙷𝙸𝙹𝙺𝙻𝙼𝙽𝙾𝙿𝚀𝚁𝚂𝚃𝚄𝚅𝚆𝚇𝚈𝚉"
)

def begin_tool(chat_id, uid, tool):
    prompts = {
        "translate": "🌍 Tarjima uchun matnni yuboring.\n\nFormat: <code>uz-en: Salom</code>\nMisol: <code>uz-ru: Assalomu alaykum</code>",
        "qr": "🔗 QR-kodga aylantiriladigan havola yoki matnni yuboring:",
        "text": "✍️ Bezatiladigan matnni yuboring:",
        "calculator": "🧮 Misolni yuboring. Masalan: <code>25*(4+2)</code>"
    }
    if tool == "password":
        password = "".join(
            random.SystemRandom().choice(string.ascii_letters + string.digits + "!@#$%&*?")
            for _ in range(18)
        )
        bot.send_message(chat_id, f"🔐 <b>Tasodifiy parol</b>\n<code>{password}</code>\n\n"
                         "Uni xavfsiz joyda saqlang va hech kimga yubormang.",
                         reply_markup=main_keyboard(uid))
        return
    user_states[uid] = {"step": tool}
    bot.send_message(chat_id, prompts.get(tool, "Matn yuboring:"), reply_markup=back_keyboard())

def translate_text(text):
    # MyMemory public endpoint: no API key required for modest personal use.
    match = re.match(r"^\s*([a-z]{2,3})\s*-\s*([a-z]{2,3})\s*:\s*(.+)$", text, re.I | re.S)
    if not match:
        raise ValueError("Format noto‘g‘ri. Masalan: uz-en: Salom dunyo")
    source, target, phrase = match.group(1).lower(), match.group(2).lower(), match.group(3).strip()
    if not phrase or len(phrase) > 450:
        raise ValueError("Matn 1–450 belgi oralig‘ida bo‘lishi kerak.")
    params = urllib.parse.urlencode({"q": phrase, "langpair": f"{source}|{target}"})
    url = "https://api.mymemory.translated.net/get?" + params
    req = urllib.request.Request(url, headers={"User-Agent": "FoydaliBot/3.1"})
    with urllib.request.urlopen(req, timeout=12) as response:
        data = json.loads(response.read().decode("utf-8"))
    translated = data.get("responseData", {}).get("translatedText", "")
    translated = html.unescape(translated).strip()
    if not translated:
        raise ValueError("Tarjima topilmadi. Til kodlarini tekshiring.")
    return translated

def process_tool(message, state):
    uid, chat_id = message.from_user.id, message.chat.id
    text = (message.text or "").strip()
    step = state["step"]
    if step == "calculator":
        result = calculate(text)
        bot.send_message(chat_id, f"🧮 Natija: <code>{html.escape(str(result))}</code>",
                         reply_markup=main_keyboard(uid))
    elif step == "decorate":
        if len(text) > 3500:
            raise ValueError("Matn juda uzun. 3500 belgidan qisqa yuboring.")
        result = f"✨ <b>Oddiy:</b>\n{html.escape(text)}\n\n<b>Monospace:</b>\n{html.escape(text.translate(MONO_MAP))}"
        bot.send_message(chat_id, result, reply_markup=main_keyboard(uid))
    elif step == "qr":
        if len(text) > 2500:
            raise ValueError("QR uchun matn juda uzun.")
        import qrcode
        image = qrcode.make(text)
        bio = BytesIO()
        bio.name = "foydali_qr.png"
        image.save(bio, "PNG")
        bio.seek(0)
        bot.send_photo(chat_id, bio, caption="✅ QR-kod tayyor.")
        bot.send_message(chat_id, "Bosh menyu:", reply_markup=main_keyboard(uid))
    elif step == "translate":
        translated = translate_text(text)
        bot.send_message(chat_id, f"🌍 <b>Tarjima natijasi</b>\n\n{html.escape(translated)}",
                         reply_markup=main_keyboard(uid))
    user_states.pop(uid, None)

# -------------------- ADMIN PANEL --------------------
def admin_keyboard():
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.row(
        types.InlineKeyboardButton("➕ Kontent qo‘shish", callback_data="admin|addcontent"),
        types.InlineKeyboardButton("➕ Quiz savoli", callback_data="admin|addquestion")
    )
    kb.row(
        types.InlineKeyboardButton("📚 Kontentlar", callback_data="admin|contents"),
        types.InlineKeyboardButton("🗑 Kontent o‘chirish", callback_data="admin|delete")
    )
    kb.row(
        types.InlineKeyboardButton("📊 Statistika", callback_data="admin|stats"),
        types.InlineKeyboardButton("👮 Adminlar", callback_data="admin|admins")
    )
    kb.row(types.InlineKeyboardButton("❓ Quiz savollari", callback_data="admin|questions"))
    kb.row(types.InlineKeyboardButton("🏠 Bosh menyu", callback_data="menu|home"))
    return kb

def admin_start(chat_id, uid):
    if not is_admin(uid):
        safe_send(chat_id, "⛔ Sizda admin huquqi yo‘q.")
        return
    bot.send_message(chat_id, "🛠 <b>Foydali_bot — boshqaruv paneli</b>\n"
                     "Kerakli amalni tanlang:", reply_markup=admin_keyboard())

def ask_admin_content(chat_id, uid):
    if not is_admin(uid):
        return
    user_states[uid] = {"step": "content_section"}
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    for key, label in SECTIONS.items():
        kb.add(types.KeyboardButton(label))
    kb.add(types.KeyboardButton("⬅️ Bekor qilish"))
    bot.send_message(chat_id, "📂 Kontent qaysi bo‘limga qo‘shilsin?", reply_markup=kb)

def ask_question(chat_id, uid):
    if not is_admin(uid):
        return
    user_states[uid] = {"step": "q_category"}
    bot.send_message(chat_id, "Quiz kategoriyasini yuboring: Umumiy, IT, Kino yoki Mantiq.\n"
                     "Bekor qilish: /cancel", reply_markup=back_keyboard())

def admin_stats(chat_id):
    with db_lock, db() as con:
        users = con.execute("SELECT COUNT(*) n FROM users").fetchone()["n"]
        contents = con.execute("SELECT COUNT(*) n FROM content").fetchone()["n"]
        questions = con.execute("SELECT COUNT(*) n FROM questions").fetchone()["n"]
        attempts = con.execute("SELECT COUNT(*) n FROM quiz_results").fetchone()["n"]
        admins = con.execute("SELECT COUNT(*) n FROM admins").fetchone()["n"]
    bot.send_message(chat_id,
        "📊 <b>Bot statistikasi</b>\n\n"
        f"👥 Foydalanuvchilar: <b>{users}</b>\n"
        f"📚 Kontentlar: <b>{contents}</b>\n"
        f"❓ Quiz savollari: <b>{questions}</b>\n"
        f"🧩 Quiz urinishlari: <b>{attempts}</b>\n"
        f"👮 Adminlar: <b>{admins}</b>"
    )

def admin_contents(chat_id):
    with db_lock, db() as con:
        rows = con.execute(
            "SELECT id,title,section FROM content ORDER BY id DESC LIMIT 30"
        ).fetchall()
    if not rows:
        safe_send(chat_id, "📚 Hozircha kontent yo‘q.")
        return
    lines = ["📚 <b>Oxirgi 30 ta kontent</b>"]
    for row in rows:
        label = SECTIONS.get(row["section"], row["section"])
        lines.append(f"#{row['id']} — {html.escape(row['title'])} ({html.escape(label)})")
    bot.send_message(chat_id, "\n".join(lines))

def admin_questions(chat_id):
    with db_lock, db() as con:
        counts = con.execute(
            "SELECT category,COUNT(*) n FROM questions GROUP BY category ORDER BY category"
        ).fetchall()
    lines = ["❓ <b>Quiz savollari</b>"]
    if counts:
        lines.extend(f"• {html.escape(row['category'])}: {row['n']} ta" for row in counts)
    else:
        lines.append("Hozircha savollar yo‘q.")
    bot.send_message(chat_id, "\n".join(lines))

def ask_delete_content(chat_id, uid):
    with db_lock, db() as con:
        rows = con.execute("SELECT id,title FROM content ORDER BY id DESC LIMIT 10").fetchall()
    if not rows:
        safe_send(chat_id, "O‘chirish uchun kontent topilmadi.")
        return
    kb = types.InlineKeyboardMarkup(row_width=1)
    for row in rows:
        kb.add(types.InlineKeyboardButton(
            f"🗑 #{row['id']} {row['title'][:35]}",
            callback_data=f"admin_delcontent|{row['id']}"
        ))
    bot.send_message(chat_id, "O‘chiriladigan kontentni tanlang:", reply_markup=kb)

def handle_admin_state(message, state):
    uid, chat_id = message.from_user.id, message.chat.id
    text = (message.text or "").strip()
    step = state["step"]
    if step.startswith("content_") and not is_admin(uid):
        user_states.pop(uid, None)
        safe_send(chat_id, "Admin huquqi talab qilinadi.")
        return True
    if step == "content_section":
        key = section_key(text)
        if not key:
            safe_send(chat_id, "Ro‘yxatdan bo‘lim tanlang.")
            return True
        state.update(step="content_title", section=key)
        safe_send(chat_id, "Kontent nomini yuboring:")
    elif step == "content_title":
        if not text:
            safe_send(chat_id, "Nom bo‘sh bo‘lmasin.")
            return True
        state.update(step="content_description", title=text[:180])
        safe_send(chat_id, "Qisqa tavsif yuboring. Kerak bo‘lmasa - yuboring:")
    elif step == "content_description":
        state.update(step="content_url", description="" if text == "-" else text[:1000])
        safe_send(chat_id, "Havola (https:// yoki http://) yuboring.\nMedia fayl bo‘lsa /skip yozing:")
    elif step == "content_url":
        if text == "/skip":
            state.update(step="content_file")
            safe_send(chat_id, "Endi video, rasm yoki hujjat yuboring:")
            return True
        if not text.startswith(("https://", "http://")):
            safe_send(chat_id, "Havola http:// yoki https:// bilan boshlanishi kerak. Yoki /skip yozing.")
            return True
        with db_lock, db() as con:
            con.execute(
                "INSERT INTO content(section,title,description,url,file_id,created_at) VALUES(?,?,?,?,?,?)",
                (state["section"], state["title"], state["description"], text, "",
                 datetime.utcnow().isoformat())
            )
        user_states.pop(uid, None)
        bot.send_message(chat_id, "✅ Kontent muvaffaqiyatli saqlandi.", reply_markup=main_keyboard(uid))
    elif step == "content_file":
        file_id, media_type = None, ""
        if message.content_type == "video":
            file_id, media_type = message.video.file_id, "video"
        elif message.content_type == "photo":
            file_id, media_type = message.photo[-1].file_id, "photo"
        elif message.content_type == "document":
            file_id, media_type = message.document.file_id, "document"
        if not file_id:
            safe_send(chat_id, "Iltimos, video, rasm yoki hujjat yuboring.")
            return True
        with db_lock, db() as con:
            con.execute(
                "INSERT INTO content(section,title,description,url,file_id,created_at,media_type) VALUES(?,?,?,?,?,?,?)",
                (state["section"], state["title"], state["description"], "", file_id,
                 datetime.utcnow().isoformat(), media_type)
            )
        user_states.pop(uid, None)
        bot.send_message(chat_id, "✅ Media kontent saqlandi.", reply_markup=main_keyboard(uid))
    elif step == "q_category":
        if text not in QUIZ_CATEGORIES:
            safe_send(chat_id, "Kategoriyani to‘g‘ri kiriting: Umumiy, IT, Kino yoki Mantiq.")
            return True
        state.update(step="q_text", category=text)
        safe_send(chat_id, "Savol matnini yuboring:")
    elif step == "q_text":
        state.update(step="q_a", question=text[:1000])
        safe_send(chat_id, "A javob:")
    elif step == "q_a":
        state.update(step="q_b", a=text[:300])
        safe_send(chat_id, "B javob:")
    elif step == "q_b":
        state.update(step="q_c", b=text[:300])
        safe_send(chat_id, "C javob:")
    elif step == "q_c":
        state.update(step="q_d", c=text[:300])
        safe_send(chat_id, "D javob:")
    elif step == "q_d":
        state.update(step="q_correct", d=text[:300])
        safe_send(chat_id, "To‘g‘ri javob harfini yuboring: A, B, C yoki D")
    elif step == "q_correct":
        correct = text.lower()
        if correct not in ("a", "b", "c", "d"):
            safe_send(chat_id, "Faqat A, B, C yoki D kiriting.")
            return True
        state.update(step="q_explanation", correct=correct)
        safe_send(chat_id, "Izoh yuboring yoki - yozing:")
    elif step == "q_explanation":
        with db_lock, db() as con:
            con.execute("""
            INSERT INTO questions(category,question,a,b,c,d,correct,explanation)
            VALUES(?,?,?,?,?,?,?,?)
            """, (state["category"], state["question"], state["a"], state["b"],
                  state["c"], state["d"], state["correct"], "" if text == "-" else text[:700]))
        user_states.pop(uid, None)
        bot.send_message(chat_id, "✅ Quiz savoli saqlandi.", reply_markup=main_keyboard(uid))
    return True

# -------------------- MESSAGE HANDLERS --------------------
@bot.message_handler(commands=["start"])
def start(message):
    touch_user(message.from_user)
    user_states.pop(message.from_user.id, None)
    send_home(message.chat.id, message.from_user.id)

@bot.message_handler(commands=["id"])
def get_id(message):
    touch_user(message.from_user)
    bot.reply_to(message, f"🆔 Telegram ID: <code>{message.from_user.id}</code>")

@bot.message_handler(commands=["ping"])
def ping(message):
    bot.reply_to(message, "🏓 Pong! Bot ishlayapti.")

@bot.message_handler(commands=["help"])
def help_cmd(message):
    bot.reply_to(message,
        "/start — bosh menyu\n/id — Telegram ID\n/ping — bot holati\n"
        "/cancel — joriy amalni bekor qilish\n\n"
        "Qo‘shimcha bo‘limlar /start menyusidagi inline tugmalarda."
    )

@bot.message_handler(commands=["cancel"])
def cancel(message):
    user_states.pop(message.from_user.id, None)
    bot.send_message(message.chat.id, "Bekor qilindi.", reply_markup=main_keyboard(message.from_user.id))

@bot.message_handler(commands=["addadmin"])
def add_admin(message):
    if message.from_user.id != OWNER_ID:
        bot.reply_to(message, "Faqat bot egasi.")
        return
    parts = (message.text or "").split()
    if len(parts) != 2 or not parts[1].isdigit():
        bot.reply_to(message, "Foydalanish: /addadmin 123456789")
        return
    with db_lock, db() as con:
        con.execute("INSERT OR IGNORE INTO admins(user_id,added_at) VALUES(?,?)",
                    (int(parts[1]), datetime.utcnow().isoformat()))
    bot.reply_to(message, "✅ Admin qo‘shildi.")

@bot.message_handler(commands=["deladmin"])
def del_admin(message):
    if message.from_user.id != OWNER_ID:
        bot.reply_to(message, "Faqat bot egasi.")
        return
    parts = (message.text or "").split()
    if len(parts) != 2 or not parts[1].isdigit():
        bot.reply_to(message, "Foydalanish: /deladmin 123456789")
        return
    target = int(parts[1])
    if target == OWNER_ID:
        bot.reply_to(message, "Bot egasini o‘chirib bo‘lmaydi.")
        return
    with db_lock, db() as con:
        con.execute("DELETE FROM admins WHERE user_id=?", (target,))
    bot.reply_to(message, "✅ Admin o‘chirildi.")

@bot.message_handler(
    func=lambda m: bool(m.from_user and m.from_user.id in user_states),
    content_types=["text", "photo", "video", "document"]
)
def state_handler(message):
    uid = message.from_user.id
    state = user_states.get(uid)
    if not state:
        return
    try:
        if message.content_type != "text" and state.get("step") != "content_file":
            safe_send(message.chat.id, "Iltimos, matn yuboring yoki /cancel yozing.")
            return
        text = (message.text or "").strip()
        if text in ("⬅️ Bekor qilish", "/cancel"):
            user_states.pop(uid, None)
            bot.send_message(message.chat.id, "Bekor qilindi.", reply_markup=main_keyboard(uid))
            return
        if state["step"] in ("search", "calculator", "decorate", "qr", "translate"):
            if message.content_type != "text":
                safe_send(message.chat.id, "Iltimos, matn yuboring.")
                return
            if state["step"] == "search":
                user_states.pop(uid, None)
                search_content(message.chat.id, text)
            else:
                process_tool(message, state)
            return
        handle_admin_state(message, state)
    except Exception as exc:
        log.exception("State handler xatosi")
        user_states.pop(uid, None)
        safe_send(message.chat.id, f"Xatolik: {html.escape(str(exc))[:250]}\n/start ni bosing.")

@bot.message_handler(content_types=["text"])
def text_handler(message):
    try:
        touch_user(message.from_user)
        uid, chat_id = message.from_user.id, message.chat.id
        text = (message.text or "").strip()
        if text.startswith("/"):
            return
        if text == "⬅️ Bosh menyu":
            user_states.pop(uid, None)
            send_home(chat_id, uid, False)
            return
        if text == "👤 Profil":
            with db_lock, db() as con:
                row = con.execute("SELECT joined_at FROM users WHERE user_id=?", (uid,)).fetchone()
                count = con.execute(
                    "SELECT COUNT(*) n FROM quiz_results WHERE user_id=?", (uid,)
                ).fetchone()["n"]
            joined = row["joined_at"][:10] if row and row["joined_at"] else "-"
            bot.send_message(chat_id,
                f"👤 <b>Profil</b>\n\n🆔 ID: <code>{uid}</code>\n"
                f"🧩 Quiz urinishlari: <b>{count}</b>\n📅 Ro‘yxatdan o‘tgan: {joined}",
                reply_markup=main_keyboard(uid))
            return
        key = section_key(text)
        if key:
            show_section(chat_id, uid, key)
            return
        bot.send_message(chat_id, "Menyudan bo‘lim tanlang yoki /start buyrug‘ini yuboring.",
                         reply_markup=main_keyboard(uid))
    except Exception:
        log.exception("Text handler xatosi")
        safe_send(message.chat.id, "Kutilmagan xatolik. Iltimos, /start ni bosing.")

# -------------------- CALLBACKS --------------------
@bot.callback_query_handler(func=lambda c: True)
def callback_handler(call):
    try:
        uid = call.from_user.id
        chat_id = call.message.chat.id if call.message else uid
        data = call.data or ""

        if data == "menu|home":
            bot.answer_callback_query(call.id)
            send_home(chat_id, uid, False)
            return
        if data == "menu|quiz":
            bot.answer_callback_query(call.id)
            bot.send_message(chat_id, "🧩 <b>Quiz kategoriyasini tanlang:</b>",
                             reply_markup=quiz_category_keyboard())
            return
        if data == "menu|favorites":
            bot.answer_callback_query(call.id)
            with db_lock, db() as con:
                rows = con.execute("""
                    SELECT c.* FROM content c JOIN favorites f ON c.id=f.content_id
                    WHERE f.user_id=? ORDER BY c.id DESC LIMIT 30
                """, (uid,)).fetchall()
            if not rows:
                safe_send(chat_id, "⭐ Sevimlilar ro‘yxati hozircha bo‘sh.")
            else:
                for row in rows:
                    send_content(chat_id, dict(row))
            return
        if data == "menu|search":
            user_states[uid] = {"step": "search"}
            bot.answer_callback_query(call.id)
            bot.send_message(chat_id, "🔎 Qidiriladigan nomni yuboring:", reply_markup=back_keyboard())
            return
        if data == "menu|settings":
            bot.answer_callback_query(call.id)
            safe_send(chat_id, "⚙️ <b>Sozlamalar</b>\nTil: 🇺🇿 O‘zbekcha")
            return
        if data.startswith("section|"):
            key = data.split("|", 1)[1]
            bot.answer_callback_query(call.id)
            show_section(chat_id, uid, key)
            return
        if data.startswith("tool|"):
            tool = data.split("|", 1)[1]
            if tool not in UTILITY_KEYS:
                bot.answer_callback_query(call.id, "Bu vosita mavjud emas.")
                return
            bot.answer_callback_query(call.id)
            begin_tool(chat_id, uid, tool)
            return
        if data.startswith("quizcat|"):
            category = data.split("|", 1)[1]
            if category not in QUIZ_CATEGORIES:
                bot.answer_callback_query(call.id, "Kategoriya noto‘g‘ri.")
                return
            bot.answer_callback_query(call.id, "Quiz boshlanmoqda...")
            start_quiz(chat_id, uid, category)
            return
        if data.startswith("quiz_restart|"):
            category = data.split("|", 1)[1]
            bot.answer_callback_query(call.id)
            start_quiz(chat_id, uid, category)
            return
        if data == "quiz_top":
            with db_lock, db() as con:
                rows = con.execute("""
                    SELECT user_id, MAX(score) score FROM quiz_results
                    GROUP BY user_id ORDER BY score DESC LIMIT 10
                """).fetchall()
            lines = ["🏆 <b>TOP-10</b>"]
            for i, row in enumerate(rows, 1):
                lines.append(f"{i}. ID <code>{row['user_id']}</code> — {row['score']}/10")
            bot.answer_callback_query(call.id)
            bot.send_message(chat_id, "\n".join(lines))
            return
        if data.startswith("answer|"):
            parts = data.split("|")
            if len(parts) != 3:
                bot.answer_callback_query(call.id, "Javob noto‘g‘ri.")
                return
            idx, answer = int(parts[1]), parts[2]
            session = quiz_sessions.get(uid)
            if not session or session["index"] != idx:
                bot.answer_callback_query(call.id, "Bu savol muddati tugagan.")
                return
            q = session["items"][idx]
            if answer == q["correct"].lower():
                session["score"] += 1
                response = "✅ To‘g‘ri!"
            else:
                response = f"❌ Noto‘g‘ri. To‘g‘ri javob: {q['correct'].upper()}"
            if q.get("explanation"):
                response += "\n" + q["explanation"]
            session["index"] += 1
            bot.answer_callback_query(call.id, response[:190])
            try:
                bot.edit_message_reply_markup(chat_id, call.message.message_id, reply_markup=None)
            except Exception:
                pass
            send_quiz_question(chat_id, uid)
            return
        if data.startswith("fav|"):
            content_id = int(data.split("|", 1)[1])
            with db_lock, db() as con:
                exists = con.execute("SELECT 1 FROM content WHERE id=?", (content_id,)).fetchone()
                if not exists:
                    bot.answer_callback_query(call.id, "Kontent topilmadi.")
                    return
                con.execute(
                    "INSERT OR IGNORE INTO favorites(user_id,content_id) VALUES(?,?)",
                    (uid, content_id)
                )
            bot.answer_callback_query(call.id, "Sevimlilarga qo‘shildi ⭐")
            return
        if data.startswith("admin|") or data.startswith("admin_delcontent|"):
            if not is_admin(uid):
                bot.answer_callback_query(call.id, "Ruxsat yo‘q.", show_alert=True)
                return
            if data == "admin|home":
                bot.answer_callback_query(call.id)
                admin_start(chat_id, uid)
            elif data == "admin|addcontent":
                bot.answer_callback_query(call.id)
                ask_admin_content(chat_id, uid)
            elif data == "admin|addquestion":
                bot.answer_callback_query(call.id)
                ask_question(chat_id, uid)
            elif data == "admin|stats":
                bot.answer_callback_query(call.id)
                admin_stats(chat_id)
            elif data == "admin|contents":
                bot.answer_callback_query(call.id)
                admin_contents(chat_id)
            elif data == "admin|questions":
                bot.answer_callback_query(call.id)
                admin_questions(chat_id)
            elif data == "admin|admins":
                with db_lock, db() as con:
                    rows = con.execute("SELECT user_id FROM admins ORDER BY user_id").fetchall()
                bot.answer_callback_query(call.id)
                safe_send(chat_id, "👮 <b>Admin IDlar</b>\n" +
                          "\n".join(str(r["user_id"]) for r in rows) +
                          "\n\nQo‘shish: <code>/addadmin ID</code>\nO‘chirish: <code>/deladmin ID</code>")
            elif data == "admin|delete":
                bot.answer_callback_query(call.id)
                ask_delete_content(chat_id, uid)
            elif data.startswith("admin_delcontent|"):
                content_id = int(data.split("|", 1)[1])
                with db_lock, db() as con:
                    con.execute("DELETE FROM content WHERE id=?", (content_id,))
                    con.execute("DELETE FROM favorites WHERE content_id=?", (content_id,))
                bot.answer_callback_query(call.id, "Kontent o‘chirildi.")
                safe_send(chat_id, f"🗑 #{content_id} kontent o‘chirildi.")
            return
        bot.answer_callback_query(call.id)
    except Exception:
        log.exception("Callback xatosi")
        try:
            bot.answer_callback_query(call.id, "Xatolik yuz berdi.")
        except Exception:
            pass

# -------------------- WEBHOOK --------------------
@app.get("/")
def index():
    return "Foydali_bot 3.1 is running", 200

@app.get("/health")
def health():
    return jsonify(status="ok", bot="Foydali_bot", version="3.1",
                   time=datetime.utcnow().isoformat()), 200

@app.post("/webhook")
def webhook():
    if WEBHOOK_SECRET:
        supplied = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
        if supplied != WEBHOOK_SECRET:
            return "forbidden", 403
    try:
        payload = request.get_json(silent=True)
        if not payload:
            return "empty", 400
        update = telebot.types.Update.de_json(json.dumps(payload))
        bot.process_new_updates([update])
        return "ok", 200
    except Exception:
        log.exception("Webhook update processing xatosi")
        return "error", 500

def configure_webhook():
    url = BASE_URL + "/webhook"
    try:
        info = bot.get_webhook_info()
        if info.url != url:
            bot.remove_webhook()
            time.sleep(1)
            bot.set_webhook(
                url=url,
                drop_pending_updates=False,
                secret_token=WEBHOOK_SECRET if WEBHOOK_SECRET else None
            )
        me = bot.get_me()
        log.info("Telegram bot ulandi: @%s (id=%s)", me.username, me.id)
        log.info("Webhook manzili: %s", url)
        log.info("Joriy webhook: %s", bot.get_webhook_info().url)
    except Exception:
        log.exception("Webhook sozlashda xatolik")
        raise

configure_webhook()

if __name__ == "__main__":
    port = int(os.getenv("PORT", "10000"))
    app.run(host="0.0.0.0", port=port)

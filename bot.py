# -*- coding: utf-8 -*-
"""
Foydali_bot 3.0 — Telegram utility, learning and entertainment bot.
Webhook deployment for Render.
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
from datetime import datetime
from urllib.parse import urlparse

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

# -------------------- BOT / DATABASE --------------------
app = Flask(__name__)
bot = telebot.TeleBot(BOT_TOKEN, threaded=False, parse_mode="HTML")
db_lock = threading.RLock()

def db():
    conn = sqlite3.connect(DB_PATH, timeout=30, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn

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
        con.execute("INSERT OR IGNORE INTO admins(user_id, added_at) VALUES(?,?)",
                    (OWNER_ID, datetime.utcnow().isoformat()))

init_db()

SECTIONS = {
    "movies": "🎬 Kinolar", "cartoons": "🎨 Multfilmlar",
    "series": "📺 Seriallar", "anime": "🦸 Anime",
    "games": "🎮 O‘yinlar", "quiz": "🧩 Quiz",
    "books": "📚 Kitoblar", "news": "📰 Yangiliklar",
    "tech": "💻 IT va texnologiya", "facts": "💡 Qiziqarli faktlar",
    "logic": "🧠 Mantiqiy savollar", "dictionary": "📖 Lug‘at",
    "education": "🎓 Ta’lim", "translate": "🌍 Tarjimon",
    "qr": "🔗 QR-kod yaratish", "text": "✍️ Matn bezash",
    "password": "🔐 Parol generatori", "calculator": "🧮 Kalkulyator"
}
LABEL_TO_KEY = {v: k for k, v in SECTIONS.items()}
user_states = {}
quiz_sessions = {}

def is_admin(uid):
    with db_lock, db() as con:
        return con.execute("SELECT 1 FROM admins WHERE user_id=?", (uid,)).fetchone() is not None

def touch_user(user):
    now = datetime.utcnow().isoformat()
    with db_lock, db() as con:
        con.execute("""INSERT INTO users(user_id,username,first_name,joined_at,last_seen)
        VALUES(?,?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET
        username=excluded.username, first_name=excluded.first_name,
        last_seen=excluded.last_seen""",
        (user.id, user.username or "", user.first_name or "", now, now))

def main_keyboard(uid):
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    buttons = [types.KeyboardButton(v) for v in SECTIONS.values()]
    kb.add(*buttons)
    kb.row("👤 Profil", "⭐ Sevimlilar")
    kb.row("🔎 Qidirish", "⚙️ Sozlamalar")
    if is_admin(uid):
        kb.row("🛠 Admin panel")
    return kb

def back_keyboard():
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    kb.add(types.KeyboardButton("⬅️ Bosh menyu"))
    return kb

def section_key(text):
    return LABEL_TO_KEY.get(text)

def send_home(chat_id, uid, greeting=True):
    msg = ("Assalomu alaykum! 👋\n\n"
           "Men <b>Foydali_bot 3.0</b> — ko‘ngilochar, bilim va foydali "
           "vositalar jamlangan botman.\n\nKerakli bo‘limni tanlang:")
    bot.send_message(chat_id, msg if greeting else "🏠 Bosh menyu:", reply_markup=main_keyboard(uid))

def safe_send(chat_id, text, **kwargs):
    try:
        return bot.send_message(chat_id, text, **kwargs)
    except Exception:
        log.exception("send_message xatosi chat_id=%s", chat_id)
        return None

# -------------------- SAFE CALCULATOR --------------------
_ALLOWED_BIN = (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow)
_ALLOWED_UNARY = (ast.UAdd, ast.USub)

def calc_node(node):
    if isinstance(node, ast.Expression):
        return calc_node(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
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
        if abs(value) > 10**15:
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
def quiz_category_keyboard():
    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton("🌐 Umumiy", callback_data="quizcat|Umumiy"))
    kb.add(types.InlineKeyboardButton("💻 IT", callback_data="quizcat|IT"))
    kb.add(types.InlineKeyboardButton("🎬 Kino", callback_data="quizcat|Kino"))
    kb.add(types.InlineKeyboardButton("🧠 Mantiq", callback_data="quizcat|Mantiq"))
    return kb

def start_quiz(chat_id, uid, category):
    with db_lock, db() as con:
        rows = con.execute("SELECT * FROM questions WHERE category=? OR category='Umumiy'",
                           (category,)).fetchall()
    if len(rows) < 10:
        safe_send(chat_id, f"Bu bo‘limda hozircha 10 ta savol tayyor emas. "
                           f"Admin savollar qo‘shishi kerak. (Topildi: {len(rows)})")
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
        score = session["score"]
        category = session["category"]
        with db_lock, db() as con:
            con.execute("INSERT INTO quiz_results(user_id,category,score,total,created_at) VALUES(?,?,?,?,?)",
                        (uid, category, score, 10, datetime.utcnow().isoformat()))
        quiz_sessions.pop(uid, None)
        kb = types.InlineKeyboardMarkup()
        kb.add(types.InlineKeyboardButton("🔁 Qayta ishlash", callback_data="quiz_restart|" + category))
        kb.add(types.InlineKeyboardButton("🏆 TOP-10", callback_data="quiz_top"))
        bot.send_message(chat_id, f"🏁 <b>Test yakunlandi!</b>\nNatija: <b>{score}/10</b>",
                         reply_markup=kb)
        return
    q = session["items"][i]
    kb = types.InlineKeyboardMarkup(row_width=2)
    for letter in ("a", "b", "c", "d"):
        kb.add(types.InlineKeyboardButton(f"{letter.upper()}) {q[letter]}",
                                           callback_data=f"answer|{i}|{letter}"))
    bot.send_message(chat_id, f"🧩 <b>{i+1}/10-savol</b>\n\n{html.escape(q['question'])}",
                     reply_markup=kb)

# -------------------- ADMIN --------------------
def admin_keyboard():
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(types.InlineKeyboardButton("➕ Kontent qo‘shish", callback_data="adm_addcontent"),
           types.InlineKeyboardButton("➕ Quiz savoli", callback_data="adm_addquestion"))
    kb.add(types.InlineKeyboardButton("📚 Kontentlar", callback_data="adm_contents"),
           types.InlineKeyboardButton("📊 Statistika", callback_data="adm_stats"))
    kb.add(types.InlineKeyboardButton("👮 Adminlar", callback_data="adm_admins"))
    return kb

def admin_start(message):
    if not is_admin(message.from_user.id):
        bot.reply_to(message, "⛔ Sizda admin huquqi yo‘q.")
        return
    bot.send_message(message.chat.id, "🛠 <b>Admin panel</b>", reply_markup=admin_keyboard())

def ask_admin_content(message):
    user_states[message.from_user.id] = {"step": "content_section"}
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    for key, label in SECTIONS.items():
        if key != "quiz" and key not in ("translate", "qr", "text", "password", "calculator"):
            kb.add(types.KeyboardButton(label))
    kb.add(types.KeyboardButton("⬅️ Bekor qilish"))
    bot.send_message(message.chat.id, "Kontent qaysi bo‘limga qo‘shilsin?", reply_markup=kb)

def ask_question(message):
    user_states[message.from_user.id] = {"step": "q_category"}
    bot.send_message(message.chat.id,
        "Savol kategoriyasini yuboring: Umumiy, IT, Kino yoki Mantiq.\nBekor qilish uchun /cancel")

def handle_state(message):
    uid, chat_id = message.from_user.id, message.chat.id
    state = user_states.get(uid)
    if not state:
        return False
    text = (message.text or "").strip()
    if text in ("⬅️ Bekor qilish", "/cancel"):
        user_states.pop(uid, None)
        bot.send_message(chat_id, "Bekor qilindi.", reply_markup=main_keyboard(uid))
        return True
    step = state.get("step")
    if step == "search":
        user_states.pop(uid, None)
        with db_lock, db() as con:
            rows = con.execute("SELECT * FROM content WHERE title LIKE ? OR description LIKE ? LIMIT 20",
                               (f"%{text}%", f"%{text}%")).fetchall()
        if not rows: bot.send_message(chat_id, "🔍 Hech narsa topilmadi.")
        else:
            for row in rows: send_content(chat_id, dict(row))
        return True
    if step == "calculator":
        try: result = calculate(text)
        except Exception as e: result = f"Xato: {e}"
        bot.send_message(chat_id, f"🧮 Natija: <code>{result}</code>", reply_markup=main_keyboard(uid))
        user_states.pop(uid, None); return True
    if step == "decorate":
        mapping = str.maketrans("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ",
                                "𝚊𝚋𝚌𝚍𝚎𝚏𝚐𝚑𝚒𝚓𝚔𝚕𝚖𝚗𝚘𝚙𝚚𝚛𝚜𝚝𝚞𝚟𝚠𝚡𝚢𝚣𝙰𝙱𝙲𝙳𝙴𝙵𝙶𝙷𝙸𝙹𝙺𝙻𝙼𝙽𝙾𝙿𝚀𝚁𝚂𝚃𝚄𝚅𝚆𝚇𝚈𝚉")
        bot.send_message(chat_id, f"✨ {html.escape(text)}\\n\\n𝙼𝚘𝚗𝚘: {html.escape(text.translate(mapping))}",
                         reply_markup=main_keyboard(uid))
        user_states.pop(uid, None); return True
    if step == "qr":
        try:
            import qrcode
            from io import BytesIO
            img = qrcode.make(text)
            bio = BytesIO(); bio.name = "qr.png"; img.save(bio, "PNG"); bio.seek(0)
            bot.send_photo(chat_id, bio, caption="✅ QR-kod tayyor.")
        except Exception:
            log.exception("QR yaratish xatosi")
            bot.send_message(chat_id, "QR yaratishda xatolik.")
        user_states.pop(uid, None); return True
    if step == "content_section":
        key = section_key(text)
        if not key:
            bot.send_message(chat_id, "Ro‘yxatdan bo‘lim tanlang.")
            return True
        state.update(step="content_title", section=key)
        bot.send_message(chat_id, "Kontent nomini yuboring:")
    elif step == "content_title":
        state.update(step="content_description", title=text)
        bot.send_message(chat_id, "Qisqa tavsif yuboring. Kerak bo‘lmasa - yuboring:")
    elif step == "content_description":
        state.update(step="content_url", description="" if text == "-" else text)
        bot.send_message(chat_id, "Havola (URL) yuboring. Fayl bo‘lsa /skip yozing:")
    elif step == "content_url":
        if text == "/skip":
            state["url"] = ""
            state["step"] = "content_file"
            bot.send_message(chat_id, "Endi media faylni (video, rasm yoki hujjat) yuboring:")
        else:
            state["url"] = text
            with db_lock, db() as con:
                con.execute("INSERT INTO content(section,title,description,url,created_at) VALUES(?,?,?,?,?)",
                            (state["section"], state["title"], state["description"], text,
                             datetime.utcnow().isoformat()))
            user_states.pop(uid, None)
            bot.send_message(chat_id, "✅ Kontent saqlandi.", reply_markup=main_keyboard(uid))
    elif step == "content_file":
        file_id = None
        if message.content_type == "video":
            file_id = message.video.file_id
        elif message.content_type == "photo":
            file_id = message.photo[-1].file_id
        elif message.content_type == "document":
            file_id = message.document.file_id
        if not file_id:
            bot.send_message(chat_id, "Video, rasm yoki hujjat yuboring.")
            return True
        with db_lock, db() as con:
            con.execute("INSERT INTO content(section,title,description,url,file_id,created_at) VALUES(?,?,?,?,?,?)",
                        (state["section"], state["title"], state["description"], "", file_id,
                         datetime.utcnow().isoformat()))
        user_states.pop(uid, None)
        bot.send_message(chat_id, "✅ Media kontent saqlandi.", reply_markup=main_keyboard(uid))
    elif step == "q_category":
        if text not in ("Umumiy", "IT", "Kino", "Mantiq"):
            bot.send_message(chat_id, "Kategoriyani to‘g‘ri kiriting.")
            return True
        state.update(step="q_text", category=text)
        bot.send_message(chat_id, "Savol matnini yuboring:")
    elif step == "q_text":
        state.update(step="q_a", question=text)
        bot.send_message(chat_id, "A javob:")
    elif step == "q_a":
        state.update(step="q_b", a=text); bot.send_message(chat_id, "B javob:")
    elif step == "q_b":
        state.update(step="q_c", b=text); bot.send_message(chat_id, "C javob:")
    elif step == "q_c":
        state.update(step="q_d", c=text); bot.send_message(chat_id, "D javob:")
    elif step == "q_d":
        state.update(step="q_correct", d=text)
        bot.send_message(chat_id, "To‘g‘ri javob harfini yuboring: A, B, C yoki D")
    elif step == "q_correct":
        correct = text.lower()
        if correct not in ("a", "b", "c", "d"):
            bot.send_message(chat_id, "Faqat A, B, C yoki D kiriting.")
            return True
        state["correct"] = correct
        state["step"] = "q_explanation"
        bot.send_message(chat_id, "Izoh yuboring yoki - yozing:")
    elif step == "q_explanation":
        with db_lock, db() as con:
            con.execute("""INSERT INTO questions(category,question,a,b,c,d,correct,explanation)
            VALUES(?,?,?,?,?,?,?,?)""",
            (state["category"], state["question"], state["a"], state["b"],
             state["c"], state["d"], state["correct"], "" if text == "-" else text))
        user_states.pop(uid, None)
        bot.send_message(chat_id, "✅ Quiz savoli saqlandi.", reply_markup=main_keyboard(uid))
    return True

# -------------------- HANDLERS --------------------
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
    bot.reply_to(message, "/start — menyu\n/id — ID\n/ping — tekshirish\n/cancel — amalni bekor qilish")

@bot.message_handler(commands=["cancel"])
def cancel(message):
    user_states.pop(message.from_user.id, None)
    bot.send_message(message.chat.id, "Bekor qilindi.", reply_markup=main_keyboard(message.from_user.id))

@bot.message_handler(func=lambda m: m.from_user and m.text and m.from_user.id in user_states, content_types=["text", "photo", "video", "document"])
def state_handler(message):
    try:
        handle_state(message)
    except Exception:
        log.exception("State handler xatosi")
        user_states.pop(message.from_user.id, None)
        safe_send(message.chat.id, "Xatolik yuz berdi. /start ni bosing.")

@bot.message_handler(content_types=["text"])
def text_handler(message):
    try:
        touch_user(message.from_user)
        uid, chat_id = message.from_user.id, message.chat.id
        text = (message.text or "").strip()
        # Admin buyruqlari umumiy matn handleridan oldin shu yerda bajariladi.
        if text.startswith("/addadmin"):
            if uid != OWNER_ID:
                bot.reply_to(message, "Faqat bot egasi."); return
            parts = text.split()
            if len(parts) != 2 or not parts[1].isdigit():
                bot.reply_to(message, "Foydalanish: /addadmin 123456789"); return
            with db_lock, db() as con:
                con.execute("INSERT OR IGNORE INTO admins(user_id,added_at) VALUES(?,?)",
                            (int(parts[1]), datetime.utcnow().isoformat()))
            bot.reply_to(message, "✅ Admin qo‘shildi."); return
        if text.startswith("/deladmin"):
            if uid != OWNER_ID:
                bot.reply_to(message, "Faqat bot egasi."); return
            parts = text.split()
            if len(parts) != 2 or not parts[1].isdigit():
                bot.reply_to(message, "Foydalanish: /deladmin 123456789"); return
            target = int(parts[1])
            if target == OWNER_ID:
                bot.reply_to(message, "Bot egasini o‘chirib bo‘lmaydi."); return
            with db_lock, db() as con:
                con.execute("DELETE FROM admins WHERE user_id=?", (target,))
            bot.reply_to(message, "✅ Admin o‘chirildi."); return
        if text.startswith("/"):
            return
        if text == "⬅️ Bosh menyu":
            user_states.pop(uid, None); send_home(chat_id, uid, False); return
        if text == "🛠 Admin panel":
            admin_start(message); return
        if text == "👤 Profil":
            with db_lock, db() as con:
                row = con.execute("SELECT joined_at FROM users WHERE user_id=?", (uid,)).fetchone()
                count = con.execute("SELECT COUNT(*) n FROM quiz_results WHERE user_id=?", (uid,)).fetchone()["n"]
            bot.send_message(chat_id, f"👤 <b>Profil</b>\nID: <code>{uid}</code>\n"
                             f"Quiz urinishlari: {count}\nRo‘yxatdan o‘tgan: {row['joined_at'][:10] if row else '-'}",
                             reply_markup=main_keyboard(uid)); return
        if text == "⭐ Sevimlilar":
            with db_lock, db() as con:
                rows = con.execute("""SELECT c.* FROM content c JOIN favorites f
                ON c.id=f.content_id WHERE f.user_id=? ORDER BY c.id DESC LIMIT 30""", (uid,)).fetchall()
            if not rows: bot.send_message(chat_id, "Hozircha sevimlilar bo‘sh.")
            else:
                for row in rows: send_content(chat_id, dict(row))
            return
        if text == "🔎 Qidirish":
            user_states[uid] = {"step": "search"}
            bot.send_message(chat_id, "Qidiriladigan nomni yuboring:", reply_markup=back_keyboard()); return
        if text == "⚙️ Sozlamalar":
            bot.send_message(chat_id, "Til: 🇺🇿 O‘zbekcha\nBoshqa tillar keyingi yangilanishlarda qo‘shiladi.",
                             reply_markup=main_keyboard(uid)); return
        if uid in user_states and user_states[uid].get("step") == "search":
            user_states.pop(uid, None)
            with db_lock, db() as con:
                rows = con.execute("SELECT * FROM content WHERE title LIKE ? OR description LIKE ? LIMIT 20",
                                   (f"%{text}%", f"%{text}%")).fetchall()
            if not rows: bot.send_message(chat_id, "🔍 Hech narsa topilmadi.")
            else:
                for row in rows: send_content(chat_id, dict(row))
            return
        key = section_key(text)
        if key:
            if key == "quiz":
                bot.send_message(chat_id, "Quiz kategoriyasini tanlang:", reply_markup=quiz_category_keyboard()); return
            if key == "calculator":
                user_states[uid] = {"step": "calculator"}
                bot.send_message(chat_id, "Misolni yuboring. Masalan: 25*(4+2)", reply_markup=back_keyboard()); return
            if key == "password":
                password = "".join(random.SystemRandom().choice(string.ascii_letters + string.digits + "!@#$%") for _ in range(16))
                bot.send_message(chat_id, f"🔐 Tasodifiy parol:\n<code>{password}</code>\n"
                                 "Uni hech kimga yubormang."); return
            if key == "text":
                user_states[uid] = {"step": "decorate"}
                bot.send_message(chat_id, "Bezatiladigan matnni yuboring:", reply_markup=back_keyboard()); return
            if key == "qr":
                user_states[uid] = {"step": "qr"}
                bot.send_message(chat_id, "QR-kodga aylantiriladigan havola yoki matnni yuboring:", reply_markup=back_keyboard()); return
            if key == "translate":
                bot.send_message(chat_id, "🌍 Tarjimon bo‘limi keyingi bosqichda tashqi tarjima API bilan ulanadi."); return
            show_section(chat_id, uid, key); return
        state = user_states.get(uid, {})
        if state.get("step") == "calculator":
            try: result = calculate(text)
            except Exception as e: result = f"Xato: {e}"
            bot.send_message(chat_id, f"🧮 Natija: <code>{result}</code>", reply_markup=main_keyboard(uid))
            user_states.pop(uid, None); return
        if state.get("step") == "decorate":
            mapping = str.maketrans("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ",
                                    "𝚊𝚋𝚌𝚍𝚎𝚏𝚐𝚑𝚒𝚓𝚔𝚕𝚖𝚗𝚘𝚙𝚚𝚛𝚜𝚝𝚞𝚟𝚠𝚡𝚢𝚣𝙰𝙱𝙲𝙳𝙴𝙵𝙶𝙷𝙸𝙹𝙺𝙻𝙼𝙽𝙾𝙿𝚀𝚁𝚂𝚃𝚄𝚅𝚆𝚇𝚈𝚉")
            bot.send_message(chat_id, f"✨ {html.escape(text)}\n\n𝙼𝚘𝚗𝚘: {html.escape(text.translate(mapping))}",
                             reply_markup=main_keyboard(uid))
            user_states.pop(uid, None); return
        if state.get("step") == "qr":
            try:
                import qrcode
                from io import BytesIO
                img = qrcode.make(text)
                bio = BytesIO(); bio.name = "qr.png"; img.save(bio, "PNG"); bio.seek(0)
                bot.send_photo(chat_id, bio, caption="✅ QR-kod tayyor.")
            except ImportError:
                bot.send_message(chat_id, "QR moduli o‘rnatilmagan. requirements.txt ni yangilang.")
            except Exception:
                log.exception("QR yaratish xatosi"); bot.send_message(chat_id, "QR yaratishda xatolik.")
            user_states.pop(uid, None); return
        bot.send_message(chat_id, "Menyudan bo‘lim tanlang yoki /help buyrug‘ini yuboring.",
                         reply_markup=main_keyboard(uid))
    except Exception:
        log.exception("Text handler xatosi")
        safe_send(message.chat.id, "Kutilmagan xatolik. Iltimos, /start ni bosing.")

def send_content(chat_id, item):
    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton("⭐ Sevimlilarga", callback_data=f"fav|{item['id']}"))
    if item.get("url"):
        kb.add(types.InlineKeyboardButton("🔗 Ochish", url=item["url"]))
    caption = f"<b>{html.escape(item['title'])}</b>"
    if item.get("description"): caption += "\n\n" + html.escape(item["description"])
    try:
        if item.get("file_id"):
            bot.send_document(chat_id, item["file_id"], caption=caption, reply_markup=kb)
        else:
            bot.send_message(chat_id, caption + (("\n\n" + html.escape(item["url"])) if item.get("url") else ""),
                             reply_markup=kb, disable_web_page_preview=True)
    except Exception:
        log.exception("Kontent yuborish xatosi")

def show_section(chat_id, uid, key):
    with db_lock, db() as con:
        rows = con.execute("SELECT * FROM content WHERE section=? ORDER BY id DESC LIMIT 20", (key,)).fetchall()
    if not rows:
        bot.send_message(chat_id, f"{SECTIONS[key]}\n\nBu bo‘limda hozircha material yo‘q.",
                         reply_markup=main_keyboard(uid)); return
    bot.send_message(chat_id, f"<b>{SECTIONS[key]}</b> — so‘nggi materiallar:")
    for row in rows: send_content(chat_id, dict(row))

# -------------------- CALLBACKS --------------------
@bot.callback_query_handler(func=lambda c: True)
def callback_handler(call):
    try:
        uid, chat_id, data = call.from_user.id, call.message.chat.id, call.data or ""
        if data.startswith("quizcat|"):
            category = data.split("|", 1)[1]
            bot.answer_callback_query(call.id, "Quiz boshlanmoqda...")
            start_quiz(chat_id, uid, category); return
        if data.startswith("quiz_restart|"):
            start_quiz(chat_id, uid, data.split("|", 1)[1]); bot.answer_callback_query(call.id); return
        if data == "quiz_top":
            with db_lock, db() as con:
                rows = con.execute("""SELECT user_id, MAX(score) score FROM quiz_results
                GROUP BY user_id ORDER BY score DESC LIMIT 10""").fetchall()
            lines = ["🏆 <b>TOP-10</b>"]
            for i, row in enumerate(rows, 1): lines.append(f"{i}. ID <code>{row['user_id']}</code> — {row['score']}/10")
            bot.send_message(chat_id, "\n".join(lines)); bot.answer_callback_query(call.id); return
        if data.startswith("answer|"):
            parts = data.split("|"); idx, answer = int(parts[1]), parts[2]
            session = quiz_sessions.get(uid)
            if not session or session["index"] != idx:
                bot.answer_callback_query(call.id, "Bu savol muddati tugagan."); return
            q = session["items"][idx]
            if answer == q["correct"].lower():
                session["score"] += 1
                response = "✅ To‘g‘ri!"
            else:
                response = f"❌ Noto‘g‘ri. To‘g‘ri javob: {q['correct'].upper()}"
            if q.get("explanation"): response += "\n" + html.escape(q["explanation"])
            session["index"] += 1
            bot.answer_callback_query(call.id, response[:190])
            try: bot.edit_message_reply_markup(chat_id, call.message.message_id, reply_markup=None)
            except Exception: pass
            send_quiz_question(chat_id, uid); return
        if data.startswith("fav|"):
            content_id = int(data.split("|")[1])
            with db_lock, db() as con:
                con.execute("INSERT OR IGNORE INTO favorites(user_id,content_id) VALUES(?,?)", (uid, content_id))
            bot.answer_callback_query(call.id, "Sevimlilarga qo‘shildi ⭐"); return
        if data.startswith("adm_"):
            if not is_admin(uid):
                bot.answer_callback_query(call.id, "Ruxsat yo‘q.", show_alert=True); return
            if data == "adm_addcontent":
                ask_admin_content(call.message)
            elif data == "adm_addquestion":
                ask_question(call.message)
            elif data == "adm_stats":
                with db_lock, db() as con:
                    users = con.execute("SELECT COUNT(*) n FROM users").fetchone()["n"]
                    contents = con.execute("SELECT COUNT(*) n FROM content").fetchone()["n"]
                    questions = con.execute("SELECT COUNT(*) n FROM questions").fetchone()["n"]
                bot.send_message(chat_id, f"📊 <b>Statistika</b>\nFoydalanuvchilar: {users}\nKontent: {contents}\nQuiz savollari: {questions}")
            elif data == "adm_contents":
                with db_lock, db() as con:
                    rows = con.execute("SELECT id,title,section FROM content ORDER BY id DESC LIMIT 30").fetchall()
                if not rows: bot.send_message(chat_id, "Kontentlar hali yo‘q.")
                else:
                    lines = ["📚 <b>Oxirgi kontentlar</b>"]
                    for r in rows: lines.append(f"#{r['id']} — {html.escape(r['title'])} ({r['section']})")
                    bot.send_message(chat_id, "\n".join(lines))
            elif data == "adm_admins":
                with db_lock, db() as con:
                    rows = con.execute("SELECT user_id FROM admins ORDER BY user_id").fetchall()
                bot.send_message(chat_id, "👮 Admin IDlar:\n" + "\n".join(str(r["user_id"]) for r in rows) +
                                 "\n\nYangi admin qo‘shish: /addadmin ID\nO‘chirish: /deladmin ID")
            bot.answer_callback_query(call.id); return
        bot.answer_callback_query(call.id)
    except Exception:
        log.exception("Callback xatosi")
        try: bot.answer_callback_query(call.id, "Xatolik yuz berdi.")
        except Exception: pass

@bot.message_handler(commands=["addadmin"])
def add_admin(message):
    if message.from_user.id != OWNER_ID:
        bot.reply_to(message, "Faqat bot egasi.")
        return
    parts = (message.text or "").split()
    if len(parts) != 2 or not parts[1].isdigit():
        bot.reply_to(message, "Foydalanish: /addadmin 123456789"); return
    with db_lock, db() as con:
        con.execute("INSERT OR IGNORE INTO admins(user_id,added_at) VALUES(?,?)",
                    (int(parts[1]), datetime.utcnow().isoformat()))
    bot.reply_to(message, "✅ Admin qo‘shildi.")

@bot.message_handler(commands=["deladmin"])
def del_admin(message):
    if message.from_user.id != OWNER_ID:
        bot.reply_to(message, "Faqat bot egasi."); return
    parts = (message.text or "").split()
    if len(parts) != 2 or not parts[1].isdigit():
        bot.reply_to(message, "Foydalanish: /deladmin 123456789"); return
    target = int(parts[1])
    if target == OWNER_ID:
        bot.reply_to(message, "Bot egasini o‘chirib bo‘lmaydi."); return
    with db_lock, db() as con:
        con.execute("DELETE FROM admins WHERE user_id=?", (target,))
    bot.reply_to(message, "✅ Admin o‘chirildi.")

# -------------------- WEBHOOK --------------------
@app.get("/")
def index():
    return "Foydali_bot 3.0 is running", 200

@app.get("/health")
def health():
    return jsonify(status="ok", bot="Foydali_bot", time=datetime.utcnow().isoformat()), 200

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
            bot.set_webhook(url=url, drop_pending_updates=False,
                            secret_token=WEBHOOK_SECRET if WEBHOOK_SECRET else None)
        log.info("Telegram bot ulandi: @%s (id=%s)", bot.get_me().username, bot.get_me().id)
        log.info("Webhook manzili: %s", url)
        log.info("Joriy webhook: %s", bot.get_webhook_info().url)
    except Exception:
        log.exception("Webhook sozlashda xatolik")
        raise

configure_webhook()

if __name__ == "__main__":
    port = int(os.getenv("PORT", "10000"))
    app.run(host="0.0.0.0", port=port)

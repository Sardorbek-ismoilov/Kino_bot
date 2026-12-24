import os
import random
import sqlite3
import logging
from flask import Flask, request
import telebot
from telebot import types

# ===================== SOZLAMALAR =====================
TOKEN = os.getenv("BOT_TOKEN")
OWNER_ID = os.getenv("OWNER_ID")
PUBLIC_URL = os.getenv("RENDER_EXTERNAL_URL", "").rstrip("/")
DB_PATH = os.getenv("DB_PATH", "foydali_bot.db")

if not TOKEN:
    raise RuntimeError("Render Environment Variables bo'limida BOT_TOKEN kiritilmagan.")
if not OWNER_ID or not OWNER_ID.isdigit():
    raise RuntimeError("Render Environment Variables bo'limida OWNER_ID (Telegram raqamli ID) kiritilmagan.")
if not PUBLIC_URL.startswith("https://"):
    raise RuntimeError("RENDER_EXTERNAL_URL topilmadi. Render Web Service URL manzilini Environment bo'limida RENDER_EXTERNAL_URL nomi bilan kiriting.")

OWNER_ID = int(OWNER_ID)
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("foydali_bot")

bot = telebot.TeleBot(TOKEN, parse_mode="HTML")
app = Flask(__name__)
user_states = {}
quiz_sessions = {}

CATEGORIES = {
    "🎬 Kinolar": "movie",
    "🎨 Multfilmlar": "cartoon",
    "📺 Seriallar": "series",
    "🦸 Anime": "anime",
    "🎮 O‘yinlar": "game",
}
CATEGORY_LABELS = {v: k for k, v in CATEGORIES.items()}

# ===================== MA'LUMOTLAR BAZASI =====================
def db():
    conn = sqlite3.connect(DB_PATH, timeout=20)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with db() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS admins (
            user_id INTEGER PRIMARY KEY, added_by INTEGER, added_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )""")
        conn.execute("""CREATE TABLE IF NOT EXISTS content (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            category TEXT NOT NULL, title TEXT NOT NULL, description TEXT DEFAULT '',
            delivery_type TEXT NOT NULL, delivery_value TEXT NOT NULL,
            added_by INTEGER, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )""")
        conn.execute("""CREATE TABLE IF NOT EXISTS questions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            question TEXT NOT NULL, a TEXT NOT NULL, b TEXT NOT NULL,
            c TEXT NOT NULL, d TEXT NOT NULL, correct TEXT NOT NULL
        )""")
        conn.execute("INSERT OR IGNORE INTO admins(user_id, added_by) VALUES(?, ?)", (OWNER_ID, OWNER_ID))

def is_admin(user_id):
    with db() as conn:
        return conn.execute("SELECT 1 FROM admins WHERE user_id=?", (user_id,)).fetchone() is not None

def main_menu(user_id):
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    kb.row("🎬 Kinolar", "🎨 Multfilmlar")
    kb.row("📺 Seriallar", "🦸 Anime")
    kb.row("🎮 O‘yinlar", "🧩 Quiz")
    kb.row("ℹ️ Yordam")
    if is_admin(user_id):
        kb.row("⚙️ Admin panel")
    return kb

def admin_menu():
    kb = types.InlineKeyboardMarkup()
    kb.row(types.InlineKeyboardButton("➕ Kontent qo‘shish", callback_data="admin:add"))
    kb.row(types.InlineKeyboardButton("🗂 Kontentlar ro‘yxati", callback_data="admin:list"))
    kb.row(types.InlineKeyboardButton("🧩 Quiz savoli qo‘shish", callback_data="admin:qadd"))
    kb.row(types.InlineKeyboardButton("👥 Adminlarni boshqarish", callback_data="admin:admins"))
    kb.row(types.InlineKeyboardButton("🏠 Bosh menyu", callback_data="admin:home"))
    return kb

def send_home(message):
    bot.send_message(message.chat.id, "Kerakli bo‘limni tanlang:", reply_markup=main_menu(message.from_user.id))

# ===================== START / YORDAM =====================
@bot.message_handler(commands=["start"])
def start(message):
    user_states.pop(message.from_user.id, None)
    quiz_sessions.pop(message.from_user.id, None)
    bot.send_message(
        message.chat.id,
        "✨ <b>Foydali_bot</b> ga xush kelibsiz!\n\n"
        "Bu botda kino, multfilm, serial, anime, o‘yinlar va quiz bo‘limlari mavjud.",
        reply_markup=main_menu(message.from_user.id)
    )

@bot.message_handler(commands=["id"])
def show_id(message):
    bot.reply_to(message, f"Sizning Telegram ID raqamingiz: <code>{message.from_user.id}</code>")

@bot.message_handler(commands=["cancel"])
def cancel(message):
    user_states.pop(message.from_user.id, None)
    bot.send_message(message.chat.id, "Amal bekor qilindi.", reply_markup=main_menu(message.from_user.id))

@bot.message_handler(func=lambda m: m.text == "ℹ️ Yordam")
def help_message(message):
    bot.send_message(message.chat.id, "Bo‘limni tanlang. Kontent bo‘yicha muammo bo‘lsa, bot administratoriga murojaat qiling.", reply_markup=main_menu(message.from_user.id))

@bot.message_handler(func=lambda m: m.text == "⚙️ Admin panel")
def open_admin(message):
    if not is_admin(message.from_user.id):
        return bot.reply_to(message, "Bu bo‘lim faqat adminlar uchun.")
    bot.send_message(message.chat.id, "⚙️ <b>Admin panel</b>", reply_markup=admin_menu())

# ===================== KATALOG =====================
def show_category(message, category):
    with db() as conn:
        rows = conn.execute("SELECT id,title,description FROM content WHERE category=? ORDER BY id DESC LIMIT 50", (category,)).fetchall()
    if not rows:
        return bot.send_message(message.chat.id, "Bu bo‘limda hozircha kontent yo‘q.", reply_markup=main_menu(message.from_user.id))
    kb = types.InlineKeyboardMarkup()
    for row in rows:
        kb.add(types.InlineKeyboardButton(row["title"][:60], callback_data=f"content:{row['id']}"))
    bot.send_message(message.chat.id, f"<b>{CATEGORY_LABELS[category]}</b>\nKerakli kontentni tanlang:", reply_markup=kb)

@bot.message_handler(func=lambda m: m.text in CATEGORIES)
def category_handler(message):
    show_category(message, CATEGORIES[message.text])

@bot.callback_query_handler(func=lambda c: c.data.startswith("content:"))
def open_content(call):
    try:
        item_id = int(call.data.split(":")[1])
    except (ValueError, IndexError):
        return bot.answer_callback_query(call.id, "Noto‘g‘ri so‘rov.")
    with db() as conn:
        item = conn.execute("SELECT * FROM content WHERE id=?", (item_id,)).fetchone()
    if not item:
        bot.answer_callback_query(call.id, "Kontent topilmadi.")
        return
    bot.answer_callback_query(call.id)
    caption = f"<b>{item['title']}</b>"
    if item["description"]:
        caption += "\n\n" + item["description"]
    if item["delivery_type"] == "link":
        kb = types.InlineKeyboardMarkup()
        kb.add(types.InlineKeyboardButton("▶️ Ochish / Tomosha qilish", url=item["delivery_value"]))
        bot.send_message(call.message.chat.id, caption, reply_markup=kb)
    elif item["delivery_type"] == "photo":
        bot.send_photo(call.message.chat.id, item["delivery_value"], caption=caption)
    elif item["delivery_type"] == "video":
        bot.send_video(call.message.chat.id, item["delivery_value"], caption=caption)
    elif item["delivery_type"] == "document":
        bot.send_document(call.message.chat.id, item["delivery_value"], caption=caption)
    else:
        bot.send_message(call.message.chat.id, caption + "\n\nKontent turi aniqlanmadi.")

# ===================== QUIZ =====================
@bot.message_handler(func=lambda m: m.text == "🧩 Quiz")
def quiz_start(message):
    with db() as conn:
        rows = conn.execute("SELECT * FROM questions ORDER BY RANDOM() LIMIT 10").fetchall()
    if not rows:
        return bot.send_message(message.chat.id, "Quiz savollari hali qo‘shilmagan.", reply_markup=main_menu(message.from_user.id))
    quiz_sessions[message.from_user.id] = {"questions": [dict(r) for r in rows], "index": 0, "score": 0}
    send_quiz_question(message.chat.id, message.from_user.id)

def send_quiz_question(chat_id, user_id):
    session = quiz_sessions.get(user_id)
    if not session:
        return
    idx = session["index"]
    if idx >= len(session["questions"]):
        score = session["score"]
        total = len(session["questions"])
        quiz_sessions.pop(user_id, None)
        bot.send_message(chat_id, f"🏁 <b>Quiz yakunlandi!</b>\nNatija: <b>{score}/{total}</b>", reply_markup=main_menu(user_id))
        return
    q = session["questions"][idx]
    kb = types.InlineKeyboardMarkup()
    for key in ("a", "b", "c", "d"):
        kb.add(types.InlineKeyboardButton(f"{key.upper()}) {q[key]}", callback_data=f"quiz:{key}"))
    bot.send_message(chat_id, f"🧩 <b>{idx+1}/{len(session['questions'])}.</b> {q['question']}", reply_markup=kb)

@bot.callback_query_handler(func=lambda c: c.data.startswith("quiz:"))
def quiz_answer(call):
    user_id = call.from_user.id
    session = quiz_sessions.get(user_id)
    if not session:
        return bot.answer_callback_query(call.id, "Quiz faol emas.")
    answer = call.data.split(":")[1]
    q = session["questions"][session["index"]]
    if answer == q["correct"]:
        session["score"] += 1
        response = "✅ To‘g‘ri!"
    else:
        response = f"❌ Noto‘g‘ri. To‘g‘ri javob: {q['correct'].upper()}"
    session["index"] += 1
    bot.answer_callback_query(call.id, response, show_alert=True)
    try:
        bot.delete_message(call.message.chat.id, call.message.message_id)
    except Exception:
        pass
    send_quiz_question(call.message.chat.id, user_id)

# ===================== ADMIN CALLBACKLAR =====================
@bot.callback_query_handler(func=lambda c: c.data.startswith("admin:"))
def admin_callbacks(call):
    uid = call.from_user.id
    if not is_admin(uid):
        return bot.answer_callback_query(call.id, "Ruxsat yo‘q.", show_alert=True)
    action = call.data.split(":")[1]
    bot.answer_callback_query(call.id)
    if action == "home":
        bot.send_message(call.message.chat.id, "Bosh menyu:", reply_markup=main_menu(uid))
    elif action == "add":
        user_states[uid] = {"step": "content_category"}
        kb = types.InlineKeyboardMarkup()
        for label, cat in CATEGORIES.items():
            kb.add(types.InlineKeyboardButton(label, callback_data=f"pickcat:{cat}"))
        bot.send_message(call.message.chat.id, "Qaysi turdagi kontent qo‘shamiz?", reply_markup=kb)
    elif action == "list":
        with db() as conn:
            rows = conn.execute("SELECT id,title,category FROM content ORDER BY id DESC LIMIT 30").fetchall()
        if not rows:
            return bot.send_message(call.message.chat.id, "Hozircha kontent yo‘q.")
        kb = types.InlineKeyboardMarkup()
        for r in rows:
            kb.add(types.InlineKeyboardButton(f"🗑 {r['title'][:35]}", callback_data=f"delete:{r['id']}"))
        bot.send_message(call.message.chat.id, "O‘chirish uchun kontentni tanlang:", reply_markup=kb)
    elif action == "qadd":
        user_states[uid] = {"step": "q_question"}
        bot.send_message(call.message.chat.id, "Quiz savolini yuboring. Bekor qilish: /cancel")
    elif action == "admins":
        kb = types.InlineKeyboardMarkup()
        kb.add(types.InlineKeyboardButton("➕ Admin qo‘shish", callback_data="admin:addadmin"))
        kb.add(types.InlineKeyboardButton("➖ Adminni o‘chirish", callback_data="admin:deladmin"))
        with db() as conn:
            admins = conn.execute("SELECT user_id FROM admins ORDER BY user_id").fetchall()
        bot.send_message(call.message.chat.id, "Admin ID'lari:\n" + "\n".join(str(x["user_id"]) for x in admins), reply_markup=kb)
    elif action == "addadmin":
        user_states[uid] = {"step": "add_admin"}
        bot.send_message(call.message.chat.id, "Yangi adminning raqamli Telegram ID sini yuboring.")
    elif action == "deladmin":
        user_states[uid] = {"step": "del_admin"}
        bot.send_message(call.message.chat.id, "O‘chiriladigan adminning Telegram ID sini yuboring. Asosiy adminni o‘chirib bo‘lmaydi.")

@bot.callback_query_handler(func=lambda c: c.data.startswith("pickcat:"))
def pick_category(call):
    uid = call.from_user.id
    if not is_admin(uid) or uid not in user_states:
        return bot.answer_callback_query(call.id, "Ruxsat yo‘q.")
    cat = call.data.split(":")[1]
    user_states[uid] = {"step": "content_title", "category": cat}
    bot.answer_callback_query(call.id)
    bot.send_message(call.message.chat.id, "Kontent nomini yuboring:")

@bot.callback_query_handler(func=lambda c: c.data.startswith("delete:"))
def delete_content(call):
    if not is_admin(call.from_user.id):
        return bot.answer_callback_query(call.id, "Ruxsat yo‘q.")
    try:
        item_id = int(call.data.split(":")[1])
    except ValueError:
        return bot.answer_callback_query(call.id, "Xato ID.")
    with db() as conn:
        conn.execute("DELETE FROM content WHERE id=?", (item_id,))
    bot.answer_callback_query(call.id, "Kontent o‘chirildi.")
    try:
        bot.edit_message_text("🗑 Kontent o‘chirildi.", call.message.chat.id, call.message.message_id)
    except Exception:
        pass

# ===================== ADMIN MATN / MEDIA BOSQICHLARI =====================
@bot.message_handler(content_types=["text", "photo", "video", "document"])
def admin_input(message):
    uid = message.from_user.id
    state = user_states.get(uid)
    if not state or not is_admin(uid):
        return
    step = state.get("step")
    text = (message.text or "").strip()

    if step == "content_title":
        if not text:
            return bot.reply_to(message, "Nom matn ko‘rinishida bo‘lishi kerak.")
        state["title"] = text[:150]
        state["step"] = "content_description"
        return bot.reply_to(message, "Qisqa tavsif yuboring. Tavsif kerak bo‘lmasa, <code>-</code> yuboring.")
    if step == "content_description":
        state["description"] = "" if text == "-" else text[:1000]
        state["step"] = "content_delivery"
        kb = types.InlineKeyboardMarkup()
        kb.add(types.InlineKeyboardButton("🔗 Telegram havolasi", callback_data="delivery:link"))
        kb.add(types.InlineKeyboardButton("📤 Botga fayl yuborish", callback_data="delivery:file"))
        return bot.send_message(message.chat.id, "Kontent qanday beriladi?", reply_markup=kb)
    if step == "add_admin":
        if not text.isdigit():
            return bot.reply_to(message, "Faqat raqamli Telegram ID yuboring.")
        new_id = int(text)
        with db() as conn:
            conn.execute("INSERT OR IGNORE INTO admins(user_id, added_by) VALUES(?,?)", (new_id, uid))
        user_states.pop(uid, None)
        return bot.reply_to(message, "Admin ro‘yxati yangilandi.")
    if step == "del_admin":
        if not text.isdigit():
            return bot.reply_to(message, "Faqat raqamli Telegram ID yuboring.")
        target = int(text)
        if target == OWNER_ID:
            return bot.reply_to(message, "Asosiy adminni o‘chirib bo‘lmaydi.")
        with db() as conn:
            conn.execute("DELETE FROM admins WHERE user_id=?", (target,))
        user_states.pop(uid, None)
        return bot.reply_to(message, "Admin o‘chirildi.")
    if step == "q_question":
        state["question"] = text[:500]
        state["step"] = "q_a"
        return bot.reply_to(message, "A javob variantini yuboring:")
    if step in ("q_a", "q_b", "q_c"):
        key = step[-1]
        state[key] = text[:250]
        next_step = {"q_a": "q_b", "q_b": "q_c", "q_c": "q_d"}[step]
        state["step"] = next_step
        return bot.reply_to(message, f"{next_step[-1].upper()} javob variantini yuboring:")
    if step == "q_d":
        state["d"] = text[:250]
        state["step"] = "q_correct"
        kb = types.InlineKeyboardMarkup()
        for k in "abcd":
            kb.add(types.InlineKeyboardButton(k.upper(), callback_data=f"correct:{k}"))
        return bot.send_message(message.chat.id, "To‘g‘ri javob qaysi?", reply_markup=kb)
    if step == "content_link":
        link = text
        if not (link.startswith("https://") or link.startswith("http://")):
            return bot.reply_to(message, "Havola http:// yoki https:// bilan boshlanishi kerak.")
        with db() as conn:
            conn.execute("""INSERT INTO content(category,title,description,delivery_type,delivery_value,added_by)
                VALUES(?,?,?,?,?,?)""", (state["category"], state["title"], state["description"], "link", link, uid))
        user_states.pop(uid, None)
        return bot.reply_to(message, "✅ Kontent saqlandi!", reply_markup=main_menu(uid))

    if step == "content_file":
        if message.content_type == "photo":
            file_id, kind = message.photo[-1].file_id, "photo"
        elif message.content_type == "video":
            file_id, kind = message.video.file_id, "video"
        elif message.content_type == "document":
            file_id, kind = message.document.file_id, "document"
        else:
            return bot.reply_to(message, "Rasm, video yoki hujjat yuboring.")
        with db() as conn:
            conn.execute("""INSERT INTO content(category,title,description,delivery_type,delivery_value,added_by)
                VALUES(?,?,?,?,?,?)""", (state["category"], state["title"], state["description"], kind, file_id, uid))
        user_states.pop(uid, None)
        return bot.reply_to(message, "✅ Kontent saqlandi!", reply_markup=main_menu(uid))

@bot.callback_query_handler(func=lambda c: c.data.startswith("delivery:"))
def delivery_choice(call):
    uid = call.from_user.id
    state = user_states.get(uid)
    if not is_admin(uid) or not state:
        return bot.answer_callback_query(call.id, "Ruxsat yo‘q.")
    choice = call.data.split(":")[1]
    if choice == "link":
        state["step"] = "content_link"
        bot.send_message(call.message.chat.id, "Telegram yoki boshqa HTTPS havolasini yuboring:")
    else:
        state["step"] = "content_file"
        bot.send_message(call.message.chat.id, "Endi rasm, video yoki hujjatni yuboring:")
    bot.answer_callback_query(call.id)

@bot.callback_query_handler(func=lambda c: c.data.startswith("correct:"))
def correct_answer(call):
    uid = call.from_user.id
    state = user_states.get(uid)
    if not is_admin(uid) or not state or state.get("step") != "q_correct":
        return bot.answer_callback_query(call.id, "So‘rov eskirgan.")
    correct = call.data.split(":")[1]
    with db() as conn:
        conn.execute("""INSERT INTO questions(question,a,b,c,d,correct) VALUES(?,?,?,?,?,?)""",
            (state["question"], state["a"], state["b"], state["c"], state["d"], correct))
    user_states.pop(uid, None)
    bot.answer_callback_query(call.id, "Saqlandi!")
    bot.send_message(call.message.chat.id, "✅ Quiz savoli qo‘shildi.")

# ===================== WEBHOOK / SERVER =====================
@app.get("/")
def home():
    return "Foydali_bot ishlayapti!", 200

@app.post("/webhook")
def webhook():
    if request.headers.get("content-type", "").split(";")[0] != "application/json":
        return "Bad Request", 400
    try:
        update = telebot.types.Update.de_json(request.get_data(as_text=True))
        bot.process_new_updates([update])
        return "OK", 200
    except Exception:
        logger.exception("Webhook update processing failed")
        return "Internal Server Error", 500

@app.get("/health")
def health():
    return {"status": "ok"}, 200

def configure_webhook():
    try:
        info = bot.get_webhook_info()
        target = PUBLIC_URL + "/webhook"
        if info.url != target:
            bot.set_webhook(url=target)
        logger.info("Webhook configured: %s", target)
    except Exception:
        logger.exception("Webhook configuration failed")
        raise

init_db()
configure_webhook()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 10000)))

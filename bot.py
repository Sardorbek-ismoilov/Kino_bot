import os
import logging
import sqlite3
from urllib.parse import urlparse

from flask import Flask, request
import telebot
from telebot import types

# ---------------- CONFIG ----------------
BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
OWNER_ID_RAW = os.getenv("OWNER_ID", "").strip()
WEBHOOK_BASE = os.getenv("RENDER_EXTERNAL_URL", "").strip().rstrip("/")
DB_PATH = os.getenv("DB_PATH", "foydali_bot.db")

if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN yo'q. Render > Environment bo'limiga BOT_TOKEN kiriting.")
if not OWNER_ID_RAW.isdigit():
    raise RuntimeError("OWNER_ID noto'g'ri yoki yo'q. Telegram raqamli ID kiriting.")
if not WEBHOOK_BASE:
    raise RuntimeError("RENDER_EXTERNAL_URL yo'q. Render Web Service URL manzilini Environment'ga kiriting.")
if urlparse(WEBHOOK_BASE).scheme != "https":
    raise RuntimeError("RENDER_EXTERNAL_URL https:// bilan boshlanishi kerak.")

OWNER_ID = int(OWNER_ID_RAW)
WEBHOOK_URL = WEBHOOK_BASE + "/webhook"

# ---------------- LOGGING ----------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s"
)
log = logging.getLogger("foydali_bot")

# threaded=False: webhook so'rovida handlerlar ketma-ket va sinxron bajariladi.
class BotErrorLogger(telebot.ExceptionHandler):
    def handle(self, exception):
        log.exception("Telegram handler xatosi", exc_info=exception)
        return True

bot = telebot.TeleBot(
    BOT_TOKEN,
    parse_mode="HTML",
    threaded=False,
    exception_handler=BotErrorLogger()
)
app = Flask(__name__)

# Foydalanuvchi jarayonlari (server qayta ishga tushsa, davom etmaydi)
states = {}
quiz_runs = {}

CATEGORIES = {
    "🎬 Kinolar": "movie",
    "🎨 Multfilmlar": "cartoon",
    "📺 Seriallar": "series",
    "🦸 Anime": "anime",
    "🎮 O‘yinlar": "game",
}
CATEGORY_NAMES = {value: key for key, value in CATEGORIES.items()}


# ---------------- DATABASE ----------------
def connect_db():
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with connect_db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS admins (
                user_id INTEGER PRIMARY KEY,
                added_by INTEGER NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS content (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category TEXT NOT NULL,
                title TEXT NOT NULL,
                description TEXT DEFAULT '',
                kind TEXT NOT NULL,
                value TEXT NOT NULL,
                added_by INTEGER NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS questions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                question TEXT NOT NULL,
                a TEXT NOT NULL,
                b TEXT NOT NULL,
                c TEXT NOT NULL,
                d TEXT NOT NULL,
                correct TEXT NOT NULL
            )
        """)
        conn.execute(
            "INSERT OR IGNORE INTO admins(user_id, added_by) VALUES(?, ?)",
            (OWNER_ID, OWNER_ID)
        )


def is_admin(user_id):
    with connect_db() as conn:
        return conn.execute(
            "SELECT 1 FROM admins WHERE user_id = ?", (user_id,)
        ).fetchone() is not None


def main_keyboard(user_id):
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    kb.row("🎬 Kinolar", "🎨 Multfilmlar")
    kb.row("📺 Seriallar", "🦸 Anime")
    kb.row("🎮 O‘yinlar", "🧩 Quiz")
    kb.row("ℹ️ Yordam")
    if is_admin(user_id):
        kb.row("⚙️ Admin panel")
    return kb


def admin_keyboard():
    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton("➕ Kontent qo‘shish", callback_data="adm:add"))
    kb.add(types.InlineKeyboardButton("🗂 Kontentlar", callback_data="adm:list"))
    kb.add(types.InlineKeyboardButton("🧩 Quiz savoli qo‘shish", callback_data="adm:qadd"))
    kb.add(types.InlineKeyboardButton("👥 Adminlar", callback_data="adm:admins"))
    return kb


def clear_state(user_id):
    states.pop(user_id, None)


# ---------------- BASIC COMMANDS ----------------
@bot.message_handler(commands=["start"])
def cmd_start(message):
    clear_state(message.from_user.id)
    quiz_runs.pop(message.from_user.id, None)
    bot.send_message(
        message.chat.id,
        "✨ <b>Foydali_bot</b> ga xush kelibsiz!\n\n"
        "Kerakli bo‘limni tanlang: kinolar, multfilmlar, seriallar, anime, "
        "o‘yinlar yoki quiz.",
        reply_markup=main_keyboard(message.from_user.id)
    )


@bot.message_handler(commands=["id"])
def cmd_id(message):
    bot.reply_to(message, f"Telegram ID: <code>{message.from_user.id}</code>")


@bot.message_handler(commands=["cancel"])
def cmd_cancel(message):
    clear_state(message.from_user.id)
    bot.send_message(
        message.chat.id, "Joriy amal bekor qilindi.",
        reply_markup=main_keyboard(message.from_user.id)
    )


@bot.message_handler(func=lambda m: m.text == "ℹ️ Yordam")
def help_handler(message):
    bot.send_message(
        message.chat.id,
        "Bo‘limni menyudan tanlang.\nAdminlar kontentni Admin panel orqali boshqaradi.",
        reply_markup=main_keyboard(message.from_user.id)
    )


# ---------------- CATALOG ----------------
@bot.message_handler(func=lambda m: m.text in CATEGORIES)
def category_handler(message):
    category = CATEGORIES[message.text]
    with connect_db() as conn:
        items = conn.execute(
            "SELECT id, title FROM content WHERE category=? ORDER BY id DESC LIMIT 50",
            (category,)
        ).fetchall()

    if not items:
        bot.send_message(
            message.chat.id, "Bu bo‘limda hozircha kontent yo‘q.",
            reply_markup=main_keyboard(message.from_user.id)
        )
        return

    kb = types.InlineKeyboardMarkup()
    for item in items:
        kb.add(types.InlineKeyboardButton(
            item["title"][:60], callback_data=f"item:{item['id']}"
        ))
    bot.send_message(
        message.chat.id, f"<b>{CATEGORY_NAMES[category]}</b>\nTanlang:",
        reply_markup=kb
    )


@bot.callback_query_handler(func=lambda c: c.data.startswith("item:"))
def item_open(call):
    try:
        item_id = int(call.data.split(":", 1)[1])
    except (ValueError, IndexError):
        bot.answer_callback_query(call.id, "Noto‘g‘ri so‘rov.")
        return

    with connect_db() as conn:
        item = conn.execute("SELECT * FROM content WHERE id=?", (item_id,)).fetchone()

    if not item:
        bot.answer_callback_query(call.id, "Kontent topilmadi.")
        return

    bot.answer_callback_query(call.id)
    caption = f"<b>{item['title']}</b>"
    if item["description"]:
        caption += "\n\n" + item["description"]

    if item["kind"] == "link":
        kb = types.InlineKeyboardMarkup()
        kb.add(types.InlineKeyboardButton("▶️ Ochish / Tomosha qilish", url=item["value"]))
        bot.send_message(call.message.chat.id, caption, reply_markup=kb)
    elif item["kind"] == "photo":
        bot.send_photo(call.message.chat.id, item["value"], caption=caption)
    elif item["kind"] == "video":
        bot.send_video(call.message.chat.id, item["value"], caption=caption)
    elif item["kind"] == "document":
        bot.send_document(call.message.chat.id, item["value"], caption=caption)


# ---------------- QUIZ ----------------
@bot.message_handler(func=lambda m: m.text == "🧩 Quiz")
def quiz_begin(message):
    with connect_db() as conn:
        questions = conn.execute(
            "SELECT * FROM questions ORDER BY RANDOM() LIMIT 10"
        ).fetchall()

    if not questions:
        bot.send_message(message.chat.id, "Quiz savollari hali qo‘shilmagan.")
        return

    quiz_runs[message.from_user.id] = {
        "questions": [dict(q) for q in questions],
        "index": 0,
        "score": 0
    }
    send_quiz_question(message.chat.id, message.from_user.id)


def send_quiz_question(chat_id, user_id):
    run = quiz_runs.get(user_id)
    if not run:
        return

    index = run["index"]
    if index >= len(run["questions"]):
        score = run["score"]
        total = len(run["questions"])
        quiz_runs.pop(user_id, None)
        bot.send_message(
            chat_id,
            f"🏁 <b>Quiz yakunlandi!</b>\nNatija: <b>{score}/{total}</b>",
            reply_markup=main_keyboard(user_id)
        )
        return

    q = run["questions"][index]
    kb = types.InlineKeyboardMarkup()
    for letter in "abcd":
        kb.add(types.InlineKeyboardButton(
            f"{letter.upper()}) {q[letter]}",
            callback_data=f"answer:{letter}"
        ))
    bot.send_message(
        chat_id,
        f"🧩 <b>{index + 1}/{len(run['questions'])}.</b> {q['question']}",
        reply_markup=kb
    )


@bot.callback_query_handler(func=lambda c: c.data.startswith("answer:"))
def quiz_answer(call):
    user_id = call.from_user.id
    run = quiz_runs.get(user_id)
    if not run:
        bot.answer_callback_query(call.id, "Quiz faol emas.")
        return

    answer = call.data.split(":", 1)[1]
    question = run["questions"][run["index"]]
    if answer == question["correct"]:
        run["score"] += 1
        result = "To‘g‘ri!"
    else:
        result = f"Noto‘g‘ri. To‘g‘ri javob: {question['correct'].upper()}"

    run["index"] += 1
    bot.answer_callback_query(call.id, result, show_alert=True)
    try:
        bot.delete_message(call.message.chat.id, call.message.message_id)
    except Exception:
        log.warning("Quiz xabarini o'chirib bo'lmadi", exc_info=True)
    send_quiz_question(call.message.chat.id, user_id)


# ---------------- ADMIN ENTRY ----------------
@bot.message_handler(func=lambda m: m.text == "⚙️ Admin panel")
def admin_open(message):
    if not is_admin(message.from_user.id):
        bot.reply_to(message, "Bu bo‘lim faqat adminlar uchun.")
        return
    bot.send_message(message.chat.id, "⚙️ <b>Admin panel</b>", reply_markup=admin_keyboard())


@bot.callback_query_handler(func=lambda c: c.data.startswith("adm:"))
def admin_actions(call):
    uid = call.from_user.id
    if not is_admin(uid):
        bot.answer_callback_query(call.id, "Ruxsat yo‘q.", show_alert=True)
        return

    action = call.data.split(":", 1)[1]
    bot.answer_callback_query(call.id)

    if action == "add":
        states[uid] = {"step": "choose_category"}
        kb = types.InlineKeyboardMarkup()
        for label, key in CATEGORIES.items():
            kb.add(types.InlineKeyboardButton(label, callback_data=f"cat:{key}"))
        bot.send_message(call.message.chat.id, "Kontent turini tanlang:", reply_markup=kb)

    elif action == "list":
        with connect_db() as conn:
            items = conn.execute(
                "SELECT id, title FROM content ORDER BY id DESC LIMIT 40"
            ).fetchall()
        if not items:
            bot.send_message(call.message.chat.id, "Hozircha kontent yo‘q.")
            return
        kb = types.InlineKeyboardMarkup()
        for item in items:
            kb.add(types.InlineKeyboardButton(
                f"🗑 {item['title'][:45]}", callback_data=f"del:{item['id']}"
            ))
        bot.send_message(call.message.chat.id, "O‘chirish uchun tanlang:", reply_markup=kb)

    elif action == "qadd":
        states[uid] = {"step": "q_question"}
        bot.send_message(call.message.chat.id, "Savol matnini yuboring. Bekor qilish: /cancel")

    elif action == "admins":
        with connect_db() as conn:
            admins = conn.execute("SELECT user_id FROM admins ORDER BY user_id").fetchall()
        kb = types.InlineKeyboardMarkup()
        kb.add(types.InlineKeyboardButton("➕ Admin qo‘shish", callback_data="adm:addadmin"))
        kb.add(types.InlineKeyboardButton("➖ Adminni o‘chirish", callback_data="adm:deladmin"))
        ids = "\n".join(str(row["user_id"]) for row in admins)
        bot.send_message(call.message.chat.id, "Admin ID'lari:\n" + ids, reply_markup=kb)

    elif action == "addadmin":
        states[uid] = {"step": "new_admin"}
        bot.send_message(call.message.chat.id, "Yangi adminning Telegram ID raqamini yuboring.")

    elif action == "deladmin":
        states[uid] = {"step": "remove_admin"}
        bot.send_message(call.message.chat.id, "O‘chiriladigan admin ID raqamini yuboring.")


@bot.callback_query_handler(func=lambda c: c.data.startswith("cat:"))
def admin_choose_category(call):
    uid = call.from_user.id
    state = states.get(uid)
    if not is_admin(uid) or not state or state.get("step") != "choose_category":
        bot.answer_callback_query(call.id, "Bu amal eskirgan.")
        return
    category = call.data.split(":", 1)[1]
    if category not in CATEGORY_NAMES:
        bot.answer_callback_query(call.id, "Kategoriya noto‘g‘ri.")
        return
    states[uid] = {"step": "content_title", "category": category}
    bot.answer_callback_query(call.id)
    bot.send_message(call.message.chat.id, "Kontent nomini yuboring:")


@bot.callback_query_handler(func=lambda c: c.data.startswith("del:"))
def admin_delete_content(call):
    if not is_admin(call.from_user.id):
        bot.answer_callback_query(call.id, "Ruxsat yo‘q.")
        return
    try:
        item_id = int(call.data.split(":", 1)[1])
    except ValueError:
        bot.answer_callback_query(call.id, "ID xato.")
        return
    with connect_db() as conn:
        conn.execute("DELETE FROM content WHERE id=?", (item_id,))
    bot.answer_callback_query(call.id, "O‘chirildi.")
    bot.edit_message_text("🗑 Kontent o‘chirildi.", call.message.chat.id, call.message.message_id)


@bot.callback_query_handler(func=lambda c: c.data.startswith("correct:"))
def admin_quiz_correct(call):
    uid = call.from_user.id
    state = states.get(uid)
    if not is_admin(uid) or not state or state.get("step") != "q_correct":
        bot.answer_callback_query(call.id, "Bu amal eskirgan.")
        return
    correct = call.data.split(":", 1)[1]
    with connect_db() as conn:
        conn.execute(
            "INSERT INTO questions(question,a,b,c,d,correct) VALUES(?,?,?,?,?,?)",
            (state["question"], state["a"], state["b"], state["c"], state["d"], correct)
        )
    states.pop(uid, None)
    bot.answer_callback_query(call.id, "Saqlandi.")
    bot.send_message(call.message.chat.id, "✅ Quiz savoli saqlandi.")


# ---------------- ADMIN TEXT / MEDIA INPUT ----------------
@bot.message_handler(content_types=["text", "photo", "video", "document"])
def admin_input(message):
    uid = message.from_user.id
    state = states.get(uid)
    if not state or not is_admin(uid):
        return

    step = state.get("step")
    text = (message.text or "").strip()

    if step == "content_title":
        if not text:
            bot.reply_to(message, "Nom matn ko‘rinishida bo‘lishi kerak.")
            return
        state["title"] = text[:150]
        state["step"] = "content_description"
        bot.reply_to(message, "Tavsif yuboring. Tavsif kerak bo‘lmasa, - yuboring.")
        return

    if step == "content_description":
        state["description"] = "" if text == "-" else text[:900]
        state["step"] = "content_delivery"
        kb = types.InlineKeyboardMarkup()
        kb.add(types.InlineKeyboardButton("🔗 Havola orqali", callback_data="delivery:link"))
        kb.add(types.InlineKeyboardButton("📤 Botga fayl yuborish", callback_data="delivery:file"))
        bot.send_message(message.chat.id, "Kontent qanday beriladi?", reply_markup=kb)
        return

    if step == "content_link":
        if not (text.startswith("https://") or text.startswith("http://")):
            bot.reply_to(message, "Havola http:// yoki https:// bilan boshlanishi kerak.")
            return
        with connect_db() as conn:
            conn.execute(
                """INSERT INTO content(category,title,description,kind,value,added_by)
                   VALUES(?,?,?,?,?,?)""",
                (state["category"], state["title"], state["description"], "link", text, uid)
            )
        states.pop(uid, None)
        bot.reply_to(message, "✅ Kontent saqlandi.", reply_markup=main_keyboard(uid))
        return

    if step == "content_file":
        if message.content_type == "photo":
            kind, value = "photo", message.photo[-1].file_id
        elif message.content_type == "video":
            kind, value = "video", message.video.file_id
        elif message.content_type == "document":
            kind, value = "document", message.document.file_id
        else:
            bot.reply_to(message, "Rasm, video yoki hujjat yuboring.")
            return
        with connect_db() as conn:
            conn.execute(
                """INSERT INTO content(category,title,description,kind,value,added_by)
                   VALUES(?,?,?,?,?,?)""",
                (state["category"], state["title"], state["description"], kind, value, uid)
            )
        states.pop(uid, None)
        bot.reply_to(message, "✅ Kontent saqlandi.", reply_markup=main_keyboard(uid))
        return

    if step in ("new_admin", "remove_admin"):
        if not text.isdigit():
            bot.reply_to(message, "Faqat raqamli Telegram ID yuboring.")
            return
        target = int(text)
        if step == "new_admin":
            with connect_db() as conn:
                conn.execute(
                    "INSERT OR IGNORE INTO admins(user_id, added_by) VALUES(?,?)",
                    (target, uid)
                )
            states.pop(uid, None)
            bot.reply_to(message, "✅ Admin qo‘shildi.")
        else:
            if target == OWNER_ID:
                bot.reply_to(message, "Asosiy adminni o‘chirib bo‘lmaydi.")
                return
            with connect_db() as conn:
                conn.execute("DELETE FROM admins WHERE user_id=?", (target,))
            states.pop(uid, None)
            bot.reply_to(message, "✅ Admin o‘chirildi.")
        return

    if step == "q_question":
        if not text:
            bot.reply_to(message, "Savol matnini yuboring.")
            return
        state["question"] = text[:500]
        state["step"] = "q_a"
        bot.reply_to(message, "A javob variantini yuboring:")
        return

    if step in ("q_a", "q_b", "q_c"):
        key = step[-1]
        state[key] = text[:250]
        state["step"] = {"q_a": "q_b", "q_b": "q_c", "q_c": "q_d"}[step]
        bot.reply_to(message, f"{state['step'][-1].upper()} javob variantini yuboring:")
        return

    if step == "q_d":
        state["d"] = text[:250]
        state["step"] = "q_correct"
        kb = types.InlineKeyboardMarkup()
        for letter in "abcd":
            kb.add(types.InlineKeyboardButton(letter.upper(), callback_data=f"correct:{letter}"))
        bot.send_message(message.chat.id, "To‘g‘ri javobni tanlang:", reply_markup=kb)
        return


@bot.callback_query_handler(func=lambda c: c.data.startswith("delivery:"))
def admin_delivery_choice(call):
    uid = call.from_user.id
    state = states.get(uid)
    if not is_admin(uid) or not state or state.get("step") != "content_delivery":
        bot.answer_callback_query(call.id, "Bu amal eskirgan.")
        return
    choice = call.data.split(":", 1)[1]
    if choice == "link":
        state["step"] = "content_link"
        bot.send_message(call.message.chat.id, "Havolani yuboring:")
    elif choice == "file":
        state["step"] = "content_file"
        bot.send_message(call.message.chat.id, "Rasm, video yoki hujjat yuboring:")
    else:
        bot.answer_callback_query(call.id, "Noto‘g‘ri tanlov.")
        return
    bot.answer_callback_query(call.id)


# ---------------- WEBHOOK SERVER ----------------
@app.get("/")
def index():
    return "Foydali_bot ishlayapti!", 200


@app.get("/health")
def health():
    return {"status": "ok"}, 200


@app.post("/webhook")
def telegram_webhook():
    if request.headers.get("content-type", "").split(";")[0] != "application/json":
        return "Bad Request", 400

    try:
        raw_update = request.get_data(as_text=True)
        update = telebot.types.Update.de_json(raw_update)
        log.info("Webhook update qabul qilindi: update_id=%s", update.update_id)

        # threaded=False sababli handlerlar shu yerning o'zida bajariladi.
        bot.process_new_updates([update])
        return "OK", 200
    except Exception:
        log.exception("Webhook update qayta ishlanmadi")
        return "Internal Server Error", 500


def startup_check():
    init_db()
    me = bot.get_me()
    log.info("Telegram bot ulandi: @%s (id=%s)", me.username, me.id)
    if not me.username:
        raise RuntimeError("Telegram bot username aniqlanmadi.")
    webhook_info = bot.get_webhook_info()
    if webhook_info.url != WEBHOOK_URL:
        bot.set_webhook(url=WEBHOOK_URL, drop_pending_updates=False)
    log.info("Webhook manzili: %s", WEBHOOK_URL)
    log.info("Webhook holati: %s", bot.get_webhook_info())


startup_check()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "10000")))

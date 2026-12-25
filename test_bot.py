# -*- coding: utf-8 -*-
"""Soxta Telegram bilan to'liq sinov (internet kerak emas): python test_bot.py"""
import io, json, logging, os, shutil, sqlite3, subprocess, sys, tempfile, threading, itertools, urllib.request
import requests

OWNER, SECRET = 1000, "test_secret"
TMP = os.environ.get("TEST_TMP") or tempfile.mkdtemp()
os.environ.update(BOT_TOKEN="111:TESTTOKEN", OWNER_ID=str(OWNER), RENDER_EXTERNAL_URL="https://x.onrender.com",
                  WEBHOOK_SECRET=SECRET, DB_PATH=os.path.join(TMP, "foydali_bot.db"),
                  LOG_FILE=os.path.join(TMP, "bot.log"), BACKUP_DIR=os.path.join(TMP, "backups"))

# ---------- soxta Telegram ----------
CALLS, FILES, BUTTONS, PROBLEMS = [], {}, set(), []
PINNED_FILE = os.path.join(TMP, "pinned.json")
ids = itertools.count(1)
MENUS = ("Bo‘limlar va vositalar", "ADMIN PANEL", "Quiz kategoriyasini")


class Response:
    def __init__(self, data, content=None):
        self.status_code, self.reason = 200, "OK"
        self.content = content if content is not None else json.dumps(data).encode()
        self.text = self.content.decode("utf-8", "replace")
        self._data = data
    def json(self):
        return self._data


def fake(session, method, url, params=None, files=None, **kw):
    if "/file/bot" in url:
        with open(os.path.join(TMP, url.split("/")[-1]), "rb") as fh:
            return Response(None, fh.read())
    name, p = url.rsplit("/", 1)[-1], dict(params or {})
    CALLS.append((name, p))
    text = p.get("text") or p.get("caption") or ""
    if len(text) > 4096 or "\\n" in text:
        PROBLEMS.append(("matn", name, text[:80]))
    if p.get("reply_markup"):
        for row in json.loads(p["reply_markup"]).get("inline_keyboard", []):
            for b in row:
                data = b.get("callback_data")
                if data:
                    BUTTONS.add(data)
                    if len(data.encode()) > 64:
                        PROBLEMS.append(("callback uzun", data))
            if any(m in text for m in MENUS) and not 2 <= len(row) <= 3:
                PROBLEMS.append(("qator", text[:30], [b["text"] for b in row]))
    chat = {"id": int(p.get("chat_id", 1) if str(p.get("chat_id", 1)).lstrip("-").isdigit() else -100), "type": "private"}
    msg = {"message_id": next(ids), "date": 0, "chat": chat}
    if name == "getMe":
        result = {"id": 111, "is_bot": True, "first_name": "B", "username": "test_bot"}
    elif name == "getChat":
        result = dict(chat, title="Kanal", username="kanal", accent_color_id=0, max_reaction_count=0)
        if os.path.exists(PINNED_FILE):
            result["pinned_message"] = json.load(open(PINNED_FILE, encoding="utf-8"))
    elif name == "getWebhookInfo":
        result = {"url": "", "has_custom_certificate": False, "pending_update_count": 0}
    elif name == "getChatMember":
        result = {"status": "creator", "is_anonymous": False, "user": {"id": 111, "is_bot": True, "first_name": "B"}}
    elif name == "sendDocument":
        doc = (files or {}).get("document")
        stream = doc[1] if isinstance(doc, tuple) else doc
        stream = getattr(stream, "file", stream)
        fid = f"f{next(ids)}"
        if hasattr(stream, "read"):
            FILES[fid] = os.path.join(TMP, fid)
            open(FILES[fid], "wb").write(stream.read())
        msg["document"] = {"file_id": fid, "file_unique_id": fid}
        msg["caption"] = p.get("caption", "")
        if msg["caption"].startswith("#foydali_backup"):
            json.dump(msg, open(PINNED_FILE, "w", encoding="utf-8"))
        result = msg
    elif name == "getFile":
        result = {"file_id": p["file_id"], "file_unique_id": "u", "file_path": os.path.join(TMP, p["file_id"])}
    elif name.startswith("send"):
        result = msg
    elif name == "copyMessage":
        result = {"message_id": next(ids)}
    else:
        result = True
    return Response({"ok": True, "result": result})


requests.Session.request = fake


class FakeUrl(io.BytesIO):
    def __exit__(self, *a): return False


urllib.request.urlopen = lambda *a, **k: FakeUrl(json.dumps(
    {"responseStatus": 200, "responseData": {"translatedText": "Hello"}}).encode())


class Errors(logging.Handler):
    def emit(self, record):
        if record.levelno >= logging.ERROR:
            PROBLEMS.append(("log", self.format(record)))


def legacy_database(path):
    """3.x sxemasi: yangi ustunlarsiz, ma'lumotlar bilan."""
    c = sqlite3.connect(path)
    c.executescript("""
    CREATE TABLE users(user_id INTEGER PRIMARY KEY,username TEXT,first_name TEXT,language TEXT DEFAULT 'uz');
    CREATE TABLE content(id INTEGER PRIMARY KEY AUTOINCREMENT,section TEXT NOT NULL,title TEXT NOT NULL,description TEXT DEFAULT '',url TEXT DEFAULT '',file_id TEXT DEFAULT '',created_at TEXT);
    CREATE TABLE favorites(user_id INTEGER,content_id INTEGER,PRIMARY KEY(user_id,content_id));
    CREATE TABLE quiz_results(id INTEGER PRIMARY KEY AUTOINCREMENT,user_id INTEGER,category TEXT,score INTEGER,total INTEGER,created_at TEXT);
    INSERT INTO users VALUES(5,'eski','Eski','uz');
    INSERT INTO content(id,section,title) VALUES(7,'movies','Eski kino'),(42,'series','Eski serial');
    INSERT INTO favorites VALUES(5,7);
    INSERT INTO quiz_results(user_id,category,score,total) VALUES(5,'IT',8,10),(5,'IT',6,10);
    """)
    c.commit(); c.close()


# ---------- yangilanishlar ----------
uids = itertools.count(1)


def user(uid): return {"id": uid, "is_bot": False, "first_name": f"U{uid}"}


def message(uid, text=None, **extra):
    m = {"message_id": next(ids), "date": 0, "chat": {"id": uid, "type": "private"}, "from": user(uid), **extra}
    if text is not None:
        m["text"] = text
        if text.startswith("/"):
            m["entities"] = [{"type": "bot_command", "offset": 0, "length": len(text.split()[0])}]
    return {"update_id": next(uids), "message": m}


def callback(uid, data):
    return {"update_id": next(uids), "callback_query": {
        "id": str(next(ids)), "chat_instance": "x", "from": user(uid), "data": data,
        "message": {"message_id": 1, "date": 0, "chat": {"id": uid, "type": "private"}}}}


def main():
    legacy_database(os.environ["DB_PATH"])
    import bot as B
    import database as D
    handler = Errors(); logging.getLogger().addHandler(handler)
    client = B.app.test_client()
    passed = []

    def post(update, secret=SECRET):
        return client.post("/webhook", json=update, headers={"X-Telegram-Bot-Api-Secret-Token": secret})

    def say(uid, text=None, **kw):
        CALLS.clear(); assert post(message(uid, text, **kw)).status_code == 200
        return " ".join(str(p.get("text", p.get("caption", ""))) for _, p in CALLS)

    def click(uid, data):
        CALLS.clear(); assert post(callback(uid, data)).status_code == 200
        return " ".join(str(p.get("text", p.get("caption", ""))) for _, p in CALLS)

    def ok(name, condition):
        assert condition, f"XATO: {name}; {PROBLEMS[:5]}"
        passed.append(name)

    ok("eski ID va kodlar", [(r["id"], r["code"]) for r in D.all_rows("SELECT id,code FROM content ORDER BY id")] == [(7, 1), (42, 2)])
    ok("eski foydalanuvchi va sevimli", D.value("SELECT COUNT(*) FROM users") == 1 and D.value("SELECT COUNT(*) FROM favorites") == 1)
    ok("eski quizdan ball bir marta", D.value("SELECT SUM(points) FROM user_points WHERE user_id=5") == 80)
    ok("migratsiyadan oldin backup", any("premigration" in f for f in os.listdir(D.BACKUP_DIR)))
    D.migrate(OWNER)
    ok("migratsiyani takrorlash xavfsiz", D.value("SELECT SUM(points) FROM user_points WHERE user_id=5") == 80)

    ok("webhook secret", post(message(5, "/ping"), "xato").status_code == 403)
    u = message(5, "/ping"); CALLS.clear(); post(u); post(u)
    ok("takroriy update", sum(n == "sendMessage" for n, _ in CALLS) == 1)

    say(5, "/start"); say(OWNER, "/start")
    ok("kalkulyator", "Natija: <code>150</code>" in (click(5, "tool|calculator") and say(5, "25*(4+2)")))
    click(5, "tool|calculator")
    ok("nolga bo‘lish", "Nolga" in say(5, "1/0")); say(5, "/cancel")
    click(5, "tool|translate"); ok("tarjimon", "Hello" in say(5, "uz-en: Salom"))
    click(5, "tool|qr"); say(5, "salom"); ok("qr", any(n == "sendPhoto" for n, _ in CALLS))
    click(5, "tool|decorate"); ok("matn bezash", "𝚜𝚊𝚕𝚘𝚖" in say(5, "salom"))
    ok("parol", "Parol" in click(5, "tool|password"))

    # admin: har bir bo'limga kontent
    for i, (key, label) in enumerate(B.SECTIONS.items()):
        click(OWNER, "admin|add"); say(OWNER, label); say(OWNER, f"Nom {key}"); say(OWNER, "tavsif")
        say(OWNER, "HA"); say(OWNER, "https://example.com/v"); say(OWNER, "/done")
    ok("12 bo‘limga kontent qo‘shish", D.value("SELECT COUNT(*) FROM content") == 14)
    cid = D.value("SELECT id FROM content WHERE title='Nom books'")
    click(OWNER, "admin|edit"); say(OWNER, str(D.value("SELECT code FROM content WHERE id=?", (cid,))))
    click(OWNER, f"ed|{cid}|title"); say(OWNER, "Kitob")
    ok("tahrirlash, ID o‘zgarmaydi", D.value("SELECT title FROM content WHERE id=?", (cid,)) == "Kitob")
    click(OWNER, f"ed|{cid}|media"); say(OWNER, document={"file_id": "d1", "file_unique_id": "d1"})
    ok("media tahrirlash", D.value("SELECT file_id FROM content WHERE id=?", (cid,)) == "d1")
    click(OWNER, "admin|editcode"); say(OWNER, "1"); say(OWNER, "500")
    ok("kod o‘zgartirish", D.value("SELECT code FROM content WHERE id=7") == 500)

    click(5, f"fav|{cid}"); ok("sevimli kitob", cid in [r["id"] for r in B.S.favorites(5)])
    ok("sevimlilar ro‘yxati", "Sevimlilar" in click(5, "menu|favorites"))
    click(5, f"unfav|{cid}"); ok("sevimlidan o‘chirish", cid not in [r["id"] for r in B.S.favorites(5)])
    say(5, "🎬 Kinolar"); click(5, "menu|search"); ok("qidiruv", "Eski kino" in say(5, "Eski kino"))
    ok("tarix", "Eski kino" in click(5, "menu|history"))
    click(5, "hist|yes"); ok("tarixni tozalash", B.S.history(5) == ([], []))

    def play(uid):
        click(uid, "quizcat|IT")
        while uid in B.quiz_sessions:
            s = B.quiz_sessions[uid]
            click(uid, f"answer|{s['i']}|{s['items'][s['i']]['correct']}")

    play(5); first = B.S.total_points(5); play(5)
    ok("takroriy ball yo‘q", first == 180 and B.S.total_points(5) == 180)
    ok("yutuqlar", {"first_quiz", "perfect", "points100"} <= {a["code"] for a in B.S.profile(5)["achievements"]})
    ok("profil", all(w in say(5, "👤 Profil") for w in ("Daraja", "Ball", "Yutuqlar", "Ism")))
    ok("reyting", "U5" in click(5, "menu|rating"))

    for data in ("admin|stats", "admin|delete", "bc|yes", f"delyes|{cid}", f"ublock|{OWNER}"):
        before = D.value("SELECT COUNT(*) FROM content")
        click(5, data)
        ok(f"oddiy foydalanuvchiga taqiq: {data}", D.value("SELECT COUNT(*) FROM content") == before
           and not any(n == "sendMessage" for n, _ in CALLS))

    click(OWNER, "admin|broadcast"); say(OWNER, "e'lon"); click(OWNER, "bc|yes")
    for t in threading.enumerate():
        if t is not threading.current_thread() and t.name != "backup": t.join(10)
    ok("xabar yuborish", D.value("SELECT COUNT(*) FROM admin_logs WHERE action='broadcast'") == 1)
    click(OWNER, "ublock|5"); ok("blok", say(5, "/ping") == ""); click(OWNER, "uunblock|5")
    ok("blokdan chiqarish", "Pong" in say(5, "/ping"))
    click(OWNER, "admin|channel_add"); say(OWNER, "@kanal")
    click(OWNER, "channel|toggle|-100"); ok("kanal", D.value("SELECT auto_post FROM channels") == 1)
    click(OWNER, "admin|add"); say(OWNER, "🎬 Kinolar"); say(OWNER, "Post"); say(OWNER, "-"); say(OWNER, "HA"); say(OWNER, "/skip"); say(OWNER, "/done")
    ok("kanalga avtopost", D.value("SELECT COUNT(*) FROM events WHERE event='channel_post'") == 1)
    click(OWNER, "admin|premium"); say(OWNER, "5"); say(OWNER, "30"); ok("premium", "🟢" in say(5, "💎 Premium"))
    say(5, "📩 Bog‘lanish"); say(5, "savol"); ok("murojaat", D.value("SELECT COUNT(*) FROM contacts") == 1)
    ok("javob", "yuborildi" in say(OWNER, "/reply 5 salom"))
    click(OWNER, "admin|addquestion")
    for t in ("Kino", "S?", "1", "2", "3", "4", "A", "-"): say(OWNER, t)
    ok("quiz savoli", D.value("SELECT COUNT(*) FROM questions") == 11)
    click(OWNER, f"delcontent|{D.value('SELECT code FROM content WHERE id=?', (cid,))}")
    ok("o‘chirish tasdiq so‘raydi", D.value("SELECT COUNT(*) FROM content WHERE id=?", (cid,)) == 1)
    click(OWNER, f"delyes|{cid}"); ok("o‘chirish", D.value("SELECT COUNT(*) FROM content WHERE id=?", (cid,)) == 0)

    # barcha chiqqan tugmalarni bosib chiqish
    clicked = set()
    click(OWNER, "menu|home"); click(OWNER, "admin|home")
    while BUTTONS - clicked:
        data = sorted(BUTTONS - clicked)[0]; clicked.add(data)
        click(OWNER, data)
        ok(f"tugma {data}", any(n == "answerCallbackQuery" for n, _ in CALLS))
        B.states.clear()
    print("bosilgan tugmalar:", len(clicked))

    # parallel foydalanuvchilar
    errors, base = [], D.value("SELECT COUNT(*) FROM users")
    # tugmalar sinovi o'chirish tugmalarini ham bosadi, shuning uchun yangi kontent
    D.run("INSERT INTO content(id,section,title,code) VALUES(9000,'movies','Parallel',9000)")

    def worker(uid):
        try:
            c = B.app.test_client()
            for upd in (message(uid, "/start"), callback(uid, "fav|9000"), callback(uid, "menu|profile"), callback(uid, "quizcat|IT"), callback(uid, "answer|0|a")):
                assert c.post("/webhook", json=upd, headers={"X-Telegram-Bot-Api-Secret-Token": SECRET}).status_code == 200
        except Exception as e:
            errors.append(e)

    threads = [threading.Thread(target=worker, args=(2000 + i,)) for i in range(40)]
    [t.start() for t in threads]; [t.join() for t in threads]
    ok("40 parallel foydalanuvchi", not errors and D.value("SELECT COUNT(*) FROM users") == base + 40
       and D.value("SELECT COUNT(*) FROM favorites WHERE user_id>=2000") == 40)
    ok("health", client.get("/health").status_code == 200)

    # backup -> disk o'chishi -> avtomatik tiklash
    say(OWNER, "/backup"); ok("backup pin qilindi", os.path.exists(PINNED_FILE))
    counts = (D.value("SELECT COUNT(*) FROM content"), D.value("SELECT COUNT(*) FROM users"))
    for f in os.listdir(TMP):
        if f.startswith("foydali_bot.db"): os.remove(os.path.join(TMP, f))
    B.startup()
    ok("disk o‘chgach tiklash", counts == (D.value("SELECT COUNT(*) FROM content"), D.value("SELECT COUNT(*) FROM users")))
    saved = json.load(open(PINNED_FILE))["document"]["file_id"]
    D.run("DELETE FROM content")
    say(OWNER, document={"file_id": saved, "file_unique_id": saved}, caption="/restore")
    ok("/restore buyrug‘i", D.value("SELECT COUNT(*) FROM content") == counts[0])

    ok("xato, uzun qator, log xatosi yo‘q", not PROBLEMS)
    print(f"O‘TDI: {len(passed)} ta tekshiruv")


if __name__ == "__main__":
    main()

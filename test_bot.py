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
MENUS = ("Qo‘shimcha bo‘limlar", "ADMIN PANEL", "Quiz kategoriyasini")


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
        result.update(dict.fromkeys(("can_join_groups", "can_read_all_group_messages", "supports_guest_queries",
            "supports_inline_queries", "can_connect_to_business", "has_main_web_app", "has_topics_enabled",
            "allows_users_to_create_topics", "has_topic_sidebar", "can_manage_bots", "supports_join_request_queries",
            "needs_inline_query_location"), False))
    elif name == "getChat":
        result = dict(chat, title="Kanal", username="kanal", accent_color_id=0, max_reaction_count=0, accepted_gift_types={"unlimited_gifts": False, "limited_gifts": False, "unique_gifts": False, "premium_subscription": False, "gifts_from_channels": False})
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


def new_features(B, D, say, click, ok):
    markups = lambda: [json.loads(p["reply_markup"]) for _, p in CALLS if p.get("reply_markup")]
    say(5, "/start")
    bottom = [m["keyboard"] for m in markups() if "keyboard" in m][0]
    ok("pastki menyu", [[b["text"] for b in r] for r in bottom] == [
        ["🏠 Bosh menu", "👤 Profil"], ["🎬 Kinolar", "📺 Seriallar"], ["🎨 Multfilmlar", "🦸 Anime"],
        ["⭐ Sevimlilar", "ℹ️ Yordam"], ["💎 Premium", "📩 Bog‘lanish"]])
    ok("pastki tugmalar rangli", all(b.get("style") in ("primary", "success", "danger") for r in bottom for b in r))
    top = [b for m in markups() if "inline_keyboard" in m for r in m["inline_keyboard"] for b in r]
    ok("yuqori menyu", [b["text"] for b in top] == ["🧩 Quiz", "🏆 Reyting", "🎮 O‘yinlar", "🔗 QR-kod", "🌐 Saytimiz", "➕ Guruhga", "➕ Kanalga"]
       and all(b.get("style") for b in top))
    ok("Bosh menu salomlashuvga qaytaradi", "Assalomu alaykum" in say(5, "🏠 Bosh menu"))
    ok("Sevimlilar tugmasi", "Sevimlilar" in say(5, "⭐ Sevimlilar"))
    ok("Yordam tugmasi", "Yordam" in say(5, "ℹ️ Yordam"))

    D.run("DELETE FROM content")
    with D.db() as c:
        for cid, section, title, code in ((1, "movies", "O‘rgimchak odam", 1), (2, "series", "Qasoskorlar", 2),
                                          (3, "movies", "Qasoskorlar final", 3)):
            c.execute("INSERT INTO content(id,section,title,code,file_id,media_type,created_at,created_by) VALUES(?,?,?,?,'v','video','2026-12-25T09:00:00',?)",
                      (cid, section, title, code, OWNER))
    ok("kodlar umumiy", B.next_code() == 4)
    text = say(5, "🎬 Kinolar")
    ok("bo‘lim ro‘yxat chiqaradi, video yubormaydi", "O‘rgimchak odam" in text and "Qasoskorlar final" in text and not any(n == "sendVideo" for n, _ in CALLS))
    say(5, "1"); ok("kod bilan", any(n == "sendVideo" for n, _ in CALLS))
    say(5, "📺 Seriallar"); ok("boshqa bo‘lim kodi", "bo‘limida" in say(5, "1"))
    say(5, "🎬 Kinolar"); say(5, "o'RGIMCHAK"); ok("nom, tutuq belgisiz", any(n == "sendVideo" for n, _ in CALLS))
    ok("bo‘limsiz yozish ham qidiradi", "Topildi: 2" in say(5, "qasoskor") and not any(n == "sendVideo" for n, _ in CALLS))
    ok("topilmadi", "topilmadi" in say(5, "zzzz"))
    ok("yangi", "Yangi" in click(5, "new|all"))
    ok("top", "Top" in click(5, "top|movies") and "👁" in click(5, "top|movies"))
    click(5, "rand|series"); ok("tasodifiy", any(n == "sendVideo" for n, _ in CALLS))

    click(OWNER, "admin|epadd"); say(OWNER, "2"); say(OWNER, "1")
    for i in range(3):
        say(OWNER, video={"file_id": f"e{i}", "file_unique_id": f"e{i}", "width": 1, "height": 1, "duration": 1})
    say(OWNER, video={"file_id": "e9", "file_unique_id": "e9", "width": 1, "height": 1, "duration": 1}, caption="10")
    ok("qismlar", [r["episode"] for r in B.S.episodes(2, 1)] == [1, 2, 3, 10])
    ok("band qism", "allaqachon" in say(OWNER, video={"file_id": "x", "file_unique_id": "x", "width": 1, "height": 1, "duration": 1}, caption="1"))
    click(OWNER, "epdone|2"); click(OWNER, "epadd|2"); say(OWNER, "2"); say(OWNER, "https://example.com/s2e1")
    ok("fasllar", B.S.seasons(2) == [1, 2] and "Faslni" in click(5, "eps|2"))
    ok("qismlar ro‘yxati", "1-fasl" in click(5, "eps|2|1"))
    first = B.S.episodes(2, 1)[0]["id"]
    click(5, f"ep|{first}"); ok("qism yuboriladi", any(n == "sendVideo" for n, _ in CALLS))
    last = B.S.episodes(2, 1)[-1]
    ok("fasllar orasida o‘tish", B.S.neighbours(last)[1]["id"] == B.S.episodes(2, 2)[0]["id"])
    click(5, f"epdelyes|{first}"); ok("oddiy foydalanuvchi qism o‘chirolmaydi", B.S.episode(first) is not None)
    click(OWNER, f"epdelyes|{first}"); ok("admin qism o‘chiradi", B.S.episode(first) is None)
    text = click(OWNER, "admin|added")
    ok("kim va qachon qo‘shgan", "Qasoskorlar" in text and "25.12.2026 14:00" in text and str(OWNER) in text and "Qismlar: 4" in text)
    ok("ro‘yxat filtri", "Qasoskorlar final" not in click(OWNER, "added|series|0"))
    click(OWNER, "delyes|2"); ok("serial o‘chsa qismlari ham", B.S.episode_count(2) == 0)


def group_features(B, D, say, click, ok, post):
    import groups
    GROUP = {"id": -1001, "type": "supergroup", "title": "Guruh <1>"}
    MEMBER, CHAT_ADMIN = 7001, 7002

    def admins(session, method, url, params=None, **kw):
        if url.endswith("getChatMember"):
            uid = int(params["user_id"])
            status = "creator" if uid in (OWNER, CHAT_ADMIN) else "administrator" if uid == 111 else "member"
            u = {"id": uid, "is_bot": uid == 111, "first_name": "x"}
            result = {"status": status, "user": u, "is_anonymous": False}
            if status == "administrator":
                result.update(dict.fromkeys(("can_be_edited", "can_manage_chat", "can_delete_messages", "can_manage_video_chats",
                    "can_restrict_members", "can_promote_members", "can_change_info", "can_invite_users", "can_post_stories",
                    "can_edit_stories", "can_delete_stories"), True))
            CALLS.append(("getChatMember", dict(params)))
            return Response({"ok": True, "result": result})
        return fake(session, method, url, params=params, **kw)

    requests.Session.request = admins

    def send(update):
        CALLS.clear(); assert post(update).status_code == 200
        return " ".join(str(p.get("text", p.get("caption", ""))) for _, p in CALLS)

    def group(uid, text=None, chat=GROUP, **extra):
        u = message(uid, text, **extra); u["message"]["chat"] = chat
        return send(u)

    def names():
        return [n for n, _ in CALLS]

    def keyboards_safe():
        for _, p in CALLS:
            if not str(p.get("chat_id", "")).startswith("-"):
                continue  # faqat guruh va kanalga yuborilganlar
            m = json.loads(p["reply_markup"]) if p.get("reply_markup") else {}
            if "keyboard" in m or any("callback_data" in b for r in m.get("inline_keyboard", []) for b in r):
                return False
        return True

    def member(new, old, uid=OWNER, chat=GROUP):
        bot_user = {"id": 111, "is_bot": True, "first_name": "B"}
        def status(s):
            d = {"status": s, "user": bot_user}
            if s == "kicked": d["until_date"] = 0
            if s == "administrator":
                d.update(dict.fromkeys(("can_be_edited", "is_anonymous", "can_manage_chat", "can_delete_messages",
                    "can_manage_video_chats", "can_restrict_members", "can_promote_members", "can_change_info",
                    "can_invite_users", "can_post_stories", "can_edit_stories", "can_delete_stories"), True))
            return d
        return send({"update_id": next(uids), "my_chat_member": {"chat": chat, "from": user(uid), "date": 0,
                     "old_chat_member": status(old), "new_chat_member": status(new)}})

    ok("guruhga qo‘shilish", "admin sifatida" in member("administrator", "left") and groups.get(-1001)["active"] == 1)
    users = D.value("SELECT COUNT(*) FROM users")
    for text in ("/start", "salom hammaga", "🎬 Kinolar"):
        group(MEMBER, text); ok(f"guruhda shaxsiy menyu chiqmaydi: {text}", keyboards_safe())
    ok("guruh a’zolari foydalanuvchi bazasiga yozilmaydi", D.value("SELECT COUNT(*) FROM users") == users)
    B.states[MEMBER] = {"step": "calculator"}
    ok("guruh xabari shaxsiy holatni yemaydi", "Natija" not in group(MEMBER, "2+2") and MEMBER in B.states)
    B.states.pop(MEMBER)
    group(MEMBER, "/kino 1"); ok("guruhda kod", "sendVideo" in names() and keyboards_safe())
    group(MEMBER, "1"); ok("guruhda raqam", "sendVideo" in names())
    ok("guruhda nom", "Topildi" in group(MEMBER, "/kino qasoskor") or "sendVideo" in names())
    group(MEMBER, "/kino@boshqa_bot 1"); ok("boshqa bot buyrug‘i", not any(n.startswith("send") for n in names()))

    link = {"entities": [{"type": "url", "offset": 0, "length": 9}]}
    group(MEMBER, "http://a.uz", **link); ok("reklama sukutda o‘chirilmaydi", "deleteMessage" not in names())
    say(CHAT_ADMIN, "/start")
    ok("chat admini ro‘yxatni ko‘radi", "Guruh va kanallar" in say(CHAT_ADMIN, "/chats"))
    click(CHAT_ADMIN, "g|open|-1001"); ok("sozlama kartasi", "Bot holati: ✅ admin" in " ".join(str(p.get("text")) for _, p in CALLS))
    click(MEMBER, "g|t|antilink_on|-1001"); ok("a’zo sozlay olmaydi", groups.get(-1001)["antilink_on"] == 0)
    click(CHAT_ADMIN, "g|t|antilink_on|-1001"); ok("reklama filtri yoqildi", groups.get(-1001)["antilink_on"] == 1)
    group(MEMBER, "http://a.uz", **link); ok("reklama o‘chiriladi", "deleteMessage" in names())
    group(CHAT_ADMIN, "http://a.uz", **link); ok("admin linki qoladi", "deleteMessage" not in names())
    edited = message(MEMBER, "t.me/spam"); edited["edited_message"] = edited.pop("message"); edited["edited_message"].update(chat=GROUP, edit_date=1)
    send(edited); ok("tahrirlangan reklama", "deleteMessage" in names())

    click(CHAT_ADMIN, "g|welcome|-1001"); say(CHAT_ADMIN, "Salom {ism}, bu {guruh} <b>")
    newcomer = {"id": 7009, "is_bot": False, "first_name": "Ali<"}
    text = group(MEMBER, new_chat_members=[newcomer])
    ok("salomlashish", "Ali&lt;" in text and "Guruh &lt;1&gt;" in text and "&lt;b&gt;" in text)

    target = {"reply_to_message": {"message_id": 5, "date": 0, "chat": GROUP, "from": user(MEMBER), "text": "x"}}
    group(MEMBER, "/ban", **target); ok("a’zo ban qilolmaydi", "banChatMember" not in names())
    for command, method in (("/ban", "banChatMember"), ("/unban", "unbanChatMember"), ("/mute 5", "restrictChatMember"), ("/unmute", "restrictChatMember")):
        group(CHAT_ADMIN, command, **target); ok(command, method in names())
    target["reply_to_message"]["from"] = user(CHAT_ADMIN)
    group(CHAT_ADMIN, "/ban", **target); ok("adminni ban qilib bo‘lmaydi", "banChatMember" not in names())

    click(CHAT_ADMIN, "g|post|-1001"); say(CHAT_ADMIN, "Yangilik!"); click(CHAT_ADMIN, "g|send|yes")
    ok("guruhga post", "copyMessage" in names())
    click(CHAT_ADMIN, "g|code|-1001"); say(CHAT_ADMIN, "1"); click(CHAT_ADMIN, "g|send|yes")
    ok("katalogdan post", "sendVideo" in names() and keyboards_safe())

    CHANNEL = {"id": -1002, "type": "channel", "title": "Kanal"}
    member("administrator", "left", chat=CHANNEL)
    click(OWNER, "g|auto|-1002"); ok("avtopost", D.value("SELECT auto_post FROM channels WHERE chat_id='-1002'") == 1)
    post_update = {"update_id": next(uids), "channel_post": {"message_id": 9, "date": 0, "chat": CHANNEL, "text": "/kino 1",
                   "entities": [{"type": "bot_command", "offset": 0, "length": 5}]}}
    send(post_update); ok("kanalda buyruq", "sendVideo" in names() and "deleteMessage" in names() and keyboards_safe())
    click(OWNER, "g|t|commands_on|-1002"); post_update["update_id"] = next(uids); send(post_update)
    ok("buyruq o‘chirilgan", "sendVideo" not in names())
    member("kicked", "administrator", chat=CHANNEL)
    ok("chiqarilganda o‘chadi", groups.get(-1002)["active"] == 0 and D.value("SELECT auto_post FROM channels WHERE chat_id='-1002'") == 0)

    # quiz: takrorlanmaydi va 110 balldan oshadi
    seen, uid = [], 7100
    say(uid, "/start")
    for _ in range(3):
        click(uid, "quizcat|Umumiy")
        while uid in B.quiz_sessions:
            s = B.quiz_sessions[uid]; q = s["items"][s["i"]]; seen.append(q["id"])
            click(uid, f"answer|{s['i']}|{q['correct']}")
    ok("3 quizda savol takrorlanmaydi", len(seen) == 30 and len(set(seen)) == 30)
    ok("110 balldan oshadi", B.S.total_points(uid) == 300)
    ok("g‘alati raqam va ulkan son", "topilmadi" in say(uid, "²") and "topilmadi" in say(uid, "9" * 30))
    ok("savollar ko‘p", D.value("SELECT COUNT(*) FROM questions") > 340)
    requests.Session.request = fake


def site_features(B, D, say, click, ok, client):
    def upload(name):
        fid = name
        open(os.path.join(TMP, fid), "wb").write(b"\xff\xd8poster-" + name.encode())
        return {"file_id": fid, "file_unique_id": fid, "width": 9, "height": 9}

    click(OWNER, "admin|add"); click(OWNER, "csec|cartoons"); say(OWNER, "Sayt <multfilm>"); say(OWNER, "-"); say(OWNER, "HA")
    say(OWNER, "https://secret.example/watch")
    say(OWNER, video={"file_id": "VIDEO1", "file_unique_id": "v", "width": 1, "height": 1, "duration": 1,
                      "thumbnail": upload("thumb1")})
    item = D.one("SELECT * FROM content WHERE title='Sayt <multfilm>'")
    ok("video muqovasi poster bo‘ladi", item["poster_id"] == "thumb1")
    r = client.get("/api/catalog?section=cartoons&q=sayt")
    data = r.get_json()
    ok("API katalog", r.status_code == 200 and r.headers["Access-Control-Allow-Origin"] == "*" and data["total"] == 1
       and data["items"][0]["bot_link"].endswith(f"?start=code_{item['code']}"))
    ok("maxfiy ma’lumot chiqmaydi", "VIDEO1" not in r.get_data(as_text=True) and "secret.example" not in r.get_data(as_text=True)
       and "created_by" not in data["items"][0])
    poster = client.get(data["items"][0]["poster"])
    ok("poster", poster.status_code == 200 and poster.mimetype == "image/jpeg" and poster.data.endswith(b"thumb1"))
    click(OWNER, f"ed|{item['id']}|poster"); say(OWNER, photo=[upload("photo1")])
    click(OWNER, f"ed|{item['id']}|genre"); say(OWNER, "Komediya")
    click(OWNER, f"ed|{item['id']}|year"); say(OWNER, "abc"); say(OWNER, "2025")
    new = client.get("/api/catalog?q=sayt").get_json()["items"][0]
    ok("janr, yil, yangi poster", (new["genre"], new["year"]) == ("Komediya", 2025) and new["poster"] != data["items"][0]["poster"])
    ok("yo‘q poster 404", client.get("/api/poster/999999").status_code == 404
       and client.get("/api/poster/" + "9" * 30).status_code == 404)
    ok("noto‘g‘ri bo‘lim", client.get("/api/catalog?section=books").status_code == 400)
    ok("sahifalash", len(client.get("/api/catalog?limit=1&page=2").get_json()["items"]) == 1)
    ok("botdan saytga tugma", "web_app" in (say(5, "/start") and json.dumps([p.get("reply_markup") for _, p in CALLS])))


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
        click(OWNER, "admin|add"); click(OWNER, f"csec|{key}"); say(OWNER, f"Nom {key}"); say(OWNER, "tavsif")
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

    play(5); first = B.S.total_points(5)
    ref = D.value("SELECT ref FROM user_points WHERE user_id=5 AND ref LIKE 'q:%'")
    ok("takroriy ball yo‘q", first == 180 and not B.S.add_points(5, 10, ref, "x") and B.S.total_points(5) == 180)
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
    click(OWNER, "admin|add"); click(OWNER, "csec|movies"); say(OWNER, "Post"); say(OWNER, "-"); say(OWNER, "HA"); say(OWNER, "/skip"); say(OWNER, "/done")
    ok("kanalga avtopost", D.value("SELECT COUNT(*) FROM events WHERE event='channel_post'") == 1)
    click(OWNER, "admin|premium"); say(OWNER, "5"); say(OWNER, "30"); ok("premium", "🟢" in say(5, "💎 Premium"))
    say(5, "📩 Bog‘lanish"); say(5, "savol"); ok("murojaat", D.value("SELECT COUNT(*) FROM contacts") == 1)
    ok("javob", "yuborildi" in say(OWNER, "/reply 5 salom"))
    click(OWNER, "admin|addquestion")
    for t in ("Kino", "S?", "1", "2", "3", "4", "A", "-"): say(OWNER, t)
    ok("quiz savoli", D.value("SELECT COUNT(*) FROM questions WHERE question='S?'") == 1)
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
    new_features(B, D, say, click, ok)
    group_features(B, D, say, click, ok, post)
    site_features(B, D, say, click, ok, client)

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

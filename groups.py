# -*- coding: utf-8 -*-
"""Guruh va kanallar: qo'shish, sozlash, post yuborish, salomlashish, moderatsiya, kod bilan qidirish.

Guruh/kanalga hech qachon pastki klaviatura yoki callback tugma yuborilmaydi (faqat havola tugmalari).
"""
import html
import logging
import re
import time

from telebot import types

import database as D
import services as S

log = logging.getLogger("foydali_bot.groups")
core = None  # bot.py moduli (setup orqali beriladi)
_username = None

TOGGLES = {"welcome_on": "👋 Salomlashish", "antilink_on": "🚫 Reklama o‘chirish",
           "search_on": "🔎 Kod bilan qidirish", "commands_on": "⌨️ A’zo buyruqlari"}
DEFAULT_WELCOME = "👋 Assalomu alaykum, {ism}! {guruh} guruhiga xush kelibsiz."
GROUP_HELP = ("🤖 <b>Guruh buyruqlari</b>\n/kino KOD yoki NOM — qidirish\n\n<b>Adminlar uchun</b> (xabarga javob qilib):\n"
              "/ban — chiqarib yuborish\n/unban — blokdan olish\n/mute 60 — 60 daqiqa yozishni yopish\n"
              "/unmute — ochish\n/sozlama — sozlamalar")


def setup(module):
    global core
    core = module


def username():
    global _username
    if not _username:
        _username = core.bot.get_me().username
    return _username


def esc(value):
    return html.escape(str(value))


# ---------- Baza ----------
def upsert(chat, added_by=None):
    """Chatni ro'yxatga oladi. Yangi bo'lsa True."""
    cid = str(chat.id)
    with D.db() as c:
        old = c.execute("SELECT title,active FROM chats WHERE chat_id=?", (cid,)).fetchone()
        if not old:
            c.execute("""INSERT INTO chats(chat_id,title,type,username,added_by,added_at,active,welcome_on,
                         antilink_on,search_on,commands_on,welcome_text) VALUES(?,?,?,?,?,?,1,0,0,1,1,'')""",
                      (cid, chat.title or "", chat.type, chat.username or "", added_by, D.now()))
        else:
            c.execute("UPDATE chats SET title=?,type=?,username=?,active=1,added_by=COALESCE(added_by,?) WHERE chat_id=?",
                      (chat.title or "", chat.type, chat.username or "", added_by, cid))
    return not old or not old["active"]


def get(cid):
    return D.one("SELECT * FROM chats WHERE chat_id=?", (str(cid),))


def import_channels():
    """Avval ulangan kanallarni yangi ro'yxatga ham qo'shadi."""
    D.run("""INSERT OR IGNORE INTO chats(chat_id,title,type,username,added_by,added_at,active,welcome_on,
             antilink_on,search_on,commands_on,welcome_text)
             SELECT chat_id,title,'channel',username,added_by,added_at,1,0,0,1,1,'' FROM channels""")


# ---------- Huquqlar ----------
def status_of(cid, uid):
    try:
        return core.bot.get_chat_member(cid, uid).status
    except Exception:
        log.info("a'zolik tekshirilmadi chat=%s user=%s", cid, uid, exc_info=True)
        return None


def can_manage(uid, row):
    """Chat administratori, yoki chatni bot adminlari qo'shgan bo'lsa bot admini."""
    if core.is_admin(uid) and row.get("added_by") and core.is_admin(row["added_by"]):
        return True
    return status_of(row["chat_id"], uid) in ("creator", "administrator")


# ---------- Shaxsiy chatdagi panel ----------
def add_buttons():
    return [types.InlineKeyboardButton("➕ Guruhga qo‘shish", style="success",
                                       url=f"https://t.me/{username()}?startgroup=true&admin=delete_messages+restrict_members+invite_users"),
            types.InlineKeyboardButton("➕ Kanalga qo‘shish", style="primary",
                                       url=f"https://t.me/{username()}?startchannel=true&admin=post_messages+edit_messages+delete_messages")]


def show_list(chat, uid):
    import_channels()
    rows = [r for r in D.all_rows("SELECT * FROM chats WHERE active=1 ORDER BY added_at DESC LIMIT 60") if can_manage(uid, r)]
    k = types.InlineKeyboardMarkup()
    for r in rows:
        icon = "📢" if r["type"] == "channel" else "👥"
        k.row(core.btn(f"{icon} {(r['title'] or r['chat_id'])[:40]}", f"g|open|{r['chat_id']}"))
    k.row(*add_buttons())
    if core.is_admin(uid):
        k.row(core.btn("🔗 Kanalni @username bilan ulash", "admin|channel_add"))
    k.row(core.btn(*core.HOME))
    note = "Sozlash uchun tanlang:" if rows else "Hali ulangan guruh yoki kanal yo‘q. Botni qo‘shib, admin qiling."
    core.safe(chat, f"👥 <b>Guruh va kanallar</b>\n{core.LINE}\n{note}", reply_markup=k)


def show_card(chat, row):
    cid, channel = row["chat_id"], row["type"] == "channel"
    role = status_of(cid, core.bot.get_me().id)
    lines = [f"{'📢' if channel else '👥'} <b>{esc(row['title'])}</b>", core.LINE,
             "Bot holati: " + ("✅ admin" if role == "administrator" else "⚠️ admin emas, funksiyalar ishlamaydi")]
    buttons = []
    for field in (("commands_on",) if channel else tuple(TOGGLES)):
        state = "✅" if row[field] else "❌"
        buttons.append((f"{state} {TOGGLES[field]}", f"g|t|{field}|{cid}", "success" if row[field] else "danger"))
    if channel:
        auto = D.value("SELECT auto_post FROM channels WHERE chat_id=?", (cid,))
        buttons.append((f"{'✅' if auto else '❌'} 🤖 Avtopost", f"g|auto|{cid}", "success" if auto else "danger"))
    else:
        buttons.append(("✏️ Salom matni", f"g|welcome|{cid}"))
    buttons += [("📝 Post yuborish", f"g|post|{cid}"), ("🎬 Katalogdan post", f"g|code|{cid}"),
                ("⬅️ Ro‘yxat", "g|list"), core.HOME]
    core.safe(chat, "\n".join(lines), reply_markup=core.grid(buttons))


def callback(call, chat, uid, arg):
    parts = arg.split("|")
    action = parts[0]
    if action == "list":
        core.ack(call)
        core.states.pop(uid, None)
        return show_list(chat, uid)
    if action == "send":
        core.ack(call)
        return confirm_send(chat, uid, parts[1])
    row = get(parts[-1])
    if not row or not can_manage(uid, row):
        return core.ack(call, "Bu chatni boshqarish huquqingiz yo‘q.", True)
    core.ack(call)
    cid = row["chat_id"]
    if action == "open":
        core.states.pop(uid, None)
    elif action == "t" and parts[1] in TOGGLES:
        D.run(f"UPDATE chats SET {parts[1]}=1-COALESCE({parts[1]},0) WHERE chat_id=?", (cid,))
        core.log_admin(uid, "chat_" + parts[1], cid)
    elif action == "auto":
        with D.db() as c:
            old = c.execute("SELECT auto_post FROM channels WHERE chat_id=?", (cid,)).fetchone()
            if old:
                c.execute("UPDATE channels SET auto_post=? WHERE chat_id=?", (0 if old["auto_post"] else 1, cid))
            else:
                c.execute("INSERT INTO channels(chat_id,title,username,added_by,added_at,auto_post) VALUES(?,?,?,?,?,1)",
                          (cid, row["title"], row["username"], uid, D.now()))
        core.log_admin(uid, "chat_autopost", cid)
    elif action == "welcome":
        return core.ask(chat, uid, "g_welcome", "✏️ Yangi salom matnini yuboring.\n<code>{ism}</code> — a’zo ismi, "
                        "<code>{guruh}</code> — guruh nomi.\n<code>-</code> yuborsangiz standart matn qaytadi.", cid=cid)
    elif action == "post":
        return core.ask(chat, uid, "g_post", "📝 Yuboriladigan <b>bitta</b> xabarni yuboring (matn, rasm, video):", cid=cid)
    elif action == "code":
        return core.ask(chat, uid, "g_code", "🎬 Qaysi kontent? <b>Kodini</b> yuboring:", cid=cid)
    show_card(chat, get(cid))


def state(m, s):
    uid, chat, text = m.from_user.id, m.chat.id, (m.text or "").strip()
    row = get(s["cid"])
    if not row or not can_manage(uid, row):
        core.states.pop(uid, None)
        return core.safe(chat, "Bu chatni boshqarish huquqingiz yo‘q.", reply_markup=core.main_kb(uid))
    step = s["step"]
    if step == "g_welcome":
        D.run("UPDATE chats SET welcome_text=?,welcome_on=1 WHERE chat_id=?", ("" if text == "-" else text[:1000], row["chat_id"]))
        core.log_admin(uid, "chat_welcome", row["chat_id"])
        core.states.pop(uid, None)
        core.safe(chat, "✅ Saqlandi va salomlashish yoqildi.", reply_markup=core.main_kb(uid))
        show_card(chat, get(row["chat_id"]))
    elif step == "g_code":
        item = core.content_by("code", int(text)) if core.is_num(text) and len(text) < 13 else None
        if not item:
            return core.safe(chat, "Bunday kod topilmadi. Qayta yuboring.")
        s.update(step="g_confirm", item=item["id"])
        ask_confirm(chat, f"«{esc(item['title'])}» — {esc(row['title'])} ga yuborilsinmi?")
    elif step == "g_post":
        s.update(step="g_confirm", from_chat=chat, message_id=m.message_id)
        ask_confirm(chat, f"Shu xabar <b>{esc(row['title'])}</b> ga yuborilsinmi?")
    else:
        core.safe(chat, "Tasdiqlash yoki bekor qilish tugmasini bosing.")


def ask_confirm(chat, text):
    core.safe(chat, text, reply_markup=core.grid([("✅ Yuborish", "g|send|yes", "success"),
                                                   ("❌ Bekor qilish", "g|send|no", "danger")]))


def confirm_send(chat, uid, answer):
    s = core.states.get(uid)
    if not s or s["step"] != "g_confirm":
        return core.safe(chat, "Yuboriladigan xabar topilmadi.")
    core.states.pop(uid, None)
    row = get(s["cid"])
    if answer != "yes":
        return core.safe(chat, "Bekor qilindi.", reply_markup=core.main_kb(uid))
    if not row or not can_manage(uid, row):
        return core.safe(chat, "Huquq yo‘q.")
    try:
        if "item" in s:
            item = core.content_by("id", s["item"])
            if not item:
                return core.safe(chat, "Kontent o‘chirilgan.")
            send_card(row["chat_id"], item)
        else:
            core.bot.copy_message(row["chat_id"], s["from_chat"], s["message_id"])
    except Exception:
        log.exception("chatga post yuborilmadi")
        return core.safe(chat, "❌ Yuborilmadi. Bot o‘sha chatda admin va post yuborish huquqiga ega ekanini tekshiring.",
                         reply_markup=core.main_kb(uid))
    core.log_admin(uid, "chat_post", row["chat_id"])
    core.safe(chat, "✅ Yuborildi.", reply_markup=core.main_kb(uid))


# ---------- Guruh/kanal ichida ----------
def send_card(cid, item):
    caption = (f"🎬 <b>{esc(item['title'])}</b>\n<blockquote>🔢 Kod: <code>{item['code']}</code></blockquote>"
               f"\n{esc(item.get('description') or '')}")
    k = types.InlineKeyboardMarkup()
    url = item.get("url") or ""
    if url.startswith(("https://", "http://")):
        k.row(types.InlineKeyboardButton("▶️ Tomosha qilish", url=url))
    k.row(types.InlineKeyboardButton("🤖 Botda ko‘rish", url=f"https://t.me/{username()}?start=code_{item['code']}"))
    core.send_media(cid, item, caption, k)


def search(cid, query, uid):
    query = query.strip()[:100]
    if not query:
        return core.safe(cid, "Masalan: <code>/kino 5</code> yoki <code>/kino nomi</code>")
    if core.is_num(query) and len(query) < 13:
        item = core.content_by("code", int(query))
        rows = [item] if item else []
    else:
        rows = S.find_by_name(query, limit=15)
    if not rows:
        return core.safe(cid, "🔍 Topilmadi.")
    if len(rows) == 1:
        core.event(uid, "content_open", rows[0]["id"])
        return send_card(cid, rows[0])
    lines = ["🔎 <b>Topildi</b>. Kerakligini <code>/kino KOD</code> bilan oching:"]
    lines += [f"<code>{r['code']}</code> — {esc(r['title'][:80])}" for r in rows]
    core.send_lines(cid, lines)


def is_exempt(m):
    """Adminlar, anonim adminlar va bog'langan kanal postlari moderatsiya qilinmaydi."""
    if m.sender_chat and m.sender_chat.id == m.chat.id:
        return True
    if getattr(m, "is_automatic_forward", False):
        return True
    if not m.from_user:
        return True
    if m.sender_chat:  # boshqa kanal nomidan yozilgan xabar
        return False
    return core.is_admin(m.from_user.id) or status_of(m.chat.id, m.from_user.id) in ("creator", "administrator")


def is_ad(m):
    entities = list(m.entities or []) + list(m.caption_entities or [])
    if any(e.type in ("url", "text_link") for e in entities):
        return True
    origin = getattr(m, "forward_origin", None)
    if origin is not None and getattr(origin, "type", "") == "channel":
        return True
    return bool(re.search(r"(t\.me|telegram\.me)/", (m.text or m.caption or ""), re.I))


def moderate(m, row):
    if not (row["antilink_on"] and is_ad(m)) or is_exempt(m):
        return False
    try:
        core.bot.delete_message(m.chat.id, m.message_id)
    except Exception:
        log.warning("reklama o'chirilmadi chat=%s", m.chat.id, exc_info=True)
        return False
    name = esc(m.from_user.first_name) if m.from_user else "Foydalanuvchi"
    core.safe(m.chat.id, f"🚫 {name}, guruhda reklama va havola yuborish mumkin emas.")
    return True


def punish(m, command, args):
    cid, sender = m.chat.id, m.from_user.id
    anonymous = bool(m.sender_chat and m.sender_chat.id == cid)
    if not anonymous and not (core.is_admin(sender) or status_of(cid, sender) in ("creator", "administrator")):
        return core.safe(cid, "⛔ Bu buyruq faqat adminlar uchun.")
    reply = m.reply_to_message
    if reply and reply.from_user and not reply.sender_chat:
        target, rest = reply.from_user.id, args
    elif args and core.is_num(args[0]) and len(args[0]) >= 5:
        target, rest = int(args[0]), args[1:]
    else:
        return core.safe(cid, "Foydalanuvchining xabariga javob qilib yozing (yoki ID kiriting).")
    if command != "unban" and command != "unmute" and status_of(cid, target) in ("creator", "administrator"):
        return core.safe(cid, "Adminga nisbatan qo‘llab bo‘lmaydi.")
    try:
        if command == "ban":
            core.bot.ban_chat_member(cid, target)
            done = "🔨 Guruhdan chiqarildi."
        elif command == "unban":
            core.bot.unban_chat_member(cid, target, only_if_banned=True)
            done = "✅ Blokdan olindi."
        else:
            mute = command == "mute"
            minutes = max(1, min(int(rest[0]), 525600)) if rest and core.is_num(rest[0]) else 60
            allow = not mute
            rights = types.ChatPermissions(
                can_send_messages=allow, can_send_audios=allow, can_send_documents=allow, can_send_photos=allow,
                can_send_videos=allow, can_send_video_notes=allow, can_send_voice_notes=allow, can_send_polls=allow,
                can_send_other_messages=allow, can_add_web_page_previews=allow, can_invite_users=True)
            core.bot.restrict_chat_member(cid, target, until_date=int(time.time()) + minutes * 60 if mute else 0,
                                          permissions=rights)
            done = f"🔇 {minutes} daqiqa yozish yopildi." if mute else "🔊 Yozish ochildi."
    except Exception:
        log.warning("moderatsiya bajarilmadi", exc_info=True)
        return core.safe(cid, "❌ Bajarilmadi. Botga “A’zolarni cheklash” huquqini bering.")
    core.log_admin(sender, "group_" + command, f"{cid} {target}")
    core.safe(cid, done)


def command_of(m):
    """('ban', ['123']) yoki (None, []). Boshqa botga yozilgan buyruq e'tiborsiz."""
    text = (m.text or "").strip()
    if not text.startswith("/"):
        return None, []
    head, *args = text.split()
    name, _, target = head[1:].partition("@")
    if target and target.lower() != username().lower():
        return None, []
    return name.lower(), args


def on_message(m, edited=False):
    if m.chat.type not in ("group", "supergroup"):
        return
    if upsert(m.chat):
        core.changed()
    row = get(m.chat.id)
    if m.content_type == "new_chat_members":
        people = [u for u in (m.new_chat_members or []) if not u.is_bot]
        if row["welcome_on"] and people:
            names = ", ".join(f'<a href="tg://user?id={u.id}">{esc(u.first_name)}</a>' for u in people[:20])
            template = esc(row["welcome_text"] or DEFAULT_WELCOME)
            core.safe(m.chat.id, template.replace("{ism}", names).replace("{guruh}", f"<b>{esc(m.chat.title)}</b>"))
        return
    if moderate(m, row) or edited or not m.from_user:
        return
    command, args = command_of(m)
    if command in ("ban", "unban", "mute", "unmute"):
        return punish(m, command, args)
    if command == "sozlama":
        return core.safe(m.chat.id, f'⚙️ <a href="https://t.me/{username()}?start=chats">Sozlamalarni botda ochish</a>')
    if command in ("help", "start"):
        return core.safe(m.chat.id, GROUP_HELP)
    if command == "kino":
        if row["commands_on"]:
            search(m.chat.id, " ".join(args), m.from_user.id)
        return
    text = (m.text or "").strip()
    if command is None and row["search_on"] and core.is_num(text) and len(text) < 13 and core.content_by("code", int(text)):
        search(m.chat.id, text, m.from_user.id)


def on_channel_post(m):
    if upsert(m.chat):
        core.changed()
    command, args = command_of(m)
    if command == "kino" and get(m.chat.id)["commands_on"] and args:
        try:
            core.bot.delete_message(m.chat.id, m.message_id)
        except Exception:
            log.info("kanal buyrug'i o'chirilmadi", exc_info=True)
        search(m.chat.id, " ".join(args), 0)


def on_membership(u):
    """Bot chatga qo'shildi, admin bo'ldi yoki chiqarildi."""
    if u.chat.type == "private":
        return
    status, before = u.new_chat_member.status, u.old_chat_member.status
    if status in ("left", "kicked"):
        D.run("UPDATE chats SET active=0 WHERE chat_id=?", (str(u.chat.id),))
        D.run("UPDATE channels SET auto_post=0 WHERE chat_id=?", (str(u.chat.id),))
        return core.changed()
    adder = u.from_user.id
    upsert(u.chat, adder)
    core.changed()
    if before in ("left", "kicked") or (status == "administrator" and before != "administrator"):
        role = "admin sifatida ulandi ✅" if status == "administrator" else "qo‘shildi. Endi uni <b>admin</b> qiling."
        core.safe(adder, f"🤖 <b>{esc(u.chat.title)}</b>: bot {role}",
                  reply_markup=core.grid([("⚙️ Sozlash", f"g|open|{u.chat.id}"), core.HOME]))


def register_commands():
    """Telegramdagi "/" menyusi: shaxsiy chat, guruh a'zolari va guruh adminlari uchun alohida."""
    def cmds(*pairs):
        return [types.BotCommand(a, b) for a, b in pairs]
    member = [("kino", "Kod yoki nom bilan qidirish"), ("help", "Yordam")]
    try:
        core.bot.set_my_commands(cmds(("start", "Bosh menu"), ("chats", "Guruh va kanallarim"), ("help", "Yordam"),
                                      ("id", "Telegram ID"), ("cancel", "Bekor qilish")),
                                 scope=types.BotCommandScopeAllPrivateChats())
        core.bot.set_my_commands(cmds(*member), scope=types.BotCommandScopeAllGroupChats())
        core.bot.set_my_commands(cmds(*member, ("ban", "Chiqarib yuborish"), ("unban", "Blokdan olish"),
                                      ("mute", "Yozishni yopish"), ("unmute", "Yozishni ochish"),
                                      ("sozlama", "Guruh sozlamalari")),
                                 scope=types.BotCommandScopeAllChatAdministrators())
    except Exception:
        log.warning("buyruqlar menyusi o'rnatilmadi", exc_info=True)

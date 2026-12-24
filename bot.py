# -*- coding: utf-8 -*-
"""Foydali_bot 4.0 — MEGA UPDATE. Flask webhook + SQLite + pyTelegramBotAPI."""
import os, re, ast, html, json, time, random, string, logging, sqlite3, threading, urllib.parse, urllib.request
from io import BytesIO
from datetime import datetime, timedelta
from flask import Flask, request, jsonify
import telebot
from telebot import types

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
OWNER_ID_RAW = os.getenv("OWNER_ID", "").strip()
BASE_URL = os.getenv("RENDER_EXTERNAL_URL", "").strip().rstrip("/")
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "").strip()
DB_PATH = os.getenv("DB_PATH", "foydali_bot.db")
if not BOT_TOKEN: raise RuntimeError("BOT_TOKEN environment variable topilmadi.")
if not OWNER_ID_RAW.isdigit(): raise RuntimeError("OWNER_ID raqam bo'lishi kerak.")
OWNER_ID = int(OWNER_ID_RAW)
if not BASE_URL.startswith("https://"): raise RuntimeError("RENDER_EXTERNAL_URL HTTPS bo'lishi kerak.")

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("foydali_bot")
app = Flask(__name__)
bot = telebot.TeleBot(BOT_TOKEN, threaded=False, parse_mode="HTML")
lock = threading.RLock()
states, quiz_sessions = {}, {}

SECTIONS = {
 "movies":"🎬 Kinolar", "series":"📺 Seriallar", "cartoons":"🎨 Multfilmlar",
 "anime":"🦸 Anime", "games":"🎮 O‘yinlar", "books":"📚 Kitoblar",
 "news":"📰 Yangiliklar", "tech":"💻 IT va texnologiya", "facts":"💡 Qiziqarli faktlar",
 "logic":"🧠 Mantiqiy savollar", "dictionary":"📖 Lug‘at", "education":"🎓 Ta’lim"
}
LABEL_TO_KEY = {v:k for k,v in SECTIONS.items()}
CATALOG = {"movies","series","cartoons","anime"}
QUIZ_CATEGORIES = ["Umumiy","IT","Kino","Mantiq"]
MONO_MAP = str.maketrans(
 "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ",
 "𝚊𝚋𝚌𝚍𝚎𝚏𝚐𝚑𝚒𝚓𝚔𝚕𝚖𝚗𝚘𝚙𝚚𝚛𝚜𝚝𝚞𝚟𝚠𝚡𝚢𝚣𝙰𝙱𝙲𝙳𝙴𝙵𝙶𝙷𝙸𝙹𝙺𝙻𝙼𝙽𝙾𝙿𝚀𝚁𝚂𝚃𝚄𝚅𝚆𝚇𝚈𝚉")

def now(): return datetime.utcnow().isoformat(timespec="seconds")
def db():
 c=sqlite3.connect(DB_PATH, timeout=30, check_same_thread=False); c.row_factory=sqlite3.Row; return c
def cols(c,t): return {r["name"] for r in c.execute(f"PRAGMA table_info({t})")}
def init_db():
 with lock, db() as c:
  c.executescript("""
  CREATE TABLE IF NOT EXISTS users(user_id INTEGER PRIMARY KEY,username TEXT,first_name TEXT,joined_at TEXT,last_seen TEXT,language TEXT DEFAULT 'uz');
  CREATE TABLE IF NOT EXISTS admins(user_id INTEGER PRIMARY KEY,added_at TEXT);
  CREATE TABLE IF NOT EXISTS content(id INTEGER PRIMARY KEY AUTOINCREMENT,section TEXT NOT NULL,title TEXT NOT NULL,description TEXT DEFAULT '',url TEXT DEFAULT '',file_id TEXT DEFAULT '',created_at TEXT);
  CREATE TABLE IF NOT EXISTS questions(id INTEGER PRIMARY KEY AUTOINCREMENT,category TEXT DEFAULT 'Umumiy',question TEXT NOT NULL,a TEXT NOT NULL,b TEXT NOT NULL,c TEXT NOT NULL,d TEXT NOT NULL,correct TEXT NOT NULL,explanation TEXT DEFAULT '');
  CREATE TABLE IF NOT EXISTS quiz_results(id INTEGER PRIMARY KEY AUTOINCREMENT,user_id INTEGER,category TEXT,score INTEGER,total INTEGER,created_at TEXT);
  CREATE TABLE IF NOT EXISTS favorites(user_id INTEGER,content_id INTEGER,PRIMARY KEY(user_id,content_id));
  CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY AUTOINCREMENT,user_id INTEGER,event TEXT,content_id INTEGER,detail TEXT,created_at TEXT);
  CREATE TABLE IF NOT EXISTS channels(chat_id TEXT PRIMARY KEY,title TEXT,username TEXT,added_by INTEGER,added_at TEXT,auto_post INTEGER DEFAULT 0);
  CREATE TABLE IF NOT EXISTS contacts(id INTEGER PRIMARY KEY AUTOINCREMENT,user_id INTEGER,username TEXT,message TEXT,status TEXT DEFAULT 'new',created_at TEXT);
  CREATE TABLE IF NOT EXISTS premium(user_id INTEGER PRIMARY KEY,until_at TEXT,granted_by INTEGER,created_at TEXT);
  CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT);
  CREATE TABLE IF NOT EXISTS admin_logs(id INTEGER PRIMARY KEY AUTOINCREMENT,admin_id INTEGER,action TEXT,detail TEXT,created_at TEXT);
  """)
  migrations={"content":{"media_type":"TEXT DEFAULT ''","code":"INTEGER","created_by":"INTEGER","updated_at":"TEXT"},
              "users":{"last_seen":"TEXT","joined_at":"TEXT"}}
  for t, fields in migrations.items():
   existing=cols(c,t)
   for name, typ in fields.items():
    if name not in existing: c.execute(f"ALTER TABLE {t} ADD COLUMN {name} {typ}")
  # Give legacy v3.1 content a shared numeric code without deleting any rows.
  used={r[0] for r in c.execute("SELECT code FROM content WHERE code IS NOT NULL")}
  for legacy in c.execute("SELECT id FROM content WHERE code IS NULL ORDER BY id").fetchall():
   n=1
   while n in used:n+=1
   c.execute("UPDATE content SET code=? WHERE id=?",(n,legacy["id"]))
   used.add(n)
  c.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_content_code_unique ON content(code)")
  c.execute("INSERT OR IGNORE INTO admins(user_id,added_at) VALUES(?,?)",(OWNER_ID,now()))
init_db()

def is_admin(uid):
 with lock, db() as c: return c.execute("SELECT 1 FROM admins WHERE user_id=?",(uid,)).fetchone() is not None
def log_admin(uid,action,detail=""):
 with lock, db() as c: c.execute("INSERT INTO admin_logs(admin_id,action,detail,created_at) VALUES(?,?,?,?)",(uid,action,detail[:500],now()))
def event(uid,kind,cid=None,detail=""):
 with lock, db() as c: c.execute("INSERT INTO events(user_id,event,content_id,detail,created_at) VALUES(?,?,?,?,?)",(uid,kind,cid,detail[:300],now()))
def touch(u):
 with lock, db() as c:
  c.execute("""INSERT INTO users(user_id,username,first_name,joined_at,last_seen) VALUES(?,?,?,?,?)
  ON CONFLICT(user_id) DO UPDATE SET username=excluded.username,first_name=excluded.first_name,last_seen=excluded.last_seen""",
  (u.id,u.username or "",u.first_name or "",now(),now()))
def main_kb(uid):
 k=types.ReplyKeyboardMarkup(resize_keyboard=True,row_width=2)
 k.row("🎬 Kinolar","📺 Seriallar"); k.row("🎨 Multfilmlar","🦸 Anime")
 k.row("👤 Profil","🏠 Bosh menu"); k.row("💎 Premium","📩 Bog‘lanish")
 if is_admin(uid): k.row("⚙️ Admin panel")
 return k
def back_kb():
 k=types.ReplyKeyboardMarkup(resize_keyboard=True); k.add("🏠 Bosh menu","❌ Bekor qilish"); return k
def home_inline(uid):
 k=types.InlineKeyboardMarkup(row_width=2)
 pairs=[("🧩 Quiz","menu|quiz"),("📚 Kitoblar","section|books"),("📰 Yangiliklar","section|news"),("💻 IT","section|tech"),
 ("🎮 O‘yinlar","section|games"),("💡 Faktlar","section|facts"),("🧠 Mantiq","section|logic"),("🎓 Ta’lim","section|education"),
 ("📖 Lug‘at","section|dictionary"),("🌍 Tarjimon","tool|translate"),("🔗 QR-kod","tool|qr"),("✍️ Matn bezash","tool|decorate"),
 ("🔐 Parol","tool|password"),("🧮 Kalkulyator","tool|calculator"),("⭐ Sevimlilar","menu|favorites"),("🔎 Qidirish","menu|search")]
 for a,b in pairs: k.add(types.InlineKeyboardButton(a,callback_data=b))
 k.add(types.InlineKeyboardButton("💎 Premium",callback_data="menu|premium"),
        types.InlineKeyboardButton("📩 Bog‘lanish",callback_data="menu|contact"))
 if is_admin(uid): k.add(types.InlineKeyboardButton("⚙️ Admin panel",callback_data="admin|home"))
 return k
def home(chat,uid,greet=False):
 msg=("Assalomu alaykum! 👋\n\nMen <b>Foydali_bot 4.0</b> — kino katalogi, bilim va foydali vositalar platformasiman.\n\n👇 Kerakli bo‘limni tanlang:" if greet else "🏠 <b>Bosh menu</b>\nKerakli bo‘limni tanlang:")
 bot.send_message(chat,msg,reply_markup=main_kb(uid))
 bot.send_message(chat,"✨ <b>Bo‘limlar va vositalar</b>",reply_markup=home_inline(uid))
def safe(chat,text,**kw):
 try: return bot.send_message(chat,text,**kw)
 except Exception: log.exception("send_message failed"); return None
def section_key(text): return LABEL_TO_KEY.get(text)
def next_code(c):
 used={r[0] for r in c.execute("SELECT code FROM content WHERE code IS NOT NULL")}
 n=1
 while n in used: n+=1
 return n
def get_content_by_code(code):
 with lock,db() as c: r=c.execute("SELECT * FROM content WHERE code=?",(code,)).fetchone()
 return dict(r) if r else None

# Safe calculator
_ALLOWED_BIN=(ast.Add,ast.Sub,ast.Mult,ast.Div,ast.FloorDiv,ast.Mod,ast.Pow); _ALLOWED_UNARY=(ast.UAdd,ast.USub)
def calc_node(n):
 if isinstance(n,ast.Expression): return calc_node(n.body)
 if isinstance(n,ast.Constant) and isinstance(n.value,(int,float)) and not isinstance(n.value,bool): return n.value
 if isinstance(n,ast.UnaryOp) and type(n.op) in _ALLOWED_UNARY:
  v=calc_node(n.operand); return v if isinstance(n.op,ast.UAdd) else -v
 if isinstance(n,ast.BinOp) and type(n.op) in _ALLOWED_BIN:
  a,b=calc_node(n.left),calc_node(n.right)
  if isinstance(n.op,ast.Pow) and abs(b)>8: raise ValueError("Daraja juda katta.")
  v={ast.Add:lambda:a+b,ast.Sub:lambda:a-b,ast.Mult:lambda:a*b,ast.Div:lambda:a/b,ast.FloorDiv:lambda:a//b,ast.Mod:lambda:a%b,ast.Pow:lambda:a**b}[type(n.op)]()
  if not isinstance(v,(int,float)) or abs(v)>10**15: raise ValueError("Natija juda katta.")
  return v
 raise ValueError("Faqat oddiy matematik amallar mumkin.")
def calculate(s):
 s=s.replace("×","*").replace("÷","/").replace(",",".").strip()
 if len(s)>100 or not re.fullmatch(r"[0-9+\\-*/().% ]+",s): raise ValueError("Ifodada ruxsat etilmagan belgi bor.")
 return calc_node(ast.parse(s,mode="eval"))

def content_kb(item,uid):
 k=types.InlineKeyboardMarkup(row_width=2)
 k.add(types.InlineKeyboardButton("⭐ Sevimlilarga",callback_data=f"fav|{item['id']}"),
       types.InlineKeyboardButton("📊 Batafsil",callback_data=f"detail|{item['id']}"))
 k.add(types.InlineKeyboardButton("▶️ Tomosha qilish",callback_data=f"watch|{item['id']}"))
 return k
def send_content(chat,item,uid):
 event(uid,"content_open",item["id"])
 title=html.escape(item.get("title") or "Nomsiz")
 caption=f"<b>{title}</b>\n🔢 Kod: <code>{item.get('code') or item['id']}</code>"
 if item.get("description"): caption+="\n\n"+html.escape(item["description"])
 kb=content_kb(item,uid); fid=item.get("file_id") or ""; mt=item.get("media_type") or ""
 try:
  if fid and mt=="photo": bot.send_photo(chat,fid,caption=caption,reply_markup=kb)
  elif fid and mt=="video": bot.send_video(chat,fid,caption=caption,reply_markup=kb)
  elif fid: bot.send_document(chat,fid,caption=caption,reply_markup=kb)
  else: bot.send_message(chat,caption,reply_markup=kb)
 except Exception: log.exception("content send failed"); safe(chat,"Kontentni yuborishda xatolik.")
def show_section(chat,uid,key):
 if key not in SECTIONS: return safe(chat,"Bo‘lim topilmadi.",reply_markup=main_kb(uid))
 with lock,db() as c: rows=c.execute("SELECT * FROM content WHERE section=? ORDER BY id DESC LIMIT 30",(key,)).fetchall()
 event(uid,"section_open",detail=key)
 if not rows: return safe(chat,f"<b>{SECTIONS[key]}</b>\n\nHozircha material yo‘q.",reply_markup=main_kb(uid))
 safe(chat,f"<b>{SECTIONS[key]}</b> — so‘nggi materiallar:",reply_markup=main_kb(uid))
 for r in rows: send_content(chat,dict(r),uid)
def search_content(chat,uid,q):
 q=q.strip()
 if not q: return safe(chat,"Qidiruv matni bo‘sh bo‘lmasin.",reply_markup=main_kb(uid))
 event(uid,"search",detail=q)
 rows=[]
 with lock,db() as c:
  if q.isdigit(): rows=c.execute("SELECT * FROM content WHERE code=?",(int(q),)).fetchall()
  if not rows: rows=c.execute("SELECT * FROM content WHERE title LIKE ? OR description LIKE ? ORDER BY id DESC LIMIT 20",(f"%{q}%",f"%{q}%")).fetchall()
 if not rows: return safe(chat,"🔍 Hech narsa topilmadi.",reply_markup=main_kb(uid))
 safe(chat,f"🔎 Topildi: <b>{len(rows)}</b> ta material.",reply_markup=main_kb(uid))
 for r in rows: send_content(chat,dict(r),uid)

# Quiz
def quiz_kb():
 k=types.InlineKeyboardMarkup(row_width=2)
 for a,b in [("🌐 Umumiy","Umumiy"),("💻 IT","IT"),("🎬 Kino","Kino"),("🧠 Mantiq","Mantiq")]:
  k.add(types.InlineKeyboardButton(a,callback_data="quizcat|"+b))
 return k
def quiz_start(chat,uid,cat):
 with lock,db() as c:
  rows=c.execute("SELECT * FROM questions WHERE category='Umumiy' OR category=? ORDER BY RANDOM() LIMIT 100",(cat,)).fetchall()
 if len(rows)<10: return safe(chat,f"Bu kategoriyada 10 ta savol yo‘q. Hozir: {len(rows)} ta.")
 quiz_sessions[uid]={"items":[dict(x) for x in random.sample(rows,10)],"i":0,"score":0,"cat":cat}
 quiz_send(chat,uid)
def quiz_send(chat,uid):
 s=quiz_sessions.get(uid)
 if not s:return
 i=s["i"]
 if i>=10:
  with lock,db() as c:c.execute("INSERT INTO quiz_results(user_id,category,score,total,created_at) VALUES(?,?,?,?,?)",(uid,s["cat"],s["score"],10,now()))
  quiz_sessions.pop(uid,None); event(uid,"quiz_complete",detail=f"{s['score']}/10")
  k=types.InlineKeyboardMarkup(); k.add(types.InlineKeyboardButton("🔁 Qayta ishlash",callback_data="quiz_restart|"+s["cat"]),types.InlineKeyboardButton("🏆 TOP-10",callback_data="quiz_top"))
  return bot.send_message(chat,f"🏁 <b>Test yakunlandi!</b>\nNatija: <b>{s['score']}/10</b>",reply_markup=k)
 q=s["items"][i]; k=types.InlineKeyboardMarkup(row_width=2)
 for x in "abcd": k.add(types.InlineKeyboardButton(f"{x.upper()}) {q[x]}"[:60],callback_data=f"answer|{i}|{x}"))
 bot.send_message(chat,f"🧩 <b>{i+1}/10-savol</b>\n\n{html.escape(q['question'])}",reply_markup=k)

# Admin UI
def admin_kb():
 k=types.InlineKeyboardMarkup(row_width=2)
 items=[("➕ Kontent qo‘shish","admin|add"),("📚 Kontentlar","admin|contents"),("🕒 Kontent tarixi","admin|history"),
 ("🔎 Kod/nom qidirish","admin|find"),("✏️ Kodni o‘zgartirish","admin|editcode"),("🗑 O‘chirish","admin|delete"),
 ("📊 Global statistika","admin|stats"),("📢 Kanallar","admin|channels"),("💎 Premium boshqaruvi","admin|premium"),
 ("📩 Murojaatlar","admin|contacts"),("➕ Quiz savoli","admin|addquestion"),("👮 Adminlar","admin|admins"),("📜 Admin harakatlari","admin|logs"),
 ("❓ Quiz savollari","admin|questions")]
 for a,b in items:k.add(types.InlineKeyboardButton(a,callback_data=b))
 k.add(types.InlineKeyboardButton("🏠 Bosh menu","menu|home")); return k
def admin_home(chat,uid):
 if not is_admin(uid):return safe(chat,"⛔ Ruxsat yo‘q.")
 bot.send_message(chat,"⚙️ <b>FOYDALI_BOT 4.0 — ADMIN PANEL</b>\nKerakli bo‘limni tanlang:",reply_markup=admin_kb())
def admin_stats(chat):
 with lock,db() as c:
  def count(sql,args=()):return c.execute(sql,args).fetchone()[0]
  users=count("SELECT COUNT(*) FROM users"); content=count("SELECT COUNT(*) FROM content"); questions=count("SELECT COUNT(*) FROM questions")
  admins=count("SELECT COUNT(*) FROM admins"); premium=count("SELECT COUNT(*) FROM premium WHERE until_at>? ",(now(),))
  quiz=count("SELECT COUNT(*) FROM quiz_results"); searches=count("SELECT COUNT(*) FROM events WHERE event='search'")
  opens=count("SELECT COUNT(*) FROM events WHERE event='content_open'"); clicks=count("SELECT COUNT(*) FROM events WHERE event='watch_click'")
  today=now()[:10]; active=count("SELECT COUNT(*) FROM users WHERE last_seen LIKE ?",(today+"%",))
  sections={k:count("SELECT COUNT(*) FROM content WHERE section=?",(k,)) for k in CATALOG}
  ev=c.execute("SELECT event,COUNT(*) n FROM events GROUP BY event ORDER BY n DESC LIMIT 12").fetchall()
 lines=["📊 <b>FOYDALI_BOT — GLOBAL STATISTIKA</b>","",f"👥 Foydalanuvchilar: <b>{users}</b>",f"🟢 Bugun faol: <b>{active}</b>",f"📚 Barcha kontent: <b>{content}</b>"]
 for k,n in sections.items():lines.append(f"{SECTIONS[k]}: <b>{n}</b>")
 lines += [f"🔎 Qidiruvlar: <b>{searches}</b>",f"📖 Kontent ochilishlari: <b>{opens}</b>",f"▶️ Tomosha tugmasi bosilishi: <b>{clicks}</b>",f"🧩 Quiz savollari: <b>{questions}</b>",f"📝 Quiz urinishlari: <b>{quiz}</b>",f"💎 Faol Premium: <b>{premium}</b>",f"👮 Adminlar: <b>{admins}</b>","", "<b>Faollik turlari:</b>"]
 lines += [f"• {html.escape(r['event'])}: {r['n']}" for r in ev]
 bot.send_message(chat,"\\n".join(lines))
def admin_list(chat):
 with lock,db() as c:r=c.execute("SELECT c.code,c.title,c.section,c.created_at,c.created_by,u.username FROM content c LEFT JOIN users u ON u.user_id=c.created_by ORDER BY c.id DESC LIMIT 40").fetchall()
 if not r:return safe(chat,"Kontentlar yo‘q.")
 lines=["🕒 <b>Oxirgi kontentlar (40 ta)</b>"]
 for x in r:
  who="@"+x["username"] if x["username"] else str(x["created_by"] or "noma'lum")
  lines.append(f"#{x['code'] or '-'} — {html.escape(x['title'])} | {SECTIONS.get(x['section'],x['section'])}\\n👤 {html.escape(who)} | {html.escape((x['created_at'] or '')[:16])}")
 for i in range(0,len(lines),10): safe(chat,"\\n".join(lines[i:i+10]))
def channel_connect(chat,uid,identifier):
 try:
  ch=bot.get_chat(identifier)
  me=bot.get_me(); member=bot.get_chat_member(ch.id,me.id)
  if member.status not in ("administrator","creator"): return safe(chat,"❌ Bot kanal administratori emas. Avval kanalga admin qilib qo‘shing.")
  can_post=getattr(member,"can_post_messages",True)
  if not can_post:return safe(chat,"❌ Botda kanalga post yuborish ruxsati yo‘q.")
  with lock,db() as c:c.execute("INSERT OR REPLACE INTO channels(chat_id,title,username,added_by,added_at,auto_post) VALUES(?,?,?,?,?,COALESCE((SELECT auto_post FROM channels WHERE chat_id=?),0))",(str(ch.id),ch.title or "",ch.username or "",uid,now(),str(ch.id)))
  log_admin(uid,"channel_connected",str(ch.id))
  safe(chat,f"✅ Kanal ulandi!\n<b>{html.escape(ch.title or '')}</b>\nID: <code>{ch.id}</code>\nUsername: @{html.escape(ch.username or '-')}")
 except Exception as e:
  log.exception("channel connect"); safe(chat,"Kanalni ulab bo‘lmadi. Bot admin ekanini, kanal ID/username to‘g‘riligini va ruxsatlarini tekshiring.")
def publish_channel(item):
 with lock,db() as c: channels=c.execute("SELECT * FROM channels WHERE auto_post=1").fetchall()
 for ch in channels:
  try:
   text=f"🎬 <b>YANGI KONTENT</b>\\n\\n<b>{html.escape(item['title'])}</b>\\n🔢 Kod: <code>{item['code']}</code>\\n\\n{html.escape(item.get('description') or '')}"
   k=types.InlineKeyboardMarkup(); 
   if item.get("url","").startswith(("https://","http://")):k.add(types.InlineKeyboardButton("▶️ Tomosha qilish",url=item["url"]))
   else:k.add(types.InlineKeyboardButton("🔎 Botda qidirish",url=f"https://t.me/{bot.get_me().username}?start=code_{item['code']}"))
   if item.get("file_id") and item.get("media_type")=="photo":bot.send_photo(ch["chat_id"],item["file_id"],caption=text,reply_markup=k)
   elif item.get("file_id") and item.get("media_type")=="video":bot.send_video(ch["chat_id"],item["file_id"],caption=text,reply_markup=k)
   else:bot.send_message(ch["chat_id"],text,reply_markup=k)
   event(0,"channel_post",item["id"],str(ch["chat_id"]))
  except Exception:log.exception("channel auto post failed")
def add_content_prompt(chat,uid):
 states[uid]={"step":"c_section"}
 k=types.ReplyKeyboardMarkup(resize_keyboard=True,row_width=2)
 for key in CATALOG:k.add(SECTIONS[key])
 k.add("❌ Bekor qilish")
 bot.send_message(chat,"Kontent turini tanlang:",reply_markup=k)
def admin_state(m,s):
 uid=m.from_user.id; chat=m.chat.id; t=(m.text or "").strip(); step=s["step"]
 if not is_admin(uid):states.pop(uid,None);return safe(chat,"Admin huquqi kerak.")
 if step=="c_section":
  key=section_key(t)
  if key not in CATALOG:return safe(chat,"Kinolar, Seriallar, Multfilmlar yoki Anime tanlang.")
  s.update(step="c_title",section=key);safe(chat,"Kontent nomini yuboring:")
 elif step=="c_title":
  if not t:return safe(chat,"Nom bo‘sh bo‘lmasin.")
  s.update(step="c_desc",title=t[:180]);safe(chat,"Tavsif yuboring yoki - yozing:")
 elif step=="c_desc":
  s.update(step="c_code",description="" if t=="-" else t[:1000])
  with lock,db() as c: suggested=next_code(c)
  s["suggested"]=suggested;s["step"]="c_code"
  safe(chat,f"🔢 Taklif qilinayotgan kod: <b>{suggested}</b>\\nShu kodni qabul qiling yoki boshqa BO‘SH raqam kiriting:")
 elif step=="c_code":
  if t.lower() in ("ha","ok","qabul","yes"): code=s["suggested"]
  elif t.isdigit() and int(t)>0: code=int(t)
  else:return safe(chat,"Musbat raqam kiriting yoki HA deb yuboring.")
  with lock,db() as c:
   if c.execute("SELECT 1 FROM content WHERE code=?",(code,)).fetchone():return safe(chat,"❌ Bu kod band. Boshqa bo‘sh raqam kiriting.")
  s["code"]=code;s["step"]="c_url";safe(chat,"Tomosha qilish havolasini yuboring yoki /skip yozing. Keyin media yuborish mumkin:")
 elif step=="c_url":
  if t=="/skip":s["url"]="";s["step"]="c_media";return safe(chat,"Rasm, video yoki hujjat yuboring. Mediasiz saqlash uchun /done yozing:")
  if not t.startswith(("https://","http://")):return safe(chat,"Havola http:// yoki https:// bilan boshlansin yoki /skip.")
  s["url"]=t;s["step"]="c_media";safe(chat,"Rasm/video/hujjat yuboring yoki /done yozing:")
 elif step=="c_media":
  if t=="/done": fid,mt="",""
  elif m.content_type=="photo":fid,mt=m.photo[-1].file_id,"photo"
  elif m.content_type=="video":fid,mt=m.video.file_id,"video"
  elif m.content_type=="document":fid,mt=m.document.file_id,"document"
  else:return safe(chat,"Media yuboring yoki /done yozing.")
  with lock,db() as c:
   if c.execute("SELECT 1 FROM content WHERE code=?",(s["code"],)).fetchone():return safe(chat,"Kod band bo‘lib qoldi. Qaytadan kontent qo‘shing.")
   cur=c.execute("""INSERT INTO content(section,title,description,url,file_id,created_at,media_type,code,created_by)
    VALUES(?,?,?,?,?,?,?,?,?)""",(s["section"],s["title"],s["description"],s.get("url",""),fid,now(),mt,s["code"],uid))
   cid=cur.lastrowid; row=dict(c.execute("SELECT * FROM content WHERE id=?",(cid,)).fetchone())
  states.pop(uid,None);log_admin(uid,"content_added",f"{row['code']} {row['title']}")
  bot.send_message(chat,f"✅ Saqlandi!\\n🎬 {html.escape(row['title'])}\\n🔢 Kod: <code>{row['code']}</code>",reply_markup=main_kb(uid))
  publish_channel(row)
 elif step=="search":states.pop(uid,None);search_content(chat,uid,t)
 elif step=="edit_code":
  if not t.isdigit():return safe(chat,"Kontentning hozirgi raqamini yuboring.")
  with lock,db() as c:r=c.execute("SELECT * FROM content WHERE code=?",(int(t),)).fetchone()
  if not r:return safe(chat,"Bu kod topilmadi.")
  s.update(step="edit_code_new",old=int(t));safe(chat,f"Yangi bo‘sh kodni kiriting. Hozirgi: {t}")
 elif step=="edit_code_new":
  if not t.isdigit() or int(t)<1:return safe(chat,"Musbat raqam kiriting.")
  with lock,db() as c:
   if c.execute("SELECT 1 FROM content WHERE code=?",(int(t),)).fetchone():return safe(chat,"Bu kod band.")
   c.execute("UPDATE content SET code=?,updated_at=? WHERE code=?",(int(t),now(),s["old"]))
  log_admin(uid,"content_code_changed",f"{s['old']} -> {t}");states.pop(uid,None);safe(chat,"✅ Kod o‘zgartirildi.",reply_markup=main_kb(uid))
 elif step=="channel_add":
  states.pop(uid,None);channel_connect(chat,uid,t);safe(chat,"🏠 Bosh menu:",reply_markup=main_kb(uid))
 elif step=="premium_user":
  if not t.isdigit():return safe(chat,"Foydalanuvchi Telegram ID sini kiriting.")
  s.update(step="premium_days",target=int(t));safe(chat,"Premium necha kunga berilsin? (masalan 30)")
 elif step=="premium_days":
  if not t.isdigit() or not 1<=int(t)<=3650:return safe(chat,"1 dan 3650 gacha kun kiriting.")
  until=(datetime.utcnow()+timedelta(days=int(t))).isoformat(timespec="seconds")
  with lock,db() as c:c.execute("INSERT OR REPLACE INTO premium(user_id,until_at,granted_by,created_at) VALUES(?,?,?,?)",(s["target"],until,uid,now()))
  states.pop(uid,None);log_admin(uid,"premium_granted",f"{s['target']} {t} days");safe(chat,"💎 Premium berildi.")
 elif step=="contact":
  states.pop(uid,None)
  with lock,db() as c:cur=c.execute("INSERT INTO contacts(user_id,username,message,created_at) VALUES(?,?,?,?)",(uid,m.from_user.username or "",t[:3000],now()));cid=cur.lastrowid
  safe(chat,"✅ Murojaatingiz yuborildi. Admin javobini kuting.",reply_markup=main_kb(uid))
  safe(OWNER_ID,f"📩 <b>Yangi murojaat #{cid}</b>\\nFoydalanuvchi: <code>{uid}</code> @{html.escape(m.from_user.username or '-') }\\n\\n{html.escape(t[:3000])}\\n\\nJavob: <code>/reply {uid} matn</code>")
 elif step=="q_category":
  if t not in QUIZ_CATEGORIES:return safe(chat,"Kategoriya: Umumiy, IT, Kino yoki Mantiq.")
  s.update(step="q_text",category=t);safe(chat,"Savol matni:")
 elif step=="q_text":s.update(step="q_a",question=t);safe(chat,"A javob:")
 elif step=="q_a":s.update(step="q_b",a=t);safe(chat,"B javob:")
 elif step=="q_b":s.update(step="q_c",b=t);safe(chat,"C javob:")
 elif step=="q_c":s.update(step="q_d",c=t);safe(chat,"D javob:")
 elif step=="q_d":s.update(step="q_correct",d=t);safe(chat,"To‘g‘ri javob harfi: A/B/C/D")
 elif step=="q_correct":
  if t.lower() not in "abcd" or len(t)!=1:return safe(chat,"A, B, C yoki D kiriting.")
  s.update(step="q_exp",correct=t.lower());safe(chat,"Izoh yoki -:")
 elif step=="q_exp":
  with lock,db() as c:c.execute("INSERT INTO questions(category,question,a,b,c,d,correct,explanation) VALUES(?,?,?,?,?,?,?,?)",(s["category"],s["question"],s["a"],s["b"],s["c"],s["d"],s["correct"],"" if t=="-" else t))
  states.pop(uid,None);log_admin(uid,"quiz_question_added",s["category"]);safe(chat,"✅ Quiz savoli saqlandi.",reply_markup=main_kb(uid))

def channel_menu(chat):
 with lock,db() as c: rows=c.execute("SELECT * FROM channels").fetchall()
 k=types.InlineKeyboardMarkup()
 k.add(types.InlineKeyboardButton("➕ Kanal ulash",callback_data="admin|channel_add"))
 for r in rows:
  status="🟢 Avto post ON" if r["auto_post"] else "⚪ Avto post OFF"
  k.add(types.InlineKeyboardButton(f"{r['title'][:22]} — {status}",callback_data=f"channel|toggle|{r['chat_id']}"))
  k.add(types.InlineKeyboardButton(f"❌ Uzish: {r['title'][:20]}",callback_data=f"channel|remove|{r['chat_id']}"))
 bot.send_message(chat,"📢 <b>Kanal boshqaruvi</b>\nKanal ulash uchun botni admin qiling, keyin @username yoki -100... ID yuboring. Kanal tugmasini bosib avtomatik postni yoqing/o‘chiring.",reply_markup=k)

# Message handlers
@bot.message_handler(commands=["start"])
def start(m):
 touch(m.from_user);states.pop(m.from_user.id,None)
 arg=(m.text or "").split(maxsplit=1)
 if len(arg)>1 and arg[1].startswith("code_"):
  code=arg[1][5:]
  item=get_content_by_code(int(code)) if code.isdigit() else None
  if item:home(m.chat.id,m.from_user.id,True);send_content(m.chat.id,item,m.from_user.id);return
 home(m.chat.id,m.from_user.id,True)
@bot.message_handler(commands=["id"])
def getid(m):touch(m.from_user);bot.reply_to(m,f"🆔 ID: <code>{m.from_user.id}</code>")
@bot.message_handler(commands=["ping"])
def ping(m):bot.reply_to(m,"🏓 Pong! Bot ishlayapti.")
@bot.message_handler(commands=["help"])
def helpcmd(m):bot.reply_to(m,"/start — bosh menu\\n/id — Telegram ID\\n/ping — holat\\n/cancel — bekor qilish")
@bot.message_handler(commands=["cancel"])
def cancel(m):
 states.pop(m.from_user.id,None);safe(m.chat.id,"Bekor qilindi.",reply_markup=main_kb(m.from_user.id))
@bot.message_handler(commands=["addadmin"])
def addadmin(m):
 if m.from_user.id!=OWNER_ID:return bot.reply_to(m,"Faqat bot egasi.")
 p=(m.text or "").split()
 if len(p)!=2 or not p[1].isdigit():return bot.reply_to(m,"/addadmin ID")
 with lock,db() as c:c.execute("INSERT OR IGNORE INTO admins(user_id,added_at) VALUES(?,?)",(int(p[1]),now()))
 log_admin(m.from_user.id,"admin_added",p[1]);bot.reply_to(m,"✅ Admin qo‘shildi.")
@bot.message_handler(commands=["deladmin"])
def deladmin(m):
 if m.from_user.id!=OWNER_ID:return bot.reply_to(m,"Faqat bot egasi.")
 p=(m.text or "").split()
 if len(p)!=2 or not p[1].isdigit():return bot.reply_to(m,"/deladmin ID")
 if int(p[1])==OWNER_ID:return bot.reply_to(m,"Bot egasini o‘chirib bo‘lmaydi.")
 with lock,db() as c:c.execute("DELETE FROM admins WHERE user_id=?",(int(p[1]),))
 log_admin(m.from_user.id,"admin_removed",p[1]);bot.reply_to(m,"✅ Admin o‘chirildi.")
@bot.message_handler(commands=["reply"])
def reply_contact(m):
 if not is_admin(m.from_user.id):return
 p=(m.text or "").split(maxsplit=2)
 if len(p)<3 or not p[1].isdigit():return bot.reply_to(m,"/reply USER_ID Javob matni")
 safe(int(p[1]),"📩 <b>Admin javobi:</b>\\n"+html.escape(p[2]));bot.reply_to(m,"Javob yuborildi.")
@bot.message_handler(func=lambda m: bool(m.from_user and m.from_user.id in states),content_types=["text","photo","video","document"])
def state_handler(m):
 uid=m.from_user.id;s=states.get(uid)
 if not s:return
 t=(m.text or "").strip()
 if t in ("❌ Bekor qilish","🏠 Bosh menu","/cancel"):
  states.pop(uid,None);home(m.chat.id,uid,False);return
 if m.content_type!="text" and s.get("step")!="c_media":return safe(m.chat.id,"Matn yuboring yoki /cancel.")
 try:
  if s.get("step") in ("calculator","decorate","qr","translate"): process_utility(m,s)
  else: admin_state(m,s)
 except Exception as e:log.exception("state error");states.pop(uid,None);safe(m.chat.id,"Xatolik: "+html.escape(str(e)[:250]))
@bot.message_handler(content_types=["text"])
def text_handler(m):
 touch(m.from_user);uid=m.from_user.id;chat=m.chat.id;t=(m.text or "").strip()
 if t.startswith("/"):return
 if t in ("🏠 Bosh menu","⬅️ Bosh menyu"):states.pop(uid,None);home(chat,uid,False);return
 if t=="🎬 Kinolar":show_section(chat,uid,"movies");return
 if t=="📺 Seriallar":show_section(chat,uid,"series");return
 if t=="🎨 Multfilmlar":show_section(chat,uid,"cartoons");return
 if t=="🦸 Anime":show_section(chat,uid,"anime");return
 if t=="👤 Profil":
  with lock,db() as c:
   q=c.execute("SELECT joined_at FROM users WHERE user_id=?",(uid,)).fetchone()
   fav=c.execute("SELECT COUNT(*) FROM favorites WHERE user_id=?",(uid,)).fetchone()[0]
   premium=c.execute("SELECT until_at FROM premium WHERE user_id=?",(uid,)).fetchone()
  safe(chat,f"👤 <b>Profil</b>\\n🆔 <code>{uid}</code>\\n⭐ Sevimlilar: {fav}\\n💎 Premium: {html.escape(premium['until_at'][:10]) if premium and premium['until_at']>now() else 'Faol emas'}\\n📅 A'zo: {(q['joined_at'] or '')[:10] if q else '-'}",reply_markup=main_kb(uid));return
 if t=="💎 Premium":premium_info(chat,uid);return
 if t=="📩 Bog‘lanish":states[uid]={"step":"contact"};safe(chat,"📩 Xabaringizni yozing. U bot egasiga yuboriladi.",reply_markup=back_kb());return
 if t=="⚙️ Admin panel":admin_home(chat,uid);return
 if t in LABEL_TO_KEY:show_section(chat,uid,LABEL_TO_KEY[t]);return
 safe(chat,"Menyudan bo‘lim tanlang yoki 🔎 Qidirish tugmasidan foydalaning.",reply_markup=main_kb(uid))

def premium_info(chat,uid):
 with lock,db() as c:r=c.execute("SELECT until_at FROM premium WHERE user_id=?",(uid,)).fetchone()
 active=bool(r and r["until_at"]>now())
 safe(chat,"💎 <b>PREMIUM</b>\\n\\nPremium imkoniyatlar va obuna bo‘yicha admin bilan bog‘laning.\\nHolat: "+("🟢 Faol — "+r["until_at"][:10] if active else "⚪ Faol emas"),reply_markup=main_kb(uid))

# Callbacks
@bot.callback_query_handler(func=lambda c:True)
def callbacks(call):
 try:
  uid=call.from_user.id;chat=call.message.chat.id if call.message else uid;d=call.data or ""
  if d.startswith("tool|"):
   tool=d.split("|",1)[1];bot.answer_callback_query(call.id)
   if tool=="password":
    pw="".join(random.SystemRandom().choice(string.ascii_letters+string.digits+"!@#$%&*?") for _ in range(18))
    safe(chat,f"🔐 Parol: <code>{pw}</code>",reply_markup=main_kb(uid));return
   if tool in ("translate","qr","decorate","calculator"):
    states[uid]={"step":tool}
    safe(chat,{"translate":"🌍 Tarjima: uz-en: Salom","qr":"QR uchun matn yoki havola yuboring:","decorate":"Bezatiladigan matnni yuboring:","calculator":"Misol yuboring: 25*(4+2)"}[tool],reply_markup=back_kb())
   return
  if d=="menu|home":bot.answer_callback_query(call.id);states.pop(uid,None);home(chat,uid,False);return
  if d=="menu|quiz":bot.answer_callback_query(call.id);bot.send_message(chat,"🧩 Quiz kategoriyasini tanlang:",reply_markup=quiz_kb());return
  if d=="menu|search":bot.answer_callback_query(call.id);states[uid]={"step":"search"};bot.send_message(chat,"🔎 Kino nomi yoki raqamli kodni yuboring:",reply_markup=back_kb());return
  if d=="menu|favorites":
   bot.answer_callback_query(call.id)
   with lock,db() as c:rows=c.execute("SELECT x.* FROM content x JOIN favorites f ON f.content_id=x.id WHERE f.user_id=? ORDER BY x.id DESC",(uid,)).fetchall()
   if not rows:safe(chat,"Sevimlilar bo‘sh.")
   for r in rows:send_content(chat,dict(r),uid)
   return
  if d=="menu|premium":bot.answer_callback_query(call.id);premium_info(chat,uid);return
  if d=="menu|contact":bot.answer_callback_query(call.id);states[uid]={"step":"contact"};safe(chat,"📩 Xabaringizni yozing:",reply_markup=back_kb());return
  if d.startswith("section|"):bot.answer_callback_query(call.id);show_section(chat,uid,d.split("|",1)[1]);return
  if d.startswith("quizcat|"):bot.answer_callback_query(call.id);quiz_start(chat,uid,d.split("|",1)[1]);return
  if d.startswith("quiz_restart|"):bot.answer_callback_query(call.id);quiz_start(chat,uid,d.split("|",1)[1]);return
  if d=="quiz_top":
   with lock,db() as c:rows=c.execute("SELECT user_id,MAX(score) score FROM quiz_results GROUP BY user_id ORDER BY score DESC LIMIT 10").fetchall()
   bot.answer_callback_query(call.id);return safe(chat,"🏆 <b>TOP-10</b>\\n"+"\\n".join(f"{i}. <code>{r['user_id']}</code> — {r['score']}/10" for i,r in enumerate(rows,1)))
  if d.startswith("answer|"):
   _,ix,a=d.split("|");s=quiz_sessions.get(uid)
   if not s or s["i"]!=int(ix):return bot.answer_callback_query(call.id,"Savol muddati tugagan.")
   q=s["items"][s["i"]];ok=a==q["correct"].lower()
   if ok:s["score"]+=1
   s["i"]+=1;bot.answer_callback_query(call.id,"✅ To‘g‘ri!" if ok else "❌ Noto‘g‘ri")
   try:bot.edit_message_reply_markup(chat,call.message.message_id,reply_markup=None)
   except:pass
   quiz_send(chat,uid);return
  if d.startswith("fav|"):
   cid=int(d.split("|")[1])
   with lock,db() as c:c.execute("INSERT OR IGNORE INTO favorites(user_id,content_id) VALUES(?,?)",(uid,cid))
   bot.answer_callback_query(call.id,"Sevimlilarga qo‘shildi ⭐");event(uid,"favorite",cid);return
  if d.startswith("watch|"):
   cid=int(d.split("|")[1])
   with lock,db() as c:r=c.execute("SELECT url FROM content WHERE id=?",(cid,)).fetchone()
   event(uid,"watch_click",cid)
   bot.answer_callback_query(call.id)
   if r and r["url"]: return bot.send_message(chat, f'▶️ <a href="{html.escape(r["url"], quote=True)}">Tomosha qilish</a>')
   return safe(chat,"Bu kontent uchun tomosha havolasi qo‘shilmagan.")
  if d.startswith("detail|"):
   cid=int(d.split("|")[1])
   with lock,db() as c:r=c.execute("SELECT * FROM content WHERE id=?",(cid,)).fetchone()
   bot.answer_callback_query(call.id)
   if r:return safe(chat,f"📚 <b>{html.escape(r['title'])}</b>\\n🔢 Kod: {r['code']}\\n📂 {SECTIONS.get(r['section'],r['section'])}\\n📅 {r['created_at'] or '-'}\\n\\n{html.escape(r['description'] or '-')}")
   return
  if d.startswith("admin|") or d.startswith("channel|"):
   if not is_admin(uid):return bot.answer_callback_query(call.id,"Ruxsat yo‘q.",show_alert=True)
   bot.answer_callback_query(call.id)
   if d=="admin|home":admin_home(chat,uid)
   elif d=="admin|add":add_content_prompt(chat,uid)
   elif d=="admin|stats":admin_stats(chat)
   elif d=="admin|addquestion":states[uid]={"step":"q_category"};safe(chat,"Quiz kategoriyasi: Umumiy, IT, Kino yoki Mantiq",reply_markup=back_kb())
   elif d in ("admin|contents","admin|history"):admin_list(chat)
   elif d=="admin|editcode":states[uid]={"step":"edit_code"};safe(chat,"O‘zgartiriladigan hozirgi kodni yuboring:",reply_markup=back_kb())
   elif d=="admin|find":states[uid]={"step":"search"};safe(chat,"Kontent nomi yoki kodini yuboring:",reply_markup=back_kb())
   elif d=="admin|channels":channel_menu(chat)
   elif d=="admin|channel_add":states[uid]={"step":"channel_add"};safe(chat,"Kanal @username yoki -100... ID sini yuboring:",reply_markup=back_kb())
   elif d=="admin|premium":states[uid]={"step":"premium_user"};safe(chat,"Premium beriladigan foydalanuvchi ID sini yuboring:",reply_markup=back_kb())
   elif d=="admin|contacts":
    with lock,db() as c:rs=c.execute("SELECT * FROM contacts ORDER BY id DESC LIMIT 20").fetchall()
    if not rs:safe(chat,"Murojaatlar yo‘q.")
    for r in rs:safe(chat,f"#{r['id']} | ID <code>{r['user_id']}</code> | {r['created_at']}\\n{html.escape(r['message'][:800])}")
   elif d=="admin|admins":
    with lock,db() as c:rs=c.execute("SELECT user_id FROM admins").fetchall()
    safe(chat,"👮 Adminlar:\\n" + "\\n".join(str(x[0]) for x in rs)+"\\n/addadmin ID va /deladmin ID")
   elif d=="admin|logs":
    with lock,db() as c:rs=c.execute("SELECT * FROM admin_logs ORDER BY id DESC LIMIT 20").fetchall()
    safe(chat,"📜 <b>Admin amallari</b>\\n"+"\\n".join(f"{r['created_at']} | {r['admin_id']} | {html.escape(r['action'])} | {html.escape(r['detail'])}" for r in rs))
   elif d=="admin|delete":
    with lock,db() as c:rs=c.execute("SELECT code,title FROM content ORDER BY id DESC LIMIT 20").fetchall()
    k=types.InlineKeyboardMarkup()
    for r in rs:k.add(types.InlineKeyboardButton(f"🗑 {r['code']} — {r['title'][:30]}",callback_data=f"delcontent|{r['code']}"))
    safe(chat,"O‘chirish uchun kontentni tanlang:",reply_markup=k)
   elif d=="admin|questions":
    with lock,db() as c:rs=c.execute("SELECT category,COUNT(*) n FROM questions GROUP BY category").fetchall()
    safe(chat,"❓ Quiz savollari\\n"+"\\n".join(f"{r['category']}: {r['n']}" for r in rs))
   elif d.startswith("channel|toggle|"):
    cid=d.split("|",2)[2]
    with lock,db() as c:c.execute("UPDATE channels SET auto_post=CASE auto_post WHEN 1 THEN 0 ELSE 1 END WHERE chat_id=?",(cid,))
    channel_menu(chat)
   elif d.startswith("channel|remove|"):
    cid=d.split("|",2)[2]
    with lock,db() as c:c.execute("DELETE FROM channels WHERE chat_id=?",(cid,))
    safe(chat,"Kanal uzildi.");channel_menu(chat)
   return
  if d.startswith("delcontent|"):
   if not is_admin(uid):return bot.answer_callback_query(call.id,"Ruxsat yo‘q.")
   code=int(d.split("|")[1])
   with lock,db() as c:r=c.execute("SELECT id,title FROM content WHERE code=?",(code,)).fetchone()
   if r:
    with lock,db() as c:c.execute("DELETE FROM content WHERE code=?",(code,));c.execute("DELETE FROM favorites WHERE content_id=?",(r["id"],))
    log_admin(uid,"content_deleted",f"{code} {r['title']}")
   bot.answer_callback_query(call.id,"O‘chirildi.");safe(chat,f"🗑 {code} kodi o‘chirildi.");return
  bot.answer_callback_query(call.id)
 except Exception:log.exception("callback failed")

def process_utility(m,s):
 uid=m.from_user.id;chat=m.chat.id;t=(m.text or "").strip();step=s["step"]
 if step=="calculator":safe(chat,f"🧮 Natija: <code>{html.escape(str(calculate(t)))}</code>",reply_markup=main_kb(uid))
 elif step=="decorate":safe(chat,f"✨ <b>Oddiy:</b>\\n{html.escape(t[:3500])}\\n\\n<b>Monospace:</b>\\n{html.escape(t[:3500].translate(MONO_MAP))}",reply_markup=main_kb(uid))
 elif step=="qr":
  import qrcode
  im=qrcode.make(t[:2500]);bio=BytesIO();bio.name="qr.png";im.save(bio,"PNG");bio.seek(0);bot.send_photo(chat,bio,caption="✅ QR-kod tayyor.",reply_markup=main_kb(uid))
 elif step=="translate":
  mt=re.match(r"^([a-z]{2,3})-([a-z]{2,3}):\\s*(.+)$",t,re.I|re.S)
  if not mt:raise ValueError("Format: uz-en: Salom")
  params=urllib.parse.urlencode({"q":mt.group(3)[:450],"langpair":mt.group(1)+"|"+mt.group(2)})
  req=urllib.request.Request("https://api.mymemory.translated.net/get?"+params,headers={"User-Agent":"FoydaliBot/4.0"})
  with urllib.request.urlopen(req,timeout=12) as res:data=json.loads(res.read().decode())
  result=html.unescape(data.get("responseData",{}).get("translatedText",""))
  safe(chat,"🌍 "+html.escape(result or "Tarjima topilmadi."),reply_markup=main_kb(uid))
 states.pop(uid,None)


@app.get("/")
def index():return "Foydali_bot 4.0 is running",200
@app.get("/health")
def health():return jsonify(status="ok",bot="Foydali_bot",version="4.0",time=now()),200
@app.post("/webhook")
def webhook():
 if WEBHOOK_SECRET and request.headers.get("X-Telegram-Bot-Api-Secret-Token","")!=WEBHOOK_SECRET:return "forbidden",403
 try:
  payload=request.get_json(silent=True)
  if not payload:return "empty",400
  bot.process_new_updates([telebot.types.Update.de_json(json.dumps(payload))]);return "ok",200
 except Exception:log.exception("webhook error");return "error",500
def configure_webhook():
 url=BASE_URL+"/webhook"
 info=bot.get_webhook_info()
 if info.url!=url:
  bot.remove_webhook();time.sleep(1)
  bot.set_webhook(url=url,drop_pending_updates=False,secret_token=WEBHOOK_SECRET or None)
 me=bot.get_me();log.info("Telegram bot ulandi: @%s (id=%s)",me.username,me.id);log.info("Webhook: %s",url)
configure_webhook()
if __name__=="__main__":app.run(host="0.0.0.0",port=int(os.getenv("PORT","10000")))

# -*- coding: utf-8 -*-
"""SQLite: ulanish, xavfsiz migratsiya, backup va tiklash."""
import logging
import os
import re
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime

import questions as bank

log = logging.getLogger("foydali_bot.db")

DB_PATH = os.getenv("DB_PATH", "foydali_bot.db")
BACKUP_DIR = os.getenv("BACKUP_DIR") or os.path.join(os.path.dirname(os.path.abspath(DB_PATH)), "backups")
SCHEMA_VERSION = 7
LOCK = threading.RLock()


def now():
    return datetime.utcnow().isoformat(timespec="seconds")


def norm(text):
    """Qidiruv uchun: katta-kichik harf va tutuq belgisi farqi yo'qoladi."""
    return re.sub("[\u2018\u2019\u02bb\u02bc'`\u00b4]", "", text or "").casefold()


def _open(path):
    conn = sqlite3.connect(path, timeout=30, check_same_thread=False, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=30000")
    conn.create_function("norm", 1, norm, deterministic=True)
    return conn


@contextmanager
def db():
    """Bitta tranzaksiya: muvaffaqiyatda commit, xatoda rollback, oxirida yopiladi."""
    with LOCK:
        conn = _open(DB_PATH)
        try:
            conn.execute("BEGIN IMMEDIATE")
            yield conn
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()


def one(sql, args=()):
    with db() as c:
        row = c.execute(sql, args).fetchone()
    return dict(row) if row else None


def all_rows(sql, args=()):
    with db() as c:
        return [dict(r) for r in c.execute(sql, args).fetchall()]


def value(sql, args=()):
    with db() as c:
        row = c.execute(sql, args).fetchone()
    return row[0] if row else None


def run(sql, args=()):
    with db() as c:
        return c.execute(sql, args).rowcount


# ---------- Sxema ----------
# Faqat CREATE IF NOT EXISTS va ADD COLUMN: hech qanday jadval yoki qator o'chirilmaydi.
TABLES = {
    "users": "user_id INTEGER PRIMARY KEY,username TEXT,first_name TEXT,joined_at TEXT,last_seen TEXT,language TEXT DEFAULT 'uz',blocked INTEGER DEFAULT 0",
    "admins": "user_id INTEGER PRIMARY KEY,added_at TEXT",
    "content": "id INTEGER PRIMARY KEY AUTOINCREMENT,section TEXT NOT NULL,title TEXT NOT NULL,description TEXT DEFAULT '',url TEXT DEFAULT '',file_id TEXT DEFAULT '',created_at TEXT,media_type TEXT DEFAULT '',code INTEGER,created_by INTEGER,updated_at TEXT,poster_id TEXT,genre TEXT,year INTEGER",
    "questions": "id INTEGER PRIMARY KEY AUTOINCREMENT,category TEXT DEFAULT 'Umumiy',question TEXT NOT NULL,a TEXT NOT NULL,b TEXT NOT NULL,c TEXT NOT NULL,d TEXT NOT NULL,correct TEXT NOT NULL,explanation TEXT DEFAULT ''",
    "quiz_results": "id INTEGER PRIMARY KEY AUTOINCREMENT,user_id INTEGER,category TEXT,score INTEGER,total INTEGER,created_at TEXT",
    "favorites": "user_id INTEGER,content_id INTEGER,PRIMARY KEY(user_id,content_id)",
    "events": "id INTEGER PRIMARY KEY AUTOINCREMENT,user_id INTEGER,event TEXT,content_id INTEGER,detail TEXT,created_at TEXT",
    "channels": "chat_id TEXT PRIMARY KEY,title TEXT,username TEXT,added_by INTEGER,added_at TEXT,auto_post INTEGER DEFAULT 0",
    "contacts": "id INTEGER PRIMARY KEY AUTOINCREMENT,user_id INTEGER,username TEXT,message TEXT,status TEXT DEFAULT 'new',created_at TEXT",
    "premium": "user_id INTEGER PRIMARY KEY,until_at TEXT,granted_by INTEGER,created_at TEXT",
    "settings": "key TEXT PRIMARY KEY,value TEXT",
    "admin_logs": "id INTEGER PRIMARY KEY AUTOINCREMENT,admin_id INTEGER,action TEXT,detail TEXT,created_at TEXT",
    "search_history": "id INTEGER PRIMARY KEY AUTOINCREMENT,user_id INTEGER,query TEXT,created_at TEXT",
    "service_history": "id INTEGER PRIMARY KEY AUTOINCREMENT,user_id INTEGER,service TEXT,created_at TEXT",
    "achievements": "code TEXT PRIMARY KEY,icon TEXT,title TEXT,description TEXT",
    "user_achievements": "user_id INTEGER,code TEXT,earned_at TEXT,PRIMARY KEY(user_id,code)",
    "user_points": "id INTEGER PRIMARY KEY AUTOINCREMENT,user_id INTEGER,points INTEGER,ref TEXT,reason TEXT,created_at TEXT,UNIQUE(user_id,ref)",
    "episodes": "id INTEGER PRIMARY KEY AUTOINCREMENT,content_id INTEGER,season INTEGER,episode INTEGER,file_id TEXT,media_type TEXT,url TEXT,created_at TEXT,created_by INTEGER,UNIQUE(content_id,season,episode)",
    "chats": "chat_id TEXT PRIMARY KEY,title TEXT,type TEXT,username TEXT,added_by INTEGER,added_at TEXT,active INTEGER,welcome_on INTEGER,welcome_text TEXT,antilink_on INTEGER,search_on INTEGER,commands_on INTEGER",
    "quiz_seen": "user_id INTEGER,question_id INTEGER,times INTEGER,PRIMARY KEY(user_id,question_id)",
    "processed_updates": "update_id INTEGER PRIMARY KEY,created_at TEXT",
}

ACHIEVEMENTS = [
    ("first_quiz", "🎯", "Ilk qadam", "Birinchi quizni yakunlash"),
    ("perfect", "💯", "Benuqson", "Quizda 10/10 natija"),
    ("quiz5", "🧩", "Bilim izlovchi", "5 ta quiz yakunlash"),
    ("points100", "🥉", "Bronza medal", "100 ball to‘plash"),
    ("points300", "🥈", "Kumush medal", "300 ball to‘plash"),
    ("points1000", "🥇", "Oltin medal", "1000 ball to‘plash"),
    ("fav5", "❤️", "Kolleksioner", "5 ta sevimli saqlash"),
    ("explorer", "🧭", "Tadqiqotchi", "5 xil xizmatdan foydalanish"),
]

SEED_QUESTIONS = [
    ("O‘zbekiston poytaxti qaysi shahar?", "Samarqand", "Toshkent", "Buxoro", "Namangan", "b"),
    ("1 kilobayt (ikkilik hisobda) necha bayt?", "1000", "512", "1024", "2048", "c"),
    ("Quyosh tizimidagi eng katta sayyora?", "Yupiter", "Saturn", "Mars", "Neptun", "a"),
    ("Suvning kimyoviy formulasi?", "CO2", "O2", "NaCl", "H2O", "d"),
    ("Kabisa bo‘lmagan yilda necha kun bor?", "364", "365", "366", "360", "b"),
    ("Yer yuzidagi eng katta okean?", "Atlantika", "Hind", "Tinch", "Shimoliy Muz", "c"),
    ("HTML nima?", "Belgilash tili", "Operatsion tizim", "Brauzer", "Ma’lumotlar bazasi", "a"),
    ("Uchburchak ichki burchaklari yig‘indisi?", "90°", "120°", "360°", "180°", "d"),
    ("200 ning 15 foizi nechaga teng?", "15", "30", "45", "20", "b"),
    ("Yorug‘lik qaysi muhitda eng tez tarqaladi?", "Suvda", "Shishada", "Vakuumda", "Olmosda", "c"),
]


def _tables(conn):
    return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}


def _counts(conn, names):
    return {t: conn.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in names}


def is_healthy(path):
    try:
        conn = sqlite3.connect(path)
        try:
            return conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        finally:
            conn.close()
    except sqlite3.DatabaseError:
        return False


def is_bot_database(path):
    if not os.path.isfile(path) or not is_healthy(path):
        return False
    conn = sqlite3.connect(path)
    try:
        return {"users", "content"} <= _tables(conn)
    finally:
        conn.close()


def copy_database(source, target):
    """SQLite backup API: WAL rejimida ham to'liq va izchil nusxa."""
    with LOCK:
        src, dst = sqlite3.connect(source), sqlite3.connect(target)
        try:
            src.backup(dst)
        finally:
            src.close()
            dst.close()


def backup(tag="manual", keep=10):
    os.makedirs(BACKUP_DIR, exist_ok=True)
    name = f"foydali_bot-{datetime.utcnow():%Y%m%d-%H%M%S-%f}-{tag}.db"
    path = os.path.join(BACKUP_DIR, name)
    copy_database(DB_PATH, path)
    if not is_healthy(path):
        raise RuntimeError("Backup tekshiruvdan o‘tmadi: " + path)
    # Migratsiyadan oldingi nusxalar hech qachon avtomatik o'chirilmaydi.
    routine = sorted(f for f in os.listdir(BACKUP_DIR) if f.endswith(".db") and "premigration" not in f)
    for old in routine[:-keep]:
        os.remove(os.path.join(BACKUP_DIR, old))
    return path


def _find_legacy_database():
    target = os.path.abspath(DB_PATH)
    folders = [os.path.dirname(target), os.getcwd()]
    for folder in folders:
        for name in ("foydali_bot.db", "bot.db", "database.db"):
            path = os.path.abspath(os.path.join(folder, name))
            if path != target and is_bot_database(path):
                return path
    return None


def add_questions(conn):
    """Bankdagi yangi savollarni qo'shadi; mavjudlariga tegmaydi."""
    have = {r[0] for r in conn.execute("SELECT question FROM questions")}
    rows = [("Umumiy", q, a, b, c, d, correct) for q, a, b, c, d, correct in SEED_QUESTIONS]
    rows += [(*item, "a") for item in bank.all_questions()]
    conn.executemany("INSERT INTO questions(category,question,a,b,c,d,correct) VALUES(?,?,?,?,?,?,?)",
                     [r for r in rows if r[1] not in have])


def migrate(owner_id):
    with LOCK:
        conn = _open(DB_PATH)
        try:
            old_tables = _tables(conn)
            before = _counts(conn, old_tables)
            conn.execute("BEGIN IMMEDIATE")
            for table, spec in TABLES.items():
                conn.execute(f"CREATE TABLE IF NOT EXISTS {table}({spec})")
                have = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
                for column in spec.split(","):
                    parts = column.strip().split(" ", 1)
                    name = parts[0]
                    if len(parts) < 2 or name.isupper() or not name.isidentifier() or name in have:
                        continue
                    if "(" in name or "PRIMARY KEY" in parts[1]:
                        continue
                    declared = parts[1].replace("NOT NULL", "").strip()
                    conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {declared}")

            # Kodsiz eski kontentlarga bo'sh raqam beriladi; id o'zgarmaydi.
            used = {r[0] for r in conn.execute("SELECT code FROM content WHERE code IS NOT NULL")}
            number = 1
            for row in conn.execute("SELECT id FROM content WHERE code IS NULL ORDER BY id").fetchall():
                while number in used:
                    number += 1
                conn.execute("UPDATE content SET code=? WHERE id=?", (number, row["id"]))
                used.add(number)
            duplicates = conn.execute("SELECT code FROM content GROUP BY code HAVING COUNT(*)>1").fetchall()
            if duplicates:
                log.warning("Takroriy kodlar bor, o'zgartirilmadi: %s", [r[0] for r in duplicates])
            else:
                conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_content_code_unique ON content(code)")

            if not conn.execute("SELECT 1 FROM sqlite_master WHERE name='movies'").fetchone():
                conn.execute("CREATE VIEW movies AS SELECT * FROM content WHERE section IN ('movies','series','cartoons','anime')")

            for row in ACHIEVEMENTS:
                conn.execute("INSERT OR REPLACE INTO achievements(code,icon,title,description) VALUES(?,?,?,?)", row)

            version = conn.execute("PRAGMA user_version").fetchone()[0]
            # Bir martalik ko'chirish: faqat 4.0 dan oldingi bazalar uchun.
            if version < 4:
                # Eski qidiruvlar va eng yaxshi quiz natijalari yangi jadvallarga ko'chiriladi.
                conn.execute("""INSERT INTO search_history(user_id,query,created_at)
                    SELECT user_id,detail,created_at FROM events WHERE event='search'""")
                conn.execute("""INSERT OR IGNORE INTO user_points(user_id,points,ref,reason,created_at)
                    SELECT user_id,MAX(score)*10,'legacy:'||COALESCE(category,''),'Oldingi quiz natijasi',?
                    FROM quiz_results WHERE score>0 GROUP BY user_id,category""", (now(),))
            add_questions(conn)
            # Ilgari to'g'ri javob berilgan savollar "ko'rilgan" hisoblanadi.
            conn.execute("""INSERT OR IGNORE INTO quiz_seen(user_id,question_id,times)
                SELECT user_id,CAST(substr(ref,3) AS INTEGER),1 FROM user_points WHERE ref LIKE 'q:%'""")
            conn.execute("INSERT OR IGNORE INTO admins(user_id,added_at) VALUES(?,?)", (owner_id, now()))

            after = _counts(conn, old_tables)
            lost = [t for t in old_tables if after[t] < before[t]]
            if lost:
                raise RuntimeError(f"Migratsiya bekor qilindi, qatorlar kamaygan: {lost}")
            conn.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()


def prepare(owner_id):
    """Ishga tushishda chaqiriladi. Qaytaradi: baza yangi (bo'sh) yaratildimi."""
    folder = os.path.dirname(os.path.abspath(DB_PATH))
    os.makedirs(folder, exist_ok=True)
    fresh = not os.path.exists(DB_PATH) or os.path.getsize(DB_PATH) == 0
    if fresh:
        legacy = _find_legacy_database()
        if legacy:
            log.warning("Eski baza topildi va ko'chirildi: %s", legacy)
            copy_database(legacy, DB_PATH)
            fresh = False
    if not fresh:
        if not is_healthy(DB_PATH):
            raise RuntimeError(f"Baza shikastlangan, unga tegilmadi: {DB_PATH}")
        conn = sqlite3.connect(DB_PATH)
        try:
            outdated = conn.execute("PRAGMA user_version").fetchone()[0] < SCHEMA_VERSION
        finally:
            conn.close()
        if outdated:
            log.info("Migratsiyadan oldingi backup: %s", backup("premigration"))
    else:
        log.warning("Baza topilmadi, yangisi yaratiladi: %s", DB_PATH)
    migrate(owner_id)
    return fresh


def restore(source, owner_id):
    if not is_bot_database(source):
        raise ValueError("Bu fayl Foydali_bot bazasi emas yoki shikastlangan.")
    with LOCK:
        backup("before-restore")
        copy_database(source, DB_PATH)
        migrate(owner_id)

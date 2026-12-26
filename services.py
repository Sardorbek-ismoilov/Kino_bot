# -*- coding: utf-8 -*-
"""Ballar, darajalar, yutuqlar, tarix, sevimlilar, profil va reyting."""
import random

import database as D

POINTS_PER_QUESTION = 10
LEVELS = [(0, "🌱 Yangi a’zo"), (50, "⚡ Faol"), (150, "📘 Bilimdon"), (400, "🔥 Usta"), (1000, "👑 Chempion")]


def level(points):
    return [name for need, name in LEVELS if points >= need][-1]


def total_points(uid):
    return D.value("SELECT COALESCE(SUM(points),0) FROM user_points WHERE user_id=?", (uid,))


def add_points(uid, points, ref, reason):
    """Bir xil ref uchun ball faqat bir marta beriladi."""
    return D.run("INSERT OR IGNORE INTO user_points(user_id,points,ref,reason,created_at) VALUES(?,?,?,?,?)",
                 (uid, points, ref, reason, D.now())) == 1


def check_achievements(uid):
    """Yangi olingan yutuqlar ro'yxatini qaytaradi."""
    with D.db() as c:
        def n(sql):
            return c.execute(sql, (uid,)).fetchone()[0] or 0
        points = n("SELECT SUM(points) FROM user_points WHERE user_id=?")
        quizzes = n("SELECT COUNT(*) FROM quiz_results WHERE user_id=?")
        earned = {
            "first_quiz": quizzes >= 1,
            "perfect": n("SELECT COUNT(*) FROM quiz_results WHERE user_id=? AND total>0 AND score=total") >= 1,
            "quiz5": quizzes >= 5,
            "points100": points >= 100,
            "points300": points >= 300,
            "points1000": points >= 1000,
            "fav5": n("SELECT COUNT(*) FROM favorites WHERE user_id=?") >= 5,
            "explorer": n("SELECT COUNT(DISTINCT service) FROM service_history WHERE user_id=?") >= 5,
        }
        new = []
        for code, ok in earned.items():
            if ok and c.execute("INSERT OR IGNORE INTO user_achievements(user_id,code,earned_at) VALUES(?,?,?)",
                                (uid, code, D.now())).rowcount:
                new.append(dict(c.execute("SELECT * FROM achievements WHERE code=?", (code,)).fetchone()))
    return new


def track(uid, service):
    D.run("INSERT INTO service_history(user_id,service,created_at) VALUES(?,?,?)", (uid, service, D.now()))


def add_search(uid, query):
    D.run("INSERT INTO search_history(user_id,query,created_at) VALUES(?,?,?)", (uid, query[:200], D.now()))


def history(uid, limit=10):
    services = D.all_rows("SELECT service,created_at FROM service_history WHERE user_id=? ORDER BY id DESC LIMIT ?", (uid, limit))
    searches = D.all_rows("SELECT query,created_at FROM search_history WHERE user_id=? ORDER BY id DESC LIMIT ?", (uid, limit))
    return services, searches


def clear_history(uid):
    with D.db() as c:
        c.execute("DELETE FROM service_history WHERE user_id=?", (uid,))
        c.execute("DELETE FROM search_history WHERE user_id=?", (uid,))


def add_favorite(uid, cid):
    with D.db() as c:
        if not c.execute("SELECT 1 FROM content WHERE id=?", (cid,)).fetchone():
            return None
        if c.execute("SELECT 1 FROM favorites WHERE user_id=? AND content_id=?", (uid, cid)).fetchone():
            return False
        c.execute("INSERT INTO favorites(user_id,content_id) VALUES(?,?)", (uid, cid))
    return True


def remove_favorite(uid, cid):
    return D.run("DELETE FROM favorites WHERE user_id=? AND content_id=?", (uid, cid)) > 0


def favorites(uid):
    return D.all_rows("""SELECT x.* FROM content x JOIN favorites f ON f.content_id=x.id
                         WHERE f.user_id=? ORDER BY x.section,x.id DESC""", (uid,))


def profile(uid):
    with D.db() as c:
        def n(sql):
            return c.execute(sql, (uid,)).fetchone()[0] or 0
        user = c.execute("SELECT * FROM users WHERE user_id=?", (uid,)).fetchone()
        premium = c.execute("SELECT until_at FROM premium WHERE user_id=?", (uid,)).fetchone()
        data = {
            "name": (user["first_name"] if user else "") or "-",
            "joined": ((user["joined_at"] or "") if user else "")[:10] or "-",
            "premium": premium["until_at"][:10] if premium and premium["until_at"] > D.now() else None,
            "services": n("SELECT COUNT(*) FROM service_history WHERE user_id=?"),
            "quizzes": n("SELECT COUNT(*) FROM quiz_results WHERE user_id=?"),
            "best": n("SELECT MAX(score) FROM quiz_results WHERE user_id=?"),
            "points": n("SELECT SUM(points) FROM user_points WHERE user_id=?"),
            "favorites": n("SELECT COUNT(*) FROM favorites f JOIN content x ON x.id=f.content_id WHERE f.user_id=?"),
            "searches": n("SELECT COUNT(*) FROM search_history WHERE user_id=?"),
            "achievements": [dict(r) for r in c.execute(
                """SELECT a.* FROM achievements a JOIN user_achievements u ON u.code=a.code
                   WHERE u.user_id=? ORDER BY u.earned_at""", (uid,))],
        }
    return data


def top_points(limit=10):
    return D.all_rows("""SELECT p.user_id,u.first_name,SUM(p.points) total FROM user_points p
        LEFT JOIN users u ON u.user_id=p.user_id WHERE COALESCE(u.blocked,0)=0
        GROUP BY p.user_id ORDER BY total DESC,p.user_id LIMIT ?""", (limit,))


def top_active(limit=10):
    return D.all_rows("""SELECT s.user_id,u.first_name,COUNT(*) total FROM service_history s
        LEFT JOIN users u ON u.user_id=s.user_id WHERE COALESCE(u.blocked,0)=0
        GROUP BY s.user_id ORDER BY total DESC,s.user_id LIMIT ?""", (limit,))


# ---------- Katalog ----------
CATALOG = ("movies", "series", "cartoons", "anime")


def _where(section):
    keys = (section,) if section in CATALOG else CATALOG
    return f"x.section IN ({','.join('?' * len(keys))})", keys


def newest(section, limit=10):
    where, keys = _where(section)
    return D.all_rows(f"SELECT x.* FROM content x WHERE {where} ORDER BY x.id DESC LIMIT ?", (*keys, limit))


def most_viewed(section, limit=10):
    where, keys = _where(section)
    return D.all_rows(f"""SELECT x.*,COUNT(e.id) views FROM content x
        LEFT JOIN events e ON e.content_id=x.id AND e.event='content_open'
        WHERE {where} GROUP BY x.id ORDER BY views DESC,x.id DESC LIMIT ?""", (*keys, limit))


def random_item(section):
    where, keys = _where(section)
    return D.one(f"SELECT x.* FROM content x WHERE {where} ORDER BY RANDOM() LIMIT 1", keys)


def find_by_name(query, section=None, limit=30):
    needle = D.norm(query).strip()
    if not needle:
        return []
    sql = "SELECT * FROM content WHERE (norm(title) LIKE ? OR norm(description) LIKE ?)"
    args = [f"%{needle}%", f"%{needle}%"]
    if section:
        sql += " AND section=?"
        args.append(section)
    sql += " ORDER BY norm(title) LIKE ? DESC, id DESC LIMIT ?"
    return D.all_rows(sql, (*args, f"%{needle}%", limit))


# ---------- Qismlar ----------
def episode_count(cid):
    return D.value("SELECT COUNT(*) FROM episodes WHERE content_id=?", (cid,))


def seasons(cid):
    return [r["season"] for r in D.all_rows("SELECT DISTINCT season FROM episodes WHERE content_id=? ORDER BY season", (cid,))]


def episodes(cid, season):
    return D.all_rows("SELECT * FROM episodes WHERE content_id=? AND season=? ORDER BY episode", (cid, season))


def episode(eid):
    return D.one("SELECT * FROM episodes WHERE id=?", (eid,))


def neighbours(item):
    """Oldingi va keyingi qism (fasllar orasida ham)."""
    before = D.one("""SELECT id FROM episodes WHERE content_id=? AND (season<? OR (season=? AND episode<?))
        ORDER BY season DESC,episode DESC LIMIT 1""", (item["content_id"], item["season"], item["season"], item["episode"]))
    after = D.one("""SELECT id FROM episodes WHERE content_id=? AND (season>? OR (season=? AND episode>?))
        ORDER BY season,episode LIMIT 1""", (item["content_id"], item["season"], item["season"], item["episode"]))
    return before, after


def add_episode(cid, season, number, file_id, media_type, url, uid):
    """number=None bo'lsa navbatdagisi beriladi. Band bo'lsa None qaytadi."""
    with D.db() as c:
        if number is None:
            number = (c.execute("SELECT MAX(episode) FROM episodes WHERE content_id=? AND season=?",
                                (cid, season)).fetchone()[0] or 0) + 1
        done = c.execute("""INSERT OR IGNORE INTO episodes(content_id,season,episode,file_id,media_type,url,created_at,created_by)
            VALUES(?,?,?,?,?,?,?,?)""", (cid, season, number, file_id, media_type, url, D.now(), uid)).rowcount
    return number if done else None


# ---------- Quiz ----------
def quiz_pick(uid, category, count=10):
    """Avval hali ko'rilmagan savollar, keyin eng kam ko'rilganlari. Variantlar aralashtiriladi."""
    rows = D.all_rows("""SELECT q.* FROM questions q
        LEFT JOIN quiz_seen s ON s.question_id=q.id AND s.user_id=?
        WHERE q.category='Umumiy' OR q.category=?
        ORDER BY COALESCE(s.times,0), q.category<>?, RANDOM() LIMIT ?""", (uid, category, category, count))
    for q in rows:
        correct = q[str(q["correct"]).strip().lower()]
        options = [q[x] for x in "abcd"]
        random.shuffle(options)
        q.update(zip("abcd", options))
        q["correct"] = "abcd"[options.index(correct)]
    return rows


def mark_seen(uid, question_id):
    D.run("""INSERT INTO quiz_seen(user_id,question_id,times) VALUES(?,?,1)
             ON CONFLICT(user_id,question_id) DO UPDATE SET times=times+1""", (uid, question_id))

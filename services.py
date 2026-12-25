# -*- coding: utf-8 -*-
"""Ballar, darajalar, yutuqlar, tarix, sevimlilar, profil va reyting."""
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

# -*- coding: utf-8 -*-
"""Sayt uchun faqat o'qiladigan ochiq API. Video, tomosha havolasi va foydalanuvchi ma'lumotlari chiqmaydi."""
import hashlib
import logging
import os
from collections import OrderedDict

from flask import Response, jsonify, request

import database as D
import services as S

log = logging.getLogger("foydali_bot.api")
SITE_URL = os.getenv("SITE_URL", "https://sardorbek-ismoilov.github.io/KinoUz/").strip()
_posters = OrderedDict()  # poster_id -> rasm baytlari
MAX_CACHED = 100


def poster_of(row):
    """Rasm: alohida poster, video muqovasi yoki rasmli kontentning o'zi."""
    return row.get("poster_id") or (row.get("file_id") if row.get("media_type") == "photo" else "") or ""


def register(app, core):
    @app.after_request
    def allow_site(response):
        if request.path.startswith("/api/"):
            response.headers["Access-Control-Allow-Origin"] = "*"
        return response

    @app.get("/api/catalog")
    def catalog():
        section = request.args.get("section", "")
        if section and section not in S.CATALOG:
            return jsonify(error="section noto'g'ri"), 400
        keys = (section,) if section else S.CATALOG
        where = f"section IN ({','.join('?' * len(keys))})"
        args = list(keys)
        needle = D.norm(request.args.get("q", "")[:100]).strip()
        if needle:
            where += " AND norm(title) LIKE ?"
            args.append(f"%{needle}%")
        page = max(1, min(request.args.get("page", 1, type=int), 100000))
        limit = max(1, min(request.args.get("limit", 200, type=int), 200))
        total = D.value(f"SELECT COUNT(*) FROM content WHERE {where}", args)
        rows = D.all_rows(f"""SELECT content.*,(SELECT COUNT(*) FROM episodes e WHERE e.content_id=content.id) parts
            FROM content WHERE {where} ORDER BY id DESC LIMIT ? OFFSET ?""", (*args, limit, (page - 1) * limit))
        username = core.groups.username()
        items = []
        for r in rows:
            poster = poster_of(r)
            version = hashlib.sha256(poster.encode()).hexdigest()[:8]
            items.append({
                "code": r["code"], "section": r["section"], "title": r["title"],
                "description": r["description"] or "", "genre": r["genre"] or "", "year": r["year"] or None,
                "episodes": r["parts"], "added_at": r["created_at"] or "",
                "poster": f"/api/poster/{r['code']}?v={version}" if poster else None,
                "bot_link": f"https://t.me/{username}?start=code_{r['code']}",
            })
        response = jsonify(version=1, bot=username, total=total, page=page,
                           pages=max(1, (total + limit - 1) // limit), items=items)
        response.headers["Cache-Control"] = "public, max-age=60"
        return response

    @app.get("/api/poster/<int:code>")
    def poster(code):
        row = D.one("SELECT * FROM content WHERE code=?", (code,)) if code < 10 ** 15 else None
        file_id = poster_of(row) if row and row["section"] in S.CATALOG else ""
        if not file_id:
            return "", 404
        data = _posters.get(file_id)
        if data is None:
            try:
                data = core.bot.download_file(core.bot.get_file(file_id).file_path)
            except Exception:
                log.warning("poster olinmadi code=%s", code, exc_info=True)
                return "", 404
            _posters[file_id] = data
            while len(_posters) > MAX_CACHED:
                _posters.popitem(last=False)
        kind = "image/png" if data[:4] == b"\x89PNG" else "image/jpeg"
        return Response(data, mimetype=kind, headers={"Cache-Control": "public, max-age=86400"})

# -*- coding: utf-8 -*-
"""Render bepul tarifida disk o'chadi. Baza nusxasi bot egasi chatida pin qilib saqlanadi
va qayta ishga tushganda shu yerdan tiklanadi."""
import json
import logging
import os
import tempfile
import threading
import time

import database as D

log = logging.getLogger("foydali_bot.cloud")
MARKER = "#foydali_backup"
MAX_DOWNLOAD = 20 * 1024 * 1024  # Bot API getFile chegarasi


class CloudBackup:
    def __init__(self, bot, owner_id):
        self.bot, self.owner = bot, owner_id
        self.enabled = os.getenv("AUTO_BACKUP", "1") != "0"
        self.interval = max(1, int(os.getenv("BACKUP_MINUTES", "10"))) * 60
        self.dirty, self.last = False, 0.0
        # Tiklashni tekshirib bo'lmasa, yaxshi nusxa ustidan yozmaslik uchun avtomatika to'xtaydi.
        self.safe_to_upload = True
        self.lock = threading.Lock()

    def has_data(self):
        return D.value("SELECT (SELECT COUNT(*) FROM content)+(SELECT COUNT(*) FROM users WHERE user_id<>?)", (self.owner,)) > 0

    def send(self, force=False):
        """force=True: egasi /backup bosganda."""
        if not force and not (self.enabled and self.safe_to_upload and self.has_data()):
            return False
        with self.lock:
            stamp = f"{time.time():.3f}"
            D.run("INSERT OR REPLACE INTO settings(key,value) VALUES('backup_stamp',?)", (stamp,))
            self.dirty = False
            try:
                path = D.backup("cloud")
                if os.path.getsize(path) > MAX_DOWNLOAD:
                    raise RuntimeError("Baza 20 MB dan katta: Telegram orqali tiklab bo‘lmaydi.")
                with open(path, "rb") as fh:
                    msg = self.bot.send_document(
                        self.owner, fh, caption=f"{MARKER} {stamp}\nBazaning zaxira nusxasi. O‘chirmang.",
                        visible_file_name="foydali_bot_backup.db", disable_notification=True)
                self.bot.pin_chat_message(self.owner, msg.message_id, disable_notification=True)
                self.last = time.time()
                self._trim(msg.message_id)
                return True
            except Exception:
                self.dirty = True
                log.exception("cloud backup yuborilmadi")
                return False

    def _trim(self, message_id):
        """Chat to'lib ketmasligi uchun oxirgi 5 ta nusxa qoldiriladi."""
        raw = D.value("SELECT value FROM settings WHERE key='backup_messages'")
        ids = json.loads(raw or "[]") + [message_id]
        for old in ids[:-5]:
            try:
                self.bot.delete_message(self.owner, old)
            except Exception:
                log.info("Eski backup xabari o'chirilmadi: %s", old)
        D.run("INSERT OR REPLACE INTO settings(key,value) VALUES('backup_messages',?)", (json.dumps(ids[-5:]),))

    def download(self, file_id):
        info = self.bot.get_file(file_id)
        data = self.bot.download_file(info.file_path)
        fd, path = tempfile.mkstemp(suffix=".db")
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        return path

    def restore_on_start(self):
        """Pin qilingan nusxa mahalliy bazadan yangi bo'lsa, tiklaydi: 'restored' | 'none' | 'error'."""
        if not self.enabled:
            return "none"
        for attempt in range(3):
            path = None
            try:
                pinned = self.bot.get_chat(self.owner).pinned_message
                caption = (pinned.caption or "") if pinned else ""
                if not (pinned and pinned.document and caption.startswith(MARKER)):
                    return "none"
                remote = float(caption.split()[1])
                local = float(D.value("SELECT value FROM settings WHERE key='backup_stamp'") or 0)
                if remote <= local:
                    return "none"
                path = self.download(pinned.document.file_id)
                D.restore(path, self.owner)
                log.info("Baza Telegram zaxirasidan tiklandi")
                return "restored"
            except Exception:
                log.exception("tiklash urinishi %s muvaffaqiyatsiz", attempt + 1)
                time.sleep(2 ** attempt)
            finally:
                if path and os.path.exists(path):
                    os.remove(path)
        self.safe_to_upload = False
        return "error"

    def start_worker(self):
        def loop():
            while True:
                time.sleep(30)
                try:
                    if self.dirty and time.time() - self.last >= self.interval:
                        self.send()
                except Exception:
                    log.exception("backup worker")
        if self.enabled:
            threading.Thread(target=loop, daemon=True, name="backup").start()

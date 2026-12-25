# Foydali_bot 4.0

## ⚠️ Deploy qilishdan OLDIN
Render **bepul** tarifida fayllar har deploy, restart va uyquga ketishda o‘chadi
(https://render.com/docs/free). Ya’ni eski botning bazasi ham saqlanmaydi.

- **Pullik tarif + disk:** eski `DB_PATH` qiymatini o‘zgartirmang. Ehtiyot uchun
  Render Shell orqali `.db` faylni nusxalab oling.
- **Bepul tarif:** eski kodda bazani yuklab olish buyrug‘i yo‘q. `.db` nusxangiz bo‘lsa,
  deploydan keyin botga hujjat qilib yuboring va izohiga `/restore` yozing.

## O‘rnatish
1. GitHub repodagi `bot.py`, `requirements.txt` ni yangilang va `database.py`,
   `services.py`, `cloud.py` ni qo‘shing (hammasi bitta papkada). `.db` faylni o‘chirmang.
2. Render → xizmatingiz → Settings → Start Command:
   `gunicorn bot:app --workers 1 --threads 8 --timeout 120`
3. Environment: `BOT_TOKEN`, `OWNER_ID` (eskisi qoladi), `WEBHOOK_SECRET` (ixtiyoriy).
   `RENDER_EXTERNAL_URL` ni Render o‘zi beradi.
4. **Manual Deploy → Deploy latest commit**.
5. Botga `/start`, so‘ng `/backup` yuboring.

`render.yaml` faqat yangi xizmat ochayotganlar uchun.

## Zaxira qanday ishlaydi
- Bot bazani sizning chatingizga yuborib **pin** qiladi (o‘zgarish bo‘lsa, taxminan har 10 daqiqada).
- Disk o‘chsa, ishga tushganda pin qilingan nusxadan o‘zi tiklaydi.
- Bu xabarni o‘chirmang, chatni tozalamang va boshqa xabarni pin qilmang.
- Kutilmagan restartda oxirgi ~10 daqiqalik o‘zgarish yo‘qolishi mumkin.
- Telegram orqali tiklash chegarasi: 20 MB.
- O‘chirish: `AUTO_BACKUP=0`. Oraliq: `BACKUP_MINUTES`.

## Egasi uchun buyruqlar
`/backup`, `/restore` (fayl izohida), `/log`, `/addadmin ID`, `/deladmin ID`

Adminlar: `/reply ID matn`

## Test
`python test_bot.py` — soxta Telegram bilan, internetsiz.

## Eslatmalar
- Jadvallar o‘chirilmaydi. Kontent `content` jadvalida qoladi, `movies` — uning ko‘rinishi (view).
- Migratsiyadan oldin `backups/` ichida nusxa olinadi.
- Ball: har bir savolga birinchi to‘g‘ri javob uchun 10 ball.

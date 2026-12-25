# Foydali_bot 5.0

## 4.0 dan 5.0 ga yangilash
1. Botga `/backup` yuboring va yangi pin qilingan xabar chiqqanini tekshiring.
2. GitHub’da **bitta commit**da almashtiring: `bot.py`, `database.py`, `services.py`, `requirements.txt`.
   (`cloud.py` o‘zgarmagan.)
3. Render → **Manual Deploy → Deploy latest commit** (Auto-Deploy yoqilgan bo‘lsa o‘zi boshlanadi).
4. Deploy tugaguncha kontent qo‘shmang. Keyin botga `/start` yuboring.

## Qismlar qo‘shish
Admin panel → 🎞 Qism qo‘shish → kod → fasl raqami → videolarni bittadan yuboring → ✅ Tugatdim.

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

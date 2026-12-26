# Foydali_bot 7.0

## 7.0 ga yangilash
1. Botga `/backup` yuboring.
2. GitHub’da **bitta commit**da yuklang: `bot.py`, `database.py`, `api.py` (yangi).
   6.0 hali o‘rnatilmagan bo‘lsa, zip ichidagi barcha `.py` fayllar va `requirements.txt`.
3. Render → **Manual Deploy**.

## Sayt
- `GET /api/catalog` — kino, serial, multfilm, anime (havola va videosiz).
- Poster: video yuklansa muqovasi olinadi; almashtirish: Admin → Tahrirlash → 🖼 Poster.
- Sayt manzili boshqa bo‘lsa, Render’da `SITE_URL` qo‘ying.

## Guruh va kanal
- Bosh menyudagi **➕ Guruhga / Kanalga qo‘shish**, so‘ng botni admin qiling.
- Sozlash: `/chats` (yoki Admin panel → Guruh va kanallar). Chat adminlari o‘z chatini sozlay oladi.
- Avval ulangan kanal ham ro‘yxatda chiqadi. Avval qo‘shilgan guruh unda birinchi xabardan keyin chiqadi.
- Guruhda: `/kino KOD`, `/ban`, `/unban`, `/mute 60`, `/unmute` (xabarga javoban).
- Reklama o‘chirish sukut bo‘yicha o‘chiq: sozlamadan yoqing.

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

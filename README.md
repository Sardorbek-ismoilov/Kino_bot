# Foydali_bot 3.0

## Render sozlamalari
- Build Command: `pip install -r requirements.txt`
- Start Command: `gunicorn --workers 1 --threads 1 --timeout 120 bot:app`

## Environment Variables
- `BOT_TOKEN` — BotFather bergan token (maxfiy, hech kimga yubormang)
- `OWNER_ID` — bot egasining Telegram raqamli ID si
- `RENDER_EXTERNAL_URL` — Render servisining HTTPS manzili (odatda Render avtomatik beradi)
- `WEBHOOK_SECRET` — ixtiyoriy, maxfiy webhook kaliti

## Muhim
Render Free diskidagi SQLite ma'lumotlari qayta deploy yoki servis qayta yaratilganda yo'qolishi mumkin.
Ma'lumotlar saqlanishi kerak bo'lsa Render Persistent Disk yoki PostgreSQL ulash kerak.
Tarjimon hozircha tayyor xabar ko'rsatadi; haqiqiy tarjima API keyingi bosqichda ulanadi.
Quizda test boshlanishi uchun tegishli kategoriyada kamida 10 ta savol bo'lishi kerak.

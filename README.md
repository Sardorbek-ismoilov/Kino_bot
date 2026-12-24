# Foydali_bot v2

## Render
Build Command: `pip install -r requirements.txt`
Start Command: `gunicorn bot:app`

## Environment Variables
- `BOT_TOKEN` — BotFather tokeni (hech kimga yubormang).
- `OWNER_ID` — egasining raqamli Telegram ID raqami.
- `RENDER_EXTERNAL_URL` — Render Web Service URL. Render odatda o'zi beradi.

## Ishga tushirish
1. GitHub repository ichidagi `bot.py` va `requirements.txt` fayllarini almashtiring.
2. Render Environment'da yuqoridagi uchta qiymatni tekshiring.
3. Deploy latest commit qiling.
4. Logs ichida `Telegram bot ulandi: @...` va `Webhook manzili: ...` yozuvlarini tekshiring.
5. Telegram'da botga `/start` yuboring.

## Eslatma
Render Free servis faollik bo'lmasa uxlab qolishi mumkin. SQLite fayli lokal diskda saqlanadi; bepul servis qayta yaratilsa ma'lumotlar yo'qolishi mumkin.

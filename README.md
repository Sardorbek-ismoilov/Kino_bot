# Foydali_bot

## GitHub fayllari
- `bot.py`
- `requirements.txt`

## Render sozlamalari
- Build Command: `pip install -r requirements.txt`
- Start Command: `gunicorn bot:app`

## Environment Variables
- `BOT_TOKEN` — BotFather bergan yangi token
- `OWNER_ID` — egasining Telegram raqamli ID raqami (`/id` buyrug‘i orqali bilib olish mumkin)
- `RENDER_EXTERNAL_URL` — Render odatda avtomatik beradi. Agar mavjud bo‘lmasa, servis URL manzilini kiriting, masalan `https://your-service.onrender.com`.

## Ishlatish
1. Botga `/start` yuboring.
2. Ega admin paneldan kontent va quiz savollarini qo‘shadi.
3. Kontent Telegram havolasi yoki botga yuklangan rasm/video/hujjat orqali beriladi.
4. Admin qo‘shish uchun yangi adminning Telegram ID raqami kerak.

Eslatma: Render Free rejasi uzoq vaqt faollik bo‘lmasa uxlab qolishi mumkin. Bu kod xatosi emas.

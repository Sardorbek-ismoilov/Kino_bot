import os
import telebot

TOKEN = os.getenv("BOT_TOKEN")

if not TOKEN:
    raise ValueError("BOT_TOKEN sozlanmagan!")

bot = telebot.TeleBot(TOKEN)

@bot.message_handler(commands=["start"])
def start(message):
    bot.reply_to(
        message,
        "✨ Foydali_bot ga xush kelibsiz!\n\n"
        "🎬 Kinolar\n"
        "🎨 Multfilmlar\n"
        "📺 Seriallar\n"
        "🦸 Anime\n"
        "🎮 O‘yinlar\n\n"
        "Tez orada yangi imkoniyatlar!"
    )

print("Foydali_bot ishga tushdi!")

bot.infinity_polling(skip_pending=True)
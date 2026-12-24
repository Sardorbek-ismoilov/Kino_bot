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
        "🎬 Ismoilovvv botiga xush kelibsiz!"
    )

print("Ismoilovvv ishga tushdi!")

bot.infinity_polling(skip_pending=True)

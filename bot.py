
import os
import telebot
from flask import Flask, request

TOKEN = os.getenv("BOT_TOKEN")
URL = os.getenv("RENDER_EXTERNAL_URL")

if not TOKEN or not URL:
    raise ValueError("BOT_TOKEN yoki RENDER_EXTERNAL_URL sozlanmagan!")

bot = telebot.TeleBot(TOKEN)
app = Flask(__name__)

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

@app.route("/")
def home():
    return "Foydali_bot ishlayapti!"

@app.route("/webhook", methods=["POST"])
def webhook():
    if request.headers.get("content-type") == "application/json":
        update = telebot.types.Update.de_json(
            request.get_data().decode("utf-8")
        )
        bot.process_new_updates([update])
        return "OK", 200
    return "Bad Request", 400

bot.remove_webhook()
bot.set_webhook(url=URL + "/webhook")

if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 10000))
    )

import os
import threading
from flask import Flask
import telebot
from telebot import types

BOT_TOKEN = (
    os.environ.get("BOT_TOKEN")
    or "8718336128:AAF18oVU-xiiRpT8m0hw6R0UtMnpUQYi4YA"
)
bot = telebot.TeleBot(BOT_TOKEN)

# خادم ويب خفيف لفتح منفذ Render وتجنب Port scan timeout
web_app = Flask(__name__)


@web_app.route("/")
def home():
  return "Bot is alive!", 200


def run_web():
  port = int(os.environ.get("PORT", 10000))
  web_app.run(host="0.0.0.0", port=port, use_reloader=False)


# توقيعات أشهر صيغ الصور (Magic Bytes)
SIGNATURES = {
    "PNG": b"\x89PNG\r\n\x1a\n",
    "JPEG": b"\xff\xd8\xff",
    "GIF": b"GIF8",
    "WEBP": b"RIFF",
}

# تخزين مؤقت لمفتاح مخصص لكل مستخدم
user_keys = {}


def setup_bot_menu():
  """إعداد قائمة الأوامر الجانبية بجانب حقل الرسالة."""
  bot.set_my_commands([
      types.BotCommand("start", "بدء"),
      types.BotCommand("cancel", "الغاء"),
  ])


def try_decrypt_xor(data: bytes, custom_key: int | None = None):
  """يحاول فك تشفير XOR إما بمفتاح محدد أو بالبحث عن مفتاح بايت واحد يطابق ترويسة صورة."""
  if custom_key is not None:
    decrypted = bytes([b ^ custom_key for b in data])
    for fmt, sig in SIGNATURES.items():
      if decrypted.startswith(sig):
        return decrypted, fmt.lower(), custom_key
    return decrypted, "bin", custom_key

  if len(data) < 4:
    return None, None, None

  for key in range(256):
    b0 = data[0] ^ key
    b1 = data[1] ^ key
    if (b0 == 0x89 and b1 == 0x50) or (b0 == 0xFF and b1 == 0xD8):
      decrypted = bytes([b ^ key for b in data])
      for fmt, sig in SIGNATURES.items():
        if decrypted.startswith(sig):
          return decrypted, fmt.lower(), key
  return None, None, None


@bot.message_handler(commands=["start"])
def send_welcome(message):
  bot.reply_to(
      message,
      "أهلاً بك! 👋\n\n"
      "أرسل لي **ملفاً** (كملف Document وليس كصورة عادية)، وسأحاول فحصه وفك تشفير XOR عنه تلقائياً.\n\n"
      "يمكنك فتح **القائمة** بجانب حقل الكتابة لاختيار الأوامر السريعة.",
      parse_mode="Markdown",
  )


@bot.message_handler(commands=["cancel"])
def cancel_command(message):
  user_keys.pop(message.from_user.id, None)
  bot.clear_step_handler_by_chat_id(message.chat.id)
  bot.reply_to(message, "❌ تم إلغاء العملية الحالية.")


@bot.message_handler(
    func=lambda m: m.text and m.text.strip().lower().startswith("key:")
)
def set_key(message):
  raw = message.text.strip().split(":", 1)[1].strip()
  try:
    key_val = int(raw, 0)
    if not (0 <= key_val <= 255):
      raise ValueError()
    user_keys[message.from_user.id] = key_val
    bot.reply_to(
        message,
        f"✅ تم حفظ المفتاح: `{hex(key_val)}`",
        parse_mode="Markdown",
    )
  except ValueError:
    bot.reply_to(
        message,
        "❌ أدخل رقماً صحيحاً بين `0` و `255` (أو `0x00` إلى `0xFF`).",
        parse_mode="Markdown",
    )


@bot.message_handler(content_types=["document"])
def handle_document(message):
  doc = message.document
  if doc.file_size and doc.file_size > 15 * 1024 * 1024:
    bot.reply_to(message, "⚠️ حجم الملف كبير جداً (الحد الأقصى 15MB).")
    return

  status_msg = bot.reply_to(message, "⏳ جاري تحميل الملف وفحصه...")
  try:
    file_info = bot.get_file(doc.file_id)
    downloaded_bytes = bot.download_file(file_info.file_path)

    custom_key = user_keys.pop(message.from_user.id, None)
    decrypted, ext, used_key = try_decrypt_xor(downloaded_bytes, custom_key)

    header_hex = downloaded_bytes[:16].hex(" ")

    if decrypted and ext in ("png", "jpeg", "gif", "webp"):
      out_name = f"decrypted.{ext}"
      with open(out_name, "wb") as f:
        f.write(decrypted)

      with open(out_name, "rb") as photo:
        bot.send_document(
            message.chat.id,
            photo,
            caption=(
                f"✅ تم فك التشفير بنجاح!\n🔑 المفتاح: `{hex(used_key)}`\n📄"
                f" الصيغة: `{ext.upper()}`"
            ),
            parse_mode="Markdown",
        )
      if os.path.exists(out_name):
        os.remove(out_name)
      bot.delete_message(message.chat.id, status_msg.message_id)
    else:
      bot.edit_message_text(
          f"⚠️ لم أتمكن من التعرف على صورة تلقائياً.\n"
          f"🔍 أول 16 بايت (Hex):\n`{header_hex}`\n\n"
          f"إذا كنت تعرف مفتاح XOR، أرسله بصيغة `key:0xAA` ثم أعد إرسال"
          " الملف.",
          message.chat.id,
          status_msg.message_id,
          parse_mode="Markdown",
      )
  except Exception as e:
    bot.edit_message_text(
        f"❌ حدث خطأ أثناء المعالجة:\n`{e}`",
        message.chat.id,
        status_msg.message_id,
        parse_mode="Markdown",
    )


setup_bot_menu()
threading.Thread(target=run_web, daemon=True).start()
print("Bot is running...")
bot.infinity_polling(skip_pending=True)

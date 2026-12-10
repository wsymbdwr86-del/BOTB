import os
import telebot
from telebot import types

BOT_TOKEN = (
    os.environ.get("BOT_TOKEN")
    or "9253492413:AAEQw3vqhZcsKsWHYequVSZtNdlkyZJsrHk"
)
bot = telebot.TeleBot(BOT_TOKEN)

# توقيعات أشهر صيغ الصور (Magic Bytes)
SIGNATURES = {
    "PNG": b"\x89PNG\r\n\x1a\n",
    "JPEG": b"\xff\xd8\xff",
    "GIF": b"GIF8",
    "WEBP": b"RIFF",
}

# تخزين مؤقت لمفتاح مخصص لكل مستخدم
user_keys = {}


def main_keyboard():
  """لوحة أزرار سفلية مختصرة تشمل زر /start."""
  kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
  kb.row(types.KeyboardButton("/start"))
  kb.row(
      types.KeyboardButton("🔑 تعيين مفتاح XOR"),
      types.KeyboardButton("ℹ️ طريقة الاستخدام"),
  )
  return kb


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
      "يمكنك استخدام الأزرار بالأسفل في أي وقت للاختصار.",
      parse_mode="Markdown",
      reply_markup=main_keyboard(),
  )


@bot.message_handler(func=lambda m: m.text == "ℹ️ طريقة الاستخدام")
def help_button(message):
  bot.reply_to(
      message,
      "📌 **خطوات الفحص والفك:**\n"
      "1. أرسل الملف المشفر كـ **Document**.\n"
      "2. سيجرب البوت تلقائياً مفاتيح XOR الشائعة للصور (`PNG` / `JPEG`).\n"
      "3. إذا لم ينجح، يمكنك تعيين مفتاح يدوي مثل: `key:0x55` ثم إرسال الملف.\n\n"
      "اضغط `/start` بالأسفل لإعادة ضبط القائمة.",
      parse_mode="Markdown",
      reply_markup=main_keyboard(),
  )


@bot.message_handler(func=lambda m: m.text == "🔑 تعيين مفتاح XOR")
def ask_key_button(message):
  msg = bot.reply_to(
      message,
      "🔑 أرسل المفتاح الآن بصيغة `key:0x55` أو رقماً من `0` إلى `255` (مثال: `85` أو `0x55`):",
      parse_mode="Markdown",
  )
  bot.register_next_step_handler(msg, process_key_step)


def process_key_step(message):
  if not message.text:
    bot.reply_to(message, "❌ لم يتم استلام نص.", reply_markup=main_keyboard())
    return
  raw = message.text.strip()
  if raw.lower().startswith("key:"):
    raw = raw.split(":", 1)[1].strip()
  try:
    key_val = int(raw, 0)
    if not (0 <= key_val <= 255):
      raise ValueError()
    user_keys[message.from_user.id] = key_val
    bot.reply_to(
        message,
        f"✅ تم حفظ المفتاح: `{hex(key_val)}` — أرسل الملف الآن.",
        parse_mode="Markdown",
        reply_markup=main_keyboard(),
    )
  except ValueError:
    bot.reply_to(
        message,
        "❌ أدخل رقماً صحيحاً بين `0` و `255` (أو `0x00` إلى `0xFF`).",
        parse_mode="Markdown",
        reply_markup=main_keyboard(),
    )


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
        reply_markup=main_keyboard(),
    )
  except ValueError:
    bot.reply_to(
        message,
        "❌ أدخل رقماً صحيحاً بين `0` و `255` (أو `0x00` إلى `0xFF`).",
        parse_mode="Markdown",
        reply_markup=main_keyboard(),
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


print("Bot is running...")
bot.infinity_polling(skip_pending=True)

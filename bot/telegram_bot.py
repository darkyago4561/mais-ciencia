#!/usr/bin/env python3
"""
Bot Telegram MyCiência - Long Polling
Responde perguntas em linguagem natural via /api/ask
"""
import os
import logging
import requests
from telegram import Update
from telegram.ext import ApplicationBuilder, CommandHandler, MessageHandler, filters, ContextTypes

# ────────────────── CONFIG ──────────────────
TG_BOT_TOKEN = os.getenv("TG_BOT_TOKEN")
SELF_URL = os.getenv("SELF_URL", "http://localhost:8000")
ASK_ENDPOINT = f"{SELF_URL}/api/ask"

if not TG_BOT_TOKEN:
    raise RuntimeError("TG_BOT_TOKEN não definido")

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# ────────────────── HANDLERS ──────────────────
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🌱 <b>MyCiência Bot</b>\n\n"
        "Pergunte o que quiser sobre a horta:\n"
        "• <i>\"Como está o solo?\"</i>\n"
        "• <i>\"Vai chover hoje?\"</i>\n"
        "• <i>\"A bomba ligou?\"</i>\n"
        "• <i>\"Qual a temperatura?\"</i>\n"
        "• <i>\"Resumo da última hora\"</i>\n\n"
        "Dados vêm da estação micro:bit + ESP32-S3.",
        parse_mode="HTML"
    )

async def handle_msg(update: Update, context: ContextTypes.DEFAULT_TYPE):
    texto = update.message.text.strip()
    if not texto:
        return

    try:
        r = requests.post(ASK_ENDPOINT, json={"pergunta": texto}, timeout=15)
        r.raise_for_status()
        resposta = r.json().get("resposta", "Sem resposta.")
    except Exception as e:
        logger.exception("Erro ao chamar /api/ask")
        resposta = f"⚠️ Erro: {e}"

    await update.message.reply_text(resposta)

# ────────────────── MAIN ──────────────────
if __name__ == "__main__":
    app = ApplicationBuilder().token(TG_BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_msg))

    logger.info("Bot iniciado (long-polling)...")
    app.run_polling(drop_pending_updates=True)
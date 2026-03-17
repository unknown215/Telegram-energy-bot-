import logging
import sqlite3
from datetime import datetime, time
from telegram import Update, ReplyKeyboardMarkup, ReplyKeyboardRemove
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
    ConversationHandler,
)
from apscheduler.schedulers.asyncio import AsyncIOScheduler

# Enable logging
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s', level=logging.INFO
)
logger = logging.getLogger(__name__)

# Conversation states
ENERGY_INPUT, TASK_NAME, TASK_ENERGY = range(3)

# Database setup
def init_db():
    conn = sqlite3.connect('energy_bot.db')
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS users
                 (user_id INTEGER PRIMARY KEY, energy_level INTEGER, last_checkin TEXT)''')
    c.execute('''CREATE TABLE IF NOT EXISTS tasks
                 (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, name TEXT, energy_cost INTEGER, status TEXT)''')
    conn.commit()
    conn.close()

# Helper functions
def get_user_energy(user_id):
    conn = sqlite3.connect('energy_bot.db')
    c = conn.cursor()
    c.execute("SELECT energy_level FROM users WHERE user_id=?", (user_id,))
    res = c.fetchone()
    conn.close()
    return res[0] if res else 3

def update_user_energy(user_id, level):
    conn = sqlite3.connect('energy_bot.db')
    c = conn.cursor()
    now = datetime.now().isoformat()
    c.execute("INSERT OR REPLACE INTO users (user_id, energy_level, last_checkin) VALUES (?, ?, ?)",
              (user_id, level, now))
    conn.commit()
    conn.close()

def add_task(user_id, name, energy_cost):
    conn = sqlite3.connect('energy_bot.db')
    c = conn.cursor()
    c.execute("INSERT INTO tasks (user_id, name, energy_cost, status) VALUES (?, ?, ?, 'pending')",
              (user_id, name, energy_cost))
    conn.commit()
    conn.close()

def get_tasks(user_id):
    conn = sqlite3.connect('energy_bot.db')
    c = conn.cursor()
    c.execute("SELECT name, energy_cost FROM tasks WHERE user_id=? AND status='pending'", (user_id,))
    tasks = c.fetchall()
    conn.close()
    return tasks

# Command Handlers
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Hi! I'm your Energy-Aware Planning Agent. ⚡\n\n"
        "I'll help you plan your day based on how you feel, not just your deadlines.\n"
        "Use /checkin to set your energy level for the day.\n"
        "Use /addtask to add a new task.\n"
        "Use /plan to see your recommended tasks for now."
    )

async def checkin_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    reply_keyboard = [['1', '2', '3', '4', '5']]
    await update.message.reply_text(
        "How's your energy level right now? (1-5)\n"
        "1: Very Low 😴\n5: Peak Performance 🚀",
        reply_markup=ReplyKeyboardMarkup(reply_keyboard, one_time_keyboard=True),
    )
    return ENERGY_INPUT

async def energy_received(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.message.from_user.id
    level = int(update.message.text)
    update_user_energy(user_id, level)
    await update.message.reply_text(f"Got it! Energy level set to {level}. Let's plan accordingly.", reply_markup=ReplyKeyboardRemove())
    return ConversationHandler.END

async def addtask_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("What's the name of the task?")
    return TASK_NAME

async def task_name_received(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data['task_name'] = update.message.text
    reply_keyboard = [['1 (Low)', '2 (Medium)', '3 (High)']]
    await update.message.reply_text(
        "What's the energy cost for this task?",
        reply_markup=ReplyKeyboardMarkup(reply_keyboard, one_time_keyboard=True),
    )
    return TASK_ENERGY

async def task_energy_received(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.message.from_user.id
    name = context.user_data['task_name']
    cost_str = update.message.text.split()[0]
    cost = int(cost_str)
    add_task(user_id, name, cost)
    await update.message.reply_text(f"Task '{name}' added with energy cost {cost}.", reply_markup=ReplyKeyboardRemove())
    return ConversationHandler.END

async def plan(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.message.from_user.id
    energy = get_user_energy(user_id)
    tasks = get_tasks(user_id)
    
    if not tasks:
        await update.message.reply_text("You have no pending tasks! Use /addtask to add some.")
        return

    # Simple prioritization logic
    recommended = []
    others = []
    for name, cost in tasks:
        if (energy >= 4 and cost >= 2) or (energy == 3 and cost <= 2) or (energy <= 2 and cost == 1):
            recommended.append(f"✅ {name} (Cost: {cost})")
        else:
            others.append(f"⏳ {name} (Cost: {cost})")

    message = f"Current Energy: {energy}/5\n\n"
    if recommended:
        message += "🌟 Recommended for now:\n" + "\n".join(recommended) + "\n\n"
    if others:
        message += "Other tasks:\n" + "\n".join(others)

    await update.message.reply_text(message)

async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Action cancelled.", reply_markup=ReplyKeyboardRemove())
    return ConversationHandler.END

# Reminder functions
async def send_reminder(context: ContextTypes.DEFAULT_TYPE):
    job = context.job
    await context.bot.send_message(job.chat_id, text=job.data)

async def set_reminders(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_message.chat_id
    # Clear existing jobs for this chat
    current_jobs = context.job_queue.get_jobs_by_name(str(chat_id))
    for job in current_jobs:
        job.schedule_removal()

    # Schedule new reminders
    # Move reminder every 90 minutes
    context.job_queue.run_repeating(send_reminder, interval=5400, first=10, chat_id=chat_id, name=str(chat_id), data="Time to move! 🚶‍♂️ Take a short walk or stretch.")
    # Eat reminders (simplified for this prototype)
    context.job_queue.run_daily(send_reminder, time=time(12, 30), chat_id=chat_id, name=str(chat_id), data="Lunch time! 🥗 Don't forget to fuel up.")
    context.job_queue.run_daily(send_reminder, time=time(19, 0), chat_id=chat_id, name=str(chat_id), data="Dinner time! 🍽️ Enjoy your meal.")
    
    await update.message.reply_text("Reminders for moving and eating have been set! ⏰")

if __name__ == '__main__':
    init_db()
    import os
    TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "YOUR_BOT_TOKEN")
    
    application = ApplicationBuilder().token(TOKEN).build()
    
    # Conversation Handlers
    checkin_conv = ConversationHandler(
        entry_points=[CommandHandler('checkin', checkin_start)],
        states={ENERGY_INPUT: [MessageHandler(filters.Regex('^[1-5]$'), energy_received)]},
        fallbacks=[CommandHandler('cancel', cancel)],
    )
    
    addtask_conv = ConversationHandler(
        entry_points=[CommandHandler('addtask', addtask_start)],
        states={
            TASK_NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, task_name_received)],
            TASK_ENERGY: [MessageHandler(filters.Regex('^[1-3]'), task_energy_received)],
        },
        fallbacks=[CommandHandler('cancel', cancel)],
    )

    application.add_handler(CommandHandler("start", start))
    application.add_handler(checkin_conv)
    application.add_handler(addtask_conv)
    application.add_handler(CommandHandler("plan", plan))
    application.add_handler(CommandHandler("reminders", set_reminders))

    print("Bot is starting...")
    application.run_polling()

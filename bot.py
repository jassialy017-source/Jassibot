import logging
import os
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dotenv import load_dotenv
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    ConversationHandler,
    MessageHandler,
    filters,
)

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
UPI_ID = os.getenv("UPI_ID", "yourupi@bank").strip()
UPI_NAME = os.getenv("UPI_NAME", "JASSI PREMIUM").strip()
SUPPORT_USERNAME = os.getenv("SUPPORT_USERNAME", "@admin").strip()

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "bot.db"
QR_PATH = BASE_DIR / "payment_qr.jpg"

WAITING_PAYMENT, WAITING_SUPPORT = range(2)

PLANS = {
    "plan_7": {"name": "7 Days Premium", "days": 7, "price": 99},
    "plan_30": {"name": "30 Days Premium", "days": 30, "price": 249},
    "plan_90": {"name": "90 Days Premium", "days": 90, "price": 599},
}

logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)


def db_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with db_connection() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                full_name TEXT NOT NULL,
                joined_at TEXT NOT NULL,
                premium_until TEXT,
                is_blocked INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS payments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                plan_key TEXT NOT NULL,
                amount INTEGER NOT NULL,
                proof_file_id TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                created_at TEXT NOT NULL,
                reviewed_at TEXT,
                FOREIGN KEY(user_id) REFERENCES users(user_id)
            );

            CREATE TABLE IF NOT EXISTS support_tickets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                message TEXT NOT NULL,
                created_at TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'open'
            );
            """
        )


def now_utc():
    return datetime.now(timezone.utc)


def iso(dt):
    return dt.isoformat()


def parse_dt(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def save_user(user):
    with db_connection() as conn:
        conn.execute(
            """
            INSERT INTO users(user_id, username, full_name, joined_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                username=excluded.username,
                full_name=excluded.full_name
            """,
            (user.id, user.username or "", user.full_name, iso(now_utc())),
        )


def get_user(user_id):
    with db_connection() as conn:
        return conn.execute(
            "SELECT * FROM users WHERE user_id = ?", (user_id,)
        ).fetchone()


def premium_until(user_id):
    row = get_user(user_id)
    return parse_dt(row["premium_until"]) if row else None


def is_premium(user_id):
    expiry = premium_until(user_id)
    return bool(expiry and expiry > now_utc())


def is_admin(user_id):
    return user_id == ADMIN_ID


def main_keyboard(user_id):
    premium_text = "💎 Premium Dashboard" if is_premium(user_id) else "🔒 Premium Dashboard"
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("🛒 Buy Premium", callback_data="buy")],
            [InlineKeyboardButton(premium_text, callback_data="premium")],
            [
                InlineKeyboardButton("👤 My Profile", callback_data="profile"),
                InlineKeyboardButton("🆘 Support", callback_data="support"),
            ],
            [InlineKeyboardButton("ℹ️ About", callback_data="about")],
        ]
    )


def back_keyboard():
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton("⬅️ Back to Menu", callback_data="home")]]
    )


def plan_keyboard():
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("7 Days — ₹99", callback_data="plan_7")],
            [InlineKeyboardButton("30 Days — ₹249", callback_data="plan_30")],
            [InlineKeyboardButton("90 Days — ₹599", callback_data="plan_90")],
            [InlineKeyboardButton("⬅️ Back", callback_data="home")],
        ]
    )


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    save_user(update.effective_user)
    text = (
        "🔥 <b>Welcome to JASSI PREMIUM BOT</b>\n\n"
        "Premium tools, digital services and member-only content ek hi jagah.\n\n"
        "Neeche se option select karo:"
    )
    await update.effective_message.reply_text(
        text, parse_mode=ParseMode.HTML, reply_markup=main_keyboard(update.effective_user.id)
    )


async def show_home(query, user_id):
    await query.edit_message_text(
        "🔥 <b>JASSI PREMIUM BOT</b>\n\nApna option select karo:",
        parse_mode=ParseMode.HTML,
        reply_markup=main_keyboard(user_id),
    )


async def menu_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = query.from_user.id
    save_user(query.from_user)

    if query.data == "home":
        await show_home(query, user_id)

    elif query.data == "buy":
        await query.edit_message_text(
            "💎 <b>Choose Premium Plan</b>\n\n"
            "Payment verify hone ke baad plan activate hoga.",
            parse_mode=ParseMode.HTML,
            reply_markup=plan_keyboard(),
        )

    elif query.data == "profile":
        expiry = premium_until(user_id)
        if is_premium(user_id):
            status = f"✅ Active until: <code>{expiry.astimezone().strftime('%d %b %Y, %I:%M %p')}</code>"
        else:
            status = "❌ No active subscription"
        await query.edit_message_text(
            f"👤 <b>Your Profile</b>\n\n"
            f"Name: {query.from_user.full_name}\n"
            f"User ID: <code>{user_id}</code>\n"
            f"Premium: {status}",
            parse_mode=ParseMode.HTML,
            reply_markup=back_keyboard(),
        )

    elif query.data == "premium":
        if not is_premium(user_id):
            await query.answer("Premium plan required.", show_alert=True)
            await query.edit_message_text(
                "🔒 <b>Premium Locked</b>\n\n"
                "Premium plan buy karke member-only buttons unlock karo.",
                parse_mode=ParseMode.HTML,
                reply_markup=InlineKeyboardMarkup(
                    [
                        [InlineKeyboardButton("🛒 Buy Premium", callback_data="buy")],
                        [InlineKeyboardButton("⬅️ Back", callback_data="home")],
                    ]
                ),
            )
            return

        await query.edit_message_text(
            "💎 <b>Premium Dashboard</b>\n\n"
            "✅ Premium access active hai.\n\n"
            "Yahan apne legal digital products/services ke buttons add kar sakte ho.",
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup(
                [
                    [InlineKeyboardButton("📚 Premium Library", callback_data="tool_library")],
                    [InlineKeyboardButton("🎁 Member Offers", callback_data="tool_offers")],
                    [InlineKeyboardButton("⚡ Priority Support", callback_data="support")],
                    [InlineKeyboardButton("⬅️ Back", callback_data="home")],
                ]
            ),
        )

    elif query.data == "about":
        await query.edit_message_text(
            "ℹ️ <b>About</b>\n\n"
            "JASSI PREMIUM BOT is a subscription-based shop bot for legal products, "
            "services and members-only content.\n\n"
            f"Support: {SUPPORT_USERNAME}",
            parse_mode=ParseMode.HTML,
            reply_markup=back_keyboard(),
        )

    elif query.data in {"tool_library", "tool_offers"}:
        if not is_premium(user_id):
            await query.answer("Subscription expired or inactive.", show_alert=True)
            return
        message = (
            "📚 <b>Premium Library</b>\n\nAdd your authorized downloads or content here."
            if query.data == "tool_library"
            else "🎁 <b>Member Offers</b>\n\nAdd genuine member discounts or services here."
        )
        await query.edit_message_text(
            message, parse_mode=ParseMode.HTML, reply_markup=back_keyboard()
        )


async def choose_plan(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    plan = PLANS.get(query.data)
    if not plan:
        return ConversationHandler.END

    context.user_data["selected_plan"] = query.data

    caption = (
        f"💳 <b>{plan['name']}</b>\n"
        f"Amount: <b>₹{plan['price']}</b>\n\n"
        f"UPI ID: <code>{UPI_ID}</code>\n"
        f"Payee: <b>{UPI_NAME}</b>\n\n"
        "Payment karne ke baad isi chat me payment screenshot bhejo.\n\n"
        "⚠️ Approval se pehle admin bank/UPI app me payment verify karega."
    )

    if QR_PATH.exists():
        await query.message.reply_photo(
            photo=QR_PATH.open("rb"),
            caption=caption,
            parse_mode=ParseMode.HTML,
        )
    else:
        await query.message.reply_text(caption, parse_mode=ParseMode.HTML)

    await query.message.reply_text(
        "📸 Ab payment screenshot bhejo, ya /cancel likho."
    )
    return WAITING_PAYMENT


async def receive_payment(update: Update, context: ContextTypes.DEFAULT_TYPE):
    plan_key = context.user_data.get("selected_plan")
    plan = PLANS.get(plan_key)

    if not plan:
        await update.message.reply_text("Plan session expire ho gaya. /start se dobara try karo.")
        return ConversationHandler.END

    file_id = update.message.photo[-1].file_id
    user = update.effective_user

    with db_connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO payments(user_id, plan_key, amount, proof_file_id, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (user.id, plan_key, plan["price"], file_id, iso(now_utc())),
        )
        payment_id = cursor.lastrowid

    admin_buttons = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(
                    f"✅ Approve {plan['days']} Days",
                    callback_data=f"approve:{payment_id}",
                ),
                InlineKeyboardButton("❌ Reject", callback_data=f"reject:{payment_id}"),
            ]
        ]
    )

    admin_caption = (
        "💰 <b>New Payment Proof</b>\n\n"
        f"Payment ID: <code>{payment_id}</code>\n"
        f"User: {user.full_name}\n"
        f"Username: @{user.username or 'none'}\n"
        f"User ID: <code>{user.id}</code>\n"
        f"Plan: <b>{plan['name']}</b>\n"
        f"Amount: <b>₹{plan['price']}</b>\n\n"
        "Bank/UPI app me payment verify karke hi approve karein."
    )

    await context.bot.send_photo(
        chat_id=ADMIN_ID,
        photo=file_id,
        caption=admin_caption,
        parse_mode=ParseMode.HTML,
        reply_markup=admin_buttons,
    )

    await update.message.reply_text(
        "✅ Payment proof admin ko bhej diya gaya.\n"
        "Verification ke baad subscription activate hoga.",
        reply_markup=main_keyboard(user.id),
    )
    context.user_data.pop("selected_plan", None)
    return ConversationHandler.END


async def invalid_payment(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Please payment ka screenshot photo ke form me bhejo, ya /cancel likho.")
    return WAITING_PAYMENT


async def review_payment(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not is_admin(query.from_user.id):
        await query.answer("Admin only.", show_alert=True)
        return

    await query.answer()
    action, payment_id_text = query.data.split(":", 1)
    payment_id = int(payment_id_text)

    with db_connection() as conn:
        payment = conn.execute(
            "SELECT * FROM payments WHERE id = ?", (payment_id,)
        ).fetchone()

        if not payment or payment["status"] != "pending":
            await query.answer("Already reviewed or not found.", show_alert=True)
            return

        plan = PLANS[payment["plan_key"]]

        if action == "approve":
            current_expiry = premium_until(payment["user_id"])
            base = current_expiry if current_expiry and current_expiry > now_utc() else now_utc()
            new_expiry = base + timedelta(days=plan["days"])

            conn.execute(
                "UPDATE users SET premium_until = ? WHERE user_id = ?",
                (iso(new_expiry), payment["user_id"]),
            )
            conn.execute(
                "UPDATE payments SET status='approved', reviewed_at=? WHERE id=?",
                (iso(now_utc()), payment_id),
            )

            await context.bot.send_message(
                chat_id=payment["user_id"],
                text=(
                    "🎉 <b>Payment Approved!</b>\n\n"
                    f"Your <b>{plan['name']}</b> is active.\n"
                    f"Valid until: <code>{new_expiry.astimezone().strftime('%d %b %Y, %I:%M %p')}</code>"
                ),
                parse_mode=ParseMode.HTML,
                reply_markup=main_keyboard(payment["user_id"]),
            )
            result = "✅ APPROVED"

        else:
            conn.execute(
                "UPDATE payments SET status='rejected', reviewed_at=? WHERE id=?",
                (iso(now_utc()), payment_id),
            )
            await context.bot.send_message(
                chat_id=payment["user_id"],
                text="❌ Payment proof reject ho gaya. Details check karke support se contact karo.",
                reply_markup=main_keyboard(payment["user_id"]),
            )
            result = "❌ REJECTED"

    old_caption = query.message.caption or ""
    await query.edit_message_caption(
        caption=f"{old_caption}\n\n<b>{result}</b>",
        parse_mode=ParseMode.HTML,
    )


async def support_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.callback_query:
        query = update.callback_query
        await query.answer()
        await query.message.reply_text(
            "🆘 Apna support message bhejo, ya /cancel likho."
        )
    else:
        await update.message.reply_text(
            "🆘 Apna support message bhejo, ya /cancel likho."
        )
    return WAITING_SUPPORT


async def receive_support(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    message = update.message.text.strip()

    with db_connection() as conn:
        cursor = conn.execute(
            "INSERT INTO support_tickets(user_id, message, created_at) VALUES (?, ?, ?)",
            (user.id, message, iso(now_utc())),
        )
        ticket_id = cursor.lastrowid

    await context.bot.send_message(
        ADMIN_ID,
        (
            f"🆘 <b>Support Ticket #{ticket_id}</b>\n\n"
            f"User: {user.full_name}\n"
            f"Username: @{user.username or 'none'}\n"
            f"User ID: <code>{user.id}</code>\n\n"
            f"Message:\n{message}"
        ),
        parse_mode=ParseMode.HTML,
    )
    await update.message.reply_text(
        f"✅ Ticket #{ticket_id} admin ko bhej diya gaya.",
        reply_markup=main_keyboard(user.id),
    )
    return ConversationHandler.END


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    await update.effective_message.reply_text(
        "Cancelled.", reply_markup=main_keyboard(update.effective_user.id)
    )
    return ConversationHandler.END


async def status_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    save_user(update.effective_user)
    expiry = premium_until(update.effective_user.id)
    if is_premium(update.effective_user.id):
        text = f"✅ Premium active until {expiry.astimezone().strftime('%d %b %Y, %I:%M %p')}."
    else:
        text = "❌ Premium inactive."
    await update.message.reply_text(text)


async def admin_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    await update.message.reply_text(
        "👑 <b>Admin Panel</b>\n\n"
        "/stats — user/payment statistics\n"
        "/broadcast message — send message to all users",
        parse_mode=ParseMode.HTML,
    )


async def stats_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    with db_connection() as conn:
        total = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        pending = conn.execute(
            "SELECT COUNT(*) FROM payments WHERE status='pending'"
        ).fetchone()[0]
        approved = conn.execute(
            "SELECT COUNT(*) FROM payments WHERE status='approved'"
        ).fetchone()[0]
        rows = conn.execute("SELECT premium_until FROM users").fetchall()
    active = sum(1 for row in rows if parse_dt(row["premium_until"]) and parse_dt(row["premium_until"]) > now_utc())
    await update.message.reply_text(
        f"📊 <b>Bot Statistics</b>\n\n"
        f"Total users: <b>{total}</b>\n"
        f"Active premium: <b>{active}</b>\n"
        f"Pending payments: <b>{pending}</b>\n"
        f"Approved payments: <b>{approved}</b>",
        parse_mode=ParseMode.HTML,
    )


async def broadcast_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    message = " ".join(context.args).strip()
    if not message:
        await update.message.reply_text("Use: /broadcast your message")
        return

    with db_connection() as conn:
        user_ids = [row[0] for row in conn.execute("SELECT user_id FROM users").fetchall()]

    sent = failed = 0
    for user_id in user_ids:
        try:
            await context.bot.send_message(user_id, message)
            sent += 1
        except Exception:
            failed += 1

    await update.message.reply_text(f"Broadcast complete.\nSent: {sent}\nFailed: {failed}")


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE):
    logger.exception("Unhandled error", exc_info=context.error)


def main():
    if not BOT_TOKEN or BOT_TOKEN == "PASTE_BOTFATHER_TOKEN_HERE":
        raise RuntimeError("BOT_TOKEN missing. Create .env from .env.example and add your token.")
    if not ADMIN_ID:
        raise RuntimeError("ADMIN_ID missing. Add your numeric Telegram ID in .env.")

    init_db()

    app = Application.builder().token(BOT_TOKEN).build()

    payment_conversation = ConversationHandler(
        entry_points=[CallbackQueryHandler(choose_plan, pattern=r"^plan_(7|30|90)$")],
        states={
            WAITING_PAYMENT: [
                MessageHandler(filters.PHOTO, receive_payment),
                MessageHandler(~filters.COMMAND, invalid_payment),
            ]
        },
        fallbacks=[CommandHandler("cancel", cancel)],
        allow_reentry=True,
    )

    support_conversation = ConversationHandler(
        entry_points=[
            CallbackQueryHandler(support_start, pattern=r"^support$"),
            CommandHandler("support", support_start),
        ],
        states={
            WAITING_SUPPORT: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, receive_support)
            ]
        },
        fallbacks=[CommandHandler("cancel", cancel)],
        allow_reentry=True,
    )

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("status", status_command))
    app.add_handler(CommandHandler("admin", admin_command))
    app.add_handler(CommandHandler("stats", stats_command))
    app.add_handler(CommandHandler("broadcast", broadcast_command))
    app.add_handler(payment_conversation)
    app.add_handler(support_conversation)
    app.add_handler(CallbackQueryHandler(review_payment, pattern=r"^(approve|reject):\d+$"))
    app.add_handler(CallbackQueryHandler(menu_callback))
    app.add_error_handler(error_handler)

    logger.info("Bot started")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()

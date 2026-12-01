
import os
import logging
import sqlite3
import secrets
from io import BytesIO
from urllib.parse import urlencode
from contextlib import contextmanager

import qrcode
from dotenv import load_dotenv

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
UPI_ID = os.getenv("UPI_ID")
PAYEE_NAME = os.getenv("PAYEE_NAME", "Safqat Gaming Store")
SUPPORT_PHONE = os.getenv("SUPPORT_PHONE", "")
DB_PATH = os.getenv("DB_PATH", "store.db")
RENDER_URL = os.getenv("RENDER_EXTERNAL_URL", "").rstrip("/")
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET") or secrets.token_urlsafe(32)

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO
)
logger = logging.getLogger(__name__)

RECHARGE_AMOUNTS = [100, 200, 500]

PRODUCTS = {
    "software": {
        "name": "Authorized Software License",
        "plans": {
            "1": ("1 Day", 29),
            "7": ("7 Days", 149),
            "30": ("30 Days", 300),
        },
    },
    "digital": {
        "name": "Digital Service",
        "plans": {
            "1": ("1 Day", 30),
            "7": ("7 Days", 100),
            "30": ("30 Days", 250),
        },
    },
}


# DATABASE

@contextmanager
def db():
    con = sqlite3.connect(DB_PATH, timeout=30)
    con.execute("PRAGMA foreign_keys = ON")
    try:
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def init_db():
    with db() as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS wallets (
                user_id INTEGER PRIMARY KEY,
                balance INTEGER NOT NULL DEFAULT 0
            )
        """)

        con.execute("""
            CREATE TABLE IF NOT EXISTS topups (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                amount INTEGER NOT NULL,
                status TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        con.execute("""
            CREATE TABLE IF NOT EXISTS wallet_transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                amount INTEGER NOT NULL,
                transaction_type TEXT NOT NULL,
                topup_id INTEGER UNIQUE,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        con.execute("""
            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                username TEXT,
                product TEXT NOT NULL,
                plan TEXT NOT NULL,
                amount INTEGER NOT NULL,
                status TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)


# KEYBOARDS

def main_menu():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("💰 My Wallet", callback_data="wallet")],
        [InlineKeyboardButton("➕ Add Money", callback_data="addmoney")],
        [InlineKeyboardButton("🛒 Buy Products", callback_data="catalogue")],
        [InlineKeyboardButton("📦 My Orders", callback_data="myorders")],
        [InlineKeyboardButton("📞 Support", callback_data="support")],
    ])


def home_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("⬅️ Home", callback_data="home")]
    ])


# WALLET

def get_balance(user_id):
    with db() as con:
        row = con.execute(
            "SELECT balance FROM wallets WHERE user_id=?",
            (user_id,)
        ).fetchone()

    return row[0] if row else 0


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user

    with db() as con:
        con.execute(
            "INSERT OR IGNORE INTO wallets(user_id, balance) VALUES(?, 0)",
            (user.id,)
        )

    await update.message.reply_text(
        f"👑 Welcome to SAFQAT GAMING STORE, {user.first_name}!\n\n"
        "💰 Add money to your wallet.\n"
        "🛒 Buy products using your wallet balance.\n"
        "📦 Track your orders anytime.",
        reply_markup=main_menu()
    )


async def balance_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    balance = get_balance(user_id)

    await update.message.reply_text(
        f"💎 YOUR WALLET\n\nAvailable Balance: ₹{balance}",
        reply_markup=main_menu()
    )


async def show_wallet(query, user_id):
    balance = get_balance(user_id)

    await query.edit_message_text(
        f"💎 YOUR WALLET\n\n"
        f"Available Balance: ₹{balance}\n\n"
        "Add money to purchase products.",
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("➕ Add Money", callback_data="addmoney")],
            [InlineKeyboardButton("⬅️ Home", callback_data="home")]
        ])
    )


# UPI PAYMENT

async def add_money_menu(query):
    buttons = []

    for amount in RECHARGE_AMOUNTS:
        buttons.append([
            InlineKeyboardButton(
                f"₹{amount}",
                callback_data=f"topup:{amount}"
            )
        ])

    buttons.append([
        InlineKeyboardButton("⬅️ Home", callback_data="home")
    ])

    await query.edit_message_text(
        "➕ ADD MONEY TO WALLET\n\nChoose recharge amount:",
        reply_markup=InlineKeyboardMarkup(buttons)
    )


def make_qr(amount, topup_id):
    payment_url = "upi://pay?" + urlencode({
        "pa": UPI_ID,
        "pn": PAYEE_NAME,
        "am": str(amount),
        "cu": "INR",
        "tn": f"SAFQAT TOPUP {topup_id}"
    })

    qr = qrcode.make(payment_url)
    image = BytesIO()
    image.name = "payment.png"
    qr.save(image, format="PNG")
    image.seek(0)

    return image


async def create_topup(query, user):
    amount = int(query.data.split(":")[1])

    if amount not in RECHARGE_AMOUNTS:
        await query.answer("Invalid amount.", show_alert=True)
        return

    with db() as con:
        cur = con.execute(
            "INSERT INTO topups(user_id, amount, status) VALUES(?, ?, ?)",
            (user.id, amount, "pending_payment")
        )
        topup_id = cur.lastrowid

    qr = make_qr(amount, topup_id)

    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton(
            "✅ I HAVE PAID",
            callback_data=f"paid:{topup_id}"
        )]
    ])

    await query.message.reply_photo(
        photo=qr,
        caption=(
            f"💳 WALLET RECHARGE\n\n"
            f"Recharge ID: #{topup_id}\n"
            f"Amount: ₹{amount}\n"
            f"UPI ID: {UPI_ID}\n\n"
            "Pay the exact amount using this QR.\n"
            "After payment, press I HAVE PAID."
        ),
        reply_markup=keyboard
    )

    await query.edit_message_text(
        f"✅ Recharge request #{topup_id} created.\n"
        "Complete payment using the QR above."
    )


async def mark_paid(query, user_id):
    topup_id = int(query.data.split(":")[1])

    with db() as con:
        cur = con.execute(
            """
            UPDATE topups
            SET status='awaiting_screenshot'
            WHERE id=? AND user_id=? AND status='pending_payment'
            """,
            (topup_id, user_id)
        )

        if cur.rowcount != 1:
            await query.answer(
                "This recharge is not available.",
                show_alert=True
            )
            return

    await query.answer("Payment screenshot requested.")

    await query.edit_message_text(
        f"📸 Recharge #{topup_id}\n\n"
        "Now send your payment screenshot here.\n"
        "Your wallet will be credited only after admin verifies payment."
    )


# PAYMENT SCREENSHOT

async def receive_screenshot(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    message = update.effective_message

    with db() as con:
        topup = con.execute(
            """
            SELECT id, amount FROM topups
            WHERE user_id=? AND status='awaiting_screenshot'
            ORDER BY id DESC LIMIT 1
            """,
            (user.id,)
        ).fetchone()

        if not topup:
            await message.reply_text(
                "No recharge is waiting for a screenshot.\n"
                "Please create a recharge first using /start."
            )
            return

        topup_id, amount = topup

        con.execute(
            "UPDATE topups SET status='pending_admin_review' WHERE id=?",
            (topup_id,)
        )

    caption = (
        "🔔 NEW WALLET RECHARGE\n\n"
        f"Recharge ID: #{topup_id}\n"
        f"Customer: {user.first_name}\n"
        f"Username: @{user.username or 'Not set'}\n"
        f"User ID: {user.id}\n"
        f"Amount: ₹{amount}\n\n"
        "⚠️ Check your FamPay transaction history before approval."
    )

    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "✅ APPROVE",
                callback_data=f"approve:{topup_id}"
            ),
            InlineKeyboardButton(
                "❌ REJECT",
                callback_data=f"reject:{topup_id}"
            )
        ]
    ])

    try:
        if message.photo:
            await context.bot.send_photo(
                chat_id=ADMIN_ID,
                photo=message.photo[-1].file_id,
                caption=caption,
                reply_markup=keyboard
            )
        else:
            await context.bot.send_document(
                chat_id=ADMIN_ID,
                document=message.document.file_id,
                caption=caption,
                reply_markup=keyboard
            )

        await message.reply_text(
            f"✅ Screenshot received for recharge #{topup_id}.\n"
            "Please wait for admin verification."
        )

    except Exception:
        logger.exception("Admin notification failed")

        with db() as con:
            con.execute(
                """
                UPDATE topups
                SET status='awaiting_screenshot'
                WHERE id=? AND status='pending_admin_review'
                """,
                (topup_id,)
            )

        await message.reply_text(
            "Could not submit screenshot. Please try again."
        )


# ADMIN APPROVAL

async def admin_decision(query, context):
    if query.from_user.id != ADMIN_ID:
        await query.answer("Not authorized.", show_alert=True)
        return

    action, topup_text = query.data.split(":")
    topup_id = int(topup_text)

    if action not in ("approve", "reject"):
        await query.answer("Invalid action.", show_alert=True)
        return

    amount = None
    user_id = None
    new_balance = None
    already_processed = False

    with db() as con:
        con.execute("BEGIN IMMEDIATE")

        topup = con.execute(
            """
            SELECT user_id, amount, status
            FROM topups WHERE id=?
            """,
            (topup_id,)
        ).fetchone()

        if not topup or topup[2] != "pending_admin_review":
            already_processed = True
        else:
            user_id, amount, status = topup

            if action == "approve":
                con.execute(
                    "INSERT OR IGNORE INTO wallets(user_id, balance) VALUES(?, 0)",
                    (user_id,)
                )

                cur = con.execute(
                    """
                    INSERT OR IGNORE INTO wallet_transactions
                    (user_id, amount, transaction_type, topup_id)
                    VALUES(?, ?, 'recharge', ?)
                    """,
                    (user_id, amount, topup_id)
                )

                if cur.rowcount == 1:
                    con.execute(
                        "UPDATE wallets SET balance=balance+? WHERE user_id=?",
                        (amount, user_id)
                    )

                    con.execute(
                        "UPDATE topups SET status='approved' WHERE id=?",
                        (topup_id,)
                    )

                    new_balance = con.execute(
                        "SELECT balance FROM wallets WHERE user_id=?",
                        (user_id,)
                    ).fetchone()[0]
                else:
                    already_processed = True

            else:
                con.execute(
                    "UPDATE topups SET status='rejected' WHERE id=?",
                    (topup_id,)
                )

    if already_processed:
        await query.answer(
            "Already processed or invalid request.",
            show_alert=True
        )
        return

    await query.answer("Decision saved.")

    if action == "approve":
        try:
            await context.bot.send_message(
                chat_id=user_id,
                text=(
                    f"🎉 Recharge #{topup_id} approved!\n\n"
                    f"Added: ₹{amount}\n"
                    f"Wallet Balance: ₹{new_balance}"
                )
            )
        except Exception:
            logger.exception("Could not notify customer")

        result = f"✅ Recharge #{topup_id} APPROVED.\n₹{amount} added."

    else:
        try:
            await context.bot.send_message(
                chat_id=user_id,
                text=(
                    f"❌ Recharge #{topup_id} was rejected.\n"
                    "Please contact support if you believe this is a mistake."
                )
            )
        except Exception:
            logger.exception("Could not notify customer")

        result = f"❌ Recharge #{topup_id} REJECTED."

    try:
        await query.edit_message_caption(
            caption=(query.message.caption or "") + "\n\n" + result,
            reply_markup=None
        )
    except Exception:
        logger.exception("Could not update admin message")


# PRODUCTS

async def show_catalogue(query):
    keyboard = [
        [InlineKeyboardButton("💻 Software License", callback_data="product:software")],
        [InlineKeyboardButton("🎮 Digital Service", callback_data="product:digital")],
        [InlineKeyboardButton("⬅️ Home", callback_data="home")]
    ]

    await query.edit_message_text(
        "🛒 Choose a product:",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


async def show_product(query, key):
    if key not in PRODUCTS:
        await query.answer("Product not found.", show_alert=True)
        return

    product = PRODUCTS[key]
    keyboard = []

    for plan_id, (name, price) in product["plans"].items():
        keyboard.append([
            InlineKeyboardButton(
                f"{name} — ₹{price}",
                callback_data=f"buy:{key}:{plan_id}"
            )
        ])

    keyboard.append([
        InlineKeyboardButton("⬅️ Back", callback_data="catalogue")
    ])

    await query.edit_message_text(
        f"{product['name']}\n\nChoose your plan:",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


async def buy_with_wallet(query, user):
    _, key, plan_id = query.data.split(":")

    if key not in PRODUCTS or plan_id not in PRODUCTS[key]["plans"]:
        await query.answer("Invalid product.", show_alert=True)
        return

    product = PRODUCTS[key]
    plan, price = product["plans"][plan_id]

    with db() as con:
        con.execute("BEGIN IMMEDIATE")

        con.execute(
            "INSERT OR IGNORE INTO wallets(user_id, balance) VALUES(?, 0)",
            (user.id,)
        )

        balance = con.execute(
            "SELECT balance FROM wallets WHERE user_id=?",
            (user.id,)
        ).fetchone()[0]

        if balance < price:
            await query.answer(
                "Insufficient wallet balance.",
                show_alert=True
            )
            return

        con.execute(
            "UPDATE wallets SET balance=balance-? WHERE user_id=?",
            (price, user.id)
        )

        cur = con.execute(
            """
            INSERT INTO orders
            (user_id, username, product, plan, amount, status)
            VALUES(?, ?, ?, ?, ?, 'paid')
            """,
            (user.id, user.username or "", product["name"], plan, price)
        )

        order_id = cur.lastrowid

        con.execute(
            """
            INSERT INTO wallet_transactions
            (user_id, amount, transaction_type)
            VALUES(?, ?, 'purchase')
            """,
            (user.id, -price)
        )

        new_balance = balance - price

    await query.answer("Purchase successful!")

    await query.edit_message_text(
        f"🎉 ORDER SUCCESSFUL!\n\n"
        f"Order: #{order_id}\n"
        f"Product: {product['name']}\n"
        f"Plan: {plan}\n"
        f"Paid: ₹{price}\n"
        f"Remaining Balance: ₹{new_balance}\n\n"
        "Thank you for shopping!"
    )


# ORDER HISTORY

async def show_orders(query, user_id):
    with db() as con:
        rows = con.execute(
            """
            SELECT id, product, plan, amount, status, created_at
            FROM orders WHERE user_id=?
            ORDER BY id DESC LIMIT 10
            """,
            (user_id,)
        ).fetchall()

    if not rows:
        text = "You have no orders yet."
    else:
        text = "📦 YOUR ORDERS\n\n"

        for row in rows:
            text += (
                f"Order #{row[0]}\n"
                f"{row[1]} — {row[2]}\n"
                f"₹{row[3]} | {row[4]}\n"
                f"{row[5]}\n\n"
            )

    await query.edit_message_text(
        text,
        reply_markup=home_keyboard()
    )


async def myorders_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id

    with db() as con:
        rows = con.execute(
            """
            SELECT id, product, plan, amount, status
            FROM orders WHERE user_id=?
            ORDER BY id DESC LIMIT 10
            """,
            (user_id,)
        ).fetchall()

    if not rows:
        await update.message.reply_text("You have no orders yet.")
        return

    text = "📦 YOUR ORDERS\n\n"

    for row in rows:
        text += (
            f"#{row[0]} | {row[1]} | {row[2]} | "
            f"₹{row[3]} | {row[4]}\n"
        )

    await update.message.reply_text(text)


# ADMIN STATS

async def stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        return

    with db() as con:
        total = con.execute(
            "SELECT COUNT(*) FROM orders"
        ).fetchone()[0]

        approved = con.execute(
            "SELECT COUNT(*) FROM topups WHERE status='approved'"
        ).fetchone()[0]

        pending = con.execute(
            "SELECT COUNT(*) FROM topups WHERE status='pending_admin_review'"
        ).fetchone()[0]

    await update.message.reply_text(
        f"📊 STORE STATS\n\n"
        f"Orders: {total}\n"
        f"Approved Recharges: {approved}\n"
        f"Pending Recharges: {pending}"
    )


# CALLBACK BUTTONS

async def buttons(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    data = query.data
    user = query.from_user

    if data.startswith(("approve:", "reject:")):
        await admin_decision(query, context)
        return

    if data.startswith("paid:"):
        await mark_paid(query, user.id)
        return

    await query.answer()

    if data == "home":
        await query.edit_message_text(
            "👑 SAFQAT GAMING STORE",
            reply_markup=main_menu()
        )

    elif data == "wallet":
        await show_wallet(query, user.id)

    elif data == "addmoney":
        await add_money_menu(query)

    elif data.startswith("topup:"):
        await create_topup(query, user)

    elif data == "catalogue":
        await show_catalogue(query)

    elif data.startswith("product:"):
        await show_product(query, data.split(":")[1])

    elif data.startswith("buy:"):
        await buy_with_wallet(query, user)

    elif data == "myorders":
        await show_orders(query, user.id)

    elif data == "support":
        await query.edit_message_text(
            f"📞 Support: {SUPPORT_PHONE or 'Contact store support'}",
            reply_markup=home_keyboard()
        )


# MAIN WEBHOOK SERVER

def main():
    if not BOT_TOKEN or not UPI_ID or ADMIN_ID == 0:
        raise RuntimeError(
            "Set BOT_TOKEN, ADMIN_ID and UPI_ID in hosting environment."
        )

    if not RENDER_URL:
        raise RuntimeError(
            "RENDER_EXTERNAL_URL is missing. Deploy this on Render Web Service."
        )

    init_db()

    app = ApplicationBuilder().token(BOT_TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("balance", balance_command))
    app.add_handler(CommandHandler("myorders", myorders_command))
    app.add_handler(CommandHandler("stats", stats))
    app.add_handler(CallbackQueryHandler(buttons))

    app.add_handler(
        MessageHandler(
            filters.PHOTO | filters.Document.IMAGE,
            receive_screenshot
        )
    )

    logger.info("SAFQAT GAMING STORE webhook starting.")

    app.run_webhook(
        listen="0.0.0.0",
        port=int(os.getenv("PORT", "10000")),
        url_path="telegram",
        webhook_url=f"{RENDER_URL}/telegram",
        secret_token=WEBHOOK_SECRET,
        drop_pending_updates=True
    )


if __name__ == "__main__":
    main()

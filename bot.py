import os
import re
import html
import sqlite3
import logging
import secrets
from io import BytesIO
from urllib.parse import urlencode
from contextlib import contextmanager

import qrcode
from dotenv import load_dotenv

from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    ReplyKeyboardMarkup,
)
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

load_dotenv()

# ---------------- CONFIG ----------------

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_ID = int(os.getenv("ADMIN_ID", "8536727781"))

UPI_ID = os.getenv("UPI_ID", "").strip()
PAYEE_NAME = os.getenv("PAYEE_NAME", "SAFQAT GAMING STORE").strip()
SUPPORT_PHONE = os.getenv("SUPPORT_PHONE", "").strip()

DB_PATH = os.getenv("DB_PATH", "store.db")
PORT = int(os.getenv("PORT", "10000"))

WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "").strip()
if not WEBHOOK_SECRET:
    WEBHOOK_SECRET = secrets.token_hex(24)

WEBHOOK_PATH = "telegram"

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

# ---------------- PRODUCTS ----------------

PRODUCTS = {
    "alpha": {
        "name": "ALPHA AIM — CARROM POOL",
        "plans": {
            "1 Day": 29,
            "3 Days": 69,
            "7 Days": 149,
            "15 Days": 200,
            "30 Days": 300,
            "90 Days": 799,
        },
    },
    "aim": {
        "name": "AIM AI ENGINE — CARROM",
        "plans": {
            "1 Day": 99,
            "7 Days": 250,
            "15 Days": 400,
            "30 Days": 700,
        },
    },
    "kos": {
        "name": "KOS ENGINE — CARROM POOL",
        "plans": {
            "1 Day": 99,
            "7 Days": 250,
            "15 Days": 400,
            "30 Days": 700,
        },
    },
    "kuro": {
        "name": "KURO — CARROM POOL",
        "plans": {
            "1 Day": 70,
            "3 Days": 100,
            "7 Days": 180,
            "15 Days": 280,
            "30 Days": 400,
        },
    },
    "shinigami": {
        "name": "SHINIGAMI",
        "plans": {
            "1 Day": 50,
            "3 Days": 99,
            "7 Days": 170,
            "15 Days": 270,
            "30 Days": 499,
        },
    },
}

# ---------------- DATABASE ----------------

@contextmanager
def db():
    connection = sqlite3.connect(DB_PATH, timeout=30)
    connection.row_factory = sqlite3.Row
    try:
        connection.execute("PRAGMA journal_mode=WAL")
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def init_db():
    with db() as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                first_name TEXT,
                username TEXT,
                balance INTEGER DEFAULT 0,
                joined_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        con.execute("""
            CREATE TABLE IF NOT EXISTS topups (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                amount INTEGER NOT NULL,
                status TEXT DEFAULT 'awaiting_screenshot',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        con.execute("""
            CREATE TABLE IF NOT EXISTS transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                amount INTEGER NOT NULL,
                transaction_type TEXT NOT NULL,
                description TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        con.execute("""
            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                product TEXT NOT NULL,
                plan TEXT NOT NULL,
                amount INTEGER NOT NULL,
                status TEXT DEFAULT 'Pending',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)


def register_user(user):
    with db() as con:
        con.execute("""
            INSERT INTO users (user_id, first_name, username)
            VALUES (?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                first_name = excluded.first_name,
                username = excluded.username
        """, (
            user.id,
            user.first_name or "",
            user.username or "",
        ))


def get_balance(user_id):
    with db() as con:
        row = con.execute(
            "SELECT balance FROM users WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        return row["balance"] if row else 0


def credit_wallet(user_id, amount, description):
    with db() as con:
        con.execute("""
            INSERT OR IGNORE INTO users (user_id, balance)
            VALUES (?, 0)
        """, (user_id,))

        con.execute("""
            UPDATE users SET balance = balance + ?
            WHERE user_id = ?
        """, (amount, user_id))

        con.execute("""
            INSERT INTO transactions
            (user_id, amount, transaction_type, description)
            VALUES (?, ?, 'CREDIT', ?)
        """, (user_id, amount, description))


def debit_wallet(user_id, amount, description):
    with db() as con:
        result = con.execute("""
            UPDATE users
            SET balance = balance - ?
            WHERE user_id = ? AND balance >= ?
        """, (amount, user_id, amount))

        if result.rowcount != 1:
            return False

        con.execute("""
            INSERT INTO transactions
            (user_id, amount, transaction_type, description)
            VALUES (?, ?, 'DEBIT', ?)
        """, (user_id, amount, description))

        return True


# ---------------- KEYBOARDS ----------------

def main_keyboard(user_id):
    rows = [
        ["🖤 My Wallet", "🟡 Add Money"],
        ["🛒 Buy Products", "📦 My Orders"],
        ["🎧 Support", "📜 Transaction History"],
    ]

    if user_id == ADMIN_ID:
        rows.append(["👑 Admin Panel"])

    return ReplyKeyboardMarkup(
        rows,
        resize_keyboard=True,
    )


def back_button():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("⬅️ BACK TO MENU", callback_data="home")]
    ])


def admin_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("➕ Admin Add Money", callback_data="admin_add")],
        [InlineKeyboardButton("💰 Check User Wallet", callback_data="admin_wallet")],
        [InlineKeyboardButton("⬅️ Back", callback_data="home")],
    ])


# ---------------- START / HOME ----------------

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    register_user(user)

    context.user_data.clear()

    message = (
        "🖤 <b>SAFQAT GAMING STORE</b> 🟡\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        f"👤 Welcome, {html.escape(user.first_name or 'Player')}!\n"
        f"🆔 ID: <code>{user.id}</code>\n\n"
        "🎮 <b>Premium Gaming Store</b>\n"
        "💎 Secure Wallet System\n"
        "⚡ Fast Order Processing\n\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "👇 Select an option below"
    )

    await update.message.reply_text(
        message,
        parse_mode="HTML",
        reply_markup=main_keyboard(user.id),
    )


async def show_home(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    context.user_data.clear()

    await update.message.reply_text(
        "🖤 <b>SAFQAT GAMING STORE</b> 🟡\n\n"
        "Welcome back!\n"
        "👇 Choose your option",
        parse_mode="HTML",
        reply_markup=main_keyboard(user.id),
    )


# ---------------- WALLET ----------------

async def show_wallet(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    balance = get_balance(user_id)

    await update.message.reply_text(
        "🖤 <b>MY WALLET</b> 🟡\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        f"🆔 User ID: <code>{user_id}</code>\n"
        f"💰 Available Balance: <b>₹{balance}</b>\n\n"
        "━━━━━━━━━━━━━━━━━━",
        parse_mode="HTML",
        reply_markup=back_button(),
    )


# ---------------- ADD MONEY ----------------

async def add_money_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not UPI_ID:
        await update.message.reply_text(
            "⚠️ Payment system abhi configure nahi hai. Admin se contact karein."
        )
        return

    context.user_data["state"] = "waiting_amount"

    await update.message.reply_text(
        "🟡 <b>ADD MONEY</b>\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        "💰 Kitna amount add karna hai?\n"
        "Example: <code>100</code>\n\n"
        "Minimum amount: ₹10\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "Amount number mein bhejein.",
        parse_mode="HTML",
        reply_markup=back_button(),
    )


async def create_topup(update: Update, context: ContextTypes.DEFAULT_TYPE, amount: int):
    user = update.effective_user

    if amount < 10 or amount > 100000:
        await update.message.reply_text(
            "⚠️ Amount ₹10 se ₹1,00,000 ke beech hona chahiye."
        )
        return

    with db() as con:
        cursor = con.execute("""
            INSERT INTO topups (user_id, amount, status)
            VALUES (?, ?, 'awaiting_screenshot')
        """, (user.id, amount))
        topup_id = cursor.lastrowid

    upi_url = "upi://pay?" + urlencode({
        "pa": UPI_ID,
        "pn": PAYEE_NAME,
        "am": str(amount),
        "cu": "INR",
        "tn": f"Wallet Topup {topup_id}",
    })

    qr = qrcode.make(upi_url)
    image = BytesIO()
    image.name = "payment_qr.png"
    qr.save(image, format="PNG")
    image.seek(0)

    context.user_data["state"] = "waiting_screenshot"
    context.user_data["topup_id"] = topup_id

    caption = (
        "🟡 <b>PAYMENT QR CODE</b>\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        f"💰 Amount: <b>₹{amount}</b>\n"
        f"🆔 Payment ID: <code>{topup_id}</code>\n"
        f"🏦 UPI ID: <code>{html.escape(UPI_ID)}</code>\n\n"
        "1️⃣ QR scan karke payment karein.\n"
        "2️⃣ Payment complete hone ke baad screenshot bhejein.\n"
        "3️⃣ Admin verification ke baad wallet credit hoga.\n\n"
        "⚠️ Screenshot bhejne se balance automatic add nahi hoga."
    )

    await update.message.reply_photo(
        photo=image,
        caption=caption,
        parse_mode="HTML",
        reply_markup=back_button(),
    )


async def receive_screenshot(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    topup_id = context.user_data.get("topup_id")

    if not topup_id:
        await update.message.reply_text(
            "Pehle Add Money mein amount enter karein."
        )
        return

    with db() as con:
        topup = con.execute("""
            SELECT * FROM topups
            WHERE id = ? AND user_id = ? AND status = 'awaiting_screenshot'
        """, (topup_id, user.id)).fetchone()

        if not topup:
            await update.message.reply_text(
                "⚠️ Payment request nahi mili. Dobara Add Money karein."
            )
            context.user_data.clear()
            return

        con.execute("""
            UPDATE topups
            SET status = 'pending_admin_review'
            WHERE id = ?
        """, (topup_id,))

    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "✅ APPROVE",
                callback_data=f"topup:approve:{topup_id}",
            ),
            InlineKeyboardButton(
                "❌ REJECT",
                callback_data=f"topup:reject:{topup_id}",
            ),
        ]
    ])

    caption = (
        "🟡 <b>NEW PAYMENT REQUEST</b>\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        f"👤 Name: {html.escape(user.first_name or '')}\n"
        f"🆔 User ID: <code>{user.id}</code>\n"
        f"💰 Amount: <b>₹{topup['amount']}</b>\n"
        f"🧾 Topup ID: <code>{topup_id}</code>\n\n"
        "⚠️ UPI transaction verify karke hi approve karein."
    )

    try:
        if update.message.photo:
            await context.bot.send_photo(
                chat_id=ADMIN_ID,
                photo=update.message.photo[-1].file_id,
                caption=caption,
                parse_mode="HTML",
                reply_markup=keyboard,
            )
        elif update.message.document:
            await context.bot.send_document(
                chat_id=ADMIN_ID,
                document=update.message.document.file_id,
                caption=caption,
                parse_mode="HTML",
                reply_markup=keyboard,
            )
    except Exception:
        logger.exception("Admin ko payment screenshot bhejne mein error")
        with db() as con:
            con.execute("""
                UPDATE topups
                SET status = 'awaiting_screenshot'
                WHERE id = ?
            """, (topup_id,))

        await update.message.reply_text(
            "⚠️ Screenshot admin tak nahi pahunch paya. Dobara bhejein."
        )
        return

    context.user_data.clear()

    await update.message.reply_text(
        "✅ Screenshot admin ko bhej diya gaya hai.\n"
        "Payment verify hone ke baad wallet credit hoga.",
        reply_markup=main_keyboard(user.id),
    )


# ---------------- PRODUCTS ----------------

async def show_products(update: Update, context: ContextTypes.DEFAULT_TYPE):
    keyboard = []

    for key, product in PRODUCTS.items():
        keyboard.append([
            InlineKeyboardButton(
                f"🟡 {product['name']}",
                callback_data=f"product:{key}",
            )
        ])

    keyboard.append([
        InlineKeyboardButton("⬅️ BACK", callback_data="home")
    ])

    await update.message.reply_text(
        "🖤 <b>BUY PRODUCTS</b> 🟡\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        "Apna product select karein:",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(keyboard),
    )


async def show_product_plans(query, product_key):
    product = PRODUCTS.get(product_key)

    if not product:
        await query.edit_message_text("Product nahi mila.")
        return

    keyboard = []

    for plan, price in product["plans"].items():
        keyboard.append([
            InlineKeyboardButton(
                f"{plan} — ₹{price}",
                callback_data=f"buy:{product_key}:{plan}",
            )
        ])

    keyboard.append([
        InlineKeyboardButton("⬅️ BACK TO PRODUCTS", callback_data="products")
    ])

    await query.edit_message_text(
        f"🖤 <b>{html.escape(product['name'])}</b> 🟡\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        "Apna plan select karein:\n\n"
        "👇 Available Plans",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(keyboard),
    )


async def buy_product(query, context, product_key, plan):
    user_id = query.from_user.id
    product = PRODUCTS.get(product_key)

    if not product or plan not in product["plans"]:
        await query.answer("Invalid product or plan.", show_alert=True)
        return

    amount = product["plans"][plan]
    description = f"{product['name']} - {plan}"

    success = debit_wallet(user_id, amount, description)

    if not success:
        balance = get_balance(user_id)
        await query.answer(
            f"Insufficient balance!\nWallet: ₹{balance}\nRequired: ₹{amount}",
            show_alert=True,
        )
        return

    with db() as con:
        cursor = con.execute("""
            INSERT INTO orders (user_id, product, plan, amount, status)
            VALUES (?, ?, ?, ?, 'Pending')
        """, (user_id, product["name"], plan, amount))
        order_id = cursor.lastrowid

    await query.answer("Order placed successfully!")

    await query.edit_message_text(
        "🟡 <b>ORDER PLACED</b>\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        f"📦 Order ID: <code>#{order_id}</code>\n"
        f"🎮 Product: {html.escape(product['name'])}\n"
        f"⏳ Plan: {html.escape(plan)}\n"
        f"💰 Paid: ₹{amount}\n"
        "📌 Status: <b>Pending</b>\n\n"
        "Admin aapka order process karega.",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("🏠 HOME", callback_data="home")]
        ]),
    )

    try:
        await context.bot.send_message(
            ADMIN_ID,
            "🟡 <b>NEW ORDER</b>\n"
            "━━━━━━━━━━━━━━━━━━\n\n"
            f"📦 Order ID: <code>#{order_id}</code>\n"
            f"👤 User: <code>{user_id}</code>\n"
            f"🎮 Product: {html.escape(product['name'])}\n"
            f"⏳ Plan: {html.escape(plan)}\n"
            f"💰 Amount: ₹{amount}\n",
            parse_mode="HTML",
        )
    except Exception:
        logger.exception("Admin order notification failed")


# ---------------- ORDERS / HISTORY ----------------

async def show_orders(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id

    with db() as con:
        rows = con.execute("""
            SELECT * FROM orders
            WHERE user_id = ?
            ORDER BY id DESC LIMIT 10
        """, (user_id,)).fetchall()

    if not rows:
        await update.message.reply_text(
            "📦 Abhi aapka koi order nahi hai.",
            reply_markup=back_button(),
        )
        return

    message = "📦 <b>MY ORDERS</b>\n━━━━━━━━━━━━━━━━━━\n\n"

    for row in rows:
        message += (
            f"🆔 Order: <code>#{row['id']}</code>\n"
            f"🎮 {html.escape(row['product'])}\n"
            f"⏳ {html.escape(row['plan'])}\n"
            f"💰 ₹{row['amount']}\n"
            f"📌 Status: {html.escape(row['status'])}\n"
            "──────────────\n"
        )

    await update.message.reply_text(
        message,
        parse_mode="HTML",
        reply_markup=back_button(),
    )


async def show_history(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id

    with db() as con:
        rows = con.execute("""
            SELECT * FROM transactions
            WHERE user_id = ?
            ORDER BY id DESC LIMIT 15
        """, (user_id,)).fetchall()

    if not rows:
        await update.message.reply_text(
            "📜 Abhi koi transaction nahi hai.",
            reply_markup=back_button(),
        )
        return

    message = "📜 <b>TRANSACTION HISTORY</b>\n━━━━━━━━━━━━━━━━━━\n\n"

    for row in rows:
        sign = "+" if row["transaction_type"] == "CREDIT" else "-"

        message += (
            f"🆔 #{row['id']}\n"
            f"💰 {sign}₹{row['amount']}\n"
            f"📌 {html.escape(row['description'] or row['transaction_type'])}\n"
            f"🕒 {html.escape(row['created_at'])}\n"
            "──────────────\n"
        )

    await update.message.reply_text(
        message,
        parse_mode="HTML",
        reply_markup=back_button(),
    )


# ---------------- SUPPORT ----------------

async def show_support(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = (
        "🎧 <b>SUPPORT CENTER</b>\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        "Kisi bhi problem ke liye admin se contact karein.\n"
    )

    if SUPPORT_PHONE:
        message += f"\n📞 Support: {html.escape(SUPPORT_PHONE)}"

    message += "\n\n🆔 Admin ID: <code>8536727781</code>"

    await update.message.reply_text(
        message,
        parse_mode="HTML",
        reply_markup=back_button(),
    )


# ---------------- ADMIN PANEL ----------------

async def show_admin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        await update.message.reply_text("⛔ Access denied.")
        return

    await update.message.reply_text(
        "👑 <b>ADMIN PANEL</b>\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        "🖤 SAFQAT GAMING STORE\n"
        "🟡 Admin controls",
        parse_mode="HTML",
        reply_markup=admin_keyboard(),
    )


async def ask_admin_add(query, context):
    if query.from_user.id != ADMIN_ID:
        return

    context.user_data.clear()
    context.user_data["state"] = "admin_waiting_user"

    await query.edit_message_text(
        "➕ <b>ADMIN ADD MONEY</b>\n\n"
        "Customer ka Telegram User ID bhejein:",
        parse_mode="HTML",
    )


async def ask_admin_wallet(query, context):
    if query.from_user.id != ADMIN_ID:
        return

    context.user_data.clear()
    context.user_data["state"] = "admin_waiting_wallet"

    await query.edit_message_text(
        "💰 Customer ka Telegram User ID bhejein:",
    )


async def admin_topup_decision(query, context, action, topup_id):
    if query.from_user.id != ADMIN_ID:
        await query.answer("Access denied.", show_alert=True)
        return

    with db() as con:
        topup = con.execute("""
            SELECT * FROM topups WHERE id = ?
        """, (topup_id,)).fetchone()

        if not topup or topup["status"] != "pending_admin_review":
            await query.answer("Already processed or not found.", show_alert=True)
            return

        if action == "approve":
            con.execute("""
                UPDATE topups SET status = 'approved'
                WHERE id = ?
            """, (topup_id,))

            con.execute("""
                UPDATE users SET balance = balance + ?
                WHERE user_id = ?
            """, (topup["amount"], topup["user_id"]))

            con.execute("""
                INSERT INTO transactions
                (user_id, amount, transaction_type, description)
                VALUES (?, ?, 'CREDIT', ?)
            """, (
                topup["user_id"],
                topup["amount"],
                f"Wallet topup #{topup_id}",
            ))

        elif action == "reject":
            con.execute("""
                UPDATE topups SET status = 'rejected'
                WHERE id = ?
            """, (topup_id,))

        else:
            await query.answer("Invalid action.")
            return

    if action == "approve":
        await query.answer("Payment approved!")
        result = "✅ APPROVED"
        try:
            await context.bot.send_message(
                topup["user_id"],
                f"✅ Payment approved!\n₹{topup['amount']} wallet mein add ho gaye hain.",
            )
        except Exception:
            logger.exception("User approval notification failed")
    else:
        await query.answer("Payment rejected!")
        result = "❌ REJECTED"
        try:
            await context.bot.send_message(
                topup["user_id"],
                f"❌ Payment request rejected.\nTopup ID: {topup_id}\nAdmin se contact karein.",
            )
        except Exception:
            logger.exception("User rejection notification failed")

    try:
        await query.edit_message_caption(
            caption=f"Topup #{topup_id}\nAmount: ₹{topup['amount']}\nStatus: {result}",
        )
    except Exception:
        try:
            await query.edit_message_text(
                f"Topup #{topup_id}\nAmount: ₹{topup['amount']}\nStatus: {result}"
            )
        except Exception:
            pass


# ---------------- TEXT INPUT HANDLER ----------------

async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    text = (update.message.text or "").strip()
    state = context.user_data.get("state")

    if state == "waiting_amount":
        if not text.isdigit():
            await update.message.reply_text("⚠️ Sirf amount number mein bhejein.")
            return

        await create_topup(update, context, int(text))
        return

    if state == "admin_waiting_user":
        if user.id != ADMIN_ID:
            return

        if not text.isdigit():
            await update.message.reply_text("Valid Telegram User ID bhejein.")
            return

        context.user_data["target_user"] = int(text)
        context.user_data["state"] = "admin_waiting_amount"

        await update.message.reply_text("Ab amount bhejein (₹):")
        return

    if state == "admin_waiting_amount":
        if user.id != ADMIN_ID:
            return

        if not text.isdigit() or int(text) < 1:
            await update.message.reply_text("Valid amount bhejein.")
            return

        target_user = context.user_data.get("target_user")
        amount = int(text)

        credit_wallet(target_user, amount, "Admin wallet credit")
        context.user_data.clear()

        await update.message.reply_text(
            f"✅ ₹{amount} user {target_user} ke wallet mein add ho gaye."
        )

        try:
            await context.bot.send_message(
                target_user,
                f"🟡 Admin ne aapke wallet mein ₹{amount} add kiye hain.\n"
                f"💰 New Balance: ₹{get_balance(target_user)}",
            )
        except Exception:
            await update.message.reply_text(
                "⚠️ User ko notification nahi ja saka. Ho sakta hai user ne bot start na kiya ho."
            )
        return

    if state == "admin_waiting_wallet":
        if user.id != ADMIN_ID:
            return

        if not text.isdigit():
            await update.message.reply_text("Valid Telegram User ID bhejein.")
            return

        target_user = int(text)
        balance = get_balance(target_user)
        context.user_data.clear()

        await update.message.reply_text(
            f"👤 User ID: {target_user}\n"
            f"💰 Wallet Balance: ₹{balance}"
        )
        return

    # Main menu buttons
    if text == "🖤 My Wallet":
        await show_wallet(update, context)
    elif text == "🟡 Add Money":
        await add_money_start(update, context)
    elif text == "🛒 Buy Products":
        await show_products(update, context)
    elif text == "📦 My Orders":
        await show_orders(update, context)
    elif text == "🎧 Support":
        await show_support(update, context)
    elif text == "📜 Transaction History":
        await show_history(update, context)
    elif text == "👑 Admin Panel":
        await show_admin(update, context)
    else:
        await update.message.reply_text(
            "Menu se option select karein.",
            reply_markup=main_keyboard(user.id),
        )


# ---------------- CALLBACK ROUTER ----------------

async def callbacks(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    data = query.data or ""

    if data.startswith("topup:"):
        parts = data.split(":")
        if len(parts) == 3 and parts[1] in ("approve", "reject"):
            try:
                topup_id = int(parts[2])
            except ValueError:
                await query.answer("Invalid request.")
                return

            await admin_topup_decision(
                query, context, parts[1], topup_id
            )
            return

    if data.startswith("buy:"):
        parts = data.split(":", 2)
        if len(parts) == 3:
            await buy_product(query, context, parts[1], parts[2])
            return

    # Baaki callback actions yahan ek baar answer honge
    await query.answer()

    if data == "home":
        context.user_data.clear()
        await query.message.reply_text(
            "🖤 SAFQAT GAMING STORE 🟡\n\nChoose an option:",
            reply_markup=main_keyboard(query.from_user.id),
        )

    elif data == "products":
        keyboard = []
        for key, product in PRODUCTS.items():
            keyboard.append([
                InlineKeyboardButton(
                    product["name"],
                    callback_data=f"product:{key}",
                )
            ])

        keyboard.append([
            InlineKeyboardButton("⬅️ BACK", callback_data="home")
        ])

        await query.edit_message_text(
            "🛒 Select your product:",
            reply_markup=InlineKeyboardMarkup(keyboard),
        )

    elif data.startswith("product:"):
        product_key = data.split(":", 1)[1]
        await show_product_plans(query, product_key)

    elif data == "admin_add":
        await ask_admin_add(query, context)

    elif data == "admin_wallet":
        await ask_admin_wallet(query, context)


# ---------------- SCREENSHOT HANDLER ----------------

async def handle_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if context.user_data.get("state") == "waiting_screenshot":
        await receive_screenshot(update, context)
    else:
        await update.message.reply_text(
            "Screenshot bhejne se pehle Add Money mein payment request banayein."
        )


async def handle_document(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if context.user_data.get("state") == "waiting_screenshot":
        document = update.message.document

        if document and document.mime_type and document.mime_type.startswith("image/"):
            await receive_screenshot(update, context)
        else:
            await update.message.reply_text("Image screenshot file bhejein.")
    else:
        await update.message.reply_text(
            "Pehle Add Money mein payment request banayein."
        )


# ---------------- ERROR HANDLER ----------------

async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE):
    logger.exception("Bot error:", exc_info=context.error)


# ---------------- MAIN ----------------

def main():
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN Render Environment mein set nahi hai.")

    init_db()

    app = ApplicationBuilder().token(BOT_TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("admin", show_admin))

    app.add_handler(CallbackQueryHandler(callbacks))

    app.add_handler(MessageHandler(filters.PHOTO, handle_photo))
    app.add_handler(MessageHandler(filters.Document.ALL, handle_document))

    app.add_handler(MessageHandler(
        filters.TEXT & ~filters.COMMAND,
        handle_text,
    ))

    app.add_error_handler(error_handler)

    render_url = os.getenv("RENDER_EXTERNAL_URL", "").strip()

    if render_url:
        logger.info("Starting webhook mode")
        app.run_webhook(
            listen="0.0.0.0",
            port=PORT,
            url_path=WEBHOOK_PATH,
            webhook_url=f"{render_url.rstrip('/')}/{WEBHOOK_PATH}",
            secret_token=WEBHOOK_SECRET,
            drop_pending_updates=True,
        )
    else:
        logger.info("Starting polling mode")
        app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()

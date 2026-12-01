
import os
import logging
import sqlite3
import secrets
from io import BytesIO
from contextlib import contextmanager
from urllib.parse import urlencode
from html import escape

import qrcode
from dotenv import load_dotenv

from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
)
from telegram.constants import ParseMode
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

load_dotenv()

# ================= CONFIG =================

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_ID = int(os.getenv("ADMIN_ID", "8536727781"))
UPI_ID = os.getenv("UPI_ID", "").strip()
PAYEE_NAME = os.getenv("PAYEE_NAME", "Safqat Gaming Store")
SUPPORT_PHONE = os.getenv("SUPPORT_PHONE", "")
DB_PATH = os.getenv("DB_PATH", "store.db")

RENDER_URL = os.getenv("RENDER_EXTERNAL_URL", "").rstrip("/")
WEBHOOK_PATH = "telegram"

# Telegram webhook secret must contain only A-Z, a-z, 0-9, _ or -
# token_hex creates a safe alphanumeric secret.
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET") or secrets.token_hex(24)

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

# ================= PRODUCTS =================

PRODUCTS = {
    "alpha_aim": {
        "name": "ALPHA AIM — CARROM POOL",
        "plans": {
            "1": {"label": "1 Day", "price": 29},
            "3": {"label": "3 Days", "price": 69},
            "7": {"label": "7 Days", "price": 149},
            "15": {"label": "15 Days", "price": 200},
            "30": {"label": "30 Days", "price": 300},
            "90": {"label": "90 Days", "price": 799},
        },
    },
    "aim_ai_engine": {
        "name": "AIM AI ENGINE — CARROM",
        "plans": {
            "1": {"label": "1 Day", "price": 99},
            "7": {"label": "7 Days", "price": 250},
            "15": {"label": "15 Days", "price": 400},
            "30": {"label": "30 Days", "price": 700},
        },
    },
    "kos_engine": {
        "name": "KOS ENGINE — CARROM POOL",
        "plans": {
            "1": {"label": "1 Day", "price": 99},
            "7": {"label": "7 Days", "price": 250},
            "15": {"label": "15 Days", "price": 400},
            "30": {"label": "30 Days", "price": 700},
        },
    },
    "kuro": {
        "name": "KURO — CARROM POOL",
        "plans": {
            "1": {"label": "1 Day", "price": 70},
            "3": {"label": "3 Days", "price": 100},
            "7": {"label": "7 Days", "price": 180},
            "15": {"label": "15 Days", "price": 280},
            "30": {"label": "30 Days", "price": 400},
        },
    },
    "shinigami": {
        "name": "SHINIGAMI",
        "plans": {
            "1": {"label": "1 Day", "price": 50},
            "3": {"label": "3 Days", "price": 99},
            "7": {"label": "7 Days", "price": 170},
            "15": {"label": "15 Days", "price": 270},
            "30": {"label": "30 Days", "price": 499},
        },
    },
}

# ================= DATABASE =================

@contextmanager
def db():
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db():
    folder = os.path.dirname(DB_PATH)
    if folder:
        os.makedirs(folder, exist_ok=True)

    with db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                first_name TEXT,
                balance INTEGER DEFAULT 0,
                joined_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS topups (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                amount INTEGER NOT NULL,
                status TEXT DEFAULT 'awaiting_screenshot',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                amount INTEGER NOT NULL,
                type TEXT NOT NULL,
                note TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        conn.execute("""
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
    with db() as conn:
        conn.execute("""
            INSERT INTO users (user_id, username, first_name)
            VALUES (?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                username=excluded.username,
                first_name=excluded.first_name
        """, (user.id, user.username or "", user.first_name or ""))


def get_balance(user_id):
    with db() as conn:
        row = conn.execute(
            "SELECT balance FROM users WHERE user_id=?",
            (user_id,),
        ).fetchone()
        return row["balance"] if row else 0


def add_transaction(user_id, amount, kind, note):
    with db() as conn:
        conn.execute(
            """INSERT INTO transactions
               (user_id, amount, type, note)
               VALUES (?, ?, ?, ?)""",
            (user_id, amount, kind, note),
        )


def credit_wallet(user_id, amount, kind, note):
    with db() as conn:
        conn.execute(
            "UPDATE users SET balance=balance+? WHERE user_id=?",
            (amount, user_id),
        )
        conn.execute(
            """INSERT INTO transactions
               (user_id, amount, type, note)
               VALUES (?, ?, ?, ?)""",
            (user_id, amount, kind, note),
        )


# ================= KEYBOARDS =================

def main_keyboard(user_id):
    buttons = [
        [
            InlineKeyboardButton("💰 My Wallet", callback_data="wallet"),
            InlineKeyboardButton("➕ Add Money", callback_data="add_money"),
        ],
        [
            InlineKeyboardButton("🛍 Buy Products", callback_data="products"),
            InlineKeyboardButton("📦 My Orders", callback_data="orders"),
        ],
        [
            InlineKeyboardButton("🧾 Transaction History", callback_data="history"),
            InlineKeyboardButton("☎️ Support", callback_data="support"),
        ],
    ]

    if user_id == ADMIN_ID:
        buttons.append([
            InlineKeyboardButton("👑 Admin Panel", callback_data="admin")
        ])

    return InlineKeyboardMarkup(buttons)


def back_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("⬅️ Main Menu", callback_data="home")]
    ])


def admin_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("➕ Admin Add Money", callback_data="admin_add")],
        [InlineKeyboardButton("📊 View User Wallet", callback_data="admin_wallet")],
        [InlineKeyboardButton("⬅️ Main Menu", callback_data="home")],
    ])


# ================= START / HOME =================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    register_user(user)
    context.user_data.clear()

    text = (
        "🖤 <b>SAFQAT GAMING STORE</b> 🟡\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "✨ <b>PREMIUM DIGITAL STORE</b>\n\n"
        f"👤 Welcome, <b>{escape(user.first_name or 'Customer')}</b>!\n"
        f"🆔 ID: <code>{user.id}</code>\n\n"
        "🛡 Trusted Store • Fast Support\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "👇 <b>Select an option below</b>"
    )

    await update.message.reply_text(
        text,
        parse_mode=ParseMode.HTML,
        reply_markup=main_keyboard(user.id),
    )


async def show_home(query, user_id):
    await query.edit_message_text(
        "🖤 <b>SAFQAT GAMING STORE</b> 🟡\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "✨ <b>PREMIUM DIGITAL STORE</b>\n\n"
        "👇 Select an option below",
        parse_mode=ParseMode.HTML,
        reply_markup=main_keyboard(user_id),
    )


# ================= WALLET =================

async def show_wallet(query, user_id):
    balance = get_balance(user_id)
    await query.edit_message_text(
        "💰 <b>MY WALLET</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"🪙 Available Balance: <b>₹{balance}</b>\n"
        "━━━━━━━━━━━━━━━━━━",
        parse_mode=ParseMode.HTML,
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("➕ Add Money", callback_data="add_money")],
            [InlineKeyboardButton("⬅️ Main Menu", callback_data="home")],
        ]),
    )


# ================= ADD MONEY / UPI =================

async def ask_add_money(query, context):
    if not UPI_ID:
        await query.edit_message_text(
            "⚠️ UPI payment is not configured. Please contact support.",
            reply_markup=back_keyboard(),
        )
        return

    context.user_data["state"] = "waiting_amount"

    await query.edit_message_text(
        "➕ <b>ADD MONEY TO WALLET</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "Enter the amount you want to add.\n\n"
        "Example: <code>100</code>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "Send amount in rupees.",
        parse_mode=ParseMode.HTML,
        reply_markup=back_keyboard(),
    )


def make_upi_qr(amount):
    params = {
        "pa": UPI_ID,
        "pn": PAYEE_NAME,
        "am": str(amount),
        "cu": "INR",
    }
    upi_url = "upi://pay?" + urlencode(params)

    qr = qrcode.QRCode(box_size=8, border=3)
    qr.add_data(upi_url)
    qr.make(fit=True)

    image = qr.make_image(fill_color="black", back_color="white")
    bio = BytesIO()
    bio.name = "payment_qr.png"
    image.save(bio, format="PNG")
    bio.seek(0)
    return bio


async def create_topup(update, context, amount):
    user_id = update.effective_user.id

    with db() as conn:
        cursor = conn.execute(
            "INSERT INTO topups (user_id, amount) VALUES (?, ?)",
            (user_id, amount),
        )
        topup_id = cursor.lastrowid

    context.user_data["state"] = "waiting_screenshot"
    context.user_data["topup_id"] = topup_id

    qr = make_upi_qr(amount)

    await update.message.reply_photo(
        photo=qr,
        caption=(
            "🖤 <b>SAFQAT GAMING STORE</b> 🟡\n"
            "━━━━━━━━━━━━━━━━━━\n"
            f"💰 Amount: <b>₹{amount}</b>\n"
            f"🆔 Payment Request: <code>#{topup_id}</code>\n\n"
            f"🏦 Payee: <b>{escape(PAYEE_NAME)}</b>\n"
            f"📲 UPI ID: <code>{escape(UPI_ID)}</code>\n\n"
            "1️⃣ Scan the QR and complete payment.\n"
            "2️⃣ Send your payment screenshot here.\n"
            "3️⃣ Admin will verify your payment.\n"
            "━━━━━━━━━━━━━━━━━━\n"
            "⚠️ Wallet credit happens only after verification."
        ),
        parse_mode=ParseMode.HTML,
    )


async def receive_screenshot(update, context):
    user_id = update.effective_user.id
    topup_id = context.user_data.get("topup_id")

    if context.user_data.get("state") != "waiting_screenshot" or not topup_id:
        await update.message.reply_text(
            "Please tap Add Money first and create a payment request."
        )
        return

    with db() as conn:
        row = conn.execute(
            """SELECT * FROM topups
               WHERE id=? AND user_id=? AND status='awaiting_screenshot'""",
            (topup_id, user_id),
        ).fetchone()

        if not row:
            await update.message.reply_text("This payment request is no longer active.")
            context.user_data.clear()
            return

        conn.execute(
            "UPDATE topups SET status='pending_admin_review' WHERE id=?",
            (topup_id,),
        )

    caption = (
        "🟡 <b>NEW PAYMENT SCREENSHOT</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"🆔 Request: <code>#{topup_id}</code>\n"
        f"👤 User ID: <code>{user_id}</code>\n"
        f"💰 Amount: <b>₹{row['amount']}</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "Verify the actual UPI transaction before approval."
    )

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

    try:
        if update.message.photo:
            file_id = update.message.photo[-1].file_id
            await context.bot.send_photo(
                chat_id=ADMIN_ID,
                photo=file_id,
                caption=caption,
                parse_mode=ParseMode.HTML,
                reply_markup=keyboard,
            )
        else:
            file_id = update.message.document.file_id
            await context.bot.send_document(
                chat_id=ADMIN_ID,
                document=file_id,
                caption=caption,
                parse_mode=ParseMode.HTML,
                reply_markup=keyboard,
            )
    except Exception:
        logger.exception("Could not send payment screenshot to admin")
        with db() as conn:
            conn.execute(
                "UPDATE topups SET status='awaiting_screenshot' WHERE id=?",
                (topup_id,),
            )
        await update.message.reply_text(
            "⚠️ Screenshot could not be sent to admin. Please try again."
        )
        return

    context.user_data.clear()
    await update.message.reply_text(
        "✅ Screenshot received!\n"
        "Your payment is waiting for admin verification.\n"
        "Wallet will be credited only after approval.",
        reply_markup=main_keyboard(user_id),
    )


async def admin_topup_decision(query, context, action, topup_id):
    if query.from_user.id != ADMIN_ID:
        await query.answer("Not authorized.", show_alert=True)
        return

    with db() as conn:
        row = conn.execute(
            "SELECT * FROM topups WHERE id=?",
            (topup_id,),
        ).fetchone()

        if not row or row["status"] != "pending_admin_review":
            await query.answer("This request is already processed.", show_alert=True)
            return

        if action == "approve":
            conn.execute(
                "UPDATE users SET balance=balance+? WHERE user_id=?",
                (row["amount"], row["user_id"]),
            )
            conn.execute(
                """INSERT INTO transactions
                   (user_id, amount, type, note)
                   VALUES (?, ?, 'topup', ?)""",
                (row["user_id"], row["amount"], f"Top-up #{topup_id} approved"),
            )
            conn.execute(
                "UPDATE topups SET status='approved' WHERE id=?",
                (topup_id,),
            )
        else:
            conn.execute(
                "UPDATE topups SET status='rejected' WHERE id=?",
                (topup_id,),
            )

    if action == "approve":
        status_text = "✅ APPROVED"
        customer_text = (
            f"✅ Your payment of ₹{row['amount']} has been approved.\n"
            "💰 Amount credited to your wallet."
        )
    else:
        status_text = "❌ REJECTED"
        customer_text = (
            f"❌ Your payment request #{topup_id} was rejected.\n"
            "Please contact support if you believe this is a mistake."
        )

    try:
        await context.bot.send_message(
            chat_id=row["user_id"],
            text=customer_text,
        )
    except Exception:
        logger.warning("Could not notify customer %s", row["user_id"])

    try:
        await query.edit_message_caption(
            caption=f"Payment Request #{topup_id}\n{status_text}",
            reply_markup=None,
        )
    except Exception:
        try:
            await query.edit_message_text(
                f"Payment Request #{topup_id}\n{status_text}",
                reply_markup=None,
            )
        except Exception:
            pass

    await query.answer(status_text)


# ================= PRODUCTS / ORDERS =================

async def show_products(query):
    buttons = []
    for key, product in PRODUCTS.items():
        buttons.append([
            InlineKeyboardButton(
                f"🟡 {product['name']}",
                callback_data=f"product:{key}",
            )
        ])

    buttons.append([
        InlineKeyboardButton("⬅️ Main Menu", callback_data="home")
    ])

    await query.edit_message_text(
        "🛍 <b>OUR PREMIUM PRODUCTS</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "Select a product to view its plans:\n",
        parse_mode=ParseMode.HTML,
        reply_markup=InlineKeyboardMarkup(buttons),
    )


async def show_product_plans(query, product_key):
    product = PRODUCTS.get(product_key)
    if not product:
        await query.edit_message_text("Product not found.", reply_markup=back_keyboard())
        return

    buttons = []
    for days, plan in product["plans"].items():
        buttons.append([
            InlineKeyboardButton(
                f"✨ {plan['label']} — ₹{plan['price']}",
                callback_data=f"buy:{product_key}:{days}",
            )
        ])

    buttons.append([
        InlineKeyboardButton("⬅️ All Products", callback_data="products")
    ])

    await query.edit_message_text(
        "🖤 <b>" + escape(product["name"]) + "</b> 🟡\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "Select your plan:\n",
        parse_mode=ParseMode.HTML,
        reply_markup=InlineKeyboardMarkup(buttons),
    )


async def buy_product(query, context, product_key, days):
    user_id = query.from_user.id
    product = PRODUCTS.get(product_key)

    if not product or days not in product["plans"]:
        await query.answer("Invalid product or plan.", show_alert=True)
        return

    plan = product["plans"][days]
    price = plan["price"]

    with db() as conn:
        user = conn.execute(
            "SELECT balance FROM users WHERE user_id=?",
            (user_id,),
        ).fetchone()

        balance = user["balance"] if user else 0

        if balance < price:
            await query.answer(
                f"Insufficient balance. Your balance is ₹{balance}.",
                show_alert=True,
            )
            return

        conn.execute(
            "UPDATE users SET balance=balance-? WHERE user_id=?",
            (price, user_id),
        )
        cursor = conn.execute(
            """INSERT INTO orders (user_id, product, plan, amount)
               VALUES (?, ?, ?, ?)""",
            (user_id, product["name"], plan["label"], price),
        )
        order_id = cursor.lastrowid

        conn.execute(
            """INSERT INTO transactions
               (user_id, amount, type, note)
               VALUES (?, ?, 'purchase', ?)""",
            (user_id, -price, f"Order #{order_id}"),
        )

    await query.edit_message_text(
        "✅ <b>ORDER PLACED SUCCESSFULLY</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"🆔 Order ID: <code>#{order_id}</code>\n"
        f"📦 Product: <b>{escape(product['name'])}</b>\n"
        f"⏳ Plan: <b>{plan['label']}</b>\n"
        f"💰 Paid: <b>₹{price}</b>\n"
        f"💳 Remaining Wallet: <b>₹{balance - price}</b>\n\n"
        "Your order is pending admin fulfillment.",
        parse_mode=ParseMode.HTML,
        reply_markup=back_keyboard(),
    )

    try:
        await context.bot.send_message(
            chat_id=ADMIN_ID,
            text=(
                "🛒 <b>NEW ORDER</b>\n"
                "━━━━━━━━━━━━━━━━━━\n"
                f"🆔 Order: <code>#{order_id}</code>\n"
                f"👤 User ID: <code>{user_id}</code>\n"
                f"📦 Product: {escape(product['name'])}\n"
                f"⏳ Plan: {plan['label']}\n"
                f"💰 Amount: ₹{price}\n"
                "Status: Pending fulfillment"
            ),
            parse_mode=ParseMode.HTML,
        )
    except Exception:
        logger.exception("Could not notify admin about order")


async def show_orders(query, user_id):
    with db() as conn:
        rows = conn.execute(
            """SELECT * FROM orders
               WHERE user_id=? ORDER BY id DESC LIMIT 10""",
            (user_id,),
        ).fetchall()

    if not rows:
        text = "📦 <b>MY ORDERS</b>\n\nYou have no orders yet."
    else:
        text = "📦 <b>MY ORDERS</b>\n━━━━━━━━━━━━━━━━━━\n"
        for row in rows:
            text += (
                f"\n🆔 Order: <code>#{row['id']}</code>\n"
                f"📦 {escape(row['product'])}\n"
                f"⏳ {escape(row['plan'])} | ₹{row['amount']}\n"
                f"📌 Status: <b>{escape(row['status'])}</b>\n"
                "━━━━━━━━━━━━━━━━━━\n"
            )

    await query.edit_message_text(
        text,
        parse_mode=ParseMode.HTML,
        reply_markup=back_keyboard(),
    )


# ================= TRANSACTION HISTORY =================

async def show_history(query, user_id):
    with db() as conn:
        rows = conn.execute(
            """SELECT * FROM transactions
               WHERE user_id=? ORDER BY id DESC LIMIT 10""",
            (user_id,),
        ).fetchall()

    if not rows:
        text = "🧾 <b>TRANSACTION HISTORY</b>\n\nNo transactions yet."
    else:
        text = "🧾 <b>TRANSACTION HISTORY</b>\n━━━━━━━━━━━━━━━━━━\n"
        for row in rows:
            sign = "+" if row["amount"] > 0 else ""
            text += (
                f"\n🆔 #{row['id']} — <b>{escape(row['type'])}</b>\n"
                f"💰 Amount: {sign}₹{row['amount']}\n"
                f"📝 {escape(row['note'] or '')}\n"
                f"🕒 {row['created_at']}\n"
                "━━━━━━━━━━━━━━━━━━\n"
            )

    await query.edit_message_text(
        text,
        parse_mode=ParseMode.HTML,
        reply_markup=back_keyboard(),
    )


# ================= SUPPORT =================

async def show_support(query):
    contact = (
        f"\n\n☎️ Contact: {escape(SUPPORT_PHONE)}"
        if SUPPORT_PHONE else
        "\n\nPlease contact the store administrator."
    )

    await query.edit_message_text(
        "☎️ <b>SAFQAT GAMING STORE SUPPORT</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "For payment, wallet or order-related help, contact support."
        + contact,
        parse_mode=ParseMode.HTML,
        reply_markup=back_keyboard(),
    )


# ================= ADMIN PANEL =================

async def show_admin(query):
    if query.from_user.id != ADMIN_ID:
        await query.answer("Not authorized.", show_alert=True)
        return

    await query.edit_message_text(
        "👑 <b>ADMIN PANEL</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "Welcome, Admin!\n"
        "Select an option below:",
        parse_mode=ParseMode.HTML,
        reply_markup=admin_keyboard(),
    )


async def ask_admin_add(query, context):
    if query.from_user.id != ADMIN_ID:
        await query.answer("Not authorized.", show_alert=True)
        return

    context.user_data["state"] = "admin_waiting_user_id"
    await query.edit_message_text(
        "➕ <b>ADMIN ADD MONEY</b>\n\n"
        "Send the customer's Telegram User ID:",
        parse_mode=ParseMode.HTML,
        reply_markup=back_keyboard(),
    )


async def ask_admin_wallet(query, context):
    if query.from_user.id != ADMIN_ID:
        await query.answer("Not authorized.", show_alert=True)
        return

    context.user_data["state"] = "admin_check_wallet"
    await query.edit_message_text(
        "Send the customer's Telegram User ID to check wallet balance:",
        reply_markup=back_keyboard(),
    )


# ================= TEXT INPUT HANDLER =================

async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    message = update.message.text.strip()
    state = context.user_data.get("state")

    if state == "waiting_amount":
        try:
            amount = int(message)
            if amount < 1 or amount > 100000:
                raise ValueError
        except ValueError:
            await update.message.reply_text(
                "Enter a valid amount between ₹1 and ₹100000."
            )
            return

        await create_topup(update, context, amount)
        return

    if state == "admin_waiting_user_id":
        if user_id != ADMIN_ID:
            context.user_data.clear()
            return
        try:
            target_id = int(message)
        except ValueError:
            await update.message.reply_text("Please send a valid numeric Telegram User ID.")
            return

        with db() as conn:
            user = conn.execute(
                "SELECT user_id FROM users WHERE user_id=?",
                (target_id,),
            ).fetchone()

        if not user:
            await update.message.reply_text(
                "User not found. The customer must start the bot first."
            )
            return

        context.user_data["admin_target_id"] = target_id
        context.user_data["state"] = "admin_waiting_amount"
        await update.message.reply_text("Now send the amount to credit in rupees:")
        return

    if state == "admin_waiting_amount":
        if user_id != ADMIN_ID:
            context.user_data.clear()
            return
        try:
            amount = int(message)
            if amount < 1 or amount > 1000000:
                raise ValueError
        except ValueError:
            await update.message.reply_text("Enter a valid amount.")
            return

        target_id = context.user_data.get("admin_target_id")
        credit_wallet(target_id, amount, "admin_credit", "Admin wallet credit")
        context.user_data.clear()

        await update.message.reply_text(
            f"✅ ₹{amount} credited to user {target_id}."
        )
        try:
            await context.bot.send_message(
                chat_id=target_id,
                text=f"🎉 Admin has added ₹{amount} to your wallet.\n💰 New balance: ₹{get_balance(target_id)}",
            )
        except Exception:
            logger.warning("Could not notify credited user")

        return

    if state == "admin_check_wallet":
        if user_id != ADMIN_ID:
            context.user_data.clear()
            return
        try:
            target_id = int(message)
        except ValueError:
            await update.message.reply_text("Send a valid numeric Telegram User ID.")
            return

        balance = get_balance(target_id)
        context.user_data.clear()
        await update.message.reply_text(
            f"👤 User ID: {target_id}\n💰 Wallet Balance: ₹{balance}"
        )
        return

    await update.message.reply_text(
        "Please choose an option from the menu.",
        reply_markup=main_keyboard(user_id),
    )


# ================= CALLBACK ROUTER =================

async def callbacks(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    data = query.data or ""
    user_id = query.from_user.id

    if data.startswith("topup:"):
        parts = data.split(":")
        if len(parts) == 3:
            await admin_topup_decision(
                query,
                context,
                parts[1],
                int(parts[2]),
            )
        else:
            await query.answer()
        return

    await query.answer()

    if data == "home":
        context.user_data.clear()
        await show_home(query, user_id)

    elif data == "wallet":
        await show_wallet(query, user_id)

    elif data == "add_money":
        await ask_add_money(query, context)

    elif data == "products":
        await show_products(query)

    elif data.startswith("product:"):
        product_key = data.split(":", 1)[1]
        await show_product_plans(query, product_key)

    elif data.startswith("buy:"):
        parts = data.split(":")
        if len(parts) == 3:
            await buy_product(query, context, parts[1], parts[2])

    elif data == "orders":
        await show_orders(query, user_id)

    elif data == "history":
        await show_history(query, user_id)

    elif data == "support":
        await show_support(query)

    elif data == "admin":
        await show_admin(query)

    elif data == "admin_add":
        await ask_admin_add(query, context)

    elif data == "admin_wallet":
        await ask_admin_wallet(query, context)

    else:
        await query.edit_message_text(
            "Unknown option.",
            reply_markup=back_keyboard(),
        )


# ================= ERROR HANDLER =================

async def error_handler(update, context):
    logger.exception("Bot error:", exc_info=context.error)


# ================= MAIN =================

def main():
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN is missing. Add it in Render Environment.")

    init_db()

    app = (
        ApplicationBuilder()
        .token(BOT_TOKEN)
        .build()
    )

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("admin", show_admin_command))
    app.add_handler(CallbackQueryHandler(callbacks))

    app.add_handler(
        MessageHandler(
            filters.PHOTO | filters.Document.IMAGE,
            receive_screenshot,
        )
    )

    app.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            handle_text,
        )
    )

    app.add_error_handler(error_handler)

    logger.info("SAFQAT GAMING STORE bot is starting...")

    if RENDER_URL:
        logger.info("Starting webhook mode")
        app.run_webhook(
            listen="0.0.0.0",
            port=int(os.getenv("PORT", "10000")),
            url_path=WEBHOOK_PATH,
            webhook_url=f"{RENDER_URL}/{WEBHOOK_PATH}",
            secret_token=WEBHOOK_SECRET,
            allowed_updates=Update.ALL_TYPES,
        )
    else:
        logger.info("Starting polling mode")
        app.run_polling(allowed_updates=Update.ALL_TYPES)


async def show_admin_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        await update.message.reply_text("Not authorized.")
        return

    await update.message.reply_text(
        "👑 ADMIN PANEL",
        reply_markup=admin_keyboard(),
    )


if __name__ == "__main__":
    main()

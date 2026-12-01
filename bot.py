
import os
import logging
import sqlite3
import secrets
from io import BytesIO
from urllib.parse import urlencode
from contextlib import contextmanager
from datetime import datetime

import qrcode
from dotenv import load_dotenv

from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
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

# ================= CONFIG =================

BOT_TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID", "8536727781"))
UPI_ID = os.getenv("UPI_ID", "")
PAYEE_NAME = os.getenv("PAYEE_NAME", "Safqat Gaming Store")
SUPPORT_PHONE = os.getenv("SUPPORT_PHONE", "")
DB_PATH = os.getenv("DB_PATH", "store.db")
RENDER_URL = os.getenv("RENDER_EXTERNAL_URL", "").rstrip("/")
WEBHOOK_PATH = "telegram"
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET") or secrets.token_urlsafe(24)

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

# ================= PRODUCTS =================

PRODUCTS = {
    "software": {
        "name": "Software Plan",
        "plans": {
            "1": {"label": "1 Day", "price": 29},
            "7": {"label": "7 Days", "price": 149},
            "30": {"label": "30 Days", "price": 300},
        },
    },
    "service": {
        "name": "Digital Service",
        "plans": {
            "1": {"label": "1 Day", "price": 30},
            "7": {"label": "7 Days", "price": 100},
            "30": {"label": "30 Days", "price": 250},
        },
    },
}

GOLD = "✦"
MAIN_MENU = (
    "✦ <b>SAFQAT GAMING STORE</b> ✦\n"
    "━━━━━━━━━━━━━━━━━━\n"
    "Welcome! Premium Digital Store\n"
    "━━━━━━━━━━━━━━━━━━\n"
    "Choose an option below 👇"
)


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
            CREATE TABLE IF NOT EXISTS wallets (
                user_id INTEGER PRIMARY KEY,
                balance REAL NOT NULL DEFAULT 0
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS topups (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                amount REAL NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS wallet_transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                amount REAL NOT NULL,
                transaction_type TEXT NOT NULL,
                reference TEXT,
                created_at TEXT NOT NULL
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                username TEXT,
                product TEXT NOT NULL,
                plan TEXT NOT NULL,
                amount REAL NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_transactions_user
            ON wallet_transactions(user_id, id)
        """)


def now():
    return datetime.now().strftime("%d-%m-%Y %I:%M %p")


def ensure_wallet(conn, user_id):
    conn.execute(
        "INSERT OR IGNORE INTO wallets(user_id, balance) VALUES (?, 0)",
        (user_id,),
    )


def get_balance(user_id):
    with db() as conn:
        ensure_wallet(conn, user_id)
        row = conn.execute(
            "SELECT balance FROM wallets WHERE user_id=?",
            (user_id,),
        ).fetchone()
        return float(row["balance"])


def credit_wallet(conn, user_id, amount, tx_type, reference=None):
    ensure_wallet(conn, user_id)
    conn.execute(
        "UPDATE wallets SET balance = balance + ? WHERE user_id=?",
        (amount, user_id),
    )
    conn.execute("""
        INSERT INTO wallet_transactions
        (user_id, amount, transaction_type, reference, created_at)
        VALUES (?, ?, ?, ?, ?)
    """, (user_id, amount, tx_type, reference, now()))


# ================= KEYBOARDS =================

def main_keyboard(user_id):
    rows = [
        [
            InlineKeyboardButton("💰 My Wallet", callback_data="wallet"),
            InlineKeyboardButton("➕ Add Money", callback_data="addmoney"),
        ],
        [
            InlineKeyboardButton("🛍 Buy Products", callback_data="products"),
            InlineKeyboardButton("📦 My Orders", callback_data="orders"),
        ],
        [
            InlineKeyboardButton("📜 Transaction History", callback_data="history"),
            InlineKeyboardButton("☎️ Support", callback_data="support"),
        ],
    ]

    if user_id == ADMIN_ID:
        rows.append([
            InlineKeyboardButton("⚙️ Admin Panel", callback_data="admin")
        ])

    return InlineKeyboardMarkup(rows)


def back_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("⬅️ Main Menu", callback_data="home")]
    ])


# ================= START =================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    with db() as conn:
        ensure_wallet(conn, user.id)

    context.user_data.clear()

    await update.message.reply_text(
        MAIN_MENU,
        reply_markup=main_keyboard(user.id),
        parse_mode="HTML",
    )


async def show_home(query, user_id):
    await query.edit_message_text(
        MAIN_MENU,
        reply_markup=main_keyboard(user_id),
        parse_mode="HTML",
    )


# ================= WALLET =================

async def show_wallet(query, user_id):
    balance = get_balance(user_id)
    await query.edit_message_text(
        "✦ <b>MY WALLET</b> ✦\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"💰 Available Balance: <b>₹{balance:.2f}</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "Your wallet is ready.",
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("➕ Add Money", callback_data="addmoney")],
            [InlineKeyboardButton("⬅️ Main Menu", callback_data="home")],
        ]),
        parse_mode="HTML",
    )


# ================= ADD MONEY =================

async def start_add_money(query, context):
    if not UPI_ID:
        await query.edit_message_text(
            "⚠️ UPI payment is not configured. Please contact support.",
            reply_markup=back_keyboard(),
        )
        return

    context.user_data["state"] = "enter_topup_amount"

    await query.edit_message_text(
        "✦ <b>ADD MONEY</b> ✦\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "Enter the amount you want to add.\n\n"
        "Example: <code>250</code>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "Send amount in rupees.",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("❌ Cancel", callback_data="home")]
        ]),
    )


async def create_payment(update, context, amount):
    user = update.effective_user

    with db() as conn:
        ensure_wallet(conn, user.id)
        cur = conn.execute("""
            INSERT INTO topups(user_id, amount, status, created_at)
            VALUES (?, ?, 'awaiting_screenshot', ?)
        """, (user.id, amount, now()))
        topup_id = cur.lastrowid

    note = f"SGS{topup_id}"
    upi_url = "upi://pay?" + urlencode({
        "pa": UPI_ID,
        "pn": PAYEE_NAME,
        "am": f"{amount:.2f}",
        "cu": "INR",
        "tn": note,
    })

    qr = qrcode.make(upi_url)
    bio = BytesIO()
    bio.name = "payment_qr.png"
    qr.save(bio, format="PNG")
    bio.seek(0)

    context.user_data.clear()
    context.user_data["pending_topup"] = topup_id

    await update.message.reply_photo(
        photo=bio,
        caption=(
            "✦ <b>PAYMENT DETAILS</b> ✦\n"
            "━━━━━━━━━━━━━━━━━━\n"
            f"💰 Amount: <b>₹{amount:.2f}</b>\n"
            f"🆔 Payment ID: <code>{note}</code>\n"
            f"🏦 UPI ID: <code>{UPI_ID}</code>\n"
            "━━━━━━━━━━━━━━━━━━\n"
            "1. Scan the QR and complete payment.\n"
            "2. Send your payment screenshot here.\n\n"
            "⚠️ Wallet credit will happen only after admin verifies the payment."
        ),
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("❌ Cancel Payment", callback_data="cancel_topup")]
        ]),
    )


async def receive_payment_screenshot(update, context):
    topup_id = context.user_data.get("pending_topup")
    if not topup_id:
        return

    user = update.effective_user

    with db() as conn:
        topup = conn.execute(
            "SELECT * FROM topups WHERE id=? AND user_id=?",
            (topup_id, user.id),
        ).fetchone()

        if not topup or topup["status"] != "awaiting_screenshot":
            context.user_data.pop("pending_topup", None)
            await update.message.reply_text(
                "This payment request is no longer active.",
                reply_markup=main_keyboard(user.id),
            )
            return

        conn.execute(
            "UPDATE topups SET status='pending_admin_review' WHERE id=?",
            (topup_id,),
        )

    context.user_data.pop("pending_topup", None)

    username = f"@{user.username}" if user.username else "No username"
    caption = (
        "✦ <b>NEW PAYMENT REQUEST</b> ✦\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"👤 Name: {user.full_name}\n"
        f"🔖 Username: {username}\n"
        f"🆔 User ID: <code>{user.id}</code>\n"
        f"💰 Amount: <b>₹{topup['amount']:.2f}</b>\n"
        f"🧾 Top-up ID: <code>#{topup_id}</code>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "Verify the actual UPI transaction before approving."
    )

    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("✅ APPROVE", callback_data=f"approve:{topup_id}"),
            InlineKeyboardButton("❌ REJECT", callback_data=f"reject:{topup_id}"),
        ]
    ])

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
        logger.exception("Could not forward payment screenshot to admin")
        await update.message.reply_text(
            "Could not send your screenshot to admin. Please contact support."
        )
        return

    await update.message.reply_text(
        "✅ Screenshot received!\n"
        "Your payment is waiting for admin verification.\n"
        "Wallet will be credited after approval.",
        reply_markup=main_keyboard(user.id),
    )


# ================= PRODUCTS =================

async def show_products(query):
    rows = []
    for key, product in PRODUCTS.items():
        rows.append([
            InlineKeyboardButton(
                f"🛍 {product['name']}",
                callback_data=f"product:{key}",
            )
        ])
    rows.append([InlineKeyboardButton("⬅️ Main Menu", callback_data="home")])

    await query.edit_message_text(
        "✦ <b>BUY PRODUCTS</b> ✦\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "Choose your product:",
        reply_markup=InlineKeyboardMarkup(rows),
        parse_mode="HTML",
    )


async def show_product_plans(query, product_key):
    product = PRODUCTS.get(product_key)
    if not product:
        await query.answer("Product not found.", show_alert=True)
        return

    rows = []
    for days, plan in product["plans"].items():
        rows.append([
            InlineKeyboardButton(
                f"{plan['label']} — ₹{plan['price']}",
                callback_data=f"buy:{product_key}:{days}",
            )
        ])

    rows.append([InlineKeyboardButton("⬅️ Products", callback_data="products")])

    await query.edit_message_text(
        f"✦ <b>{product['name']}</b> ✦\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "Select your plan:",
        reply_markup=InlineKeyboardMarkup(rows),
        parse_mode="HTML",
    )


async def buy_product(query, context, product_key, days):
    user = query.from_user
    product = PRODUCTS.get(product_key)

    if not product or days not in product["plans"]:
        await query.answer("Invalid product.", show_alert=True)
        return

    plan = product["plans"][days]
    amount = float(plan["price"])
    order_name = product["name"]
    plan_name = plan["label"]

    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        ensure_wallet(conn, user.id)

        wallet = conn.execute(
            "SELECT balance FROM wallets WHERE user_id=?",
            (user.id,),
        ).fetchone()

        if float(wallet["balance"]) < amount:
            balance = float(wallet["balance"])
            await query.answer("Insufficient wallet balance.", show_alert=True)
            await query.edit_message_text(
                f"❌ Insufficient balance.\n\n"
                f"Price: ₹{amount:.2f}\n"
                f"Your balance: ₹{balance:.2f}",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("➕ Add Money", callback_data="addmoney")],
                    [InlineKeyboardButton("⬅️ Products", callback_data="products")],
                ]),
            )
            return

        conn.execute(
            "UPDATE wallets SET balance=balance-? WHERE user_id=?",
            (amount, user.id),
        )

        cur = conn.execute("""
            INSERT INTO orders
            (user_id, username, product, plan, amount, status, created_at)
            VALUES (?, ?, ?, ?, ?, 'pending_fulfillment', ?)
        """, (
            user.id,
            user.username or "",
            order_name,
            plan_name,
            amount,
            now(),
        ))
        order_id = cur.lastrowid

        conn.execute("""
            INSERT INTO wallet_transactions
            (user_id, amount, transaction_type, reference, created_at)
            VALUES (?, ?, 'purchase', ?, ?)
        """, (user.id, -amount, f"Order #{order_id}", now()))

    await query.edit_message_text(
        "✅ <b>ORDER PLACED</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"🧾 Order ID: <code>#{order_id}</code>\n"
        f"🛍 Product: {order_name}\n"
        f"📅 Plan: {plan_name}\n"
        f"💰 Amount: ₹{amount:.2f}\n"
        "📌 Status: Pending fulfillment\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "Your order has been recorded. Admin will process it.",
        parse_mode="HTML",
        reply_markup=back_keyboard(),
    )

    try:
        await context.bot.send_message(
            ADMIN_ID,
            "🛍 <b>NEW ORDER</b>\n"
            f"Order: #{order_id}\n"
            f"User ID: <code>{user.id}</code>\n"
            f"Product: {order_name}\n"
            f"Plan: {plan_name}\n"
            f"Amount: ₹{amount:.2f}",
            parse_mode="HTML",
        )
    except Exception:
        logger.exception("Could not notify admin about order")


# ================= ORDERS / HISTORY =================

async def show_orders(query, user_id):
    with db() as conn:
        rows = conn.execute("""
            SELECT * FROM orders WHERE user_id=?
            ORDER BY id DESC LIMIT 10
        """, (user_id,)).fetchall()

    if not rows:
        message = "📦 <b>MY ORDERS</b>\n\nNo orders found."
    else:
        lines = ["📦 <b>MY ORDERS</b>", "━━━━━━━━━━━━━━━━━━"]
        for row in rows:
            lines.append(
                f"🧾 #{row['id']} — {row['product']}\n"
                f"📅 {row['plan']} | ₹{row['amount']:.2f}\n"
                f"📌 {row['status']}"
            )
        message = "\n\n".join(lines)

    await query.edit_message_text(
        message,
        parse_mode="HTML",
        reply_markup=back_keyboard(),
    )


async def show_history(query, user_id):
    with db() as conn:
        rows = conn.execute("""
            SELECT * FROM wallet_transactions
            WHERE user_id=?
            ORDER BY id DESC LIMIT 15
        """, (user_id,)).fetchall()

    if not rows:
        message = "📜 <b>TRANSACTION HISTORY</b>\n\nNo transactions yet."
    else:
        lines = ["📜 <b>TRANSACTION HISTORY</b>", "━━━━━━━━━━━━━━━━━━"]
        for row in rows:
            sign = "+" if row["amount"] > 0 else ""
            lines.append(
                f"• {row['transaction_type'].replace('_', ' ').title()}\n"
                f"  Amount: {sign}₹{row['amount']:.2f}\n"
                f"  Date: {row['created_at']}"
            )
        message = "\n\n".join(lines)

    await query.edit_message_text(
        message,
        parse_mode="HTML",
        reply_markup=back_keyboard(),
    )


# ================= ADMIN PANEL =================

async def show_admin(query):
    if query.from_user.id != ADMIN_ID:
        await query.answer("Not authorized.", show_alert=True)
        return

    await query.edit_message_text(
        "✦ <b>ADMIN PANEL</b> ✦\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "Select an admin option:",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("➕ Admin Add Money", callback_data="admin_add")],
            [InlineKeyboardButton("📊 Store Statistics", callback_data="admin_stats")],
            [InlineKeyboardButton("⬅️ Main Menu", callback_data="home")],
        ]),
    )


async def admin_stats(query):
    if query.from_user.id != ADMIN_ID:
        await query.answer("Not authorized.", show_alert=True)
        return

    with db() as conn:
        users = conn.execute("SELECT COUNT(*) AS n FROM wallets").fetchone()["n"]
        topups = conn.execute(
            "SELECT COUNT(*) AS n FROM topups"
        ).fetchone()["n"]
        orders = conn.execute(
            "SELECT COUNT(*) AS n FROM orders"
        ).fetchone()["n"]
        pending = conn.execute("""
            SELECT COUNT(*) AS n FROM topups
            WHERE status='pending_admin_review'
        """).fetchone()["n"]
        sales = conn.execute("""
            SELECT COALESCE(SUM(amount), 0) AS total
            FROM orders
        """).fetchone()["total"]

    await query.edit_message_text(
        "📊 <b>STORE STATISTICS</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"👥 Wallet users: {users}\n"
        f"💳 Total top-up requests: {topups}\n"
        f"⏳ Pending payment reviews: {pending}\n"
        f"📦 Total orders: {orders}\n"
        f"💰 Order value: ₹{float(sales):.2f}",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("⬅️ Admin Panel", callback_data="admin")]
        ]),
    )


async def start_admin_add(query, context):
    if query.from_user.id != ADMIN_ID:
        await query.answer("Not authorized.", show_alert=True)
        return

    context.user_data["state"] = "admin_enter_user_id"
    await query.edit_message_text(
        "✦ <b>ADMIN ADD MONEY</b> ✦\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "Send the customer's Telegram User ID.",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("❌ Cancel", callback_data="admin")]
        ]),
    )


# ================= TEXT INPUT =================

async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    state = context.user_data.get("state")
    user = update.effective_user
    text = update.message.text.strip()

    if state == "enter_topup_amount":
        try:
            amount = int(text)
            if amount < 1 or amount > 1000000:
                raise ValueError
        except ValueError:
            await update.message.reply_text(
                "❌ Enter a valid amount between ₹1 and ₹10,00,000."
            )
            return

        await create_payment(update, context, amount)
        return

    if state == "admin_enter_user_id":
        if user.id != ADMIN_ID:
            return
        try:
            target_id = int(text)
            if target_id <= 0:
                raise ValueError
        except ValueError:
            await update.message.reply_text("❌ Enter a valid Telegram User ID.")
            return

        context.user_data["admin_target_id"] = target_id
        context.user_data["state"] = "admin_enter_amount"
        await update.message.reply_text(
            f"Customer ID: {target_id}\n"
            "Now send the amount to credit (in rupees)."
        )
        return

    if state == "admin_enter_amount":
        if user.id != ADMIN_ID:
            return
        try:
            amount = int(text)
            if amount < 1 or amount > 1000000:
                raise ValueError
        except ValueError:
            await update.message.reply_text(
                "❌ Enter a valid amount between ₹1 and ₹10,00,000."
            )
            return

        target_id = context.user_data.get("admin_target_id")
        if not target_id:
            context.user_data.clear()
            await update.message.reply_text("Request expired. Start again.")
            return

        with db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            credit_wallet(
                conn,
                target_id,
                amount,
                "admin_credit",
                f"Admin credit by {ADMIN_ID}",
            )

        context.user_data.clear()

        await update.message.reply_text(
            f"✅ Added ₹{amount} to user {target_id}'s wallet.",
            reply_markup=main_keyboard(user.id),
        )

        try:
            await context.bot.send_message(
                target_id,
                "✦ <b>WALLET CREDITED</b> ✦\n"
                "━━━━━━━━━━━━━━━━━━\n"
                f"💰 Amount added: ₹{amount}\n"
                f"💳 New balance: ₹{get_balance(target_id):.2f}\n"
                "━━━━━━━━━━━━━━━━━━\n"
                "Added by store admin.",
                parse_mode="HTML",
            )
        except Exception:
            await update.message.reply_text(
                "⚠️ Wallet credited, but customer notification could not be sent. "
                "The customer may need to start the bot first."
            )
        return

    await update.message.reply_text(
        "Please use the menu buttons.",
        reply_markup=main_keyboard(user.id),
    )


# ================= PAYMENT APPROVAL =================

async def handle_admin_decision(query, context, action, topup_id):
    if query.from_user.id != ADMIN_ID:
        await query.answer("Not authorized.", show_alert=True)
        return

    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")

        topup = conn.execute(
            "SELECT * FROM topups WHERE id=?",
            (topup_id,),
        ).fetchone()

        if not topup or topup["status"] != "pending_admin_review":
            await query.answer("Already processed or not found.", show_alert=True)
            return

        if action == "approve":
            conn.execute(
                "UPDATE topups SET status='approved' WHERE id=?",
                (topup_id,),
            )
            credit_wallet(
                conn,
                topup["user_id"],
                float(topup["amount"]),
                "topup",
                f"Top-up #{topup_id}",
            )
        else:
            conn.execute(
                "UPDATE topups SET status='rejected' WHERE id=?",
                (topup_id,),
            )

    if action == "approve":
        new_balance = get_balance(topup["user_id"])
        result_text = (
            f"✅ Payment #{topup_id} APPROVED\n"
            f"Amount: ₹{topup['amount']:.2f}"
        )
        customer_text = (
            "✅ <b>PAYMENT APPROVED</b>\n"
            f"₹{topup['amount']:.2f} added to your wallet.\n"
            f"New balance: ₹{new_balance:.2f}"
        )
    else:
        result_text = (
            f"❌ Payment #{topup_id} REJECTED\n"
            f"Amount: ₹{topup['amount']:.2f}"
        )
        customer_text = (
            "❌ <b>PAYMENT REJECTED</b>\n"
            "Your wallet has not been credited. Please contact support if you believe this is a mistake."
        )

    await query.edit_message_caption(
        caption=result_text,
        reply_markup=None,
    )
    await query.answer("Payment processed.")

    try:
        await context.bot.send_message(
            topup["user_id"],
            customer_text,
            parse_mode="HTML",
            reply_markup=main_keyboard(topup["user_id"]),
        )
    except Exception:
        logger.exception("Could not notify customer about payment decision")


# ================= SUPPORT =================

async def show_support(query):
    message = "☎️ <b>SUPPORT</b>\n━━━━━━━━━━━━━━━━━━\n"
    if SUPPORT_PHONE:
        message += f"Contact: {SUPPORT_PHONE}\n"
    message += "Please contact the store admin for help."

    await query.edit_message_text(
        message,
        parse_mode="HTML",
        reply_markup=back_keyboard(),
    )


# ================= CALLBACK ROUTER =================

async def callbacks(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data
    user_id = query.from_user.id

    if data == "home":
        context.user_data.clear()
        await show_home(query, user_id)

    elif data == "wallet":
        await show_wallet(query, user_id)

    elif data == "addmoney":
        await start_add_money(query, context)

    elif data == "cancel_topup":
        topup_id = context.user_data.get("pending_topup")
        if topup_id:
            with db() as conn:
                conn.execute("""
                    UPDATE topups SET status='cancelled'
                    WHERE id=? AND user_id=? AND status='awaiting_screenshot'
                """, (topup_id, user_id))
        context.user_data.clear()
        await show_home(query, user_id)

    elif data == "products":
        await show_products(query)

    elif data.startswith("product:"):
        await show_product_plans(query, data.split(":")[1])

    elif data.startswith("buy:"):
        _, product_key, days = data.split(":")
        await buy_product(query, context, product_key, days)

    elif data == "orders":
        await show_orders(query, user_id)

    elif data == "history":
        await show_history(query, user_id)

    elif data == "support":
        await show_support(query)

    elif data == "admin":
        await show_admin(query)

    elif data == "admin_add":
        await start_admin_add(query, context)

    elif data == "admin_stats":
        await admin_stats(query)

    elif data.startswith("approve:") or data.startswith("reject:"):
        action, topup_id = data.split(":")
        await handle_admin_decision(query, context, action, int(topup_id))


# ================= COMMANDS =================

async def admin_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        await update.message.reply_text("Not authorized.")
        return

    await update.message.reply_text(
        "✦ ADMIN PANEL ✦",
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("➕ Admin Add Money", callback_data="admin_add")],
            [InlineKeyboardButton("📊 Statistics", callback_data="admin_stats")],
        ]),
    )


async def cancel_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    await update.message.reply_text(
        "Cancelled.",
        reply_markup=main_keyboard(update.effective_user.id),
    )


# ================= MAIN =================

def main():
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN is missing in environment variables.")

    init_db()

    app = ApplicationBuilder().token(BOT_TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("admin", admin_command))
    app.add_handler(CommandHandler("cancel", cancel_command))

    app.add_handler(CallbackQueryHandler(callbacks))

    app.add_handler(
        MessageHandler(
            filters.PHOTO | filters.Document.IMAGE,
            receive_payment_screenshot,
        )
    )

    app.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text)
    )

    logger.info("SAFQAT GAMING STORE bot started.")

    if RENDER_URL:
        app.run_webhook(
            listen="0.0.0.0",
            port=int(os.getenv("PORT", "10000")),
            url_path=WEBHOOK_PATH,
            webhook_url=f"{RENDER_URL}/{WEBHOOK_PATH}",
            secret_token=WEBHOOK_SECRET,
            allowed_updates=Update.ALL_TYPES,
        )
    else:
        app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()

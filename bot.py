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
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup
from telegram.ext import (
    ApplicationBuilder, CommandHandler, CallbackQueryHandler,
    MessageHandler, ContextTypes, filters,
)

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_ID = int(os.getenv("ADMIN_ID", "8536727781"))
UPI_ID = os.getenv("UPI_ID", "").strip()
PAYEE_NAME = os.getenv("PAYEE_NAME", "SAFQAT GAMING STORE").strip()
SUPPORT_PHONE = os.getenv("SUPPORT_PHONE", "").strip()
DB_PATH = os.getenv("DB_PATH", "store.db")
PORT = int(os.getenv("PORT", "10000"))
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "").strip() or secrets.token_hex(24)
WEBHOOK_PATH = "telegram"

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

PRODUCTS = {
    "alpha": {
        "name": "ALPHA AIM — CARROM POOL",
        "plans": {"1 Day": 29, "3 Days": 69, "7 Days": 149, "15 Days": 200, "30 Days": 300, "90 Days": 799},
    },
    "aim": {
        "name": "AIM AI ENGINE — CARROM",
        "plans": {"1 Day": 99, "7 Days": 250, "15 Days": 400, "30 Days": 700},
    },
    "kos": {
        "name": "KOS ENGINE — CARROM POOL",
        "plans": {"1 Day": 99, "7 Days": 250, "15 Days": 400, "30 Days": 700},
    },
    "kuro": {
        "name": "KURO — CARROM POOL",
        "plans": {"1 Day": 70, "3 Days": 100, "7 Days": 180, "15 Days": 280, "30 Days": 400},
    },
    "shinigami": {
        "name": "SHINIGAMI",
        "plans": {"1 Day": 50, "3 Days": 99, "7 Days": 170, "15 Days": 270, "30 Days": 499},
    },
}

@contextmanager
def db():
    con = sqlite3.connect(DB_PATH, timeout=30)
    con.row_factory = sqlite3.Row
    try:
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("PRAGMA busy_timeout=30000")
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()

def init_db():
    with db() as con:
        con.execute("""CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY, first_name TEXT, username TEXT,
            balance INTEGER NOT NULL DEFAULT 0,
            joined_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")
        con.execute("""CREATE TABLE IF NOT EXISTS topups (
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
            amount INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'awaiting_screenshot',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")
        con.execute("""CREATE TABLE IF NOT EXISTS transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
            amount INTEGER NOT NULL, transaction_type TEXT NOT NULL,
            description TEXT, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")
        con.execute("""CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
            product TEXT NOT NULL, plan TEXT NOT NULL, amount INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'Delivered',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")
        # Add delivered_key to an older orders table without deleting old orders.
        columns = {row["name"] for row in con.execute("PRAGMA table_info(orders)").fetchall()}
        if "delivered_key" not in columns:
            con.execute("ALTER TABLE orders ADD COLUMN delivered_key TEXT")
        con.execute("""CREATE TABLE IF NOT EXISTS product_keys (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            product_code TEXT NOT NULL, plan TEXT NOT NULL, license_key TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'available',
            added_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            sold_to INTEGER, sold_at TIMESTAMP,
            UNIQUE(product_code, plan, license_key))""")
        con.execute("CREATE INDEX IF NOT EXISTS idx_keys_stock ON product_keys(product_code, plan, status)")

def register_user(user):
    with db() as con:
        con.execute("""INSERT INTO users(user_id, first_name, username)
            VALUES(?,?,?) ON CONFLICT(user_id) DO UPDATE SET
            first_name=excluded.first_name, username=excluded.username""",
            (user.id, user.first_name or "", user.username or ""))

def get_balance(user_id):
    with db() as con:
        row = con.execute("SELECT balance FROM users WHERE user_id=?", (user_id,)).fetchone()
        return int(row["balance"]) if row else 0

def credit_wallet(user_id, amount, description):
    with db() as con:
        con.execute("INSERT OR IGNORE INTO users(user_id,balance) VALUES(?,0)", (user_id,))
        con.execute("UPDATE users SET balance=balance+? WHERE user_id=?", (amount, user_id))
        con.execute("""INSERT INTO transactions(user_id,amount,transaction_type,description)
            VALUES(?,?,'CREDIT',?)""", (user_id, amount, description))

def main_keyboard(user_id):
    rows = [
        ["🖤 My Wallet", "🟡 Add Money"],
        ["🛒 Buy Products", "📦 My Orders"],
        ["🎧 Support", "📜 Transaction History"],
    ]
    if user_id == ADMIN_ID:
        rows.append(["👑 Admin Panel"])
    return ReplyKeyboardMarkup(rows, resize_keyboard=True)

def back_markup():
    return InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ BACK TO MENU", callback_data="home")]])

def product_keyboard(prefix):
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(p["name"], callback_data=f"{prefix}:{code}")]
        for code, p in PRODUCTS.items()
    ] + [[InlineKeyboardButton("⬅️ BACK", callback_data="home")]])

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    register_user(user)
    context.user_data.clear()
    await update.message.reply_text(
        "🖤 <b>SAFQAT GAMING STORE</b> 🟡\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        f"👤 Welcome, {html.escape(user.first_name or 'Player')}!\n"
        f"🆔 ID: <code>{user.id}</code>\n\n"
        "🎮 <b>Premium Gaming Store</b>\n"
        "💎 Secure Wallet System\n"
        "⚡ Fast Order Processing\n\n"
        "━━━━━━━━━━━━━━━━━━\n👇 Select an option below",
        parse_mode="HTML", reply_markup=main_keyboard(user.id))

async def show_wallet(update, context):
    uid = update.effective_user.id
    await update.message.reply_text(
        f"🖤 <b>MY WALLET</b> 🟡\n━━━━━━━━━━━━━━━━━━\n\n"
        f"🆔 User ID: <code>{uid}</code>\n💰 Available Balance: <b>₹{get_balance(uid)}</b>",
        parse_mode="HTML", reply_markup=back_markup())

async def add_money_start(update, context):
    if not UPI_ID:
        await update.message.reply_text("⚠️ Payment system configured nahi hai. Admin se contact karein.")
        return
    context.user_data.clear()
    context.user_data["state"] = "waiting_amount"
    await update.message.reply_text(
        "🟡 <b>ADD MONEY</b>\n━━━━━━━━━━━━━━━━━━\n\n"
        "💰 Kitna amount add karna hai?\nExample: <code>500</code>\n\n"
        "Amount bhejne ke baad DONE dabakar QR generate karein.",
        parse_mode="HTML", reply_markup=back_markup())

async def create_topup_qr(query, context, amount):
    user = query.from_user
    if not UPI_ID:
        await query.answer("Payment setup missing.", show_alert=True)
        return
    if not isinstance(amount, int) or amount < 10 or amount > 100000:
        await query.answer("Amount ₹10 se ₹1,00,000 ke beech hona chahiye.", show_alert=True)
        return
    with db() as con:
        cur = con.execute(
            "INSERT INTO topups(user_id,amount,status) VALUES(?,?,'awaiting_screenshot')",
            (user.id, amount))
        topup_id = cur.lastrowid
    upi_url = "upi://pay?" + urlencode({
        "pa": UPI_ID, "pn": PAYEE_NAME, "am": str(amount),
        "cu": "INR", "tn": f"Wallet Topup {topup_id}"})
    qr = qrcode.make(upi_url)
    image = BytesIO()
    image.name = "payment_qr.png"
    qr.save(image, format="PNG")
    image.seek(0)
    context.user_data["state"] = "waiting_screenshot"
    context.user_data["topup_id"] = topup_id
    await query.answer("QR generated")
    await query.message.reply_photo(
        photo=image,
        caption=("🟡 <b>PAYMENT QR CODE</b>\n━━━━━━━━━━━━━━━━━━\n\n"
                 f"💰 Amount: <b>₹{amount}</b>\n🆔 Payment ID: <code>{topup_id}</code>\n"
                 f"🏦 UPI ID: <code>{html.escape(UPI_ID)}</code>\n\n"
                 "1️⃣ QR scan karke payment karein.\n"
                 "2️⃣ Payment ke baad screenshot bhejein.\n"
                 "3️⃣ Admin verify karke approve karega.\n\n"
                 "⚠️ Screenshot se automatic wallet credit nahi hota."),
        parse_mode="HTML", reply_markup=back_markup())

async def receive_screenshot(update, context):
    user = update.effective_user
    topup_id = context.user_data.get("topup_id")
    if not topup_id:
        await update.message.reply_text("Pehle Add Money mein amount enter karke DONE dabayein.")
        return
    with db() as con:
        row = con.execute("""SELECT * FROM topups WHERE id=? AND user_id=?
            AND status='awaiting_screenshot'""", (topup_id, user.id)).fetchone()
        if not row:
            context.user_data.clear()
            await update.message.reply_text("Payment request nahi mili. Dobara Add Money karein.")
            return
        con.execute("UPDATE topups SET status='pending_admin_review' WHERE id=?", (topup_id,))
    kb = InlineKeyboardMarkup([[
        InlineKeyboardButton("✅ APPROVE", callback_data=f"topup:approve:{topup_id}"),
        InlineKeyboardButton("❌ REJECT", callback_data=f"topup:reject:{topup_id}")]])
    caption = ("🟡 <b>NEW PAYMENT REQUEST</b>\n━━━━━━━━━━━━━━━━━━\n\n"
               f"👤 {html.escape(user.first_name or '')}\n🆔 <code>{user.id}</code>\n"
               f"💰 ₹{row['amount']}\n🧾 Topup ID: <code>{topup_id}</code>\n\n"
               "UPI transaction verify karke hi approve karein.")
    try:
        if update.message.photo:
            await context.bot.send_photo(ADMIN_ID, update.message.photo[-1].file_id,
                                         caption=caption, parse_mode="HTML", reply_markup=kb)
        else:
            await context.bot.send_document(ADMIN_ID, update.message.document.file_id,
                                            caption=caption, parse_mode="HTML", reply_markup=kb)
    except Exception:
        logger.exception("Could not forward payment proof to admin")
        with db() as con:
            con.execute("UPDATE topups SET status='awaiting_screenshot' WHERE id=?", (topup_id,))
        await update.message.reply_text("Screenshot admin tak nahi pahunchi. Dobara bhejein.")
        return
    context.user_data.clear()
    await update.message.reply_text("✅ Screenshot admin ko bhej diya. Verification ke baad wallet credit hoga.",
                                    reply_markup=main_keyboard(user.id))

async def show_products(update, context):
    await update.message.reply_text("🖤 <b>BUY PRODUCTS</b> 🟡\n━━━━━━━━━━━━━━━━━━\nProduct select karein:",
                                    parse_mode="HTML", reply_markup=product_keyboard("product"))

async def show_product_plans(query, code):
    product = PRODUCTS.get(code)
    if not product:
        await query.edit_message_text("Product nahi mila.")
        return
    rows = []
    with db() as con:
        for plan, price in product["plans"].items():
            stock = con.execute("""SELECT COUNT(*) AS n FROM product_keys
                WHERE product_code=? AND plan=? AND status='available'""", (code, plan)).fetchone()["n"]
            rows.append([InlineKeyboardButton(
                f"{plan} — ₹{price} | Stock: {stock}", callback_data=f"buy:{code}:{plan}")])
    rows.append([InlineKeyboardButton("⬅️ BACK TO PRODUCTS", callback_data="products")])
    await query.edit_message_text(f"🖤 <b>{html.escape(product['name'])}</b> 🟡\n\nPlan select karein:",
                                  parse_mode="HTML", reply_markup=InlineKeyboardMarkup(rows))

async def buy_product(query, context, code, plan):
    uid = query.from_user.id
    product = PRODUCTS.get(code)
    if not product or plan not in product["plans"]:
        await query.answer("Invalid product or plan.", show_alert=True)
        return
    price = product["plans"][plan]
    # Atomically check stock, debit wallet, reserve key and create order.
    try:
        with db() as con:
            con.execute("BEGIN IMMEDIATE")
            key_row = con.execute("""SELECT id,license_key FROM product_keys
                WHERE product_code=? AND plan=? AND status='available'
                ORDER BY id LIMIT 1""", (code, plan)).fetchone()
            if not key_row:
                await query.answer("❌ Is plan ki Key abhi stock mein nahi hai.", show_alert=True)
                return
            debit = con.execute("UPDATE users SET balance=balance-? WHERE user_id=? AND balance>=?",
                                (price, uid, price))
            if debit.rowcount != 1:
                bal = con.execute("SELECT balance FROM users WHERE user_id=?", (uid,)).fetchone()
                balance = bal["balance"] if bal else 0
                await query.answer(f"Insufficient balance. Wallet ₹{balance}, Required ₹{price}", show_alert=True)
                return
            cur = con.execute("""INSERT INTO orders(user_id,product,plan,amount,status,delivered_key)
                VALUES(?,?,?,?, 'Delivered', ?)""",
                (uid, product["name"], plan, price, key_row["license_key"]))
            order_id = cur.lastrowid
            con.execute("""UPDATE product_keys SET status='sold',sold_to=?,sold_at=CURRENT_TIMESTAMP
                WHERE id=? AND status='available'""", (uid, key_row["id"]))
            con.execute("""INSERT INTO transactions(user_id,amount,transaction_type,description)
                VALUES(?,?,'DEBIT',?)""", (uid, price, f"{product['name']} - {plan}, order #{order_id}"))
    except Exception:
        logger.exception("Purchase transaction failed")
        await query.answer("Purchase failed. Please try again.", show_alert=True)
        return
    await query.answer("Purchase successful!")
    await query.message.reply_text(
        "🎉 <b>ORDER SUCCESSFUL</b>\n━━━━━━━━━━━━━━━━━━\n"
        f"📦 Order: <code>#{order_id}</code>\n🎮 {html.escape(product['name'])}\n"
        f"⏳ {html.escape(plan)}\n💰 Paid: ₹{price}\n\n"
        f"🔑 <b>Your Key:</b>\n<code>{html.escape(key_row['license_key'])}</code>\n\n"
        "Key ko safe rakhein. Yeh order aapke account mein Delivered mark hai.",
        parse_mode="HTML", reply_markup=back_markup())
    try:
        await context.bot.send_message(ADMIN_ID,
            f"🟡 <b>KEY DELIVERED</b>\nOrder #{order_id}\nUser: <code>{uid}</code>\n"
            f"{html.escape(product['name'])} — {html.escape(plan)}\n₹{price}",
            parse_mode="HTML")
    except Exception:
        logger.exception("Admin order notification failed")

async def show_orders(update, context):
    with db() as con:
        rows = con.execute("SELECT * FROM orders WHERE user_id=? ORDER BY id DESC LIMIT 10",
                           (update.effective_user.id,)).fetchall()
    if not rows:
        await update.message.reply_text("📦 Abhi koi order nahi hai.", reply_markup=back_markup())
        return
    msg = "📦 <b>MY ORDERS</b>\n━━━━━━━━━━━━━━━━━━\n\n"
    for r in rows:
        msg += (f"🆔 Order: <code>#{r['id']}</code>\n🎮 {html.escape(r['product'])}\n"
                f"⏳ {html.escape(r['plan'])}\n💰 ₹{r['amount']}\n"
                f"📌 {html.escape(r['status'])}\n──────────────\n")
    await update.message.reply_text(msg, parse_mode="HTML", reply_markup=back_markup())

async def show_history(update, context):
    with db() as con:
        rows = con.execute("SELECT * FROM transactions WHERE user_id=? ORDER BY id DESC LIMIT 15",
                           (update.effective_user.id,)).fetchall()
    if not rows:
        await update.message.reply_text("📜 Abhi koi transaction nahi hai.", reply_markup=back_markup())
        return
    msg = "📜 <b>TRANSACTION HISTORY</b>\n━━━━━━━━━━━━━━━━━━\n\n"
    for r in rows:
        sign = "+" if r["transaction_type"] == "CREDIT" else "-"
        msg += f"{sign}₹{r['amount']} — {html.escape(r['description'] or '')}\n"
    await update.message.reply_text(msg, parse_mode="HTML", reply_markup=back_markup())

async def show_support(update, context):
    msg = "🎧 <b>SUPPORT CENTER</b>\n\nAdmin se contact karein."
    if SUPPORT_PHONE:
        msg += f"\n📞 {html.escape(SUPPORT_PHONE)}"
    msg += "\n🆔 Admin ID: <code>8536727781</code>"
    await update.message.reply_text(msg, parse_mode="HTML", reply_markup=back_markup())

# ----- Admin panel and key inventory -----

def is_admin(user_id):
    return user_id == ADMIN_ID

async def show_admin(update, context):
    if not is_admin(update.effective_user.id):
        await update.message.reply_text("⛔ Access denied.")
        return
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("🔑 ADD PRODUCT KEYS", callback_data="key_add")],
        [InlineKeyboardButton("📊 KEY STOCK", callback_data="key_stock")],
        [InlineKeyboardButton("➕ ADMIN ADD MONEY", callback_data="admin_add")],
        [InlineKeyboardButton("💰 CHECK USER WALLET", callback_data="admin_wallet")],
        [InlineKeyboardButton("⬅️ BACK", callback_data="home")]])
    await update.message.reply_text("👑 <b>ADMIN PANEL</b>\n━━━━━━━━━━━━━━━━━━\nChoose an action:",
                                    parse_mode="HTML", reply_markup=kb)

async def key_choose_product(query):
    await query.edit_message_text("🔑 <b>KEY INVENTORY</b>\nProduct choose karein:",
                                  parse_mode="HTML", reply_markup=product_keyboard("keyproduct"))

async def key_choose_plan(query, code):
    product = PRODUCTS.get(code)
    if not product:
        await query.edit_message_text("Invalid product.")
        return
    rows = []
    for plan in product["plans"]:
        rows.append([InlineKeyboardButton(plan, callback_data=f"keyplan:{code}:{plan}")])
    rows.append([InlineKeyboardButton("⬅️ BACK", callback_data="key_add")])
    await query.edit_message_text(f"🔑 {html.escape(product['name'])}\nPlan choose karein:",
                                  parse_mode="HTML", reply_markup=InlineKeyboardMarkup(rows))

async def begin_key_input(query, context, code, plan):
    product = PRODUCTS.get(code)
    if not product or plan not in product["plans"]:
        await query.edit_message_text("Invalid selection.")
        return
    context.user_data.clear()
    context.user_data["state"] = "admin_waiting_keys"
    context.user_data["key_product"] = code
    context.user_data["key_plan"] = plan
    await query.edit_message_text(
        f"🔑 <b>ADD KEYS</b>\nProduct: {html.escape(product['name'])}\nPlan: {html.escape(plan)}\n\n"
        "Ab Keys bhejein — har line mein ek Key.\n\n"
        "Example:\n<code>ALPHA-KEY-001\nALPHA-KEY-002\nALPHA-KEY-003</code>\n\n"
        "Cancel karne ke liye /cancel bhejein.",
        parse_mode="HTML")

async def save_keys(update, context):
    code = context.user_data.get("key_product")
    plan = context.user_data.get("key_plan")
    if not code or not plan:
        context.user_data.clear()
        await update.message.reply_text("Key entry session expired. Dobara Admin Panel kholein.")
        return
    keys = [line.strip() for line in update.message.text.splitlines() if line.strip()]
    if not keys:
        await update.message.reply_text("Kam se kam ek Key bhejein.")
        return
    if len(keys) > 500:
        await update.message.reply_text("Ek baar mein maximum 500 Keys bhej sakte hain.")
        return
    added = 0
    with db() as con:
        for key in keys:
            cur = con.execute("""INSERT OR IGNORE INTO product_keys(product_code,plan,license_key)
                VALUES(?,?,?)""", (code, plan, key))
            added += cur.rowcount
    context.user_data.clear()
    with db() as con:
        stock = con.execute("""SELECT COUNT(*) n FROM product_keys
            WHERE product_code=? AND plan=? AND status='available'""", (code, plan)).fetchone()["n"]
    await update.message.reply_text(
        f"✅ Keys save ho gayi.\nNew keys added: {added}\nDuplicate skipped: {len(keys)-added}\n"
        f"Available stock for {PRODUCTS[code]['name']} / {plan}: {stock}",
        reply_markup=main_keyboard(update.effective_user.id))

async def show_key_stock(query):
    lines = ["📊 <b>AVAILABLE KEY STOCK</b>\n━━━━━━━━━━━━━━━━━━"]
    with db() as con:
        for code, product in PRODUCTS.items():
            lines.append(f"\n<b>{html.escape(product['name'])}</b>")
            for plan in product["plans"]:
                n = con.execute("""SELECT COUNT(*) n FROM product_keys
                    WHERE product_code=? AND plan=? AND status='available'""", (code, plan)).fetchone()["n"]
                lines.append(f"• {html.escape(plan)}: {n}")
    await query.edit_message_text("\n".join(lines), parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ ADMIN PANEL", callback_data="admin_home")]]))

async def admin_topup_decision(query, context, action, topup_id):
    if not is_admin(query.from_user.id):
        await query.answer("Access denied.", show_alert=True)
        return
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute("SELECT * FROM topups WHERE id=?", (topup_id,)).fetchone()
        if not row or row["status"] != "pending_admin_review":
            await query.answer("Already processed or not found.", show_alert=True)
            return
        if action == "approve":
            con.execute("UPDATE topups SET status='approved' WHERE id=?", (topup_id,))
            con.execute("UPDATE users SET balance=balance+? WHERE user_id=?", (row["amount"], row["user_id"]))
            con.execute("""INSERT INTO transactions(user_id,amount,transaction_type,description)
                VALUES(?,?,'CREDIT',?)""", (row["user_id"], row["amount"], f"Wallet topup #{topup_id}"))
        else:
            con.execute("UPDATE topups SET status='rejected' WHERE id=?", (topup_id,))
    await query.answer("Done")
    status = "✅ APPROVED" if action == "approve" else "❌ REJECTED"
    try:
        await context.bot.send_message(row["user_id"],
            f"{status}\nTopup #{topup_id}\nAmount: ₹{row['amount']}" +
            ("\nWallet credited." if action == "approve" else "\nPlease contact admin."))
    except Exception:
        logger.exception("Could not notify user about topup")
    try:
        await query.edit_message_caption(caption=f"Topup #{topup_id} — ₹{row['amount']}\n{status}")
    except Exception:
        pass

async def handle_text(update, context):
    user = update.effective_user
    text = (update.message.text or "").strip()
    state = context.user_data.get("state")
    if state == "admin_waiting_keys":
        if not is_admin(user.id):
            return
        await save_keys(update, context)
        return
    if state == "waiting_amount":
        if not text.isdigit() or not (10 <= int(text) <= 100000):
            await update.message.reply_text("₹10 se ₹1,00,000 ke beech valid amount bhejein.")
            return
        context.user_data["amount"] = int(text)
        context.user_data["state"] = "confirm_amount"
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("✅ DONE — GENERATE QR", callback_data="topup_done")],
            [InlineKeyboardButton("⬅️ BACK TO MENU", callback_data="home")]])
        await update.message.reply_text(
            f"🟡 <b>CONFIRM ADD MONEY</b>\n\nAmount: <b>₹{int(text)}</b>\n\n"
            "QR generate karne ke liye DONE dabayein.",
            parse_mode="HTML", reply_markup=kb)
        return
    if state == "admin_waiting_user":
        if not is_admin(user.id):
            return
        if not text.isdigit():
            await update.message.reply_text("Valid Telegram User ID bhejein.")
            return
        context.user_data["target_user"] = int(text)
        context.user_data["state"] = "admin_waiting_amount"
        await update.message.reply_text("Ab amount bhejein:")
        return
    if state == "admin_waiting_amount":
        if not is_admin(user.id):
            return
        if not text.isdigit() or int(text) < 1:
            await update.message.reply_text("Valid amount bhejein.")
            return
        target, amount = context.user_data["target_user"], int(text)
        credit_wallet(target, amount, "Admin wallet credit")
        context.user_data.clear()
        await update.message.reply_text(f"✅ ₹{amount} user {target} ke wallet mein add ho gaye.")
        try:
            await context.bot.send_message(target, f"Admin ne ₹{amount} add kiye. New balance: ₹{get_balance(target)}")
        except Exception:
            pass
        return
    if state == "admin_waiting_wallet":
        if not is_admin(user.id):
            return
        if not text.isdigit():
            await update.message.reply_text("Valid User ID bhejein.")
            return
        target = int(text)
        context.user_data.clear()
        await update.message.reply_text(f"User ID: {target}\nWallet: ₹{get_balance(target)}")
        return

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
        await update.message.reply_text("Menu se option select karein.", reply_markup=main_keyboard(user.id))

async def callbacks(update, context):
    q = update.callback_query
    data = q.data or ""
    if data.startswith("topup:"):
        parts = data.split(":")
        if len(parts) == 3 and parts[1] in ("approve", "reject"):
            try:
                await admin_topup_decision(q, context, parts[1], int(parts[2]))
            except ValueError:
                await q.answer("Invalid request.")
            return
    if data.startswith("buy:"):
        parts = data.split(":", 2)
        if len(parts) == 3:
            await buy_product(q, context, parts[1], parts[2])
            return
    if data == "topup_done":
        amount = context.user_data.get("amount")
        if context.user_data.get("state") != "confirm_amount" or not amount:
            await q.answer("Amount session expired. Dobara try karein.", show_alert=True)
            return
        await create_topup_qr(q, context, int(amount))
        return
    if data == "home":
        await q.answer()
        context.user_data.clear()
        await q.message.reply_text("🖤 SAFQAT GAMING STORE 🟡\nChoose an option:",
                                   reply_markup=main_keyboard(q.from_user.id))
    elif data == "products":
        await q.answer()
        await q.edit_message_text("🛒 Select product:", reply_markup=product_keyboard("product"))
    elif data.startswith("product:"):
        await q.answer()
        await show_product_plans(q, data.split(":", 1)[1])
    elif data == "key_add":
        await q.answer()
        if not is_admin(q.from_user.id):
            return
        await key_choose_product(q)
    elif data.startswith("keyproduct:"):
        await q.answer()
        if not is_admin(q.from_user.id):
            return
        await key_choose_plan(q, data.split(":", 1)[1])
    elif data.startswith("keyplan:"):
        await q.answer()
        if not is_admin(q.from_user.id):
            return
        parts = data.split(":", 2)
        if len(parts) == 3:
            await begin_key_input(q, context, parts[1], parts[2])
    elif data == "key_stock":
        await q.answer()
        if is_admin(q.from_user.id):
            await show_key_stock(q)
    elif data == "admin_home":
        await q.answer()
        if is_admin(q.from_user.id):
            kb = InlineKeyboardMarkup([
                [InlineKeyboardButton("🔑 ADD PRODUCT KEYS", callback_data="key_add")],
                [InlineKeyboardButton("📊 KEY STOCK", callback_data="key_stock")],
                [InlineKeyboardButton("➕ ADMIN ADD MONEY", callback_data="admin_add")],
                [InlineKeyboardButton("💰 CHECK USER WALLET", callback_data="admin_wallet")],
                [InlineKeyboardButton("⬅️ BACK", callback_data="home")]])
            await q.edit_message_text("👑 ADMIN PANEL", reply_markup=kb)
    elif data == "admin_add":
        await q.answer()
        if not is_admin(q.from_user.id):
            return
        context.user_data.clear()
        context.user_data["state"] = "admin_waiting_user"
        await q.message.reply_text("Customer ka Telegram User ID bhejein:")
    elif data == "admin_wallet":
        await q.answer()
        if not is_admin(q.from_user.id):
            return
        context.user_data.clear()
        context.user_data["state"] = "admin_waiting_wallet"
        await q.message.reply_text("Customer ka Telegram User ID bhejein:")
    else:
        await q.answer()

async def handle_photo(update, context):
    if context.user_data.get("state") == "waiting_screenshot":
        await receive_screenshot(update, context)
    else:
        await update.message.reply_text("Pehle Add Money request banayein.")

async def handle_document(update, context):
    doc = update.message.document
    if context.user_data.get("state") == "waiting_screenshot" and doc and doc.mime_type and doc.mime_type.startswith("image/"):
        await receive_screenshot(update, context)
    else:
        await update.message.reply_text("Payment screenshot image bhejein, aur pehle Add Money request banayein.")

async def cancel(update, context):
    context.user_data.clear()
    await update.message.reply_text("Current action cancelled.", reply_markup=main_keyboard(update.effective_user.id))

async def error_handler(update, context):
    logger.exception("Bot error:", exc_info=context.error)

def main():
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN Render Environment mein set nahi hai.")
    init_db()
    app = ApplicationBuilder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("admin", show_admin))
    app.add_handler(CommandHandler("cancel", cancel))
    app.add_handler(CallbackQueryHandler(callbacks))
    app.add_handler(MessageHandler(filters.PHOTO, handle_photo))
    app.add_handler(MessageHandler(filters.Document.ALL, handle_document))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))
    app.add_error_handler(error_handler)

    render_url = os.getenv("RENDER_EXTERNAL_URL", "").strip()
    if render_url:
        app.run_webhook(
            listen="0.0.0.0", port=PORT, url_path=WEBHOOK_PATH,
            webhook_url=f"{render_url.rstrip('/')}/{WEBHOOK_PATH}",
            secret_token=WEBHOOK_SECRET, drop_pending_updates=True)
    else:
        app.run_polling(drop_pending_updates=True)

if __name__ == "__main__":
    main()

# SAFQAT GAMING STORE — Dragon Mini App

## What this package does
- Black-and-gold Telegram Mini App interface.
- Every navigation action plays a short flying-dragon / fire transition, then opens the selected screen.
- Includes home, wallet, add money, product plans, orders, transaction history and support screens.
- Product plan names and prices match the current bot catalog.

## Important
This is the **visual Mini App front-end**. Wallet balance, payment approval, order history and key delivery remain controlled by the existing Telegram bot. The front-end does not pretend to verify payments or credit wallets. Product plan selection sends a `web_app_data` event, but this starter package does not yet connect a live purchase API.

## Deploy the Mini App
1. Upload the `mini_app` folder contents (`index.html`, `style.css`, `app.js`) to a static HTTPS host such as GitHub Pages.
2. Copy the public HTTPS page URL.
3. In Render, add environment variable `MINI_APP_URL` with that URL.
4. Redeploy the bot.
5. Open the bot and send `/start`; tap **🐉 OPEN DRAGON STORE**.

## Bot configuration
Keep the existing Render variables:
- `BOT_TOKEN` — use a fresh token from BotFather if the old token was ever exposed.
- `ADMIN_ID=8536727781`
- `UPI_ID` — your actual UPI ID
- `PAYEE_NAME=SAFQAT GAMING STORE`
- `WEBHOOK_SECRET` — alphanumeric only
- `DB_PATH=store.db`

Build command: `pip install -r requirements.txt`
Start command: `python bot.py`

For production wallet/key inventory, use persistent storage (Render persistent disk or PostgreSQL). Do not rely on ephemeral local storage for money or stock records.

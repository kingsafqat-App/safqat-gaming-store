"""Authenticated Telegram Mini App API for SAFQAT GAMING STORE."""
import os, json, hmac, hashlib, time, sqlite3, base64, urllib.parse, io
from threading import Thread
from wsgiref.simple_server import make_server
from functools import wraps
from flask import Flask, request, jsonify
from flask_cors import CORS
import qrcode
import requests

BOT_TOKEN = os.getenv('BOT_TOKEN','').strip()
ADMIN_ID = int(os.getenv('ADMIN_ID','8536727781'))
UPI_ID = os.getenv('UPI_ID','').strip()
PAYEE_NAME = os.getenv('PAYEE_NAME','SAFQAT GAMING STORE').strip()
DB_PATH = os.getenv('DB_PATH','store.db')
API_PORT = int(os.getenv('PORT','10000'))

PRODUCTS = {
 'alpha': {'name':'ALPHA AIM — CARROM POOL','plans':{'1 Day':29,'3 Days':69,'7 Days':149,'15 Days':200,'30 Days':300,'90 Days':799}},
 'aim': {'name':'AIM AI ENGINE — CARROM','plans':{'1 Day':99,'7 Days':250,'15 Days':400,'30 Days':700}},
 'kos': {'name':'KOS ENGINE — CARROM POOL','plans':{'1 Day':99,'7 Days':250,'15 Days':400,'30 Days':700}},
 'kuro': {'name':'KURO — CARROM POOL','plans':{'1 Day':70,'3 Days':100,'7 Days':180,'15 Days':280,'30 Days':400}},
 'shinigami': {'name':'SHINIGAMI','plans':{'1 Day':50,'3 Days':99,'7 Days':170,'15 Days':270,'30 Days':499}},
}
app = Flask(__name__)
CORS(app, resources={r"/api/*": {"origins": "*"}}, allow_headers=["Content-Type", "X-Telegram-Init-Data"])

def connect():
    c=sqlite3.connect(DB_PATH, timeout=30); c.row_factory=sqlite3.Row
    c.execute('PRAGMA busy_timeout=30000'); return c

def verify_init_data(raw):
    if not raw or not BOT_TOKEN: return None
    try:
        data=dict(urllib.parse.parse_qsl(raw, keep_blank_values=True))
        received=data.pop('hash',None)
        if not received: return None
        auth_date=int(data.get('auth_date','0'))
        if abs(time.time()-auth_date)>86400: return None
        check='\n'.join(f'{k}={v}' for k,v in sorted(data.items()))
        secret=hmac.new(b'WebAppData', BOT_TOKEN.encode(), hashlib.sha256).digest()
        expected=hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, received): return None
        user=json.loads(data.get('user','{}'))
        if not user.get('id'): return None
        return user
    except Exception: return None

def auth(fn):
    @wraps(fn)
    def wrapped(*a,**kw):
        user=verify_init_data(request.headers.get('X-Telegram-Init-Data',''))
        if not user: return jsonify(ok=False,error='Telegram session invalid. Bot ke Mini App button se open karein.'),401
        request.tg_user=user
        return fn(*a,**kw)
    return wrapped

def tg_api(method, payload=None, files=None):
    if not BOT_TOKEN: return
    try:
        requests.post(f'https://api.telegram.org/bot{BOT_TOKEN}/{method}', data=payload or {}, files=files, timeout=20)
    except Exception:
        app.logger.exception('Telegram notification failed')

def register(uid,u):
    c=connect()
    c.execute('''INSERT INTO users(user_id,first_name,username) VALUES(?,?,?)
      ON CONFLICT(user_id) DO UPDATE SET first_name=excluded.first_name,username=excluded.username''',
      (uid,u.get('first_name',''),u.get('username','')))
    c.commit(); c.close()

def balance(uid):
    c=connect(); r=c.execute('SELECT balance FROM users WHERE user_id=?',(uid,)).fetchone(); c.close()
    return int(r['balance']) if r else 0

def stock_counts(c):
    out={}
    for code,p in PRODUCTS.items():
        out[code]={}
        for plan,price in p['plans'].items():
            r=c.execute("SELECT COUNT(*) n FROM product_keys WHERE product_code=? AND plan=? AND status='available'",(code,plan)).fetchone()
            out[code][plan]={'price':price,'stock':r['n']}
    return out

@app.get('/api/health')
def health(): return jsonify(ok=True,service='SAFQAT Mini App API')

@app.get('/api/me')
@auth
def me():
    u=request.tg_user; uid=int(u['id']); register(uid,u)
    c=connect()
    orders=[dict(x) for x in c.execute('SELECT id,product,plan,amount,status,created_at FROM orders WHERE user_id=? ORDER BY id DESC LIMIT 20',(uid,)).fetchall()]
    tx=[dict(x) for x in c.execute('SELECT amount,transaction_type,description,created_at FROM transactions WHERE user_id=? ORDER BY id DESC LIMIT 30',(uid,)).fetchall()]
    stock=stock_counts(c); c.close()
    return jsonify(ok=True,user={'id':uid,'name':u.get('first_name','Player')},balance=balance(uid),orders=orders,transactions=tx,products=PRODUCTS,stock=stock)

@app.post('/api/topup')
@auth
def topup():
    if not UPI_ID: return jsonify(ok=False,error='UPI ID configured nahi hai.'),400
    u=request.tg_user; uid=int(u['id']); register(uid,u)
    c=connect(); cur=c.execute("INSERT INTO topups(user_id,amount,status) VALUES(?,0,'awaiting_amount')",(uid,)); tid=cur.lastrowid; c.commit(); c.close()
    uri='upi://pay?'+urllib.parse.urlencode({'pa':UPI_ID,'pn':PAYEE_NAME,'cu':'INR','tn':f'Wallet Topup {tid}'})
    qr=qrcode.make(uri); b=io.BytesIO(); qr.save(b,format='PNG')
    data='data:image/png;base64,'+base64.b64encode(b.getvalue()).decode()
    return jsonify(ok=True,topup_id=tid,upi_id=UPI_ID,payee=PAYEE_NAME,qr=data)

@app.post('/api/topup/<int:tid>/proof')
@auth
def proof(tid):
    u=request.tg_user; uid=int(u['id']); amount=request.form.get('amount','')
    if not amount.isdigit() or not (10<=int(amount)<=100000): return jsonify(ok=False,error='₹10 se ₹1,00,000 tak valid amount likhein.'),400
    f=request.files.get('screenshot')
    if not f: return jsonify(ok=False,error='Payment screenshot upload karein.'),400
    c=connect(); cur=c.execute("UPDATE topups SET amount=?,status='pending_admin_review' WHERE id=? AND user_id=? AND status='awaiting_amount'",(int(amount),tid,uid)); c.commit(); c.close()
    if cur.rowcount!=1: return jsonify(ok=False,error='Top-up request expire ya submit ho chuki hai.'),409
    caption=(f'🟡 NEW PAYMENT REQUEST\nName: {u.get("first_name","Player")}\nUser ID: {uid}\nAmount: ₹{int(amount)}\nTopup ID: {tid}\nSource: MINI APP\n\nUPI transaction verify karein.')
    kb=json.dumps({'inline_keyboard':[[{'text':'✅ APPROVE','callback_data':f'topup:approve:{tid}'},{'text':'❌ REJECT','callback_data':f'topup:reject:{tid}'}]]})
    tg_api('sendPhoto',{'chat_id':ADMIN_ID,'caption':caption,'reply_markup':kb}, {'photo':(f.filename or 'payment.jpg',f.stream,f.mimetype or 'image/jpeg')})
    return jsonify(ok=True,message='Screenshot Admin ko bhej diya. Verification ke baad wallet credit hoga.')

@app.post('/api/purchase')
@auth
def purchase():
    u=request.tg_user; uid=int(u['id']); register(uid,u)
    body=request.get_json(silent=True) or {}; code=body.get('product'); plan=body.get('plan')
    p=PRODUCTS.get(code)
    if not p or plan not in p['plans']: return jsonify(ok=False,error='Invalid product/plan.'),400
    price=p['plans'][plan]; c=connect()
    try:
        c.execute('BEGIN IMMEDIATE')
        key=c.execute("SELECT id,license_key FROM product_keys WHERE product_code=? AND plan=? AND status='available' ORDER BY id LIMIT 1",(code,plan)).fetchone()
        if not key: c.rollback(); return jsonify(ok=False,error='Is plan ki key stock mein nahi hai.'),409
        cur=c.execute('UPDATE users SET balance=balance-? WHERE user_id=? AND balance>=?',(price,uid,price))
        if cur.rowcount!=1:
            r=c.execute('SELECT balance FROM users WHERE user_id=?',(uid,)).fetchone(); c.rollback()
            return jsonify(ok=False,error=f'Wallet balance kam hai. Available ₹{r["balance"] if r else 0}, required ₹{price}.'),402
        order=c.execute("INSERT INTO orders(user_id,product,plan,amount,status,delivered_key) VALUES(?,?,?,?, 'Delivered',?)",(uid,p['name'],plan,price,key['license_key']))
        oid=order.lastrowid
        c.execute("UPDATE product_keys SET status='sold',sold_to=?,sold_at=CURRENT_TIMESTAMP WHERE id=? AND status='available'",(uid,key['id']))
        c.execute("INSERT INTO transactions(user_id,amount,transaction_type,description) VALUES(?,?,'DEBIT',?)",(uid,price,f'{p["name"]} - {plan}, order #{oid}'))
        c.commit()
    except Exception:
        c.rollback(); app.logger.exception('Purchase failed'); return jsonify(ok=False,error='Purchase failed. Please retry.'),500
    finally: c.close()
    msg=(f'⚡ NEW PURCHASE ALERT!\nCustomer: {u.get("first_name","Player")} (@{u.get("username","-")})\n'
         f'User ID: {uid}\nProduct: {p["name"]}\nPlan: {plan}\nAmount: ₹{price}\n'
         f'Source: MINI APP\nOrder: #{oid}\nStatus: KEY DELIVERED\nKey: {key["license_key"]}')
    tg_api('sendMessage',{'chat_id':ADMIN_ID,'text':msg})
    return jsonify(ok=True,order_id=oid,product=p['name'],plan=plan,amount=price,key=key['license_key'],balance=balance(uid))

@app.get('/api/keys-stock')
@auth
def keys_stock():
    if int(request.tg_user['id'])!=ADMIN_ID: return jsonify(ok=False,error='Admin only'),403
    c=connect(); s=stock_counts(c); c.close(); return jsonify(ok=True,stock=s)

def run_api():
    server=make_server('0.0.0.0',API_PORT,app,threaded=True)
    server.serve_forever()

def start_api():
    Thread(target=run_api,daemon=True,name='miniapp-api').start()

@app.post('/api/admin/keys')
@auth
def admin_add_keys():
    if int(request.tg_user['id']) != ADMIN_ID: return jsonify(ok=False,error='Admin only'),403
    body=request.get_json(silent=True) or {}; code=body.get('product'); plan=body.get('plan'); raw=body.get('keys','')
    if code not in PRODUCTS or plan not in PRODUCTS[code]['plans']: return jsonify(ok=False,error='Invalid product or plan'),400
    keys=list(dict.fromkeys(x.strip() for x in str(raw).splitlines() if x.strip()))
    if not keys or len(keys)>500: return jsonify(ok=False,error='1 se 500 keys, har line mein ek key.'),400
    c=connect(); added=0
    for key in keys:
        cur=c.execute('INSERT OR IGNORE INTO product_keys(product_code,plan,license_key) VALUES(?,?,?)',(code,plan,key)); added+=cur.rowcount
    c.commit(); row=c.execute("SELECT COUNT(*) n FROM product_keys WHERE product_code=? AND plan=? AND status='available'",(code,plan)).fetchone(); c.close()
    return jsonify(ok=True,added=added,duplicates=len(keys)-added,stock=row['n'])

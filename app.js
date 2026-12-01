const tg = window.Telegram?.WebApp;
if (tg) { tg.ready(); tg.expand(); }
const $ = (id) => document.getElementById(id);
const screen = $("screen");
const transition = $("dragon-transition");
const prices = {
 alpha:["ALPHA AIM — CARROM POOL",[["1 Day",29],["3 Days",69],["7 Days",149],["15 Days",200],["30 Days",300],["90 Days",799]]],
 aim:["AIM AI ENGINE — CARROM",[["1 Day",99],["7 Days",250],["15 Days",400],["30 Days",700]]],
 kos:["KOS ENGINE — CARROM POOL",[["1 Day",99],["7 Days",250],["15 Days",400],["30 Days",700]]],
 kuro:["KURO — CARROM POOL",[["1 Day",70],["3 Days",100],["7 Days",180],["15 Days",280],["30 Days",400]]],
 shinigami:["SHINIGAMI",[["1 Day",50],["3 Days",99],["7 Days",170],["15 Days",270],["30 Days",499]]]
};
let current="home", balance=0;
const homeHTML=screen.innerHTML;
function nav(page){
 current=page;
 document.querySelectorAll(".bottom-nav button").forEach(b=>b.classList.toggle("active",b.dataset.page===page));
 if(page==="home"){screen.innerHTML=homeHTML;bind();return;}
 const back='<button class="back" data-page="home">← BACK TO HOME</button>';
 const pages={
 wallet:`<div class="page">${back}<div class="eyebrow">PLAYER ACCOUNT</div><h1>My Wallet</h1><p>Your available store balance.</p><div class="info-card"><small class="muted">AVAILABLE BALANCE</small><br><strong>₹${balance.toFixed(2)}</strong></div><button class="gold-btn" data-page="addmoney">＋ ADD MONEY</button></div>`,
 addmoney:`<div class="page">${back}<div class="eyebrow">UPI TOP-UP</div><h1>Add Money</h1><p>Start a top-up from the Telegram bot. Your payment will be checked by the store admin before wallet credit.</p><div class="info-card"><strong>UPI PAYMENT</strong><p>Open the bot chat and tap <b>Add Money</b> to get the store QR and submit your payment screenshot.</p></div><button class="gold-btn" id="openBot">OPEN BOT CHAT ↗</button></div>`,
 products:`<div class="page">${back}<div class="eyebrow">PREMIUM INVENTORY</div><h1>Buy Products</h1><p>Choose a product and plan. Purchase and key delivery are completed securely in the bot.</p>${Object.entries(prices).map(([code,p])=>`<div class="product-card"><h3>${p[0]}</h3>${p[1].map(([plan,price])=>`<div class="plan-row"><span>${plan} · ₹${price}</span><button data-buy="${code}|${plan}">SELECT</button></div>`).join("")}</div>`).join("")}</div>`,
 orders:`<div class="page">${back}<div class="eyebrow">YOUR PURCHASES</div><h1>My Orders</h1><div class="empty">Your order list is available in the Telegram bot.<br>Open the bot to view order status and delivered keys.</div><button class="gold-btn" id="openBot">OPEN BOT CHAT ↗</button></div>`,
 history:`<div class="page">${back}<div class="eyebrow">ACCOUNT ACTIVITY</div><h1>Transaction History</h1><div class="empty">Transaction records are shown in your Telegram bot.</div><button class="gold-btn" id="openBot">OPEN BOT CHAT ↗</button></div>`,
 support:`<div class="page">${back}<div class="eyebrow">WE ARE HERE TO HELP</div><h1>Support</h1><p>For payment, order or key-related help, contact the store support team through the Telegram bot.</p><button class="gold-btn" id="openBot">OPEN BOT CHAT ↗</button></div>`
 };
 screen.innerHTML=pages[page]||pages.home; bind();
}
function bind(){
 screen.querySelectorAll("[data-page]").forEach(el=>el.addEventListener("click",()=>go(el.dataset.page)));
 screen.querySelectorAll("[data-buy]").forEach(el=>el.addEventListener("click",()=>{const [code,plan]=el.dataset.buy.split("|");if(tg)tg.sendData(JSON.stringify({action:"select_plan",product:code,plan}));openBot();}));
 const open=$("openBot"); if(open)open.addEventListener("click",openBot);
}
function openBot(){ if(tg){tg.close();} else {window.location.href="https://t.me/";}}
function go(page){
 transition.classList.remove("play"); void transition.offsetWidth; transition.classList.add("play");
 setTimeout(()=>{nav(page);},570);
}
document.querySelectorAll(".bottom-nav [data-page]").forEach(el=>el.addEventListener("click",()=>go(el.dataset.page)));
bind();
const user=tg?.initDataUnsafe?.user;
if(user){$("avatar").textContent=(user.first_name||"S").slice(0,1).toUpperCase();}

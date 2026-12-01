const tg = window.Telegram?.WebApp;
if (tg) { tg.ready(); tg.expand(); }
const API = 'https://safqat-gaming-store.onrender.com';
const $ = id => document.getElementById(id);
const screen = $('screen'), transition = $('dragon-transition');
let current='home', me=null, busy=false;
const initData = tg?.initData || '';
const headers = {'Content-Type':'application/json','X-Telegram-Init-Data':initData};
const money = n => '₹'+Number(n||0).toFixed(2);
async function api(path,opts={}){
 const r=await fetch(API+path,{...opts,headers:{...headers,...(opts.headers||{})}});
 const d=await r.json().catch(()=>({ok:false,error:'Server response error'}));
 if(!r.ok||!d.ok) throw new Error(d.error||'Request failed'); return d;
}
function notice(msg){if(tg)tg.showAlert(msg);else alert(msg);}
function setBalance(n){const b=$('balance');if(b)b.textContent=money(n);}
async function refresh(){
 if(!initData){notice('Please Telegram bot ke OPEN DRAGON STORE button se open karein.');return;}
 try{me=await api('/api/me');setBalance(me.balance);const a=$('avatar');if(a)a.textContent=(me.user.name||'S').slice(0,1).toUpperCase();if(me.user.id===8536727781&&!document.querySelector('[data-page=admin]')){const nav=document.querySelector('.bottom-nav');const b=document.createElement('button');b.dataset.page='admin';b.innerHTML='<span>⚙</span>Admin';b.onclick=()=>go('admin');nav.appendChild(b);}}
 catch(e){console.error(e);notice(e.message);}
}
const back='<button class="back" data-page="home">← BACK TO HOME</button>';
function nav(page){current=page;document.querySelectorAll('.bottom-nav button').forEach(b=>b.classList.toggle('active',b.dataset.page===page));
 if(page==='home'){screen.innerHTML=homeHTML;bind();refresh();return;}
 const pages={
 wallet:`<div class="page">${back}<div class="eyebrow">PLAYER ACCOUNT</div><h1>My Wallet</h1><p>Your shared Telegram + Mini App wallet.</p><div class="info-card"><small class="muted">AVAILABLE BALANCE</small><br><strong id="walletBalance">${money(me?.balance)}</strong></div><button class="gold-btn" data-page="addmoney">＋ ADD MONEY</button></div>`,
 addmoney:`<div class="page">${back}<div class="eyebrow">UPI TOP-UP</div><h1>Add Money</h1><p>Scan QR, pay any amount in your UPI app, then upload payment screenshot.</p><div id="topupBox" class="info-card"><button class="gold-btn" id="getQR">GENERATE UPI QR</button></div></div>`,
 products:`<div class="page">${back}<div class="eyebrow">PREMIUM INVENTORY</div><h1>Buy Products</h1><p>Purchases debit your shared wallet. Keys deliver instantly when stock is available.</p>${renderProducts()}</div>`,
 orders:`<div class="page">${back}<div class="eyebrow">YOUR PURCHASES</div><h1>My Orders</h1>${(me?.orders||[]).map(o=>`<div class="product-card"><b>#${o.id} · ${esc(o.product)}</b><p>${esc(o.plan)} · ${money(o.amount)}</p><small>${esc(o.status)} · ${esc(o.created_at||'')}</small></div>`).join('')||'<div class="empty">No orders yet.</div>'}</div>`,
 history:`<div class="page">${back}<div class="eyebrow">ACCOUNT ACTIVITY</div><h1>Transactions</h1>${(me?.transactions||[]).map(t=>`<div class="product-card"><b>${t.transaction_type==='CREDIT'?'+':'−'}${money(t.amount)}</b><p>${esc(t.description||'')}</p><small>${esc(t.created_at||'')}</small></div>`).join('')||'<div class="empty">No transactions yet.</div>'}</div>`,
 support:`<div class="page">${back}<div class="eyebrow">WE ARE HERE TO HELP</div><h1>Customer Support</h1><p>Payment, order or key-related help.</p><div class="product-card"><h3>Telegram Support</h3><p>@Safqat007</p><a class="gold-btn" href="https://t.me/Safqat007" target="_blank">OPEN TELEGRAM ↗</a></div><div class="product-card"><h3>WhatsApp Support</h3><p>+91 95480 67627</p><a class="gold-btn" href="https://wa.me/919548067627" target="_blank">OPEN WHATSAPP ↗</a></div></div>`,
 admin:`<div class="page">${back}<div class="eyebrow">OWNER CONTROLS</div><h1>Admin Panel</h1><div class="product-card"><label>Product</label><select id="adminProduct">${Object.entries(me.products).map(([c,p])=>`<option value="${c}">${esc(p.name)}</option>`).join('')}</select><label>Plan</label><select id="adminPlan"></select><label>Keys — one per line</label><textarea id="adminKeys" rows="7" placeholder="Paste product keys here"></textarea><button class="gold-btn" id="saveKeys">UPLOAD KEYS</button><p id="keyResult"></p></div><div class="product-card"><h3>Key Stock</h3>${Object.entries(me.stock||{}).map(([c,plans])=>`<p><b>${esc(me.products[c].name)}</b><br>${Object.entries(plans).map(([pl,v])=>`${esc(pl)}: ${v.stock}`).join(' · ')}</p>`).join('')}</div></div>`
 };
 screen.innerHTML=pages[page]||pages.wallet;bind();
 if(page==='wallet')api('/api/me').then(d=>{const el=$('walletBalance');if(el)el.textContent=money(d.balance);}).catch(e=>notice(e.message));
 if(page==='addmoney')$('getQR')?.addEventListener('click',createTopup);
 if(page==='admin')setupAdmin();
}
function esc(s){return String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}
function renderProducts(){if(!me)return '<div class="empty">Loading store…</div>';return Object.entries(me.products).map(([code,p])=>`<div class="product-card"><h3>${esc(p.name)}</h3>${Object.entries(p.plans).map(([plan,price])=>{const st=me.stock?.[code]?.[plan]?.stock??0;return `<div class="plan-row"><span>${esc(plan)} · ₹${price}<small> · Stock ${st}</small></span><button data-buy="${code}|${esc(plan)}" ${st<1?'disabled':''}>${st<1?'OUT OF STOCK':'BUY'}</button></div>`}).join('')}</div>`).join('');}
function setupAdmin(){const prod=$('adminProduct'),plan=$('adminPlan');if(!prod||!plan)return;const fill=()=>{plan.innerHTML=Object.keys(me.products[prod.value].plans).map(x=>`<option>${esc(x)}</option>`).join('');};prod.onchange=fill;fill();$('saveKeys').onclick=async()=>{try{const d=await api('/api/admin/keys',{method:'POST',body:JSON.stringify({product:prod.value,plan:plan.value,keys:$('adminKeys').value})});$('keyResult').textContent=`Added ${d.added}; duplicates ${d.duplicates}; stock ${d.stock}`;$('adminKeys').value='';await refresh();}catch(e){notice(e.message);}};}
function bind(){screen.querySelectorAll('[data-page]').forEach(el=>el.addEventListener('click',()=>go(el.dataset.page)));screen.querySelectorAll('[data-buy]').forEach(el=>el.addEventListener('click',()=>buy(el.dataset.buy)));}
async function buy(value){if(busy)return;const [product,plan]=value.split('|');if(!confirm(`Confirm purchase ${product.toUpperCase()} · ${plan}?`))return;busy=true;try{const d=await api('/api/purchase',{method:'POST',body:JSON.stringify({product,plan})});notice(`Purchase successful!\nOrder #${d.order_id}\nYour Key: ${d.key}\nNew Balance: ${money(d.balance)}`);await refresh();nav('orders');}catch(e){notice(e.message);await refresh();}finally{busy=false;}}
async function createTopup(){const box=$('topupBox');if(!box)return;box.innerHTML='Generating QR…';try{const d=await api('/api/topup',{method:'POST',body:'{}'});box.innerHTML=`<h3>SCAN & PAY</h3><img src="${d.qr}" alt="UPI QR" style="display:block;width:min(260px,100%);margin:14px auto;background:#fff;padding:10px;border-radius:12px"><p><b>UPI ID:</b> ${esc(d.upi_id)}</p><p><b>Payee:</b> ${esc(d.payee)}</p><label>Amount paid (₹)</label><input id="paidAmount" type="number" min="10" max="100000" placeholder="Enter amount"><label>Payment screenshot</label><input id="proofFile" type="file" accept="image/*"><button class="gold-btn" id="submitProof">SUBMIT PAYMENT</button><small>Wallet credit only after admin verifies your UPI transaction.</small>`;$('submitProof').onclick=()=>submitProof(d.topup_id);}catch(e){box.innerHTML=`<p>${esc(e.message)}</p><button class="gold-btn" id="retryQR">TRY AGAIN</button>`;$('retryQR').onclick=createTopup;}}
async function submitProof(id){const amount=$('paidAmount').value,file=$('proofFile').files[0];if(!amount||Number(amount)<10||Number(amount)>100000)return notice('Valid amount ₹10–₹1,00,000 enter karein.');if(!file)return notice('Payment screenshot select karein.');const fd=new FormData();fd.append('amount',amount);fd.append('screenshot',file);try{const r=await fetch(`${API}/api/topup/${id}/proof`,{method:'POST',headers:{'X-Telegram-Init-Data':initData},body:fd});const d=await r.json();if(!r.ok||!d.ok)throw new Error(d.error||'Submit failed');notice(d.message);nav('wallet');}catch(e){notice(e.message);}}
function openBot(){if(tg)tg.close();else location.href='https://t.me/';}
function go(page){transition.classList.remove('play');void transition.offsetWidth;transition.classList.add('play');setTimeout(()=>nav(page),570);}
const homeHTML=screen.innerHTML;
document.querySelectorAll('.bottom-nav [data-page]').forEach(el=>el.addEventListener('click',()=>go(el.dataset.page)));
bind();refresh();

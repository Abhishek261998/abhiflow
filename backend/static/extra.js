const esc=v=>String(v??'').replace(/[&<>"']/g,c=>'&#'+c.charCodeAt(0)+';');
const ART=`<svg viewBox="0 0 120 130" width="120" fill="#ff9157" stroke="#2b2745" stroke-width="2"><path fill="none" d="M52 52c-14-14 14-18 0-34M70 52c-12-12 12-16 0-30"/><path d="M28 62h66c0 30-14 46-33 46S28 92 28 62z"/><path fill="none" d="M93 70c22-2 18 26-8 24"/><ellipse cx="61" cy="113" rx="48" ry="7"/><ellipse cx="102" cy="22" rx="10" ry="15" transform="rotate(40 102 22)"/><path fill="none" d="M110 10c-14 6-2 18-16 24"/></svg>`;
function showBill(o){$('bill')?.remove();const d=document.createElement('div');d.id='bill';
 const line=(a,b)=>`<div class="row"><span>${a}</span><span>${b}</span></div>`;
 d.innerHTML=`<div class="inv"><div class="row"><h1>${esc(o.headline)}</h1>${ART}</div>
 <p>${esc(o.address)} ${o.shop_phone?'· '+esc(o.shop_phone):''}</p>
 ${line('<b>'+esc(o.customer||'Walk-in customer')+'</b><br>'+esc(o.phone)+'<br>Date: '+o.created.replace('T',' ').slice(0,16),'Invoice Number:<br><b>'+o.number+'</b>')}<hr>
 ${line('Product Description','Price List')}<hr>
 ${o.items.map(i=>`<div class="row"><span>${esc(i.name)} × ${i.qty}</span><i></i><span>${m(i.price*i.qty)}</span></div>`).join('')}<hr>
 ${line('Subtotal',m(o.subtotal))}${o.discount?line('Discount','−'+m(o.discount)):''}${line('Tax',m(o.tax))}
 <h3>${line('Total ('+o.payment.toUpperCase()+')',m(o.total))}</h3><p>${esc(o.footer)}</p>
 <div class="row"><div><h2 style="font-family:Poppins,sans-serif;margin:0">${esc(o.shop_name)}</h2>${esc(o.handle)}<br><small>${o.order_type} · ${esc(o.cashier)}</small></div>
 <div class="qr" style="text-align:center">${o.qr}<br><small>${o.qr_label}</small></div></div></div>
 ${o.upi_qr?`<div class="qr" style="text-align:center">${o.upi_qr}<br>Scan to pay by UPI</div>`:""}<div class="acts"><button onclick="sendBill(${o.id})">Send to number</button><button onclick="window.print()">Print / Save PDF</button><button onclick="$('bill').remove()">Close</button></div>`;
 document.body.appendChild(d)}
async function openBill(id){showBill(await api('/orders/'+id))}
const F=[['shop_name','Shop name'],['tax_percent','Tax %'],['address','Address'],['shop_phone','Phone'],['upi_id','UPI ID (for QR)'],['handle','@username'],['headline','Bill headline'],['footer','Footer note'],['offer_text','Offer message (every 5 days)']];
function settingsCard(){return `<div class="card"><h4>Shop & bill settings</h4>${F.map(([k,l])=>`<p><label>${l}<br><input id="s_${k}" value="${esc(S[k])}" style="width:320px"></label></p>`).join('')}<button onclick="sset()">Save</button></div>`}
async function sset(){try{await api('/settings','PUT',Object.fromEntries(F.map(([k])=>[k,$('s_'+k).value])));S=await api('/settings');$('shop').textContent='☕ '+S.shop_name;alert('Saved')}catch(e){alert('Check the values: shop name required, tax 0-100')}}
const iso=back=>{const d=new Date();d.setDate(d.getDate()-back);return d.toLocaleDateString('en-CA')};
async function dash(a=iso(0),b=a){const q=`?start=${a}&end=${b}`,[d,L]=await Promise.all([api('/dashboard'+q),api('/orders'+q)]);
 const max=Math.max(1,...d.daily.map(x=>x.total));
 const kpi=(l,k,f=m)=>`<div>${l}<b>${f(d[k])}</b><small>Previous period: ${f(d.previous[k])}</small></div>`;
 const table=(t,rows)=>`<div class="card" style="overflow-x:auto"><h4>${t}</h4><table>${rows.join('')||'<tr><td>No sales'}</table></div>`;
 $('main').innerHTML=`<div class="card">${[['Today',0,0],['Yesterday',1,1],['Last 7 days',6,0],['Last 30 days',29,0]].map(([l,x,y])=>`<button class="g" onclick="dash(iso(${x}),iso(${y}))">${l}</button> `).join('')}
 <p>From <input type="date" id="da" value="${d.start}"> To <input type="date" id="db" value="${d.end}"> <button onclick="dash($('da').value,$('db').value)">Show</button> <a href="/api/export/orders.csv${q}&token=${T}">Download CSV</a></p></div>
 <div class="kpi">${kpi('Orders','orders',String)}${kpi('Net sales','net')}${kpi('Total with tax','total')}${kpi('Avg order','avg')}</div><br>
 ${table('Day-wise sales',d.daily.map(x=>`<tr><td>${x.day}<td>${x.orders} orders<td style="width:45%"><div style="height:10px;background:var(--ac);width:${x.total/max*100}%"></div><td>${m(x.total)}`))}
 ${table('Top items',d.top_items.map(t=>`<tr><td>${esc(t.name)}<td>${t.qty}<td>${m(t.revenue)}`))}
 ${table('Payment mix',d.payment_mix.map(t=>`<tr><td>${t.payment}<td>${t.orders} orders<td>${m(t.amount)}`))}
 ${table('Bills',L.map(o=>`<tr><td>${o.number}<td>${o.created.slice(11,16)}<td>${esc(o.customer)}<td>${m(o.total)}<td><button class="g" onclick="openBill(${o.id})">View / Print</button>`))}
 <div class="card"><h4>Low stock (now)</h4>${d.low_stock.map(l=>`<div class="low">${esc(l.name)}: ${l.stock} ${esc(l.unit)}</div>`).join('')||'All stocked ✅'}</div>`}

/* ===== v3: AI suggestions, AI hub, customers ===== */
function sug(){const el=$('sug');if(!el)return;const ids=Object.keys(cart).map(Number);if(!ids.length){el.innerHTML='';return}
 const sc={};ids.forEach(i=>(PAIRS.pairs[i]||[]).forEach((y,r)=>sc[y]=(sc[y]||0)+10-r));PAIRS.best.forEach((y,r)=>sc[y]=(sc[y]||0)+4-r);
 const pick=Object.keys(sc).map(Number).filter(y=>!ids.includes(y)&&P.some(p=>p.id==y)).sort((a,b)=>sc[b]-sc[a]).slice(0,3);
 el.innerHTML=pick.length?`<small style="color:var(--mut)">✨ Suggest to customer</small><br>${pick.map(y=>{const p=P.find(x=>x.id==y);return`<span class="chip" onclick="add(${y})">+ ${esc(p.name)}</span>`}).join('')}`:''}
async function ai(){const d=await api('/ai/insights');const mx=Math.max(1,...d.forecast.map(x=>x.pred)),hm=Math.max(1,...d.hourly.map(x=>x.n));
 const empty=!d.top.length;
 $('main').innerHTML=`${empty?`<div class="card ai"><b>No sales history yet.</b> AI learns from your orders. <button onclick="seed()">Load 30 days demo data</button></div>`:''}
 <div class="kpi"><div>Last 7 days<b>${m(d.last7)}</b><small>${d.trend>=0?'▲':'▼'} ${Math.abs(d.trend)}% vs previous</small></div><div>Next 7 days (forecast)<b>${m(d.forecast.reduce((a,x)=>a+x.pred,0))}</b><small>weekday-pattern model</small></div></div><br>
 <div class="card ai"><h4>✨ Smart insights</h4>${d.tips.map(t=>`<div class="tip ${t.t}">${esc(t.m)}</div>`).join('')||'<i>Insights appear once you have a few days of sales.</i>'}</div>
 <div class="card ai"><h4>💬 Ask AbhiFlow AI</h4><div id="chat"></div><p><input id="q" placeholder="e.g. What should I reorder?" style="width:70%" onkeydown="if(event.key=='Enter')askAI()"> <button onclick="askAI()">Ask</button></p>
 ${['Top sellers?','Forecast next week','What to reorder?','Peak hours?'].map(s=>`<span class="chip" onclick="$('q').value='${s}';askAI()">${s}</span>`).join('')}</div>
 <div class="card"><h4>📈 7-day forecast</h4>${d.forecast.map(f=>`<div style="display:flex;gap:10px;align-items:center;margin:6px 0"><span style="width:40px">${f.label}</span><div class="bar" style="width:${f.pred/mx*60}%"></div><span>${m(f.pred)}</span></div>`).join('')}</div>
 <div class="card"><h4>⏰ Hourly demand (30 days)</h4><div style="display:flex;align-items:flex-end;gap:4px;height:110px">${d.hourly.map(h=>`<div title="${h.n} orders" style="flex:1;text-align:center;font-size:10px"><div class="bar" style="height:${h.n/hm*90}px"></div>${h.h}</div>`).join('')}</div></div>
 <div class="card" style="overflow-x:auto"><h4>📦 Smart reorder</h4><table><tr><th>Item<th>Stock<th>Use/day<th>Days left<th>Suggested order</tr>${d.stock.map(i=>`<tr><td>${esc(i.name)}<td>${i.stock} ${esc(i.unit)}<td>${i.per_day}<td class="${i.days_left!=null&&i.days_left<3?'low':''}">${i.days_left??'–'}<td>${i.order_qty?i.order_qty+' '+esc(i.unit):'OK'}`).join('')}</table></div>`}
async function askAI(){const q=$('q').value.trim();if(!q)return;const c=$('chat');c.innerHTML+=`<div class="bub u">${esc(q)}</div>`;$('q').value='';
 try{const r=await api('/ai/ask','POST',{question:q});c.innerHTML+=`<div class="bub a">${esc(r.answer)}<br><small style="color:var(--mut)">${r.engine==='claude'?'Claude':'Built-in analytics'}</small></div>`}catch(e){c.innerHTML+=`<div class="bub a">${esc(e.message)}</div>`}}
async function seed(){await api('/demo/seed','POST');ai()}
async function cust(){const L=await api('/customers');$('main').innerHTML=`<div class="card" style="overflow-x:auto"><h3>Customers & loyalty</h3><p style="color:var(--mut)">Built automatically from bills with a customer name. 1 point per ₹10 spent.</p>
 <table><tr><th>Name<th>Phone<th>Visits<th>Spent<th>Points<th>Tier</tr>${L.map(c=>`<tr><td>${esc(c.name)}<td>${esc(c.phone)}<td>${c.visits}<td>${m(c.spent)}<td>${c.points}<td><span class="badge ${c.tier}">${c.tier}</span>`).join('')||'<tr><td>No customers yet — add a name when billing.'}</table></div>`}

"""Dashboard and live traffic."""
from fastapi import APIRouter, Depends
from app.db import pool
from app.auth.deps import ui_auth
from app.ui.theme import hero_art
from app.ui.components import page, tbl, e, st

router = APIRouter()

@router.get("/", dependencies=[Depends(ui_auth)])
def dash():
    with pool.connection() as c:
        q = lambda s: c.execute(s).fetchone()["v"] or 0
        cards = [("Messages", q("select count(*) v from messages")), ("Last hour", q("select count(*) v from messages where ts>now()-interval '1 hour'")), ("Inbound", q("select count(*) v from messages where direction='IN'")), ("Outbound", q("select count(*) v from messages where direction='OUT'")), ("Admin revenue", f"${q('select sum(admin_revenue) v from messages'):.3f}"), ("Supplier cost", f"${q('select sum(cost) v from messages'):.3f}"), ("Numbers", q("select count(*) v from numbers")), ("Clients", q("select count(*) v from clients"))]
        rows = c.execute("select m.*,cl.name client_name,s.name supplier_name from messages m left join clients cl on cl.id=m.client_id left join suppliers s on s.name=m.via order by m.id desc limit 10").fetchall()
    hero='<section class=hero><div><p class=eyebrow>Operations overview</p><h2>Messaging, in focus.</h2><p>Live routing performance, client delivery and revenue at a glance.</p></div>'+hero_art()+'</section>'
    return page(hero+"<div class=cards>" + "".join(f"<div class=card><h3>{a}</h3><p>{e(b)}</p></div>" for a, b in cards) + "</div><h2>Live traffic</h2>" + tbl(["Time", "Dir", "Client", "Supplier / Via", "From", "To", "Body", "Status", "Admin revenue", "Client payout"], [(m["ts"].strftime("%H:%M:%S"), e(m["direction"]), e(m["client_name"] or "Unassigned"), e(m["supplier_name"] or m["via"] or "-"), e(m["src"]), e(m["dst"]), e(m["body"][:60]), st(m["status"]), f"${m['admin_revenue']:.4f}", f"${m['client_payout']:.4f}") for m in rows]) + "<script>setTimeout(()=>location.reload(),5000)</script>")
@router.get("/ui/feed", dependencies=[Depends(ui_auth)])
def feed(since: int = 0):
    with pool.connection() as c:
        rows = c.execute("select m.id,m.ts,m.direction,m.src,m.dst,left(m.body,80) body,m.status,m.via,coalesce(cl.name,'Unassigned') client_name,coalesce(s.name,m.via,'-') supplier_name,m.admin_revenue,m.client_payout from messages m left join clients cl on cl.id=m.client_id left join suppliers s on s.name=m.via where m.id>%s order by m.id desc limit 100", (since,)).fetchall()
        tot = c.execute("select count(*) filter (where ts>now()-interval '60 seconds') last60, count(*) filter (where ts>now()-interval '5 seconds') last5, count(*) total from messages").fetchone()
    return {"rows": [{**r, "ts": r["ts"].strftime("%H:%M:%S"), "direction":e(r["direction"]), "status":e(r["status"]), "client_name":e(r["client_name"]), "supplier_name":e(r["supplier_name"])} for r in rows], "last60": tot["last60"], "last5": tot["last5"], "total": tot["total"]}
@router.get("/live", dependencies=[Depends(ui_auth)])
def live():
    return page("""<section class=hero><div><p class=eyebrow>Streaming message feed</p><h2>Live traffic</h2><p>Every message mapped to its client and supplier source.</p></div>"""+hero_art()+"""</section><div class=cards><div class=card><h3>Total</h3><p id=t>0</p></div><div class=card><h3>Last 60s</h3><p id=m>0</p></div><div class=card><h3>Msgs/sec (5s avg)</h3><p id=r>0</p></div></div>
<table><thead><tr><th>Time</th><th>Dir</th><th>Client</th><th>Supplier / Via</th><th>From</th><th>To</th><th>Body</th><th>Status</th><th>Admin revenue</th><th>Client payout</th></tr></thead><tbody id=b></tbody></table>
<script>let last=0;const esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
(async()=>{const d=await(await fetch('/ui/feed?since=0')).json();document.getElementById('t').textContent=d.total;document.getElementById('m').textContent=d.last60;document.getElementById('r').textContent=(d.last5/5).toFixed(1);const b=document.getElementById('b');for(const m of d.rows.reverse()){last=Math.max(last,m.id);const tr=document.createElement('tr');const badge=m.status=='DELIVERED_OVER_LIMIT'?'<span class="warn">OVER LIMIT · CLIENT $0</span>':`<span class="${m.status=='DELIVERED'||m.status=='SENT'?'ok':'bad'}">${esc(m.status)}</span>`;tr.innerHTML=`<td>${esc(m.ts)}</td><td>${esc(m.direction)}</td><td>${esc(m.client_name)}</td><td>${esc(m.supplier_name)}</td><td>${esc(m.src)}</td><td>${esc(m.dst)}</td><td>${esc(m.body)}</td><td>${badge}</td><td>$${Number(m.admin_revenue).toFixed(4)}</td><td>$${Number(m.client_payout).toFixed(4)}</td>`;b.prepend(tr)}})();
async function tick(){try{const d=await (await fetch('/ui/feed?since='+last)).json();document.getElementById('t').textContent=d.total;document.getElementById('m').textContent=d.last60;document.getElementById('r').textContent=(d.last5/5).toFixed(1);const b=document.getElementById('b');for(const m of d.rows.reverse()){last=Math.max(last,m.id);const tr=document.createElement('tr');const badge=m.status=='DELIVERED_OVER_LIMIT'?'<span class="warn">OVER LIMIT · CLIENT $0</span>':`<span class="${m.status=='DELIVERED'||m.status=='SENT'?'ok':'bad'}">${esc(m.status)}</span>`;tr.innerHTML=`<td>${esc(m.ts)}</td><td>${esc(m.direction)}</td><td>${esc(m.client_name)}</td><td>${esc(m.supplier_name)}</td><td>${esc(m.src)}</td><td>${esc(m.dst)}</td><td>${esc(m.body)}</td><td>${badge}</td><td>$${Number(m.admin_revenue).toFixed(4)}</td><td>$${Number(m.client_payout).toFixed(4)}</td>`;b.prepend(tr);}while(b.rows.length>200)b.deleteRow(-1);document.getElementById('dot')?.style.setProperty('color','#4ade80')}catch(e){}}tick();setInterval(tick,1000)</script>""")

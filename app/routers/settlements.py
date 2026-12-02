"""Settlements API and page."""
from datetime import date, timedelta
from decimal import Decimal
from fastapi import APIRouter, Depends, HTTPException
from app.db import pool
from app.auth.deps import admin, ui_auth
from app.services.settlements import settlement_window
from app.ui.theme import hero_art
from app.ui.components import page, e

router = APIRouter()

@router.get("/api/settlements/preview",dependencies=[Depends(admin)])
def settlement_preview(client_id: int, period: str="weekly", from_date: date|None=None, to_date: date|None=None):
    default_from,default_to=settlement_window(period)
    start=from_date or default_from; end=to_date or default_to
    if start>end: raise HTTPException(400,"from_date must not be after to_date")
    with pool.connection() as c:
        cl=c.execute("select id,name,payout_rate,payout_period from clients where id=%s",(client_id,)).fetchone()
        if not cl: raise HTTPException(404,"client not found")
        accrued=c.execute("select count(*) sms_count,coalesce(sum(client_payout),0) earnings,coalesce(sum(admin_revenue-cost),0) admin_profit from messages where client_id=%s and direction='IN' and status in ('DELIVERED','DELIVERED_OVER_LIMIT') and ts::date >= %s and ts::date < %s",(client_id,start,end if period=="weekly" else end+timedelta(days=1))).fetchone()
        settled=c.execute("select coalesce(sum(amount),0) paid from settlements where client_id=%s and from_date=%s and to_date=%s and status='paid'",(client_id,start,end)).fetchone()["paid"]
    unpaid=max(Decimal(accrued["earnings"])-Decimal(settled),Decimal(0))
    return {"client_id":client_id,"client":cl["name"],"period":period,"from_date":str(start),"to_date":str(end),"sms_count":accrued["sms_count"],"earnings":float(accrued["earnings"]),"settled":float(settled),"unpaid":float(unpaid),"admin_profit":float(accrued["admin_profit"])}
@router.get("/api/settlements",dependencies=[Depends(admin)])
def settlement_history(client_id: int):
    with pool.connection() as c: return c.execute("select id,client_id,from_date,to_date,amount,currency,status,admin_id,created_at from settlements where client_id=%s order by created_at desc,id desc",(client_id,)).fetchall()
@router.post("/api/settlements",dependencies=[Depends(admin)])
def mark_settled(client_id: int,period: str="weekly",from_date: date|None=None,to_date: date|None=None,admin_id: str|None=None):
    preview=settlement_preview(client_id,period,from_date,to_date)
    if preview["unpaid"]<=0: raise HTTPException(400,"no unpaid amount for this date range")
    with pool.connection() as c:
        row=c.execute("insert into settlements(client_id,from_date,to_date,amount,currency,admin_id,status) values(%s,%s,%s,%s,'USD',%s,'paid') returning id,client_id,from_date,to_date,amount,currency,status,admin_id,created_at",(client_id,preview["from_date"],preview["to_date"],preview["unpaid"],admin_id)).fetchone()
    return row
@router.get("/settlements",dependencies=[Depends(ui_auth)])
def settlements_page():
    with pool.connection() as c:
        clients_rows=c.execute("select id,name,payout_rate,payout_period from clients order by name").fetchall()
    options="".join(f'<option value="{r["id"]}">{e(r["name"])}</option>' for r in clients_rows)
    return page(f"""<section class=hero><div><p class=eyebrow>Client payout tracking</p><h2>Settlements</h2><p>Review unpaid earnings, record payouts and check paid history. Weekly admin reporting follows Friday to Friday.</p></div>{hero_art()}</section>
<form id=filters><label>Client <select id=cid>{options}</select></label><label>Period <select id=period><option value=daily>Daily</option><option value=weekly selected>Weekly</option><option value=monthly>Monthly</option></select></label><button type=submit>Refresh preview</button></form><div id=summary class=cards></div><button id=pay>Mark displayed amount paid</button><h2>Paid history</h2><div id=history></div><script>
const $=id=>document.getElementById(id);async function refresh(){{let cid=$('cid').value,p=$('period').value;if(!cid){{$('summary').innerHTML='<div class=card><h3>No clients</h3><p>—</p></div>';return}}let d=await(await fetch(`/api/settlements/preview?client_id=${{cid}}&period=${{p}}`)).json();$('summary').innerHTML=[['Date range',d.from_date+' → '+d.to_date],['Messages',d.sms_count],['Earnings', '$'+Number(d.earnings).toFixed(4)],['Already paid', '$'+Number(d.settled).toFixed(4)],['Unpaid', '$'+Number(d.unpaid).toFixed(4)],['Admin profit', '$'+Number(d.admin_profit).toFixed(4)]].map(x=>`<div class=card><h3>${{x[0]}}</h3><p>${{x[1]}}</p></div>`).join('');$('pay').disabled=Number(d.unpaid)<=0;let h=await(await fetch('/api/settlements?client_id='+cid)).json();$('history').innerHTML=h.length?`<table><tr><th>Paid at</th><th>Period</th><th>Amount</th><th>Status</th></tr>${{h.map(x=>`<tr><td>${{new Date(x.created_at).toLocaleString()}}</td><td>${{x.from_date}} → ${{x.to_date}}</td><td>${{x.currency}} ${{Number(x.amount).toFixed(4)}}</td><td><span class=ok>${{x.status}}</span></td></tr>`).join('')}}</table>`:'<p>No paid settlements yet.</p>'}}$('filters').onsubmit=e=>{{e.preventDefault();refresh()}};$('cid').onchange=refresh;$('period').onchange=refresh;$('pay').onclick=async()=>{{let u='/api/settlements?client_id='+$('cid').value+'&period='+$('period').value;let r=await fetch(u,{{method:'POST'}});if(!r.ok)alert(await r.text());refresh()}};refresh();</script>""")

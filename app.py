# -*- coding: utf-8 -*-
"""Job Dashboard / Resource Monitor - rebuilt clean Flask application."""
from __future__ import annotations

import uuid
import collections
import hashlib
import json
import os
import re
import time
import threading
from datetime import datetime, timedelta
from io import BytesIO
from pathlib import Path
from urllib.parse import quote
from zoneinfo import ZoneInfo

import pandas as pd
from flask import Flask, render_template, request, redirect, jsonify, flash, send_file, g, make_response
from werkzeug.utils import secure_filename

import network_map as nm
import accounts as acc
import team_done as td

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "change-this-secret-key")

# Monthly Report is a separate app; unset = its menu entries stay hidden.
MONTHLY_REPORT_URL = os.environ.get("MONTHLY_REPORT_URL", "")


@app.context_processor
def inject_links():
    return {"monthly_report_url": MONTHLY_REPORT_URL, "current_user": getattr(g, "user", None)}

# ---------------------------------------------------------------- sign-in (accounts.py)
# Every page needs a signed-in user; /login, static files and /health stay open.
OPEN_PATHS = ("/login", "/logout", "/static/", "/health", "/favicon.ico")
LOGIN_FAILS = {}

def _https():
    return request.is_secure or request.headers.get("X-Forwarded-Proto", "") == "https"

def _wants_json():
    return request.path.startswith(("/api/", "/admin/api/")) or request.method != "GET" or \
        request.accept_mimetypes.best == "application/json"

@app.before_request
def require_login():
    g.user = acc.current_user(request.cookies.get(acc.SESSION_COOKIE))
    if request.path.startswith(OPEN_PATHS) or g.user:
        if request.path.startswith("/admin") and (not g.user or g.user["role"] != "admin"):
            return (jsonify(success=False, message="เฉพาะผู้ดูแลระบบ"), 403) if _wants_json() else redirect("/")
        return None
    if _wants_json():
        return jsonify(success=False, message="กรุณาเข้าสู่ระบบ", login=True), 401
    nxt = request.full_path if request.query_string else request.path
    return redirect("/login?next=" + quote(nxt))

def _safe_next(v):
    v = str(v or "/")
    return v if v.startswith("/") and not v.startswith("//") else "/"

@app.route("/login", methods=["GET", "POST"])
def login_page():
    nxt = _safe_next(request.values.get("next"))
    if request.method == "GET":
        if g.user:
            return redirect(nxt)
        return render_template("login.html", next=nxt, error=("เซสชันสิ้นสุดแล้ว กรุณาเข้าสู่ระบบอีกครั้ง" if request.args.get("expired") == "1" else None), other=None, username="")
    ip, now_ts = client_ip(), time.time()
    fails = [t for t in LOGIN_FAILS.get(ip, []) if now_ts - t < 900]
    username = request.form.get("username", "")
    if len(fails) >= 10:
        return render_template("login.html", next=nxt, error="ใส่รหัสผิดหลายครั้ง ลองใหม่ใน 15 นาที", other=None, username=username), 429
    device_id = request.cookies.get(acc.DEVICE_COOKIE) or acc.secrets.token_urlsafe(16)
    try:
        token = acc.login(username, request.form.get("password", ""), device_id,
                          request.headers.get("User-Agent", ""), ip)
    except acc.LoginError as e:
        if e.other_device is None:
            LOGIN_FAILS[ip] = fails + [now_ts]
        other = None
        if e.other_device:
            seen = datetime.fromtimestamp(e.other_device["last_seen"], TZ).strftime("%d/%m/%Y %H:%M")
            other = {"label": e.other_device["label"], "seen": seen}
        resp = make_response(render_template("login.html", next=nxt, error=e.message, other=other, username=username), 401)
        resp.set_cookie(acc.DEVICE_COOKIE, device_id, max_age=3 * 365 * 86400, httponly=True, samesite="Lax", secure=_https())
        return resp
    LOGIN_FAILS.pop(ip, None)
    resp = redirect(nxt)
    resp.set_cookie(acc.SESSION_COOKIE, token, max_age=365 * 86400, httponly=True, samesite="Lax", secure=_https())
    resp.set_cookie(acc.DEVICE_COOKIE, device_id, max_age=3 * 365 * 86400, httponly=True, samesite="Lax", secure=_https())
    return resp

@app.route("/logout", methods=["GET", "POST"])
def logout_page():
    acc.logout(request.cookies.get(acc.SESSION_COOKIE))
    resp = redirect("/login")
    resp.delete_cookie(acc.SESSION_COOKIE)
    return resp

_OSP_UI = r'''<style>
html.ospMenu body{--ospWidth:292px;--rail:var(--ospWidth)!important;box-sizing:border-box;padding-left:var(--ospWidth)!important;min-width:0}
html.ospMenu.ospSmall body{--ospWidth:62px}
html.ospMenu :is(#dashboard-side,#teamNav,#openMenu,.ab-nav){display:none!important}
html.ospHome body .shell{display:block;max-width:none}
html.ospTeam .mintMain,html.ospTeam .panel .table-wrap,html.ospTeam .panel table{max-width:none!important;width:100%}
@media(min-width:1331px){html.ospTeam.ospMenu body{grid-template-columns:minmax(0,1fr) clamp(184px,13vw,250px)!important;gap:12px}}
#ospRail{--bg:#fff;--wash:#f6faf3;--ink:#365827;--icon:#56832b;--chip:#ebf5df;--border:#d9e5d6;position:fixed;inset:9px auto 9px 9px;z-index:1001;width:272px;max-width:calc(100vw - 18px);padding:10px;overflow:auto;background:var(--bg);border:1px solid var(--border);border-radius:15px;box-shadow:0 3px 14px #152d2310;font:600 14px/1.25 "IBM Plex Sans Thai",Tahoma,sans-serif;color:var(--ink);scrollbar-width:thin;text-align:left}
#ospRail,#ospRail *{box-sizing:border-box}
#ospRail .ospWfm{--wash:#edf7ff;--ink:#145784;--icon:#1872ae;--chip:#d8eeff;color:var(--ink)}
:is(.night,.dark,[data-theme=dark],[data-theme=night],[data-team-theme=night]) #ospRail{--bg:#142d29;--wash:#203c34;--ink:#d6edcc;--icon:#b9df8e;--chip:#324f40;--border:#36534a}
:is(.night,.dark,[data-theme=dark],[data-theme=night],[data-team-theme=night]) #ospRail .ospWfm{--wash:#163950;--ink:#d1eeff;--icon:#8dd1ff;--chip:#254764}
#ospRail .ospHead{display:flex;align-items:center;justify-content:space-between;margin:0 3px 8px 9px;font-size:17px}
#ospRail .ospHead a{color:inherit;text-decoration:none;font-weight:700}
#ospRail #ospFold{width:32px;height:32px;padding:4px;background:transparent;color:inherit;border:0;font:22px/1 sans-serif;cursor:pointer}
#ospRail .ospGroup{display:grid;gap:5px;grid-template-columns:minmax(0,1fr)}
#ospRail .ospGroup a,#ospRail .ospGroup a>div{display:flex;align-items:center;gap:7px;min-width:0}
#ospRail .ospGroup a{min-height:46px;padding:5px 6px;border:1px solid transparent;border-radius:9px;background:var(--wash);color:var(--ink);text-decoration:none;font:inherit}
#ospRail .ospGroup a:is(:hover,[aria-current]){border-color:var(--icon);box-shadow:inset 3px 0 var(--icon)}
#ospRail .ospGroup a:after{content:'›';margin-left:auto;color:var(--icon)}
#ospRail .ospGroup a[target]:after{content:'↗'}
#ospRail .ospIcon{display:grid;place-items:center;border-radius:9px;background:var(--chip);color:var(--icon);width:32px;height:32px;flex:none}
#ospRail svg{width:19px;height:19px;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}
#ospRail .ospLabel{font:inherit;white-space:normal}
#ospRail .ospWfmTitle{display:flex;align-items:center;gap:10px;border-left:5px solid currentColor;padding-left:9px;margin:15px 6px 9px;font-size:16px;font-weight:800}
#ospRail .ospWfmTitle:after{content:'';height:1px;background:currentColor;opacity:.22;flex:1}
#ospRail .osp-live{flex:none;width:auto;min-width:30px;padding:4px 6px}
.ospSmall #ospRail{width:43px;height:44px;padding:5px;overflow:hidden}
.ospSmall #ospRail .ospHead{margin:0}
.ospSmall #ospRail :is(.ospHead a,.ospLinks){display:none}
@media(max-width:1050px){html.ospMenu body{--ospWidth:60px}}
@media print{ #ospRail{display:none}html.ospMenu body{padding-left:0!important}}
#ospRail#ospRail .ospTools{--wash:#f4edff!important;--ink:#552985!important;--icon:#7840b6!important;--chip:#e7d8ff!important;--chosen:#dfccff!important;color:var(--ink)!important}
:is(.night,.dark,[data-theme=dark],[data-theme=night],[data-team-theme=night],[data-jm=dark],[data-mode=dark],[data-bs-theme=dark]) #ospRail#ospRail .ospTools{--wash:#342648!important;--ink:#e9dcff!important;--icon:#c7a6ff!important;--chip:#49355e!important;--chosen:#533d73!important;color:var(--ink)!important}
#ospRail#ospRail .ospWfm:not(.ospTools){--wash:#e7f5ff!important;--ink:#10517f!important;--icon:#116ca7!important;--chip:#cfeaff!important;--chosen:#bfe3ff!important;color:var(--ink)!important}
:is(.night,.dark,[data-theme=dark],[data-theme=night],[data-team-theme=night],[data-jm=dark],[data-mode=dark],[data-bs-theme=dark]) #ospRail#ospRail .ospWfm:not(.ospTools){--wash:#163750!important;--ink:#d6efff!important;--icon:#88d4ff!important;--chip:#224b6b!important;--chosen:#26597b!important;color:var(--ink)!important}
#ospRail#ospRail .ospWfm .ospWfmTitle{color:var(--ink)!important}
#ospRail#ospRail .ospWfm .ospCard{background:var(--wash)!important;color:var(--ink)!important}
#ospRail#ospRail .ospWfm .ospCard:is(:hover,[aria-current],:focus-visible){background:var(--chosen)!important;border-color:var(--icon)!important;box-shadow:inset 3px 0 var(--icon)!important}
#ospRail#ospRail .ospWfm .ospIcon{background:var(--chip)!important;color:var(--icon)!important}
#ospRail#ospRail .ospWfm button.osp-live{background:var(--chip)!important;color:var(--ink)!important;border-color:var(--chosen)!important}
#ospRail#ospRail .ospWfm button.osp-live:before{background:var(--icon)!important}
</style>
<aside id="ospRail" aria-label="เมนูหลัก">
<div class="ospHead"><a href="/" title="กลับหน้าแรก"><svg style="vertical-align:middle;margin-right:6px" viewBox="0 0 24 24" aria-hidden="true"><path d="M3 11L12 3l9 8v10h-6v-7H9v7H3Z"/></svg>เมนูหลัก</a><button type="button" id="ospFold" aria-controls="ospLinks">☰</button></div>
<div class="ospLinks" id="ospLinks"><div class="ospGroup">
<a class="ospCard" href="/dashboard" title="Status Team AIS — สถานะทีม จำนวนงาน และข้อมูลติดต่อ"><div><div class="ospIcon"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c1-3.5 3.5-5.5 6.5-5.5s5.5 2 6.5 5.5"/><path d="M16 4.5a3.5 3.5 0 0 1 0 7M18 14.8c1.8.8 3 2.6 3.5 5.2"/></svg></div><div class="ospLabel">Status Team AIS</div></div></a>
<a class="ospCard" href="/status_team_3bb" title="Status Team 3BB — ทีมและงาน 3BB"><div><div class="ospIcon"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c1-3.5 3.5-5.5 6.5-5.5s5.5 2 6.5 5.5"/><path d="M16 4.5a3.5 3.5 0 0 1 0 7M18 14.8c1.8.8 3 2.6 3.5 5.2"/></svg></div><div class="ospLabel">Status Team 3BB</div></div></a>
<a class="ospCard" href="{{ '/job_3bb' if network == '3bb' else '/job_monitor' }}" title="Job Monitor — ติดตามงานตามระบบและพื้นที่"><div><div class="ospIcon"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8 6h13M8 12h13M8 18h13M3.5 6h.01M3.5 12h.01M3.5 18h.01"/></svg></div><div class="ospLabel">Job Monitor</div></div></a>
<a class="ospCard" href="/all_jobs?network={{ network }}" title="All Jobs — ค้นหางานค้างทุก Sub System"><div><div class="ospIcon"><svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/></svg></div><div class="ospLabel">All Jobs</div></div></a>
<a class="ospCard" href="/map" title="Job Map — แผนที่งานและสถานะรายโซน"><div><div class="ospIcon"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 7l6-3 6 3 6-3v13l-6 3-6-3-6 3V7Z"/><path d="M9 4v13M15 7v13"/></svg></div><div class="ospLabel">Job Map</div></div></a>
<a class="ospCard" href="/resource_monitor" title="Resource Monitor — ตรวจสอบงานและทีมรายช่วงเวลา"><div><div class="ospIcon"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg></div><div class="ospLabel">Resource Monitor</div></div></a>
<a class="ospCard" href="/daily_osp_remain" title="Daily Job OSP Remain — สรุปแนวโน้มงานค้างรายวัน"><div><div class="ospIcon"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 20h18"/><path d="m4 16 5-5 4 3 7-7"/><path d="M15 7h5v5"/></svg></div><div class="ospLabel">Daily Job OSP Remain</div></div></a>
<a class="ospCard" href="/team_done" title="Team Done — งานที่ปิดแล้วแยกตามทีมและบริษัท"><div><div class="ospIcon"><svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="3" width="18" height="18" rx="3"/><path d="m8 12 3 3 5-6"/></svg></div><div class="ospLabel">Team Done</div></div></a>
{% if monthly_report_url %}<a class="ospCard" href="{{ monthly_report_url }}" title="Monthly Report — รายงานผลการทำงานรายเดือน"><div><div class="ospIcon"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 3h8l4 4v14H6z"/><path d="M14 3v4h4M9 12h6M9 16h6"/></svg></div><div class="ospLabel">Monthly Report</div></div></a>{% endif %}
</div><div class="ospWfm ospTools"><div class="ospWfmTitle">Tools</div><div class="ospGroup">
<a class="ospCard" href="/fbb_gpon" target="_blank" rel="noopener noreferrer" aria-label="FBB GPON (เปิดในแท็บใหม่)" title="FBB GPON — คำนวณ Loss และ Power สาย OFC"><div><div class="ospIcon"><svg viewBox="0 0 24 24" aria-hidden="true"><rect x="4" y="2" width="16" height="20" rx="3"/><path d="M7 6h10v3H7zM7 13h2m2 0h2m2 0h2M7 17h2m2 0h2m2 0h2"/></svg></div><div class="ospLabel">FBB GPON</div></div></a>
<a class="ospCard" href="/site_to_site" target="_blank" rel="noopener noreferrer" aria-label="Site to Site (เปิดในแท็บใหม่)" title="Site to Site — ค้นหาพิกัดและดูเส้นทางระหว่างไซต์ A และ B"><div><div class="ospIcon"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="5" cy="6" r="3"/><circle cx="19" cy="18" r="3"/><path d="M8 6h9a3 3 0 0 1 0 6H7a3 3 0 0 0 0 6h9"/></svg></div><div class="ospLabel">Site to Site</div></div></a>
<a class="ospCard" href="https://osp-waive-ai.onrender.com/" target="_blank" rel="noopener noreferrer" aria-label="OSP Waive AI (เปิดในแท็บใหม่)" title="OSP Waive AI — ตรวจสอบและวิเคราะห์การ Waive งาน OSP"><div><div class="ospIcon"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M14 2H5v20h14V7l-5-5v5h5M8 14l3 3 5-6"/></svg></div><div class="ospLabel">OSP Waive AI</div></div></a>
<a class="ospCard" href="/job_history" title="Job History — ค้นหาประวัติการซ่อม"><div><div class="ospIcon"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 3h8l4 4v14H6z"/><path d="M14 3v4h4M9 12h6M9 16h6"/></svg></div><div class="ospLabel">Job History</div></div></a>
</div></div><div class="ospWfm"><div class="ospWfmTitle">WFM</div><div class="ospGroup">
<a class="ospCard" href="/job_follow_up?network={{ network }}" title="Job Follow-up"><div><div class="ospIcon"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 21V4h14l-3 5 3 5H5"/></svg></div><div class="ospLabel">Job Follow-up</div></div></a>
<a class="ospCard" href="/job_remain_all" title="Job Remain All — สรุปงานค้าง งานเข้า และงานที่ปิดตามกลุ่มและ Priority"><div><div class="ospIcon"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 20v-8h3v8zM11 20V3h3v17zM18 20V8h3v12z"/></svg></div><div class="ospLabel">Job Remain All</div></div></a>
<a class="ospCard" href="/shift_transfer" title="Shift Transfer — ส่งมอบงานกะ AM / PM และติดตาม Critical SLA"><div><div class="ospIcon"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M2 7h20l-5-5M22 17H2l5 5"/></svg></div><div class="ospLabel">Shift Transfer</div></div></a>
<a class="ospCard" href="/job_done" target="_blank" rel="noopener noreferrer" aria-label="Job Done Dashboard (เปิดในแท็บใหม่)" title="Job Done Dashboard — วิเคราะห์งานที่ปิดแล้วและแนวทางปรับปรุง"><div><div class="ospIcon"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 3v18h18M7 15l5-5 3 3 6-7M16 6h5v5"/></svg></div><div class="ospLabel">Job Done Dashboard</div></div></a>
</div></div></div></aside>
<script>
(()=>{
 const root=document.documentElement,rail=document.getElementById('ospRail'),btn=document.getElementById('ospFold'),small=matchMedia('(max-width:1200px)');
 document.body.append(rail);
 root.classList.add('ospMenu');
 root.classList.toggle('ospTeam',!!document.getElementById('teamNav'));
 root.classList.toggle('ospHome',location.pathname==='/');
 for(const a of rail.querySelectorAll('.ospCard'))if(a.origin===location.origin&&a.pathname===location.pathname)a.setAttribute('aria-current','page');
 function fold(value){
   root.classList.toggle('ospSmall',value);
   btn.setAttribute('aria-expanded',String(!value));
   btn.title=value?'แสดงเมนู':'ซ่อนเมนู';
   btn.setAttribute('aria-label',btn.title);
   requestAnimationFrame(()=>window.dispatchEvent(new Event('resize')));
 }
 function init(){let v=small.matches;try{if(!v)v=localStorage.getItem('osp.home.compact')==='1'}catch{}fold(v)}
 btn.onclick=()=>{const v=!root.classList.contains('ospSmall');fold(v);try{if(!small.matches)localStorage.setItem('osp.home.compact',v?'1':'0')}catch{}};
 document.addEventListener('keydown',e=>{if(e.key==='Escape'&&rail.contains(document.activeElement)){fold(true);btn.focus()}});
 document.addEventListener('click',e=>{if(small.matches&&!rail.contains(e.target)&&!root.classList.contains('ospSmall')&&!e.target.closest('#ospViewers'))fold(true)});
 small.addEventListener('change',init);init();
})();
</script>
<style>
.osp-live-link{display:flex;align-items:center;gap:4px;min-width:0}
.osp-live-link>a{flex:1;min-width:0}
button.osp-live{display:inline-flex;align-items:center;gap:4px;background:#dcfce7;color:#075e43;border:1px solid #9cdfbd;cursor:pointer;border-radius:20px;padding:3px 7px;font:600 12px/1.4 system-ui;white-space:nowrap}
button.osp-live:before{content:"";background:#059669;width:7px;height:7px;border-radius:50%}
#ospViewers{margin:auto;width:min(420px,90vw);max-height:75vh;border:none;border-radius:16px;padding:18px;background:#fff;color:#163d32;font:14px/1.6 system-ui;box-shadow:0 15px 60px #001d1740}
#ospViewers::backdrop{background:#06282166}
#ospViewers button{float:right;border:none;border-radius:8px;color:#145844;background:#eaf7ef;padding:5px 12px;cursor:pointer}
#ospViewers section>div{display:flex;justify-content:space-between;gap:10px;border-top:1px solid #dae8e0;padding:10px 0;overflow-wrap:anywhere}
#ospViewers small{white-space:nowrap;color:#45685f}
@media print{button.osp-live,#ospViewers{display:none}}
</style>
<script id="ospLiveScript">
(()=>{
function start(){
 const routes={"/job_follow_up":"follow","/dashboard": "ais", "/status_team_3bb": "3bb", "/job_monitor": "monitor", "/all_jobs": "all", "/map": "map", "/resource_monitor": "resource", "/daily_osp_remain": "daily", "/team_done": "team", "/job_history": "history", "/job_remain_all": "remain", "/shift_transfer": "shift", "/job_done": "done", "/site_to_site": "site", "/job_3bb": "monitor"};
 const labels={"follow":"Job Follow-up","ais": "Status Team AIS", "3bb": "Status Team 3BB", "monitor": "Job Monitor", "all": "All Jobs", "map": "Job Map", "resource": "Resource Monitor", "daily": "Daily Job OSP Remain", "team": "Team Done", "history": "Job History", "remain": "Job Remain All", "shift": "Shift Transfer", "done": "Job Done Dashboard", "site": "Site to Site", "monthly": "Monthly Report", "waive": "OSP Waive AI"};
 const monthly={{ monthly_report_url|default('')|tojson }};
 const tabs=new Map();
 function external(a,key){
   a.addEventListener('click',e=>{
     if(e.defaultPrevented||e.button||e.metaKey||e.ctrlKey||e.shiftKey||e.altKey)return;
     const w=window.open('about:blank','_blank');
     if(!w)return;
     e.preventDefault();
     w.opener=null;
     w.document.head.innerHTML='<meta name="referrer" content="no-referrer">';
     w.location.replace(a.href);
     tabs.set(w,key);refresh();
   });
 }
 const page=routes[location.pathname]||'', home=location.pathname==='/';
 const buttons=[], dialog=document.createElement('dialog');
 dialog.id='ospViewers';
 dialog.innerHTML='<button type="button">ปิด</button><strong></strong><p>ผู้ที่กำลังดูหน้านี้</p><section></section>';
 document.body.append(dialog);
 const list=dialog.querySelector('section');
 dialog.querySelector('button').onclick=()=>dialog.close();
 let show='',seq=0;
 dialog.onclose=()=>{show='';list.replaceChildren()};
 function badge(key,top){
   const b=document.createElement('button');
   b.type='button';b.className='osp-live';b.textContent='–';
   b.title=(['monthly','waive'].includes(key)?'ผู้เปิดแท็บผ่าน Dashboard · ':'ดูผู้ชม ')+labels[key];buttons.push({b,key,top});
   b.onclick=()=>{
     show=key;dialog.querySelector('p').textContent=['monthly','waive'].includes(key)?'ผู้เปิดแท็บผ่าน Dashboard · ค่าประมาณ อาจค้างได้ 2 นาที':'ผู้ที่กำลังดูหน้านี้';dialog.querySelector('strong').textContent=labels[key];
     list.textContent='กำลังโหลด…';dialog.showModal();refresh();
   };
   return b;
 }
 if(page||home){
   document.querySelectorAll('#ospRail .ospCard').forEach(a=>{
     const key=a.hostname==='osp-waive-ai.onrender.com'?'waive':monthly&&a.href===new URL(monthly,location.href).href?'monthly':a.origin===location.origin?routes[a.pathname]:null;
     if(!key)return;
     if(['monthly','waive'].includes(key))external(a,key);
     const wrap=document.createElement('div');wrap.className='osp-live-link';
     a.before(wrap);wrap.append(a,badge(key,false));
   });
   if(page)document.getElementById('ospAcctBtn')?.closest('.osp-acct')?.before(badge(page,true));
 }
 async function refresh(){
   for(const w of tabs.keys())if(w.closed)tabs.delete(w);
   if(document.hidden&&!tabs.size)return;
   const id=++seq,active=!document.hidden&&document.hasFocus();
   try{
     const res=await fetch('/api/online-viewers',{method:'POST',headers:{'Content-Type':'application/json'},
       body:JSON.stringify({page:active?page:'',home:active&&home,show,tabs:[...new Set(tabs.values())]}),cache:'no-store',signal:AbortSignal.timeout(12000)});
     if(id!==seq)return;
     if(res.status===401){location.replace('/login?expired=1&next='+encodeURIComponent(location.pathname+location.search));return}
     if(!res.ok)throw Error();
     const data=await res.json();if(id!==seq)return;
     for(const {b,key,top} of buttons){
       b.textContent=data.counts[key]+(top?' คน':'');
       b.setAttribute('aria-label',b.title+' '+data.counts[key]+' คน');
     }
     if(!show||!dialog.open)return;
     list.replaceChildren();
     if(!data.viewers.length)list.textContent='ยังไม่มีผู้ชม';
     for(const v of data.viewers){
       const row=document.createElement('div'),t=document.createElement('small');
       row.textContent=v.name+' · '+v.company;
       t.textContent=v.seconds<60?'ไม่ถึง 1 นาที':Math.floor(v.seconds/60)+' นาที';
       row.append(t);list.append(row);
     }
   }catch(e){
     if(id!==seq)return;
     for(const {b} of buttons)b.textContent='–';
     if(show)list.textContent='โหลดรายชื่อไม่ได้ กำลังรอลองใหม่';
   }
 }
 window.addEventListener('focus',refresh);
 document.addEventListener('visibilitychange',refresh);
 setInterval(refresh,15000);refresh();
}
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',start);else start();
})();
</script>
'''

_OSP_PATHS = frozenset(("/job_follow_up","/", "/dashboard", "/status_team_3bb", "/job_monitor", "/job_3bb",
    "/all_jobs", "/map", "/resource_monitor", "/daily_osp_remain", "/team_done", "/job_history",
    "/job_remain_all", "/shift_transfer", "/job_done", "/site_to_site", "/fbb_gpon"))

_OSP_FIT = r'''<style id="osp-responsive">
@media screen{
html.ospMenu body{box-sizing:border-box;max-width:100%;min-width:0}
html.ospMenu #ospRail{overscroll-behavior:contain}
html.ospMenu :is(main,.shell,.mintMain,.follow-grid,.panel,.box,.jr,.wrap,.split,.grid-2,.table-container,.table-wrap,.scroll,.table-scroll,.osp-age-wrap,.osp-sticky-content){min-width:0;box-sizing:border-box}
html.ospMenu :is(.table-container,.table-wrap,.table-scroll,.osp-age-wrap,.osp-xscroll){overflow-x:auto;max-width:100%!important;overscroll-behavior-x:contain}
.osp-xscroll{min-width:0;width:100%;box-sizing:border-box}
html.ospMenu dialog,body dialog[open]{box-sizing:border-box;max-width:calc(100vw - 20px);max-height:90dvh;overflow:auto}
}
@media screen and (max-width:1200px){
html.ospMenu.ospSmall body,html.ospMenu body{--ospWidth:0px!important;padding:54px 9px 10px!important;margin:0!important;width:100%!important;max-width:none!important;height:auto!important;min-height:100dvh;overflow:visible!important}
html.ospMenu{height:auto!important;overflow:visible!important}
html.ospMenu #ospRail{inset:5px auto 5px 6px;z-index:10020;box-shadow:0 4px 18px #14362924}
html.ospMenu:not(.ospSmall) #ospRail{box-shadow:0 0 0 150vmax #071e245c}
html.ospMenu.ospSmall #ospRail{width:44px;height:44px}
html.ospMenu.ospSmall body:before{content:attr(data-osp-title);position:fixed;inset:0 0 auto;height:54px;padding-left:60px;display:flex;align-items:center;background:#e6f5eb;color:#14563f;font:700 15px system-ui;z-index:10000;pointer-events:none}
html.ospMenu:is([data-jm=dark],[data-team-theme=night],[data-theme=dark],.dark,.night) body:before,html.ospMenu body:is(.dark,.night):before{background:#17342e;color:#e0fff5}
html.ospMenu :is(main,.shell,.mintMain,.wrap,.jr,.jh,.panel,.follow-grid,.box,.grid-2,.split,.table-container){max-width:100%!important;margin-inline:auto;box-sizing:border-box}
html.ospMenu :is(.st-tools,.filters,.header-row,.jm-right,.tools,.bar,.inputs,.lineHead,.jh-tools,.actions,.osp-hdr-right,.team-detail,header,.tableFoot,.network-switch,.jr-updates){flex-wrap:wrap!important;height:auto!important;min-width:0;gap:6px}
html.ospMenu :is(.filters,.tools,.bar,.st-tools,.header-row,.jm-right,header,.actions,.inputs,.lineHead)>*{min-width:0;max-width:100%;box-sizing:border-box}
html.ospMenu :is(.team-cards,.cards,.stats){display:grid!important;grid-template-columns:repeat(auto-fit,minmax(min(142px,100%),1fr))!important;gap:7px}
html.ospMenu :is(.team-stat,.card,.stats article,.split>*,.grid-2>*){min-width:0;overflow-wrap:anywhere}
html.ospTeam.ospMenu body,html.ospTeam .mintMain{display:block!important;height:auto!important;overflow:visible!important}
html.ospTeam .panel .table-wrap{margin:0!important;min-height:260px;height:auto!important;max-height:72dvh;overflow:auto!important}
html.ospTeam .panel table{min-width:940px!important}
html.ospTeam .panel #ais{min-width:1080px!important}
html.ospTeam .filters{display:flex!important;overflow:visible!important}
html.ospTeam .filters nav{display:flex;overflow:auto;flex:1 0 100%;gap:4px}
html.ospTeam .filters nav>*{flex-shrink:0}
html.ospTeam .filters input:not([type=checkbox]){flex:1 1 230px}
html.ospTeam .mintSide{position:static;margin:10px 0;max-height:none}
html.ospMenu .jh{position:relative!important;max-height:none!important}
html.ospMenu .combined{display:block;height:auto;overflow:visible}
html.ospMenu .combined .jh-tools,html.ospMenu .combined .network-switch{height:auto!important;padding:6px!important;overflow:visible}
html.ospMenu :is(.jh-zones,.jh-seg,#jmMenu,.net,.dwdm-nav){max-width:100%;overflow-x:auto;min-width:0}
html.ospMenu .table-container{width:100%!important;height:auto!important;max-height:74dvh!important;overflow:auto!important;margin:0!important}
html.ospMenu .table-container>table{min-width:1120px}
html.ospMenu .follow-grid{display:flex!important;flex-direction:column;gap:8px}
html.ospMenu .follow-grid>.box{width:100%;position:static;max-height:none}
.follow-grid .totals .summary{min-width:0!important;display:block}
.follow-grid .totals .summary thead{display:none}
.follow-grid .totals .summary tbody{display:grid;grid-template-columns:repeat(auto-fit,minmax(145px,1fr));gap:4px;padding:5px}
.follow-grid .totals .summary tr{display:flex;align-items:stretch}
.follow-grid .totals .summary td{display:flex;align-items:center;width:auto!important;height:auto!important;padding:3px}
.follow-grid .totals .summary td:first-child{flex:1}
.follow-grid .report-tools{display:flex;gap:6px;flex-wrap:wrap;align-items:center}
.follow-grid .report-tools>*{width:auto!important}
html.ospMenu .jobs{display:block;min-width:0!important;width:100%}
.jobs thead{display:none}
.jobs tbody{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(410px,100%),1fr));gap:10px;padding:6px;align-items:start}
html.ospMenu .jobs tbody tr:not([hidden]){height:auto!important;display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);border:1px solid #bcd8cf;border-radius:12px;overflow:hidden}
.jobs tbody tr[hidden]{display:none!important}
html.ospMenu .jobs tbody tr td{display:block;box-sizing:border-box;min-width:0;width:auto!important;height:auto!important;padding:8px!important;font-size:14px;overflow-wrap:anywhere}
.jobs td:nth-child(3),.jobs td:nth-child(6),.jobs td:last-child{grid-column:1/-1}
.jobs td:last-child{display:flex!important;justify-content:space-between;align-items:center;gap:6px}
.jobs td:nth-child(6):before{content:"Reason & Remark / WF";display:block;font-size:11px;font-weight:700;opacity:.77}
.jobs .age-cell:before{content:"Age (Hrs)";display:block;font-size:11px}
html.ospMenu .jobs tr:not(.expanded) td:nth-child(3) .job-content{max-height:none;overflow:visible}
html.ospMenu .jobs tr:not(.expanded) :is(.appt,.flags,.site-line){white-space:normal;overflow:visible;height:auto}
html.ospMenu .jobs tr:not(.expanded) .title-text{max-height:none;-webkit-line-clamp:3}
html.ospMenu .jobs .job-content{height:auto}
html.ospMenu :is(.split,.grid-2,.osp-sticky-layout){grid-template-columns:minmax(0,1fr)!important}
html.ospMenu .ana-filter-panel{position:static;max-height:none;width:100%}
html.ospMenu :is(.maplibregl-map,.leaflet-container,#map){max-width:100%;min-width:0}
html.ospMenu :is(.ss-panel,.osp-acct-menu){max-width:calc(100vw - 24px);max-height:70dvh;overflow:auto}
html.ospMenu .scroll:has(>.jobs){overflow:visible}
html.ospMenu .follow-grid .bar{position:static}
html.ospMenu .jr .scroll{overflow:auto;max-width:100%}
html.ospMenu .jr table{min-width:510px}
html.ospMenu .jr table.wide{min-width:760px}
html.ospMenu .jr section{min-width:0}
html.ospMenu .table-container th{top:0}
html.ospMenu .jh-kpis{overflow:auto;max-width:100%}
}
@media screen and (max-width:760px){
body :is(input,select,textarea){box-sizing:border-box;max-width:100%;font-size:16px!important}
body :is(button,a.tab,select,input[type=search]):not(.leaflet-control *, .maplibregl-ctrl *, .mapboxgl-ctrl *,#ospRail *){min-height:38px}
body :is(form,.grid,.wrap,main,header){min-width:0;max-width:100%;box-sizing:border-box}
body :is(.grid,.edit-fields,.sites,.pie-area){grid-template-columns:minmax(0,1fr)!important}
body :is(.grid,.edit-fields,.sites)>*{min-width:0;grid-column:auto!important}
html.ospMenu :is(.cards,.team-cards,.jr .stats,.jh-kpis){display:grid!important;grid-template-columns:repeat(2,minmax(0,1fr))!important}
html.ospMenu :is(.team-stat,.jr .stats article,.jh-kpi){grid-column:auto!important;padding:8px!important}
html.ospMenu :is(.jh-search,.st-upload,.jm-upload,.jm-upload-row,.bar input[type=search]){max-width:100%;flex-wrap:wrap;flex:1 1 100%;min-width:0}
html.ospMenu .combined .jh-tools .jh-seg{flex-wrap:wrap;height:auto;max-width:100%}
html.ospMenu .jh-kpis .jh-zones{grid-column:1/-1}
html.ospMenu .jh .combined .jh-tools>*{max-width:100%;box-sizing:border-box}
html.ospMenu .jh .combined .jh-tools .jm-upload{height:auto}
html.ospMenu .jh .combined .jh-tools .jm-upload input{min-width:0}
html.ospMenu .filters nav#zones{flex-wrap:nowrap}
body :is(.filters,.toolbar,.tools,.actions,form)>label{max-width:100%;min-width:0}
body :is(.toolbar,.actions,.inputs){flex-wrap:wrap}
body :is(.panel,.card,.wrap,.scroll,.table-wrap){min-width:0}
body :is(.scroll,.table-wrap){max-width:100%;overflow-x:auto}
html.ospMenu :is(.team-panel .team-cards,.jr .stats){overflow:visible}
html.ospMenu .jobs tr td:nth-child(3) .appt{white-space:normal!important}
html.ospMenu .jobs tr td:last-child button{max-width:100%}
html.ospMenu .table-container td,html.ospTeam .table-wrap td{font-size:13px}
html.ospMenu .header-row{align-items:stretch}
html.ospMenu h1{font-size:20px;white-space:normal}
html.ospMenu .follow-grid .totals .summary tbody{grid-template-columns:repeat(2,minmax(0,1fr))}
html.ospMenu .follow-grid .totals h2{padding:6px}
html.ospMenu .follow-grid .totals td button{font-size:12px;white-space:normal}
html.ospMenu .follow-grid .totals .report-tools{padding:5px}
html.ospMenu .follow-grid .totals .report-tools details[open]{flex-basis:100%}
html.ospMenu .follow-grid .totals .report-tools details[open] p{white-space:normal}
html.ospMenu .follow-grid .totals .report-tools button{flex:1}
}
</style>
<script>
(()=>{
const body=document.body, root=document.documentElement;
if(!root.classList.contains('ospMenu') && !['/login','/admin/users'].includes(location.pathname))return;
body.dataset.ospTitle=document.querySelector('#ospRail [aria-current] .ospLabel')?.textContent.trim()||document.querySelector('h1')?.textContent.trim().slice(0,32)||document.title.slice(0,32);
if(location.pathname==='/')body.dataset.ospTitle='Dashboard OSP BKK';
const mq=matchMedia('(max-width:1200px)');
function fit(){
 if(!mq.matches)return;
 for(const table of document.querySelectorAll('table')){
 if(table.closest('.follow-grid,.table-wrap,.table-container,.scroll,.table-scroll,.osp-age-wrap,.osp-xscroll,table table')||!table.offsetWidth)continue;
 const p=table.parentElement;
 if(table.scrollWidth<=p.clientWidth+1||/auto|scroll/.test(getComputedStyle(p).overflowX))continue;
 const box=document.createElement('div');box.className='osp-xscroll';box.tabIndex=0;
 table.before(box);box.append(table);
 }
}
let raf;function queue(){cancelAnimationFrame(raf);raf=requestAnimationFrame(fit)}
window.addEventListener('resize',queue);window.addEventListener('load',queue);
new MutationObserver(changes=>{if(changes.some(c=>[...c.addedNodes].some(n=>n.nodeType===1&&(n.matches('table,tr')||n.querySelector('table')))))queue()}).observe(body,{childList:true,subtree:true});
queue();
})();
</script>
'''

# Load the shared stylesheet once per worker, including standalone HTML dashboards.
_MINT_PATH = Path(app.root_path) / "static" / "osp-mint.css"
try:
    _MINT_STYLE = '<style id="osp-mint-theme">\n' + _MINT_PATH.read_text(encoding="utf-8") + '\n</style>'

except OSError:
    _MINT_STYLE = ""
    app.logger.exception("Missing static/osp-mint.css")

_WINTER_FILE = Path(app.root_path) / "templates" / "_osp_winter.html"
_WINTER_HTML = _WINTER_FILE.read_text(encoding="utf-8") if _WINTER_FILE.is_file() else ""

@app.after_request
def osp_winter_theme(response):
    if (not _WINTER_HTML or os.environ.get("OSP_WINTER_2027","1")=="0"
            or request.path not in _OSP_PATHS or request.method!="GET"
            or request.args.get("preview") or response.status_code!=200
            or response.direct_passthrough or response.mimetype!="text/html"
            or response.headers.get("Content-Disposition") or response.headers.get("Content-Encoding")):
        return response
    html=response.get_data(as_text=True)
    pos=html.lower().rfind("</body>")
    if pos>=0 and 'id="osp-winter-2027"' not in html:
        response.set_data(html[:pos]+_WINTER_HTML+html[pos:])
        if "ETag" in response.headers:
            response.add_etag(overwrite=True)
    return response

@app.after_request
def osp_light_theme(response):
    if (not _MINT_STYLE or response.status_code != 200 or response.mimetype != "text/html"
            or response.direct_passthrough or request.method == "HEAD"
            or response.headers.get("Content-Disposition") or response.headers.get("Content-Encoding")):
        return response
    html = response.get_data(as_text=True)
    if 'id="osp-mint-theme"' in html or not re.search(r"<(?:html|body|head)\b", html, re.I):
        return response
    end = html.lower().rfind("</body>")
    if end < 0:
        end = html.lower().find("</head>")
    if end < 0:
        end = len(html)
    response.set_data(html[:end] + _MINT_STYLE + html[end:])
    if "ETag" in response.headers:
        response.add_etag(overwrite=True)
    return response

@app.after_request
def osp_fit_screen(response):
    if (request.path not in _OSP_PATHS.union({"/admin/users","/login"}) or
            request.method!="GET" or response.status_code!=200 or response.direct_passthrough
            or response.mimetype!="text/html" or request.args.get("preview")):
        return response
    try:
        html=response.get_data(as_text=True)
        if not re.search(r"""<meta\s+[^>]*name\s*=\s*["']?viewport""",html,re.I):
            html=re.sub(r"(?i)</head>",'<meta name="viewport" content="width=device-width, initial-scale=1"></head>',html,count=1)
        pos=html.lower().rfind("</body>")
        if pos>=0:
            response.set_data(html[:pos]+_OSP_FIT+html[pos:])
    except Exception:
        app.logger.exception("Responsive layout skipped for %s",request.path)
    return response

@app.after_request
def inject_viewer_script(response):
    try:
        if (request.path not in _OSP_PATHS or not getattr(g,"user",None)
                or response.status_code != 200 or response.mimetype != "text/html"
                or response.direct_passthrough or request.method=="HEAD"
                or os.environ.get("OSP_DISABLE_SHARED_MENU")=="1"):
            return response
        if request.args.get("preview") and request.path in ("/job_remain_all","/shift_transfer"):
            return response
        html = response.get_data(as_text=True)
        pos = html.lower().rfind("</body>")
        if pos < 0:
            pos = len(html)
        network = request.args.get("network")
        if network not in ("ais","3bb","all"):
            network = "3bb" if request.path in ("/status_team_3bb","/job_3bb") else "all" if request.path in ("/all_jobs","/job_follow_up") else "ais"
        ui = _OSP_UI
        if 'id="ospLiveScript"' in html:
            ui = ui.split('<style>\n.osp-live-link',1)[0]
        extra = app.jinja_env.from_string(ui).render(network=network,monthly_report_url=MONTHLY_REPORT_URL)
        response.set_data(html[:pos] + extra + html[pos:])
    except Exception:
        app.logger.exception("Shared menu skipped for %s", request.path)
    return response

@app.route("/api/online-viewers", methods=["POST"])
def online_viewers():
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or any(data.get(k, "") not in ("", *acc.VIEW_PAGES) for k in ("page", "show")):
        return jsonify(success=False), 400
    tabs = data.get("tabs", [])
    if not isinstance(tabs,list) or len(tabs)>2 or any(x not in ("monthly","waive") for x in tabs) or data.get("page") in ("monthly","waive"):
        return jsonify(success=False), 400
    result = acc.viewer_snapshot(request.cookies.get(acc.SESSION_COOKIE), data.get("page", ""),
                                 data.get("show", ""), data.get("home") is True, tabs)
    if result is None:
        return jsonify(login=True), 401
    response = jsonify(result)
    response.headers["Cache-Control"] = "no-store"
    return response

@app.route("/api/me")
def api_me():
    return jsonify(user=g.user)

# ---- admin: users and companies
@app.route("/admin/users")
def admin_users_page():
    html = render_template("admin_users.html")
    pos = html.lower().rfind("</body>")
    if pos < 0:
        pos = len(html)
    return html[:pos] + render_template("_admin_delete.html") + html[pos:]

@app.route("/admin/api/state")
def admin_state():
    return jsonify(users=acc.list_users(), companies=acc.list_companies(), me=g.user)

@app.route("/admin/api/<action>", methods=["POST"])
def admin_action(action):
    d = request.get_json(silent=True) or {}
    try:
        if action in ("delete_user", "delete_company"):
            if not isinstance(d, dict) or not request.is_json:
                raise ValueError("ข้อมูลไม่ถูกต้อง")
            acc.delete_record(request.cookies.get(acc.SESSION_COOKIE), action, d.get("id"), d.get("confirm"))
        elif action == "create_user":
            acc.create_user(d.get("username"), d.get("password"), d.get("display_name"), d.get("company_id"), d.get("role", "user"))
        elif action == "update_user":
            if d.get("role") == "user" and int(d.get("id", 0)) == g.user["id"]:
                raise ValueError("ลดสิทธิ์บัญชีตัวเองไม่ได้")
            acc.update_user(d.get("id"), d.get("display_name"), d.get("company_id"), d.get("role"))
        elif action == "set_password":
            acc.set_password(d.get("id"), d.get("password"))
        elif action == "set_active":
            if int(d.get("id", 0)) == g.user["id"]:
                raise ValueError("ปิดบัญชีตัวเองไม่ได้")
            acc.set_active(d.get("id"), bool(d.get("active")))
        elif action == "release_device":
            acc.release_device(d.get("id"))
        elif action == "add_company":
            acc.add_company(d.get("name"))
        elif action == "set_company_active":
            acc.set_company_active(d.get("id"), bool(d.get("active")))
        else:
            return jsonify(success=False, message="ไม่รู้จักคำสั่ง"), 404
    except ValueError as e:
        return jsonify(success=False, message=str(e)), 400
    return jsonify(success=True, users=acc.list_users(), companies=acc.list_companies())

BASE_DIR = Path(__file__).resolve().parent
STATE_DIR = Path(os.environ.get("OSP_DATA_DIR") or BASE_DIR).expanduser().resolve()
STATE_DIR.mkdir(parents=True,exist_ok=True)
UPLOAD_FOLDER = STATE_DIR / "uploads"
if STATE_DIR != BASE_DIR:
    import shutil
    # Seed only an empty volume. Never overwrite newer state on restart.
    if not (STATE_DIR / ".osp_initialized").exists():
        for src in [BASE_DIR/"status_clock.json", BASE_DIR/"job_remain_all_isolated.json", *BASE_DIR.glob("jr_all_morning_*.json")]:
            if src.is_file() and not (STATE_DIR/src.name).exists():
                shutil.copy2(src,STATE_DIR/src.name)
        if not UPLOAD_FOLDER.exists() and (BASE_DIR/"uploads").is_dir():
            shutil.copytree(BASE_DIR/"uploads",UPLOAD_FOLDER)
        (STATE_DIR / ".osp_initialized").touch()
UPLOAD_FOLDER.mkdir(parents=True, exist_ok=True)
TZ = ZoneInfo("Asia/Bangkok")

REMARK_FILE = BASE_DIR / "remarks.json"
CONTACT_FILE = BASE_DIR / "contacts.json"
DAILY_OSP_FILE = BASE_DIR / "daily_osp_remain.json"
RESOURCE_FILE = BASE_DIR / "resource_monitor_history.json"
DAILY_OSP_SCHEDULE_FILE = BASE_DIR / "daily_osp_schedule.json"
TEAM_DONE_LEDGER = BASE_DIR / "team_done_ledger.json"   # closures seen between uploads
DAILY_OSP_DEFAULT_TIMES = ["06:00", "18:00"]
DAILY_OSP_MAX_RECORDS = 730
RESOURCE_MONITOR_MAX_RECORDS = 20000

VALID_SUBSYSTEMS = [
    "EDS-OSP", "ETS-OSP", "FTTB-OSP", "FTTH-OSP", "FTTX-OSP",
    "Splitter-OSP", "Transmission-OSP", "EDS SW NODE-OSP", "EDS IPLC-OSP",
]

TEAM_DATA = [
    {"zone":"DMP","user":f"Dmplocallatkrabang {x}"} for x in "ABC"
] + [
    {"zone":"DMP","user":f"Dmplocalpathumthani {x}"} for x in "ABC"
] + [{"zone":"Origin","user":"Originlocal Center"}] + [
    {"zone":"Origin","user":f"Originlocalthungkhru {x}"} for x in "ABC"
] + [
    {"zone":"Origin","user":f"Originlocalnonthaburi {x}"} for x in "ABC"
] + [{"zone":"EDS BKK","user":f"Exeds {x}"} for x in "AB"] + [
    {"zone":"SCT","user":f"Exsct {x}"} for x in "ABC"
] + [{"zone":"SCT","user":"Extrsct E"}] + [
    {"zone":"BPL","user":f"Exbpl {x}"} for x in "ABCDE"
] + [{"zone":"BPL","user":f"Extrbpl {x}"} for x in "FG"] + [
    {"zone":"TLC","user":f"Extlc {x}"} for x in "ABCDE"
] + [{"zone":"TLC","user":"Extrtlc F"}] + [
    {"zone":"CWT","user":f"Excwt {x}"} for x in "ABCDE"
] + [{"zone":"CWT","user":f"Extrcwt {x}"} for x in "FGH"] + [
    {"zone":"Team Spare","user":f"Exspare {x}"} for x in "ABCDEFGHI"
] + [
    {"zone":"BKK2","user":u} for u in ["Kitsada Wiraphan","Poolsak Saenmee","Chawalit Bunrod"]
] + [{"zone":"SPK","user":u} for u in ["Sittikorn Pantanoo","Phongsakron Topradit","Preecha Ruamsungneon"]] + [
    {"zone":"NTB","user":u} for u in ["Piriya Sripoon","Cherdchai Wandee","Piyanut Wattanonda"]
] + [{"zone":"AIS","user":u} for u in ["Ruj Chalanun","Parinya Khoonkrong","Songwat Sintanarot","Boonsom Duangjun","Nares Vongkasigum"]]

DASHBOARD_EXCLUDED_ZONES = {"BKK2", "SPK", "NTB", "AIS"}
ASSIGN_ORDER = [t["user"] for t in TEAM_DATA] + ["Workforce BKK Pool"]
AREA_DATA = {
    "Dmplocallatkrabang A":"หนองจอก มีนบุรี คลองสามวา คันนายาว บึงกุ่ม",
    "Dmplocallatkrabang B":"สวนหลวง ลาดกระบัง บางกะปิ",
    "Dmplocallatkrabang C":"สะพานสูง ประเวศ บางนา",
    "Dmplocalpathumthani A":"เมืองปทุมธานี สามโคก ลาดหลุมแก้ว",
    "Dmplocalpathumthani B":"คลองหลวง หนองเสือ",
    "Dmplocalpathumthani C":"ลำลูกกา ธัญบุรี",
    "Originlocal Center":"",
    "Originlocalthungkhru A":"บางขุนเทียน ราษฎร์บูรณะ จอมทอง",
    "Originlocalthungkhru B":"ทุ่งครุ บางบอน ทวีวัฒนา",
    "Originlocalthungkhru C":"หนองแขม บางแค ภาษีเจริญ",
    "Originlocalnonthaburi A":"บางใหญ่ บางบัวทอง ไทรน้อย เมืองนนทบุรี ปากเกร็ด",
    "Originlocalnonthaburi B":"บางใหญ่ บางบัวทอง ไทรน้อย เมืองนนทบุรี ปากเกร็ด",
    "Originlocalnonthaburi C":"บางใหญ่ บางบัวทอง ไทรน้อย เมืองนนทบุรี ปากเกร็ด",
    "Exsct A":"ลาดพร้าว จตุจักร บางซื่อ วังทองหลาง ห้วยขวาง ดินแดง พญาไท",
    "Exsct B":"ดุสิต ราชเทวี วัฒนา คลองเตย ปทุมวัน ป้อมปราบศัตรูพ่าย พระนคร สัมพันธวงศ์",
    "Exsct C":"บางรัก สาธร ยานนาวา บางคอแหลม คลองเตย",
    "Extrsct E":"Around the zone (Night)",
    "Exbpl A":"สะพานสูง มีนบุรี หนองจอก ลาดกระบัง รามคำแหง",
    "Exbpl B":"บางพลี(ตอนล่าง) บางเสาธง(ตอนล่าง) บางบ่อ(ตอนล่าง)",
    "Exbpl C":"บางพลี(ตอนบน) บางเสาธง(ตอนบน) บางบ่อ(ตอนบน)",
    "Exbpl D":"บางนา พระประแดง เมืองสมุทรปราการ",
    "Exbpl E":"Around the zone (Night)",
    "Extrbpl F":"คลองเตย พระโขนง สวนหลวง ประเวศ",
    "Extrbpl G":"บางกะปิ วังทองหลาง ห้วยขวาง วัฒนา",
    "Extlc A":"บางขุนเทียน พระสมุทรเจดีย์ พระประแดง ทุ่งครุ ราษฎร์บูรณะ จอมทอง บางบอน",
    "Extlc B":"บางพลัด บางกรวย บางใหญ่ เมืองนนทบุรี (Zone TLC)",
    "Extlc C":"ปากเกร็ด บางบัวทอง ไทรน้อย(ตอนล่าง) ไทรน้อย(ตอนบน)",
    "Extlc D":"Around the zone (Night)",
    "Extlc E":"หนองแขม บางแค ภาษีเจริญ ธนบุรี คลองสาน บางกอกใหญ่ บางกอกน้อย ตลิ่งชัน ทวีวัฒนา",
    "Extrtlc F":"Around the zone (Night)",
    "Excwt A":"Around the zone (Night)",
    "Excwt B":"สามโคก(ฝั่งตะวันออก) เมืองปทุมธานี(ฝั่งตะวันออก) ธัญบุรี(คลอง1-7) คลองหลวง(คลอง1-7)",
    "Excwt C":"ลำลูกกา หนองจอก คลองสามวา มีนบุรี รามอินทรา",
    "Excwt D":"ธัญบุรี(คลอง7 เป็นต้นไป) คลองหลวง(คลอง7 เป็นต้นไป) หนองเสือ",
    "Excwt E":"บางซื่อ หลักสี่ เมืองนนทบุรี ปากเกร็ด ดอนเมือง",
    "Extrcwt F":"เมืองปทุม(ฝั่งตะวันตก) สามโคก(ฝั่งตะวันตก) ลาดหลุมแก้ว",
    "Extrcwt G":"Around the zone (Night)",
    "Extrcwt H":"คันนายาว บึงกุ่ม ลาดพร้าว บางเขน สายไหม จตุจักร",
    "Exeds A":"All Zone (เน้น RRU กับงานภายในห้าง ทุกโซน)",
    "Exeds B":"All Zone",
    "Exspare A":"ปากเกร็ด บางบัวทอง ไทรน้อย",
}
for _u in [f"Exspare {x}" for x in "BCDEFGHI"]:
    AREA_DATA[_u] = "Team Spare"

def now_local():
    return datetime.now(TZ)

def clean_text(value):
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    return str(value).strip()

def load_json_file(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, (dict, list)) else default
    except (OSError, json.JSONDecodeError, TypeError):
        return default.copy() if isinstance(default, (dict, list)) else default

def atomic_save_json(path, data):
    tmp = str(path) + "." + uuid.uuid4().hex + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)

REMARKS = load_json_file(REMARK_FILE, {})
CONTACTS = load_json_file(CONTACT_FILE, {})
def load_history(path):
    data = load_json_file(path, {})
    if isinstance(data, dict):
        data = data.get("records", [])
    return data if isinstance(data, list) else []

def save_history(path, records):
    atomic_save_json(path, {"version": 1, "updated_at": now_local().isoformat(), "records": records})

DAILY_OSP_HISTORY = load_history(DAILY_OSP_FILE)

# Daily OSP Remain auto-snapshot times ("HH:MM", Asia/Bangkok), set from the page.
TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")

def normalize_times(values):
    return sorted({str(v).strip() for v in values if TIME_RE.match(str(v).strip())})

def load_daily_osp_times():
    data = load_json_file(DAILY_OSP_SCHEDULE_FILE, {})
    if isinstance(data, dict) and isinstance(data.get("times"), list):
        return normalize_times(data["times"])   # may be empty = auto snapshot off
    return list(DAILY_OSP_DEFAULT_TIMES)

DAILY_OSP_TIMES = load_daily_osp_times()

# Password for changing the schedule. Set on the server (deploy compose), never in this public repo.
# Unset = no password (local dev).
SCHEDULE_PASSWORD = os.environ.get("SCHEDULE_PASSWORD", "")
SCHEDULE_FAILS = {}   # client ip -> [timestamps of wrong passwords]

def client_ip():
    return request.headers.get("CF-Connecting-IP") or request.remote_addr or "-"
RESOURCE_HISTORY = load_history(RESOURCE_FILE)
DATA, RAW_DATA, ORIGINAL_DATA = [], [], []
LAST_UPDATE = "-"
TOTAL_JOBS = TOTAL_CRITICAL = TOTAL_MAJOR = TOTAL_MINOR = 0
TOTAL_SCT = TOTAL_CWT = TOTAL_ONT = TOTAL_TLC = 0
DATA_LOCK = threading.RLock()

def dashboard_teams():
    return [dict(t) for t in TEAM_DATA if t["zone"] not in DASHBOARD_EXCLUDED_ZONES]

def get_status_color(status_text):
    s = clean_text(status_text).lower()
    if "on-site" in s or "onsite" in s: return "#c6efce"
    if "departed" in s: return "#ffe699"
    if "assigned" in s or "accepted" in s: return "#ffc7ce"
    if "held" in s: return "#9fd5ff"
    return "#ffffff"

def normalize_status_series(df):
    return df["Status"].fillna("").astype(str).str.strip().str.lower() if "Status" in df else pd.Series("", index=df.index)

def normalize_priority_series(df):
    return df["Priority"].fillna("").astype(str).str.strip().str.lower() if "Priority" in df else pd.Series("", index=df.index)

def prepare_job_dataframe(df):
    required = ["Sub System", "Status", "Priority", "Assign to"]
    missing = [c for c in required if c not in df.columns]
    if missing:
        raise ValueError("ไม่พบคอลัมน์ที่จำเป็น: " + ", ".join(missing))
    out = df.copy()
    subsystem = out["Sub System"].fillna("").astype(str).str.strip()
    status = normalize_status_series(out)
    priority = normalize_priority_series(out)
    out = out[subsystem.isin(VALID_SUBSYSTEMS)].copy()
    status = normalize_status_series(out)
    priority = normalize_priority_series(out)
    keep = ~status.str.contains("done(not leave)", regex=False) & priority.ne("") & priority.ne("none")
    out = out.loc[keep].copy()
    return sort_by_team(out)

def sort_by_team(out):
    # known teams in table order, then anyone else, and Workforce BKK Pool (not dispatched yet) always last
    order = {name.casefold(): i for i, name in enumerate(ASSIGN_ORDER)}
    order["workforce bkk pool"] = len(ASSIGN_ORDER) + 1
    out = out.copy()
    out["_sort"] = out["Assign to"].fillna("").astype(str).str.strip().str.casefold().map(order).fillna(len(ASSIGN_ORDER))
    return out.sort_values(["_sort", "Assign to"], kind="stable").drop(columns="_sort")

LAMP_TITLE_PATTERN = r"_L[1-8]|_R[0-9]+|RHUB"

def prepare_all_jobs(df):
    """All Jobs page: every Sub System; Done(Not Leave) and jobs with no Priority dropped, like Job Monitor."""
    if df is None or df.empty or "Status" not in df.columns or "Assign to" not in df.columns:
        return pd.DataFrame()
    out = df[~normalize_status_series(df).str.contains("done(not leave)", regex=False)]
    p = normalize_priority_series(out)
    out = out.loc[p.ne("") & p.ne("none")].copy()
    # Use the displayed job title and classify only the All Jobs copy.
    if "Sub System" in out and not out.empty:
        radio = out["Sub System"].fillna("").astype(str).str.strip().str.casefold().eq("radio-osp")
        title = pd.Series("", index=out.index, dtype=str)
        for key in ("Job Title", "Title", "JOB TITLE", "TITLE", "Job title", "Job_Title",
                    "Issue Title", "Description", "ชื่อ Job", "Job Name", "รายละเอียด"):
            if key in out:
                title = title.where(title.ne(""), out[key].fillna("").astype(str).str.strip())
        lamp = title.str.contains(LAMP_TITLE_PATTERN, case=False, na=False)
        out.loc[radio & lamp, "Sub System"] = "Lamp Site"
    return sort_by_team(out)

def calculate_totals(df):
    p = normalize_priority_series(df)
    zone = df["Zone"].fillna("").astype(str) if "Zone" in df else pd.Series("", index=df.index)
    return dict(jobs=len(df), critical=int((p=="critical").sum()), major=int((p=="major").sum()),
                minor=int((p=="minor").sum()), sct=int(zone.str.contains("Bangkok-ST2",case=False,na=False).sum()),
                cwt=int(zone.str.contains("Bangkok-CWT",case=False,na=False).sum()),
                ont=int(zone.str.contains("Bangkok-ONT",case=False,na=False).sum()),
                tlc=int(zone.str.contains("Bangkok-TLC",case=False,na=False).sum()))

def build_dashboard_data(df):
    rows = []
    for team in dashboard_teams():
        user = team["user"]
        assigned = df[df["Assign to"].fillna("").astype(str).str.strip().str.casefold() == user.casefold()] if "Assign to" in df else df.iloc[0:0]
        statuses = [clean_text(v) for v in assigned.get("Status", []) if clean_text(v)]
        joined = ", ".join(dict.fromkeys(statuses))
        low = joined.lower()
        work = "On-site" if ("on-site" in low or "onsite" in low) else ("Departed" if "departed" in low else ("Working" if len(assigned) else "ว่าง"))
        rows.append({"zone":team["zone"], "user":user, "area":AREA_DATA.get(user,"Team Spare" if team["zone"]=="Team Spare" else ""),
                     "work_status":work, "job_count":len(assigned), "status_text":joined,
                     "status_color":get_status_color(joined), "contact":CONTACTS.get(user,""), "remark":REMARKS.get(user,"")})
    return rows

def empty_dashboard_data():
    return [{"zone":t["zone"],"user":t["user"],"area":AREA_DATA.get(t["user"],""),
             "work_status":"ว่าง","job_count":0,"status_text":"","status_color":"#ffffff",
             "contact":CONTACTS.get(t["user"],""),"remark":REMARKS.get(t["user"],"")} for t in dashboard_teams()]

def apply_group_rowspans(rows):
    out = [dict(r) for r in rows]
    counts = {}
    for r in out: counts[r["zone"]] = counts.get(r["zone"],0)+1
    seen = set()
    for r in out:
        r["show_zone"] = r["zone"] not in seen
        r["rowspan"] = counts[r["zone"]] if r["show_zone"] else 0
        seen.add(r["zone"])
    return out

LAST_UPLOADER = "ไม่ระบุ"
UPLOAD_INFO = UPLOAD_FOLDER / "last_upload.json"

CLOCK_PATH = STATE_DIR / "status_clock.json"
CLOCK_STATE = {}

def clock_next(previous, records, idle, stamp, now):
    jobs = {}
    for row in records:
        key = clean_text(row["Job ID"]).lower()
        team = clean_text(row.get("Assign to"))
        status = clean_text(row.get("Status")) or "ไม่ระบุ"
        history = previous.get("jobs", {}).get(key, [])
        if not history or [x.casefold() for x in history[-1][1:]] != [team.casefold(), status.casefold()]:
            history = history + [[now, team, status]]
        jobs[key] = history
    return dict(stamp=stamp, jobs=jobs, idle={k:previous.get("idle",{}).get(k,now) for k in idle})

def clock_record(stamp):
    global CLOCK_STATE
    CLOCK_STATE = {}
    old = load_json_file(CLOCK_PATH, {})
    version = int(stamp.timestamp()*1000000)
    if old.get("stamp")==version and "ais_jobs" in old:
        CLOCK_STATE = old
        return
    if old.get("stamp",0)>version:
        return
    frame = status_monitor_frame()
    records = frame.to_dict("records")
    ais_records = status_monitor_frame(ais_only=True).to_dict("records")
    busy = ais_job_details(ais_records)
    idle = {"ais:"+t["user"] for t in dashboard_teams() if t["user"].strip().casefold() not in busy}
    try:
        roster = team3_roster()
        assigned = status_3bb_data(roster,frame)["jobs"]
        idle.update("3bb:"+z+"/"+t for z,t,n in roster if t and not assigned.get(z+"/"+t))
    except Exception:
        app.logger.exception("Could not match idle 3BB teams")
    CLOCK_STATE = clock_next(old, records, idle, version, int(now_local().timestamp()*1000))
    previous = {"jobs":old.get("ais_jobs", old.get("jobs",{}))}
    CLOCK_STATE["ais_jobs"] = clock_next(previous,ais_records,[],version,int(now_local().timestamp()*1000))["jobs"]
    atomic_save_json(CLOCK_PATH,CLOCK_STATE)

def clock_view(ids, *, ais_only=False):
    state = CLOCK_STATE
    jobs = state.get("ais_jobs" if ais_only else "jobs",{})
    keys = {clean_text(i).lower() for i in ids}
    return dict(now=int(now_local().timestamp()*1000), upload=state.get("stamp",0)//1000,
                jobs={k:jobs[k] for k in keys if k in jobs}, idle=state.get("idle",{}))

def update_global_data(df, *, pending=None, destination=None, uploader="ไม่ระบุ", stamp=None):
    global LAST_UPLOADER
    global DATA, RAW_DATA, ORIGINAL_DATA, LAST_UPDATE, TOTAL_JOBS, TOTAL_CRITICAL, TOTAL_MAJOR, TOTAL_MINOR
    global TOTAL_SCT, TOTAL_CWT, TOTAL_ONT, TOTAL_TLC
    prepared = prepare_job_dataframe(df)
    totals = calculate_totals(prepared)
    original = df.fillna("").to_dict(orient="records")
    records = prepared.fillna("").to_dict(orient="records")
    dashboard_rows = build_dashboard_data(prepared)
    with DATA_LOCK:
        if pending is not None:
            mtime = pending.stat().st_mtime_ns
            os.replace(pending, destination)
            try:
                atomic_save_json(UPLOAD_INFO, {"file": destination.name, "mtime_ns": mtime, "username": uploader})
            except OSError:
                app.logger.exception("Could not persist uploader")
                flash("อัปโหลดแล้ว แต่บันทึกชื่อผู้ใช้ลงดิสก์ไม่ได้", "error")
            stamp = datetime.fromtimestamp(mtime / 1e9, TZ)
        LAST_UPLOADER = uploader
        ORIGINAL_DATA, RAW_DATA, DATA = original, records, dashboard_rows
        TOTAL_JOBS, TOTAL_CRITICAL, TOTAL_MAJOR, TOTAL_MINOR = totals["jobs"], totals["critical"], totals["major"], totals["minor"]
        TOTAL_SCT, TOTAL_CWT, TOTAL_ONT, TOTAL_TLC = totals["sct"], totals["cwt"], totals["ont"], totals["tlc"]
        LAST_UPDATE = (stamp or now_local()).strftime("%Y-%m-%d %H:%M:%S")
        try:
            clock_record(stamp or now_local())
        except Exception:
            app.logger.exception("Could not persist status clock")

def get_latest_upload_path():
    files = [p for p in UPLOAD_FOLDER.iterdir() if p.is_file() and p.suffix.lower() in (".xlsx",".xls")]
    return max(files, key=lambda p:p.stat().st_mtime) if files else None

def load_latest_excel_into_memory():
    path = get_latest_upload_path()
    if path is None: return False
    try:
        with DATA_LOCK:
            path = get_latest_upload_path()
            if path is None: return False
            mtime = path.stat().st_mtime_ns
            info = load_json_file(UPLOAD_INFO, {})
            user = "ไม่ระบุ"
            if isinstance(info,dict) and info.get("file")==path.name and info.get("mtime_ns")==mtime:
                user = info.get("username") or user
            update_global_data(pd.read_excel(path), uploader=user, stamp=datetime.fromtimestamp(mtime / 1e9,TZ))
        return True
    except Exception as exc:
        app.logger.exception("Cannot load Excel %s: %s", path, exc)
        return False

def load_daily_osp_history():
    global DAILY_OSP_HISTORY
    DAILY_OSP_HISTORY = load_history(DAILY_OSP_FILE)
    return DAILY_OSP_HISTORY

def save_daily_osp_snapshot(slot="Manual", allow_duplicate=False):
    global DAILY_OSP_HISTORY
    if not RAW_DATA: load_latest_excel_into_memory()
    if not RAW_DATA: raise ValueError("ยังไม่มีข้อมูล กรุณา Upload Excel ก่อน")
    with DATA_LOCK:
        prepared = pd.DataFrame(RAW_DATA)
        source_update = LAST_UPDATE
    now = now_local()
    sub = prepared["Sub System"].fillna("").astype(str).str.strip()
    pri = normalize_priority_series(prepared)
    rows = []
    for name in VALID_SUBSYSTEMS:
        m = sub.eq(name)
        rows.append({"subsystem": name, "critical": int((m & pri.eq("critical")).sum()),
                     "major": int((m & pri.eq("major")).sum()), "minor": int((m & pri.eq("minor")).sum()),
                     "total": int(m.sum())})
    record = {"timestamp": now.strftime("%d/%m/%Y %H:%M:%S"), "iso_timestamp": now.isoformat(),
              "date": now.strftime("%Y-%m-%d"), "slot": slot, "last_update": source_update,
              "totals": {"critical": sum(r["critical"] for r in rows), "major": sum(r["major"] for r in rows),
                         "minor": sum(r["minor"] for r in rows), "grand_total": sum(r["total"] for r in rows)},
              "subsystems": rows}
    mask = home_3bb_mask(prepared)
    record["network_totals"] = {}
    for network, subset in (("ais", prepared.loc[~mask]), ("3bb", prepared.loc[mask])):
        totals = calculate_totals(subset)
        record["network_totals"][network] = {
            "critical": totals["critical"], "major": totals["major"],
            "minor": totals["minor"], "grand_total": totals["jobs"]}
    if not allow_duplicate and any(r.get("date")==record["date"] and r.get("slot")==slot for r in DAILY_OSP_HISTORY):
        return DAILY_OSP_HISTORY[-1], False
    DAILY_OSP_HISTORY.append(record)
    DAILY_OSP_HISTORY = DAILY_OSP_HISTORY[-DAILY_OSP_MAX_RECORDS:]
    save_history(DAILY_OSP_FILE, DAILY_OSP_HISTORY)
    return record, True

def load_resource_history():
    global RESOURCE_HISTORY
    RESOURCE_HISTORY = load_history(RESOURCE_FILE)
    return RESOURCE_HISTORY

# A team can hold several jobs at once. The one it is working on is the most advanced:
# On-Site > Departed > Accepted > Assigned > Held.
STATUS_RANK = (("on-site", 5), ("onsite", 5), ("departed", 4), ("accepted", 3), ("assigned", 2), ("held", 1))

def status_rank(status):
    low = clean_text(status).lower()
    return max((r for k, r in STATUS_RANK if k in low), default=0)

# The JobMonitor export has no SITE_CODE column, but every Job Title starts with it:
# "[Important] PADUM-[1605]SitePriority=..." -> PADUM (matches SITE_CODE of the
# "Data Job done" export for 99.6% of jobs; the rest carry a sub-site suffix like LWSWB_RM).
TITLE_TAGS_RE = re.compile(r"^(\s*\[[^\]]*\]\s*)+")
SITE_CODE_RE = re.compile(r"[A-Za-z0-9_./]{2,40}")

def site_code_from_title(title):
    t = TITLE_TAGS_RE.sub("", clean_text(title))
    if "-" not in t: return ""
    code = t.split("-", 1)[0].strip()
    return code if SITE_CODE_RE.fullmatch(code) else ""

# Resource Monitor company filter: zone -> company.
ZONE_COMPANY = {"DMP": "DMP", "Origin": "Origin"}

def zone_company(zone):
    return ZONE_COMPANY.get(zone, "Ex-Press")

def save_resource_snapshot():
    global RESOURCE_HISTORY
    stamp = now_local()
    rows = []
    df = pd.DataFrame(RAW_DATA) if RAW_DATA else pd.DataFrame()
    for t in dashboard_teams():
        user=t["user"]
        jobs = df[df["Assign to"].fillna("").astype(str).str.strip().str.casefold()==user.casefold()] if "Assign to" in df else df.iloc[0:0]
        job_list = [{"job_id":clean_text(j.get("Job ID",j.get("JobID",""))),"status":clean_text(j.get("Status","")),
                     "priority":clean_text(j.get("Priority","")),"create_time":clean_text(j.get("Create Time","")),
                     "site":site_code_from_title(j.get("Job Title",""))}
                    for j in jobs.to_dict("records")]
        # Each cell used to show the first job with every job's status joined ("Accepted, On-Site"),
        # so the status often belonged to another job. Show the team's current job with its own status.
        main = max(job_list, key=lambda j: status_rank(j["status"])) if job_list else {}
        rows.append({"zone":t["zone"],"user":user,"status":main.get("status",""),"job_id":main.get("job_id",""),
                     "priority":main.get("priority",""),"create_time":main.get("create_time",""),"site":main.get("site",""),
                     "due_status":resource_due_status(main.get("priority",""),main.get("create_time",""),stamp),
                     "job_count":len(job_list),
                     "others":[{"job_id":j["job_id"],"status":j["status"],"site":j["site"]} for j in job_list if j is not main]})
    # The page shows 30-minute slots, so file the snapshot under its slot (23:17 -> 23:00).
    # An upload mid-slot replaces that slot's earlier snapshot, so a slot shows its latest state.
    slot=f"{stamp.hour:02d}:{0 if stamp.minute < 30 else 30:02d}"
    rec={"date":stamp.strftime("%Y-%m-%d"),"time":slot,"timestamp":stamp.isoformat(),"rows":rows}
    RESOURCE_HISTORY=[r for r in RESOURCE_HISTORY if not (r.get("date")==rec["date"] and r.get("time")==slot)]
    RESOURCE_HISTORY.append(rec)
    RESOURCE_HISTORY=RESOURCE_HISTORY[-RESOURCE_MONITOR_MAX_RECORDS:]
    save_history(RESOURCE_FILE,RESOURCE_HISTORY)
    return rec

def resource_due_status(priority, create_time, now=None):
    p=clean_text(priority).lower()
    if not create_time: return ""
    try:
        dt=pd.to_datetime(create_time, errors="coerce")
        if pd.isna(dt): return ""
        if getattr(dt,"tzinfo",None) is None: dt=dt.tz_localize(TZ)
        else: dt=dt.tz_convert(TZ)
        hours=((now or now_local())-dt.to_pydatetime()).total_seconds()/3600
        if p=="critical":
            return "Indue" if hours < 3 else "Outdue"
        if p=="major":
            return "Indue" if hours < 10 else "Outdue"
    except Exception:
        return ""
    return ""

def background_scheduler():
    last_minute = None
    while True:
        now=now_local()
        minute = now.strftime("%Y-%m-%d %H:%M")
        if minute != last_minute:
            last_minute = minute
            try:
                if now.minute in (0,30):
                    save_resource_snapshot()
                hhmm = now.strftime("%H:%M")
                if hhmm in DAILY_OSP_TIMES:
                    save_daily_osp_snapshot(hhmm)
                if hhmm == "03:20":   # consistent copy of the sign-in database for the nightly file backup
                    try: acc.backup(acc.AUTH_DB.with_name("auth-backup.db"))
                    except Exception: app.logger.exception("Auth DB backup failed")
                if hhmm == "03:15":   # Job Map: refresh the site position table once a day
                    threading.Thread(target=rebuild_site_table, name="site-table", daemon=True).start()
            except Exception:
                app.logger.exception("Scheduled snapshot failed")
        time.sleep(15)

def get_request_value(name):
    payload=request.get_json(silent=True) or {}
    return payload.get(name, request.form.get(name,""))

AREA_FILE = BASE_DIR / "areas.json"
AREA_LOCK = threading.Lock()

def status_monitor_frame(*, ais_only=False):
    """Both team rosters use the same uploaded jobs, before network and subsystem filters."""
    frame = pd.DataFrame(ORIGINAL_DATA)
    if frame.empty:
        return frame
    if ais_only:
        priority = normalize_priority_series(frame).str.replace(r"[\u200b\ufeff]", "", regex=True).str.strip()
        frame = frame.loc[priority.isin(("critical", "major", "minor"))]
    status = normalize_status_series(frame).str.replace(r"[\s\u200b\ufeff]", "", regex=True)
    frame = frame.loc[~status.str.contains("done(notleave)", regex=False)].copy()
    if "Job ID" not in frame:
        frame["Job ID"] = ""
    for col in ("JobID","JB ID","JB_ID"):
        if col in frame:
            blank = frame["Job ID"].map(clean_text).eq("")
            frame.loc[blank,"Job ID"] = frame.loc[blank,col]
    ids = frame["Job ID"].map(clean_text).str.casefold()
    return frame.loc[ids.ne("") & ~ids.duplicated()].copy()

def dashboard_area_rows(frame=None):
    if frame is None:
        frame = status_monitor_frame(ais_only=True)
    edits = load_json_file(AREA_FILE, {})
    return [dict(row, area=edits.get(row["user"], row.get("area", "")))
            for row in build_dashboard_data(frame)]

@app.route("/save_area", methods=["POST"])
def save_area():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or not isinstance(payload.get("area"), str):
        return jsonify(success=False), 400
    user = clean_text(payload.get("user"))
    if user not in {t["user"] for t in dashboard_teams()}:
        return jsonify(success=False), 400
    area = payload["area"].strip()
    with AREA_LOCK:
        edits = load_json_file(AREA_FILE, {})
        edits[user] = area
        atomic_save_json(AREA_FILE, edits)
    return jsonify(success=True, area=area)

@app.route("/save_remark", methods=["POST"])
def save_remark():
    user=clean_text(get_request_value("user")); remark=clean_text(get_request_value("remark"))
    if not user: return jsonify(success=False,message="ไม่พบ User"),400
    REMARKS[user]=remark; atomic_save_json(REMARK_FILE,REMARKS)
    return jsonify(success=True,user=user,remark=remark)

@app.route("/save_contact", methods=["POST"])
def save_contact():
    user=clean_text(get_request_value("user")); contact=clean_text(get_request_value("contact"))
    if not user: return jsonify(success=False,message="ไม่พบ User"),400
    CONTACTS[user]=contact; atomic_save_json(CONTACT_FILE,CONTACTS)
    return jsonify(success=True,user=user,contact=contact)

def parse_available_on(remark, now=None):
    """Return the datetime when a team becomes available from Remark.

    Supported examples:
      - Available on 22:00
      - Available on 22.00
      - Available on 03/10/2026 22:00
      - Available on 03-10-2026 22:00
      - Available on 03/10/26 22:00

    If no date is supplied, today's date in Asia/Bangkok is used.
    Returns None when the remark does not contain a usable Available on time.
    """
    text = clean_text(remark)
    if not text:
        return None

    now = now or datetime.now(ZoneInfo("Asia/Bangkok"))

    m = re.search(
        r"available\s+on\s+"
        r"(?:(\d{1,2})[/-](\d{1,2})[/-](\d{2,4})\s+)?"
        r"(\d{1,2})[:.](\d{2})",
        text,
        flags=re.IGNORECASE,
    )
    if not m:
        return None

    day, month, year, hour, minute = m.groups()
    hour = int(hour)
    minute = int(minute)
    if hour > 23 or minute > 59:
        return None

    if day and month and year:
        year = int(year)
        if year < 100:
            year += 2000
        try:
            return datetime(
                year, int(month), int(day), hour, minute,
                tzinfo=ZoneInfo("Asia/Bangkok")
            )
        except ValueError:
            return None

    return datetime(
        now.year, now.month, now.day, hour, minute,
        tzinfo=ZoneInfo("Asia/Bangkok")
    )


# -----------------------------------------------------------------------------
# OSP Job Aging Summary
# -----------------------------------------------------------------------------
# Order requested for Dashboard OSP BKK.  FTTX / EDS IPLC are intentionally
# excluded from this summary because they are not part of the requested groups.
OSP_AGING_GROUPS = [
    ("EDS", [
    "EDS-OSP",
    "ETS-OSP",
    "EDS SW NODE-OSP",
    "EDS IPLC-OSP",
]),
    ("FBB", ["FTTB-OSP", "FTTH-OSP", "Splitter-OSP"]),
    ("MBB", ["Transmission-OSP"]),
]

# The Excel export may use one of these names for the Job title.  Create Time
# is handled separately below.
TITLE_COLUMN_CANDIDATES = [
    "Title", "Job Title", "Job title", "Job_Title", "TITLE",
    "ชื่อ Job", "Job Name", "Description", "รายละเอียด",
]
CREATE_TIME_COLUMN_CANDIDATES = [
    "Create Time", "Created Time", "CreateTime", "CreatedTime",
    "Create Date", "Created Date", "วันที่สร้าง", "เวลาสร้าง",
]


def _find_column(df, candidates):
    if df.empty:
        return None
    exact = {str(c).strip().casefold(): c for c in df.columns}
    for candidate in candidates:
        found = exact.get(candidate.casefold())
        if found is not None:
            return found
    # Small fallback for exports with extra spaces / punctuation.
    normalized = {}
    for c in df.columns:
        key = re.sub(r"[^a-z0-9ก-๙]+", "", str(c).strip().casefold())
        normalized[key] = c
    for candidate in candidates:
        key = re.sub(r"[^a-z0-9ก-๙]+", "", candidate.casefold())
        if key in normalized:
            return normalized[key]
    return None


def _parse_aging_datetime(value):
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    try:
        if isinstance(value, datetime):
            dt = value
        else:
            dt = pd.to_datetime(value, dayfirst=True, errors="coerce")
            if pd.isna(dt):
                return None
            if hasattr(dt, "to_pydatetime"):
                dt = dt.to_pydatetime()
        if dt.tzinfo is None:
            return dt.replace(tzinfo=ZoneInfo("Asia/Bangkok"))
        return dt.astimezone(ZoneInfo("Asia/Bangkok"))
    except Exception:
        return None


def _transmission_type(title):
    """Classify Transmission-OSP by keywords in the Job title."""
    text = clean_text(title).casefold()
    if "node b down" in text:
        return "BBU"
    if "rru" in text:
        return "RRU"
    if "highloss" in text or "high loss" in text:
        return "High loss"
    if "ร้องเรียน" in text:
        return "ร้องเรียน"
    return "Optic LOS"


# Age buckets: (key, upper bound in hours, exclusive; None = no upper bound), in display order.
# Mutually exclusive: a job lands in the first bucket whose bound is above its age.
AGING_DAY_BUCKETS = [("today", 24), ("lt3", 72), ("lt7", 168), ("lt15", 360), ("over15", None)]
AGING_HOUR_BUCKETS = [("h3", 3), ("h10", 10), ("h24", 24), ("over24", None)]


def _empty_aging_counts(buckets=AGING_DAY_BUCKETS):
    return {**{key: 0 for key, _ in buckets}, "total": 0}


def _add_aging_bucket(counts, age_hours, buckets=AGING_DAY_BUCKETS):
    key = next(k for k, upper in buckets if upper is None or age_hours < upper)
    counts[key] += 1
    counts["total"] += 1


def build_osp_aging_summary(job_df, buckets=AGING_DAY_BUCKETS):
    """Build the requested grouped OSP aging table from Create Time.
    buckets picks the age columns: days (OSP Job Aging Summary) or hours (the hour table)."""
    rows = []
    if job_df is None or job_df.empty:
        return rows

    subsystem_col = "Sub System" if "Sub System" in job_df.columns else None
    if subsystem_col is None:
        return rows

    title_col = _find_column(job_df, TITLE_COLUMN_CANDIDATES)
    create_col = _find_column(job_df, CREATE_TIME_COLUMN_CANDIDATES)
    if create_col is None:
        # Keep the table structure valid when an old Excel file has no Create Time.
        create_col = None

    now = datetime.now(ZoneInfo("Asia/Bangkok"))
    subsystem_series = job_df[subsystem_col].fillna("").astype(str).str.strip()
    priority_series = normalize_priority_series(job_df)

    # Filter exactly like the main Job Monitor before aging the jobs.
    status_series = normalize_status_series(job_df)
    valid_mask = subsystem_series.isin({s for _, subs in OSP_AGING_GROUPS for s in subs})
    valid_mask &= ~status_series.str.contains("done(not leave)", regex=False)
    valid_mask &= priority_series.ne("") & priority_series.ne("none")
    filtered = job_df.loc[valid_mask].copy()
    filtered_subsystems = subsystem_series.loc[filtered.index]
    filtered_priority = priority_series.loc[filtered.index]

    # Build one accumulator per requested display row.
    accumulators = {}
    for group_name, subsystems in OSP_AGING_GROUPS:
        for subsystem in subsystems:
            if subsystem == "Transmission-OSP":
                for kind in ("Optic LOS", "BBU", "RRU", "High loss", "ร้องเรียน"):
                    accumulators[(group_name, subsystem, kind)] = {
                        p: _empty_aging_counts(buckets) for p in ("critical", "major", "minor")}
            else:
                accumulators[(group_name, subsystem, None)] = {
                    p: _empty_aging_counts(buckets) for p in ("critical", "major", "minor")}

    for idx, row in filtered.iterrows():
        subsystem = str(filtered_subsystems.loc[idx]).strip()
        priority = str(filtered_priority.loc[idx]).strip().casefold()
        if priority not in ("critical", "major", "minor"):
            continue

        create_dt = _parse_aging_datetime(row[create_col]) if create_col else None
        # A Job without a usable Create Time cannot be assigned an age bucket.
        if create_dt is None:
            continue
        age_hours = max((now - create_dt).total_seconds() / 3600.0, 0.0)

        kind = _transmission_type(row[title_col]) if subsystem == "Transmission-OSP" and title_col else (
            "Optic LOS" if subsystem == "Transmission-OSP" else None
        )
        key = ("MBB", subsystem, kind) if subsystem == "Transmission-OSP" else next(
            (k for k in accumulators if k[1] == subsystem and k[2] is None), None
        )
        if key is None:
            continue
        _add_aging_bucket(accumulators[key][priority], age_hours, buckets)

    for group_name, subsystems in OSP_AGING_GROUPS:
        for subsystem in subsystems:
            if subsystem == "Transmission-OSP":
                for kind in ("Optic LOS", "BBU", "RRU", "High loss", "ร้องเรียน"):
                    a = accumulators[(group_name, subsystem, kind)]
                    rows.append(_make_aging_row(group_name, kind, a, subsystem=subsystem, transmission=True))
            else:
                a = accumulators[(group_name, subsystem, None)]
                rows.append(_make_aging_row(group_name, subsystem, a, subsystem=subsystem, transmission=False))
    return rows


def _make_aging_row(group_name, label, a, subsystem="", transmission=False):
    row = {
        "group": group_name,
        "subsystem": subsystem,
        "label": label,
        "transmission": transmission,
    }
    grand = 0
    for priority in ("critical", "major", "minor"):
        counts = a[priority]
        for key, value in counts.items():
            row[f"{priority}_{key}"] = value
        grand += counts["total"]
    row["total"] = grand
    return row


DONE_SUBSYSTEM_GROUPS = {
    "all": [
        "EDS-OSP", "ETS-OSP", "EDS SW NODE-OSP", "EDS IPLC-OSP",
        "FTTB-OSP", "FTTH-OSP", "FTTX-OSP", "Splitter-OSP",
        "Transmission-OSP",
    ],
    "mbb": ["Transmission-OSP"],
    "eds": ["EDS-OSP", "ETS-OSP", "EDS SW NODE-OSP", "EDS IPLC-OSP"],
    "fbb": ["FTTB-OSP", "FTTH-OSP", "FTTX-OSP", "Splitter-OSP"],
}


def build_done_not_leave_by_group(source_df):
    """Return JSON-safe Done(Not Leave) totals grouped by the selected OSP subsystem group."""
    result = {}
    if source_df is None or source_df.empty or "Sub System" not in source_df.columns:
        for key in DONE_SUBSYSTEM_GROUPS:
            result[key] = {"total": 0, "rows": []}
        return result

    subsystem = source_df["Sub System"].fillna("").astype(str).str.strip()
    status = (source_df["Status"].fillna("").astype(str).str.strip().str.casefold()
              if "Status" in source_df.columns else pd.Series("", index=source_df.index))
    user = (source_df["Assign to"].fillna("").astype(str).str.strip()
            if "Assign to" in source_df.columns else pd.Series("", index=source_df.index))

    done_mask = status.eq("done(not leave)")

    for group_key, allowed in DONE_SUBSYSTEM_GROUPS.items():
        mask = done_mask & subsystem.isin(allowed)
        counts = user.loc[mask].replace("", "(ไม่ระบุ User)").value_counts()
        rows = [
            {"user": str(name), "count": int(count)}
            for name, count in counts.items()
        ]
        result[group_key] = {
            "total": int(mask.sum()),
            "rows": rows,
        }

    return result


# Zone columns of the home page; a job's Zone looks like "MNM-AREA1 (Bangkok-ST2)".
HOME_ZONE_RULES = [("SCT", "Bangkok-ST2"), ("CWT", "Bangkok-CWT"), ("ONT", "Bangkok-ONT"), ("TLC", "Bangkok-TLC")]

def home_3bb_mask(frame):
    zone = frame.get("Zone", pd.Series("", index=frame.index, dtype=str))
    return zone.fillna("").astype(str).str.upper().str.contains(THREE_BB_CODE, na=False)

def home_subset(frame, network):
    if network == "all":
        return frame
    mask = home_3bb_mask(frame)
    return frame.loc[mask if network == "3bb" else ~mask]

def build_zone_group_summary(job_df, network="all"):
    """Pivot like the team's Excel: rows = EDS / FBB / MBB with Critical / Major / Minor
    underneath, columns = zones. Counts the same jobs as OSP Job Aging Summary."""
    zones = [] if network == "3bb" else [name for name, _ in HOME_ZONE_RULES]
    if network != "ais":
        zones.extend(code[5:] for code in THREE_BB_ZONES)
    priorities = ["Critical", "Major", "Minor"]
    empty = lambda: {**{z: 0 for z in zones}, "อื่นๆ": 0, "total": 0}
    groups = [{"group": g, "totals": empty(), "rows": [{"priority": p, **empty()} for p in priorities]}
              for g, _ in OSP_AGING_GROUPS]
    grand = empty()
    if job_df is not None and not job_df.empty and "Sub System" in job_df.columns:
        sub = job_df["Sub System"].fillna("").astype(str).str.strip()
        pri = normalize_priority_series(job_df)
        status = normalize_status_series(job_df)
        zone_text = job_df["Zone"].fillna("").astype(str) if "Zone" in job_df.columns else pd.Series("", index=job_df.index)
        group_of = {s: i for i, (_, subs) in enumerate(OSP_AGING_GROUPS) for s in subs}
        for idx in job_df.index:
            gi = group_of.get(sub.loc[idx])
            p = pri.loc[idx]
            if gi is None or p not in ("critical", "major", "minor") or "done(not leave)" in status.loc[idx]:
                continue
            # One bucket per job even when a source cell lists several zones.
            zone = zone_text.loc[idx]
            match = THREE_BB_CODE.search(zone.upper())
            z = (match.group()[5:] if match else
                 next((name for name, token in HOME_ZONE_RULES if token.lower() in zone.lower()), "อื่นๆ"))
            g = groups[gi]
            row = g["rows"][["critical", "major", "minor"].index(p)]
            for bucket in (row, g["totals"], grand):
                bucket[z] += 1
                bucket["total"] += 1
    for g in groups:
        g["rows"] = [r for r in g["rows"] if r["total"]]
    cols = zones + (["อื่นๆ"] if grand["อื่นๆ"] else [])
    return {"zones": cols, "groups": groups, "grand": grand}

def home_unavailable_reason(network, zone, remark, now):
    import unicodedata
    text = unicodedata.normalize("NFKC", clean_text(remark)).replace("\u200b","").replace("\ufeff","")
    minutes = now.hour * 60 + now.minute
    if network == "3bb":
        if re.search(r"หยุด|(?:^|[^a-z])plan(?![a-z])|(?:^|[^ก-๎]|ทีม|พนักงาน|ช่าง|ขอ|วัน|ติด)ลา(?=$|[^ก-๎]|ป่วย|กิจ|พัก|งาน|คลอด|บวช|ครึ่ง|ทั้ง|ช่วง|เช้า|บ่าย|วันนี้|พรุ่งนี้|ต่อ|ประจำ|ไป|วันที่)",text,re.I):
            return "missing"
        day = bool(re.search(r"(?<![a-z])day(?![a-z])",text,re.I))
        night = bool(re.search(r"(?<![a-z])night(?![a-z])",text,re.I))
        return "outside" if day != night and day != (510 <= minutes < 1230) else None
    if re.search(r"ไม่มี\s*ทีม|ทีม\s*ลา(?!ด)|รถ\s*เสีย|(?:^|\s)ลา(?:$|\s|ป่วย|กิจ|พัก)",text):
        return "missing"
    local = zone.casefold() in ("dmp","origin")
    full_day = zone.strip().upper() in ("EDS BKK", "SCT")
    night = not full_day and not local and bool(re.search(r"(?<![a-z0-9_])night(?![a-z0-9_])|on[ -]?call",text,re.I))
    match = re.search(r"(?:avliable|available|avialable|avlable|aviable|aviliable|avilable)\s+on\s*(?:(\d{1,2})[/-](\d{1,2})[/-](\d{2,4})\s+)?([01]?\d|2[0-3])[:.]([0-5]\d)(?!\d)",text,re.I)
    if match:
        dd,mm,yy,h,m = match.groups()
        if yy:
            year = int(yy)
            year += 2000 if len(yy)==2 else -543 if year>2400 else 0
            try:
                if now < now.replace(year=year,month=int(mm),day=int(dd),hour=int(h),minute=int(m),second=0,microsecond=0):
                    return "late"
            except ValueError:
                pass
        else:
            def shift_min(v):
                return v+1440 if night and v<480 else v
            if shift_min(minutes)<shift_min(int(h)*60+int(m)):
                return "late"
    active = (360<=minutes<1080) if local else (night != (480<=minutes<1260))
    return None if full_day or active else "outside"


def home_team_counts(frame, network, now=None):
    now = now or datetime.now(ZoneInfo("Asia/Bangkok"))
    if "Status" in frame:
        done = frame["Status"].fillna("").astype(str).str.replace(r"[\s\u200b\ufeff]","",regex=True).str.lower().eq("done(notleave)")
        frame = frame.loc[~done]
    result = dict.fromkeys(("working","onsite","departed","free","other","missing","late","outside","ready","unavailable","total"),0)
    for net in (("ais","3bb") if network=="all" else (network,)):
        sub = home_subset(frame,net)
        if net=="ais":
            remarks=load_json_file(REMARK_FILE,REMARKS)
            rows=[(r["zone"],remarks.get(r["user"],r["remark"]),r["job_count"],r["status_text"]) for r in build_dashboard_data(sub)]
        else:
            edits=load_json_file(TEAM3_FIELDS,{})
            groups=team3_groups(edits)
            roster=[(*key.split("/",1),name) for key,staff in groups.items() for name in (staff or [""])]
            jobs=status_3bb_data(roster,sub)["jobs"]
            rows=[(key.split("/",1)[0],edits.get(key,{}).get("remark",""),len(jobs.get(key,[])),", ".join(st for _,st in jobs.get(key,[]))) for key in groups]
        for zone,remark,count,status in rows:
            reason=home_unavailable_reason(net,zone,remark,now)
            normalized=re.sub(r"[ -]","",status.casefold())
            active_spare = (net=="ais" and zone.strip().casefold()=="team spare" and count
                            and any(st in ("depart","departed","onsite") for st in normalized.split(",")))
            if active_spare and reason=="outside":
                reason=None
            if reason:
                key=reason
            elif not count:
                key="free"
            elif "onsite" in normalized:
                key="onsite"
            elif "departed" in normalized or active_spare:
                key="departed"
            elif "assigned" in normalized or "accepted" in normalized:
                key="working"
            else:
                key="other"
            result[key]+=1
            result["total"]+=1
    result["unavailable"]=sum(result[k] for k in ("missing","late","outside"))
    result["ready"]=result["total"]-result["unavailable"]
    return result


@app.route("/api/home/team-availability")
def home_team_availability():
    network=all_jobs_network() if request.args.get("network") else "ais"
    with DATA_LOCK:
        current=RAW_DATA
    return jsonify(home_team_counts(pd.DataFrame(current),network))


def build_home_summary(job_df, done_source_df, team_df, network):
    """Build the summary tables/cards used by Dashboard OSP BKK."""

    # Existing subsystem summary is kept for the chart above the aging table.
    priority_names = ["Critical", "Major", "Minor"]
    subsystem_summary = []
    if not job_df.empty and "Sub System" in job_df.columns:
        subsystem_series = job_df["Sub System"].fillna("").astype(str).str.strip()
        priority_series = normalize_priority_series(job_df)
        for subsystem in VALID_SUBSYSTEMS:
            counts = {name: int(((subsystem_series.eq(subsystem)) & (priority_series.eq(name.lower()))).sum()) for name in priority_names}
            counts["total"] = sum(counts.values())
            subsystem_summary.append({"subsystem": subsystem, **{k.lower(): v for k, v in counts.items()}})
    else:
        subsystem_summary = [{"subsystem": name, "critical": 0, "major": 0, "minor": 0, "total": 0} for name in VALID_SUBSYSTEMS]

    osp_aging_summary = build_osp_aging_summary(job_df)
    osp_aging_hours = build_osp_aging_summary(job_df, AGING_HOUR_BUCKETS)
    zone_group_summary = build_zone_group_summary(job_df, network)
    # Done(Not Leave) must be counted from the original upload because
    # prepare_job_dataframe() intentionally removes those rows.
    done_not_leave_by_group = build_done_not_leave_by_group(done_source_df)
    done_not_leave_total = int(done_not_leave_by_group.get("all", {}).get("total", 0))

    zone_summary = [{"zone": z, "jobs": zone_group_summary["grand"][z]}
                    for z in zone_group_summary["zones"]]
    zone_summary.append({"zone": "Total", "jobs": zone_group_summary["grand"]["total"]})
    return {
        "subsystem_summary": subsystem_summary,
        "osp_aging_summary": osp_aging_summary,
        "osp_aging_hours": osp_aging_hours,
        "zone_group_summary": zone_group_summary,
        "done_not_leave_by_group": done_not_leave_by_group,
        "done_not_leave_total": done_not_leave_total,
        "zone_summary": zone_summary,
        "team_summary": home_team_counts(team_df,network),
    }

@app.route("/", methods=["GET"])
def index():
    network = all_jobs_network() if request.args.get("network") else "ais"
    if not ORIGINAL_DATA and not RAW_DATA:
        load_latest_excel_into_memory()
    with DATA_LOCK:
        current, original, updated, uploader = RAW_DATA, ORIGINAL_DATA, LAST_UPDATE, LAST_UPLOADER
    team_df = pd.DataFrame(current)
    count_3bb = int(home_3bb_mask(team_df).sum())
    tabs = [("all", "ทั้งหมด", len(current)), ("ais", "AIS", len(current)-count_3bb),
            ("3bb", "3BB", count_3bb)]
    label = next(name for key, name, _ in tabs if key == network)
    jobs = home_subset(team_df, network)
    done = home_subset(pd.DataFrame(original), network)
    totals = calculate_totals(jobs)
    latest = DAILY_OSP_HISTORY[-1] if DAILY_OSP_HISTORY else None
    if latest and network != "all":
        saved = latest.get("network_totals", {}).get(network)
        latest = dict(latest, totals=saved) if saved is not None else None
    return render_template("home.html", network=network, label=label, tabs=tabs,
        total_jobs=totals["jobs"], total_critical=totals["critical"], total_major=totals["major"],
        total_minor=totals["minor"], last_update=updated, uploaded_by=uploader, latest_osp=latest,
        **build_home_summary(jobs, done, team_df, network))

def upload_job_excel(*, monitor_page=False):
    received=now_local().astimezone(TZ).replace(tzinfo=None)
    file=request.files.get("file")
    if not file or not file.filename:
        flash("กรุณาเลือกไฟล์ Excel ก่อน Upload","error"); return redirect(request.path)
    suffix=Path(file.filename).suffix.lower()
    filename=(secure_filename(Path(file.filename).stem) or "JobMonitor") + suffix
    if suffix not in (".xlsx",".xls"):
        flash("รองรับเฉพาะไฟล์ .xlsx และ .xls","error"); return redirect(request.path)
    path=UPLOAD_FOLDER/filename
    try:
        frame = pd.read_excel(file.stream)
        missing = [key for key in ("Sub System","Status","Priority","Assign to") if key not in frame.columns]
        if missing:
            flash("ไม่พบคอลัมน์ " + ", ".join(missing), "error")
            return redirect(request.path)
        from tempfile import NamedTemporaryFile
        with NamedTemporaryFile(dir=UPLOAD_FOLDER, delete=False) as tmp:
            pending = Path(tmp.name)
        try:
            file.stream.seek(0)
            file.save(pending)
            account = dict(g.user or {})
            username = clean_text(account.get("username")) or clean_text(account.get("display_name")) or "ไม่ระบุ"
            display = clean_text(account.get("display_name"))
            if display and display.casefold()!=username.casefold():
                uploader_label = f"{display} ({username})"
            else:
                uploader_label = username
            update_global_data(frame, pending=pending, destination=path, uploader=uploader_label)
            if monitor_page:
                jr_auto(frame,received,filename,uploader_label)
        finally:
            pending.unlink(missing_ok=True)
        flash(f"Upload สำเร็จ: {filename}","success")
        # Resource Monitor follows every upload: refresh the current 30-minute slot now
        # instead of waiting for the next :00 / :30 snapshot.
        try: save_resource_snapshot()
        except Exception: app.logger.exception("Resource snapshot after upload failed")
        try: record_team_closures()
        except Exception: app.logger.exception("Team Done closures after upload failed")
    except Exception as exc:
        flash(f"อ่านไฟล์ไม่สำเร็จ: {exc}","error")
    return redirect(request.path)

def ais_job_details(records):
    grouped = {}
    for record in records:
        team = clean_text(record.get("Assign to")).casefold()
        if not team:
            continue
        code = next((clean_text(record.get(k)) for k in ("Job ID","JobID","JB ID","JB_ID") if clean_text(record.get(k))), "")
        status = clean_text(record.get("Status")) or "ไม่ระบุ"
        grouped.setdefault(team, []).append((code or "ไม่ระบุ Job ID", status))
    return grouped


@app.route("/dashboard", methods=["GET","POST"])
def dashboard():
    if request.method=="POST":
        return upload_job_excel()
    if not ORIGINAL_DATA: load_latest_excel_into_memory()
    with DATA_LOCK:
        frame = status_monitor_frame(ais_only=True)
        rows = apply_group_rowspans(dashboard_area_rows(frame))
        totals = calculate_totals(frame)
        details = ais_job_details(frame.to_dict("records"))
        for row in rows:
            row["jobs"] = details.get(row["user"].strip().casefold(), [])
        view = dict(data=rows, timers=clock_view((j for row in rows for j,s in row["jobs"]),ais_only=True), total_jobs=totals["jobs"],
                    total_critical=totals["critical"],total_major=totals["major"],total_minor=totals["minor"],
                    last_update=LAST_UPDATE,uploaded_by=LAST_UPLOADER)
    return render_template("index.html",**view)

THREE_BB_ZONES = ("RC10-NTB", "RC10-BKK", "RC10-PTT", "RC10-SPK")
THREE_BB_CODE = re.compile(r"(?<![A-Z0-9_-])(?:" + "|".join(map(re.escape, THREE_BB_ZONES)) + r")(?![A-Z0-9_-])")

def monitor_frame(is_3bb):
    # Split the already filtered OSP jobs. Keep the shared source intact.
    frame = pd.DataFrame(RAW_DATA)
    zone = frame.get("Zone", pd.Series("", index=frame.index, dtype=str))
    matches = zone.fillna("").astype(str).str.upper().str.contains(THREE_BB_CODE, na=False)
    return frame.loc[matches if is_3bb else ~matches].copy()

def status_3bb_data(roster, frame):
    # Resolve exact team / staff matches, using the zone only to break ties.
    def norm(v):
        return " ".join(clean_text(v).casefold().split())
    names, teams = collections.defaultdict(set), collections.defaultdict(set)
    zones = {}
    for i,(zone,team,name) in enumerate(roster):
        key = zone + "/" + (team or str(i))
        zones[key] = zone
        if norm(name):
            names[norm(name)].add(key)
        if team:
            teams[norm(team)].add(key)
    jobs, unmatched, seen = collections.defaultdict(list), [], set()
    for r in frame.to_dict("records"):
        jid = clean_text(r.get("Job ID"))
        status = clean_text(r.get("Status"))
        if not jid or jid.casefold() in seen or re.sub(r"[\s\u200b\ufeff]", "", status.casefold())=="done(notleave)":
            continue
        seen.add(jid.casefold())
        who = norm(r.get("Assign to"))
        keys = teams.get(who) or names.get(who,set())
        zone = clean_text(r.get("Zone")).upper()
        if len(keys)>1:
            local = {k for k in keys if "RC10-"+zones[k] in zone}
            if local:
                keys = local
        if len(keys)==1:
            jobs[next(iter(keys))].append([jid,status or "ไม่ระบุ"])
        else:
            unmatched.append([jid,zone,status,"พบหลายทีม" if keys else "ไม่พบชื่อหรือรหัสทีม"])
    return dict(jobs=dict(jobs), unmatched=unmatched, total=len(seen))


TEAM3_FIELDS = BASE_DIR / "team_3bb_fields.json"

def team3_editor():
    user = g.user or {}
    return clean_text(user.get("username")) or clean_text(user.get("display_name")) or "ไม่ระบุ"

def team3_groups(edits):
    raw=json.loads(Path(app.root_path,"templates","team_3bb.json").read_text(encoding="utf-8"))
    groups={}
    for zone,team,name in raw:
        if not clean_text(team):
            continue
        key=zone+"/"+team
        group=groups.setdefault(key,[])
        if clean_text(name):
            group.append(clean_text(name))
    for key in groups:
        groups[key]=edits.get(key,{}).get("staff",groups[key])
    return groups

def team3_roster():
    groups=team3_groups(load_json_file(TEAM3_FIELDS,{}))
    return [(*key.split("/",1),name) for key,staff in groups.items() for name in (staff or [""])]

@app.route("/api/status_team_3bb/staff",methods=["POST"])
def save_team3_staff():
    import hmac
    payload=request.get_json(silent=True)
    if not isinstance(payload,dict):
        return jsonify(message="ข้อมูลไม่ถูกต้อง"),400
    if not hmac.compare_digest(str(payload.get("pin","")).encode(),os.environ.get("TEAM3_STAFF_PIN","1234").encode()):
        return jsonify(message="รหัสแก้ไขไม่ถูกต้อง"),403
    key,staff=payload.get("key"),payload.get("staff")
    if not isinstance(key,str) or not isinstance(staff,list) or len(staff)>4 or any(not isinstance(v,str) or len(v)>150 for v in staff):
        return jsonify(message="ระบุชื่อได้สูงสุด 4 คนต่อทีม"),400
    staff=[" ".join(v.split()) for v in staff if v.strip()]
    if len({n.casefold() for n in staff})!=len(staff):
        return jsonify(message="มีชื่อซ้ำในทีม กรุณาตรวจสอบรายชื่อ"),400
    with AREA_LOCK:
        edits=load_json_file(TEAM3_FIELDS,{})
        groups=team3_groups(edits)
        if key not in groups:
            return jsonify(message="ไม่พบทีม"),404
        if groups[key]!=payload.get("original"):
            return jsonify(message="รายชื่อมีการเปลี่ยนแปลง กรุณารีเฟรชแล้วลองอีกครั้ง"),409
        if groups[key]==staff:
            return jsonify(success=True)
        entry=edits.setdefault(key,{})
        entry["staff"]=staff
        entry["staff_by"]=team3_editor()
        atomic_save_json(TEAM3_FIELDS,edits)
    return jsonify(success=True)

@app.route("/api/status_team_3bb/fields", methods=["POST"])
def save_team3_fields():
    import hmac
    data = request.get_json(silent=True)
    if not isinstance(data,dict):
        return jsonify(success=False),400
    pin = os.environ.get("TEAM3_EDIT_PIN")
    if not pin:
        # Reuse the edit code configured in the existing Status Team template.
        source = Path(app.root_path,"templates","index.html").read_text(encoding="utf-8")
        match = re.search(r"""const\s+EDIT_PASSWORD\s*=\s*['"]([^'"]+)['"]""",source)
        pin = match.group(1) if match else None
    if not pin:
        return jsonify(message="กรุณาตั้งค่า TEAM3_EDIT_PIN บนเซิร์ฟเวอร์"),503
    if not hmac.compare_digest(str(data.get("pin","")).encode(),pin.encode()):
        return jsonify(message="รหัสแก้ไขไม่ถูกต้อง"),403
    key,field,value = (data.get(k) for k in ("key","field","value"))
    valid = {z+"/"+(t or "@"+n) for z,t,n in team3_roster()}
    if not isinstance(key,str) or key not in valid or field not in ("contact","remark","area") or not isinstance(value,str) or len(value)>2000:
        return jsonify(message="ข้อมูลไม่ถูกต้อง"),400
    with AREA_LOCK:
        edits=load_json_file(TEAM3_FIELDS,{})
        entry=edits.setdefault(key,{})
        if entry.get(field,"")!=data.get("original",""):
            return jsonify(message="ข้อมูลถูกเปลี่ยนแล้ว กรุณารีเฟรชก่อนแก้ไข"),409
        value=value.strip()
        if entry.get(field,"")!=value:
            entry[field]=value
            entry[field+"_by"]=team3_editor()
            atomic_save_json(TEAM3_FIELDS,edits)
        return jsonify(success=True,value=value,editor=entry.get(field+"_by",""))


@app.route("/status_team_3bb",methods=["GET","POST"])
def status_team_3bb():
    if request.method=="POST":
        return upload_job_excel()
    if not ORIGINAL_DATA:
        load_latest_excel_into_memory()
    roster = team3_roster()
    with DATA_LOCK:
        frame, updated, uploader = status_monitor_frame(), LAST_UPDATE, LAST_UPLOADER
        work = status_3bb_data(roster,frame)
        timers = clock_view(j for pairs in work["jobs"].values() for j,s in pairs)
    return render_template("status_team_3bb.html",timers=timers,edits=load_json_file(TEAM3_FIELDS,{}),roster=roster,work=work,updated=updated,uploaded_by=uploader)


@app.route("/job_monitor", methods=["GET","POST"])
def job_monitor():
    return monitor_page(False)

@app.route("/job_3bb", methods=["GET","POST"])
def job_3bb():
    return monitor_page(True)

def job_monitor_rows(is_3bb):
    if not is_3bb:
        return monitor_frame(False)
    frame = pd.DataFrame(ORIGINAL_DATA)
    if frame.empty or "Zone" not in frame:
        return frame.iloc[:0].copy()
    zones = frame["Zone"].fillna("").astype(str).str.upper()
    valid = zones.str.contains(THREE_BB_CODE, na=False)
    valid &= ~normalize_status_series(frame).str.contains("done(not leave)", regex=False)
    valid &= ~normalize_priority_series(frame).isin(["", "none"])
    return sort_by_team(frame.loc[valid].copy())

def monitor_page(is_3bb):
    if request.method == "POST":
        return upload_job_excel(monitor_page=True)
    if not (ORIGINAL_DATA if is_3bb else RAW_DATA):
        load_latest_excel_into_memory()
    with DATA_LOCK:
        frame = job_monitor_rows(is_3bb)
        timers = clock_view(frame.get("Job ID",[]))
        updated, uploader = LAST_UPDATE, LAST_UPLOADER
    totals = calculate_totals(frame)
    jobs = frame.to_dict(orient="records")
    counts = collections.Counter()
    if is_3bb:
        for row in jobs:
            codes = set(THREE_BB_CODE.findall(str(row.get("Zone", "")).upper()))
            row["_rc_codes"] = " ".join(sorted(codes))
            counts.update(codes)
    response = make_response(render_template("job_monitor.html",
        timers=timers, mode="3bb" if is_3bb else "jobs", jobs=jobs, rc_zones=THREE_BB_ZONES,
        rc_counts=counts, last_update=updated, uploaded_by=uploader,
        **{"total_" + name: value for name, value in totals.items()}))
    response.headers["Cache-Control"] = "private, no-store"
    return response

# ---------------------------------------------------------------- All Jobs
# Job Monitor for any Sub System: pick several with tick boxes, or a preset.
def is_isp_subsystem(name):
    return re.search(r"(^|[\s-])isp$", name.strip(), re.I) is not None

def all_jobs_presets(subsystems):
    return [
        {"key": "all", "label": "ทั้งหมด", "subs": subsystems},
        {"key": "osp", "label": "OSP (ชุดเดิม)", "subs": [s for s in subsystems if s in VALID_SUBSYSTEMS]},
        {"key": "radio", "label": "Radio-OSP", "subs": [s for s in subsystems if s == "Radio-OSP"]},
        *([{"key": "lamp", "label": "Lamp Site", "subs": ["Lamp Site"]}] if "Lamp Site" in subsystems else []),
        {"key": "isp", "label": "ISP + Power + Facility BS",
         "subs": [s for s in subsystems if is_isp_subsystem(s) or s in ("Power System", "Facility-Base Station")]},
    ]

def all_jobs_network():
    value = request.args.get("network", "all")
    return value if value in ("ais", "3bb") else "all"

def all_jobs_frame(network="all"):
    df = prepare_all_jobs(pd.DataFrame(ORIGINAL_DATA)) if ORIGINAL_DATA else pd.DataFrame()
    if network == "all" or df.empty:
        return df
    zone = df.get("Zone", pd.Series("",index=df.index,dtype=str))
    matches = zone.fillna("").astype(str).str.upper().str.contains(THREE_BB_CODE,na=False)
    return df.loc[matches if network == "3bb" else ~matches].copy()

@app.route("/all_jobs", methods=["GET","POST"])
def all_jobs():
    if request.method == "POST":
        result = upload_job_excel()
        return redirect("/all_jobs?network=" + all_jobs_network()) if request.args.get("network") else result
    if not ORIGINAL_DATA: load_latest_excel_into_memory()
    with DATA_LOCK:
        df = all_jobs_frame(all_jobs_network())
        updated, uploader = LAST_UPDATE, LAST_UPLOADER
    jobs = df.fillna("").to_dict(orient="records") if not df.empty else []
    t = calculate_totals(df) if not df.empty else dict(jobs=0, critical=0, major=0, minor=0, sct=0, cwt=0, ont=0, tlc=0)
    network = all_jobs_network()
    counts_3bb = collections.Counter()
    if network == "3bb":
        for row in jobs:
            codes = set(THREE_BB_CODE.findall(str(row.get("Zone","")).upper()))
            row["_rc_codes"] = " ".join(sorted(codes))
            counts_3bb.update(codes)
    sub = df["Sub System"].fillna("").astype(str).str.strip().replace("", "(ไม่ระบุ)") if not df.empty else pd.Series(dtype=str)
    counts = [{"name": n, "count": int(c)} for n, c in sub.value_counts().items()]
    response = make_response(render_template("job_monitor.html", mode="all", jobs=jobs, total_jobs=t["jobs"], total_critical=t["critical"],
        total_major=t["major"], total_minor=t["minor"], total_sct=t["sct"], total_cwt=t["cwt"],
        total_ont=t["ont"], total_tlc=t["tlc"], last_update=updated, uploaded_by=uploader,
        network=network, rc_zones=THREE_BB_ZONES, rc_counts=counts_3bb,
        subsystem_counts=counts, presets=all_jobs_presets([c["name"] for c in counts])))
    response.headers["Cache-Control"] = "private, no-store"
    return response

@app.route("/resource_monitor")
def resource_monitor():
    if not RAW_DATA: load_latest_excel_into_memory()
    dates=sorted({r.get("date") for r in RESOURCE_HISTORY if r.get("date")},reverse=True)
    selected=request.args.get("date","")
    if selected not in dates: selected=dates[0] if dates else now_local().strftime("%Y-%m-%d")
    day_records=sorted([r for r in RESOURCE_HISTORY if r.get("date")==selected],key=lambda r:r.get("time",""))
    slots=[f"{h:02d}:{m:02d}" for h in range(24) for m in (0,30)]
    users=dashboard_teams(); matrix={u["user"]:{} for u in users}
    for rec in day_records:
        for row in rec.get("rows",[]):
            if row.get("user") in matrix:
                cell={k:clean_text(row.get(k,"")) for k in ("job_id","status","priority","create_time","due_status","site")}
                cell["other_jobs"]=[o for o in (row.get("others") or []) if isinstance(o,dict)]
                cell["others"]=max(int(row.get("job_count") or 0)-1,len(cell["other_jobs"]),0)
                matrix[row["user"]][rec.get("time","")]=cell
    def cell_at(user, slot):
        c=matrix[user].get(slot,{})
        return {"job_id":"","status":c} if isinstance(c,str) else c
    display_rows=[]
    for u in users:
        cells=[]; pos=0
        while pos<len(slots):
            cur=cell_at(u["user"],slots[pos])
            jid=clean_text(cur.get("job_id","")); st=clean_text(cur.get("status","")); span=1
            if jid:
                # Same job AND same status merge; a status change (Departed -> On-Site) starts a new cell.
                while pos+span<len(slots):
                    nxt=cell_at(u["user"],slots[pos+span])
                    if clean_text(nxt.get("job_id",""))!=jid or clean_text(nxt.get("status",""))!=st: break
                    span+=1
            last=cell_at(u["user"],slots[pos+span-1])   # latest snapshot of the span: Indue may have become Outdue
            cells.append({"job_id":jid,"status":st,"priority":clean_text(cur.get("priority","")),"site":clean_text(cur.get("site","") or last.get("site","")),
                "create_time":clean_text(cur.get("create_time","")),"due_status":clean_text(last.get("due_status","")),
                "others":last.get("others",0) if jid else 0,"other_jobs":last.get("other_jobs",[]) if jid else [],
                "span":span,"time":slots[pos]})
            pos+=span
        display_rows.append({"zone":u["zone"],"user":u["user"],"company":zone_company(u["zone"]),"cells":cells})
    companies=list(dict.fromkeys(r["company"] for r in display_rows))
    zones=[{"zone":z,"company":zone_company(z)} for z in dict.fromkeys(r["zone"] for r in display_rows)]
    return render_template("resource_monitor.html",records=day_records,selected_date=selected,available_dates=dates,
        last_update=LAST_UPDATE,slots=slots,users=users,matrix=matrix,display_rows=display_rows,
        companies=companies,zones=zones,version=(RESOURCE_HISTORY[-1].get("timestamp","") if RESOURCE_HISTORY else ""))

@app.route("/resource_version")
def resource_version():
    # Polled by an open Resource Monitor page; it reloads when this changes.
    last=RESOURCE_HISTORY[-1] if RESOURCE_HISTORY else {}
    return jsonify(date=last.get("date",""),time=last.get("time",""),stamp=last.get("timestamp",""))

# ---------------------------------------------------------------- Job Map

# The network drawings are AIS internal data: opening them needs this password
# (set in the server's compose file, never in this public repo). Unset = open (local dev).
MAP_PASSWORD = os.environ.get("NETWORK_PASSWORD", "")
MAP_FAILS = {}
TEAM_ZONE = {t["user"].casefold(): t["zone"] for t in TEAM_DATA}
AREA_NAMES = {"1": "SCT", "2": "ONT", "3": "TLC", "4": "CWT"}
# Sub System -> MBB / FBB / EDS, same grouping as the home page and Job Monitor
SUB_GROUP = {sub.casefold(): g for g, subs in OSP_AGING_GROUPS for sub in subs}
SUB_GROUP.setdefault("fttx-osp", "FBB")   # Job Monitor files FTTX under FBB too

def map_password_error():
    """None when the X-Map-Key header is right, else a (json, status) response."""
    if not MAP_PASSWORD:
        return None
    ip, now_ts = client_ip(), time.time()
    fails = [t for t in MAP_FAILS.get(ip, []) if now_ts - t < 600]
    if len(fails) >= 5:
        return jsonify(success=False, message="ใส่รหัสผิดหลายครั้ง ลองใหม่ใน 10 นาที"), 429
    if request.headers.get("X-Map-Key", "") != MAP_PASSWORD:
        MAP_FAILS[ip] = fails + [now_ts]
        return jsonify(success=False, message="รหัสไม่ถูกต้อง"), 401
    MAP_FAILS.pop(ip, None)
    return None

def rebuild_site_table():
    try:
        sites, from_kmz, hist = nm.build_site_table()
        app.logger.info("Site table rebuilt: %s sites (%s from KMZ OLT, %s from job history, rest SITE_MASTER)", sites, from_kmz, hist)
    except Exception:
        app.logger.exception("Site table rebuild failed")

def map_company(team_zone):
    """Company of the team a job is assigned to — the Job Map's first filter row."""
    if not team_zone:
        return "Workforce"     # Workforce BKK Pool: not dispatched to a team yet
    if team_zone in DASHBOARD_EXCLUDED_ZONES:
        return "AIS"
    return zone_company(team_zone)

def map_jobs():
    now = now_local()
    rows = [dict(r, _done=False) for r in RAW_DATA]
    # Done(Not Leave) jobs are dropped from RAW_DATA (Job Monitor hides them); the map lists
    # them under its "Done" status filter, taken from the original upload.
    if ORIGINAL_DATA:
        odf = pd.DataFrame(ORIGINAL_DATA)
        if {"Sub System", "Status", "Priority"} <= set(odf.columns):
            sub = odf["Sub System"].fillna("").astype(str).str.strip()
            st = normalize_status_series(odf)
            pri = normalize_priority_series(odf)
            done = odf[sub.isin(VALID_SUBSYSTEMS) & st.str.contains("done(not leave)", regex=False)
                       & pri.ne("") & pri.ne("none")]
            rows += [dict(r, _done=True) for r in done.to_dict("records")]
    # Positions written in titles teach us where those sites are, for jobs that have none.
    nm.learn_sites([(site_code_from_title(r.get("Job Title", "")), nm.title_coords(r.get("Job Title", "")))
                    for r in rows if nm.title_coords(r.get("Job Title", ""))])
    kmz = nm.kmz_index()
    out = []
    for r in rows:
        title = clean_text(r.get("Job Title", ""))
        site = site_code_from_title(title)
        lat, lon, precision = nm.locate(title, site, r.get("District Name", ""))
        faults = nm.fault_refs(title)
        if site in kmz:
            nm.locate_faults(site, faults)
        if precision != "job":   # a splitter found in the drawing beats the site / district centre
            hit = next((f for f in faults if f["lat"] is not None), None)
            if hit:
                lat, lon, precision = hit["lat"], hit["lon"], "kmz"
        priority = clean_text(r.get("Priority", ""))
        create = clean_text(r.get("Create Time", ""))
        age = None
        try:
            dt = pd.to_datetime(create, errors="coerce")
            if not pd.isna(dt):
                dt = dt.tz_localize(TZ) if getattr(dt, "tzinfo", None) is None else dt.tz_convert(TZ)
                age = round((now - dt.to_pydatetime()).total_seconds() / 3600, 1)
        except Exception:
            pass
        area = re.search(r"AREA\s*(\d)", clean_text(r.get("Zone", "")), re.I)
        assign = clean_text(r.get("Assign to", ""))
        team_zone = TEAM_ZONE.get(assign.casefold(), "")
        out.append({
            "id": clean_text(r.get("Job ID", r.get("JobID", ""))), "priority": priority,
            "status": clean_text(r.get("Status", "")), "due": "" if r["_done"] else resource_due_status(priority, create, now),
            "create": create, "age_h": age, "sub": clean_text(r.get("Sub System", "")),
            "grp": SUB_GROUP.get(clean_text(r.get("Sub System", "")).casefold(), ""),
            "assign": assign, "team_zone": team_zone, "company": map_company(team_zone), "done": r["_done"],
            "area": f"A{area.group(1)}" if area else "", "area_name": AREA_NAMES.get(area.group(1), "") if area else "",
            "district": clean_text(r.get("District Name", "")), "province": clean_text(r.get("Province Name", "")),
            "site": site, "site_name": clean_text(r.get("Site Name", "")), "title": title[:400],
            "lat": lat, "lon": lon, "precision": precision, "kmz": bool(site and site in kmz), "faults": faults,
        })
    return out

@app.route("/map")
def job_map():
    if not RAW_DATA: load_latest_excel_into_memory()
    return render_template("job_map.html", last_update=LAST_UPDATE, map_locked=bool(MAP_PASSWORD))

@app.route("/api/map/jobs")
def api_map_jobs():
    if not RAW_DATA: load_latest_excel_into_memory()
    return jsonify(updated=LAST_UPDATE, jobs=map_jobs())

@app.route("/api/map/unlock", methods=["POST"])
def api_map_unlock():
    err = map_password_error()
    return err if err else jsonify(success=True)

@app.route("/api/map/kmz/<site>")
def api_map_kmz_versions(site):
    err = map_password_error()
    if err: return err
    versions = nm.kmz_versions(site)
    return jsonify(site=site.upper(), versions=[{"i": i, "title": v["title"], "date": v["date"], "size": v["size"]}
                                                for i, v in enumerate(versions)])

@app.route("/api/map/kmz/<site>/<int:i>")
def api_map_kmz(site, i):
    err = map_password_error()
    if err: return err
    versions = nm.kmz_versions(site)
    if not 0 <= i < len(versions):
        return jsonify(success=False, message="ไม่พบไฟล์ KMZ ของไซต์นี้"), 404
    try:
        gj = nm.kmz_geojson(versions[i]["file"])
    except Exception as exc:
        app.logger.exception("KMZ %s", versions[i]["file"])
        return jsonify(success=False, message=f"เปิดไฟล์ไม่สำเร็จ: {exc}"), 500
    return jsonify(site=site.upper(), title=versions[i]["title"], date=versions[i]["date"], **gj)

@app.route("/api/map/icon")
def api_map_icon():
    got = nm.remote_icon(request.args.get("u", ""))
    if not got:
        return "", 404
    resp = app.response_class(got[0], mimetype=got[1])
    resp.headers["Cache-Control"] = "public, max-age=604800"
    return resp

@app.route("/api/map/kmz/<site>/<int:i>/res")
def api_map_kmz_res(site, i):
    # images packed inside a drawing (its own icons) — not the drawing itself
    versions = nm.kmz_versions(site)
    if not 0 <= i < len(versions):
        return "", 404
    got = nm.kmz_resource(versions[i]["file"], request.args.get("p", ""))
    if not got:
        return "", 404
    resp = app.response_class(got[0], mimetype=got[1])
    resp.headers["Cache-Control"] = "public, max-age=86400"
    return resp

@app.route("/daily_osp_remain")
def daily_osp_remain():
    if not RAW_DATA: load_latest_excel_into_memory()
    return render_template("daily_osp_remain.html",records=list(reversed(DAILY_OSP_HISTORY)),
        latest=DAILY_OSP_HISTORY[-1] if DAILY_OSP_HISTORY else None,subsystem_names=VALID_SUBSYSTEMS,
        current_jobs=TOTAL_JOBS,last_update=LAST_UPDATE,schedule_times=DAILY_OSP_TIMES,
        schedule_locked=bool(SCHEDULE_PASSWORD))

@app.route("/daily_osp_schedule",methods=["GET","POST"])
def daily_osp_schedule():
    global DAILY_OSP_TIMES
    if request.method == "GET":
        return jsonify(success=True,times=DAILY_OSP_TIMES)
    body = request.get_json(silent=True) or {}
    if SCHEDULE_PASSWORD:
        ip, now_ts = client_ip(), time.time()
        fails = [t for t in SCHEDULE_FAILS.get(ip, []) if now_ts - t < 600]
        if len(fails) >= 5:
            return jsonify(success=False,message="ใส่รหัสผิดหลายครั้ง ลองใหม่ใน 10 นาที"),429
        if str(body.get("password", "")) != SCHEDULE_PASSWORD:
            SCHEDULE_FAILS[ip] = fails + [now_ts]
            return jsonify(success=False,message="รหัสไม่ถูกต้อง"),401
        SCHEDULE_FAILS.pop(ip, None)
    raw = body.get("times")
    if not isinstance(raw, list):
        return jsonify(success=False,message="รูปแบบข้อมูลไม่ถูกต้อง"),400
    bad = [str(t) for t in raw if not TIME_RE.match(str(t).strip())]
    if bad:
        return jsonify(success=False,message="เวลาไม่ถูกต้อง: "+", ".join(bad)+" (ใช้รูปแบบ HH:MM)"),400
    times = normalize_times(raw)
    if len(times) > 24:
        return jsonify(success=False,message="ตั้งได้สูงสุด 24 รอบต่อวัน"),400
    atomic_save_json(DAILY_OSP_SCHEDULE_FILE, {"times": times, "updated_at": now_local().isoformat()})
    DAILY_OSP_TIMES = times
    return jsonify(success=True,times=times,message="บันทึกรอบสรุปแล้ว")

@app.route("/daily_osp_snapshot",methods=["POST"])
def daily_osp_snapshot():
    try:
        record,created=save_daily_osp_snapshot("Manual",True)
        return jsonify(success=True,created=created,message="บันทึก Snapshot สำเร็จ",record=record)
    except Exception as exc:
        return jsonify(success=False,message=str(exc)),400

def excel_response(frame, sheet, prefix):
    output=BytesIO()
    with pd.ExcelWriter(output,engine="openpyxl") as writer:
        frame.to_excel(writer,index=False,sheet_name=sheet)
        ws=writer.book[sheet]; ws.freeze_panes="A2"; ws.auto_filter.ref=ws.dimensions
        for cells in ws.columns:
            width=max(len(str(c.value or "")) for c in cells)
            ws.column_dimensions[cells[0].column_letter].width=min(max(width+2,10),45)
    output.seek(0)
    filename=now_local().strftime(prefix+"_%Y%m%d_%H%M%S.xlsx")
    return send_file(output,as_attachment=True,download_name=filename,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

# Job Remain All is independent of the shared Job Monitor upload.
import uuid
JR_FILE = STATE_DIR / "job_remain_all_isolated.json"
JR_LOCK = threading.RLock()
JR_WORDS = (("AWN","EDS"),("-EDS ","EDS"),(" EDS","EDS"),(" FBB","FBB"),
            ("FTT","FBB"),(" OLT","FBB"),("DSLAM","FBB"),("SPLITTER","FBB"))
JR_PRI = ("Critical","Major","Minor")
JR_GROUPS = ("All","EDS","FBB","MBB","DWDM")
JR_CLEAR = {"done","close","report","accept","assign","initiate","reject"}

def jr_read(file, name, required, optional=()):
    if not file or not file.filename.lower().endswith((".xlsx",".xls")):
        raise ValueError("กรุณาเลือกไฟล์ Excel สำหรับ " + name)
    try:
        with pd.ExcelFile(file.stream) as book:
            for sheet in book.sheet_names:
                header = book.parse(sheet,nrows=0)
                keys = {str(c).strip().casefold(): c for c in header.columns}
                if all(c.casefold() in keys for c in required):
                    required = list(required)
                    if "group" in keys:
                        required.append("Group")
                    required.extend(k for k in optional if k.casefold() in keys)
                    cols = [keys[c.casefold()] for c in required]
                    frame = book.parse(sheet,usecols=cols,dtype=str,keep_default_na=False)
                    return frame[cols].set_axis(required,axis=1)
    except ImportError as err:
        raise ValueError("กรุณาติดตั้ง xlrd สำหรับ .xls และ openpyxl สำหรับ .xlsx") from err
    except Exception as err:
        raise ValueError("อ่านไฟล์ " + name + " ไม่สำเร็จ กรุณาตรวจรูปแบบไฟล์") from err
    raise ValueError(name + " ต้องมีคอลัมน์ " + ", ".join(required))

def is_dwdm_title(title):
    return bool(re.search(r"(?<![A-Z0-9])DWDM(?![A-Z0-9])", str(title), re.I))

def jr_group(title, supplied):
    # Keep the same eligibility check as Shift Transfer.
    value = str(supplied[0]).strip().upper() if supplied else None
    if supplied and value not in JR_GROUPS[1:]:
        return None
    text = str(title).upper()
    if is_dwdm_title(text):
        return "DWDM"
    if value and value != "DWDM":
        return value
    # A DWDM label without the title keyword falls back to Map Word.
    fallback = "FBB" if "WDWDM" in text and re.search(r"\bPON[ _-]+DOWN\b", text) else "MBB"
    return next((g for term,g in JR_WORDS if term in text), fallback)


def jr_pivot(remain, income):
    counts = {g:[[0,0,0,0,0] for _ in range(3)] for g in JR_GROUPS}
    used = [0,0]
    for source, frame in enumerate((remain, income)):
        for job,priority,title,status,*supplied in frame.itertuples(index=False,name=None):
            priority = clean_text(priority).capitalize()
            if not clean_text(job) or priority not in JR_PRI:
                continue
            group = jr_group(title, supplied)
            if group is None:
                continue
            used[source] += 1
            for key in ("All",group):
                row = counts[key][JR_PRI.index(priority)]
                if source:
                    row[2] += 1
                    row[3] += int(clean_text(status).casefold() in JR_CLEAR)
                else:
                    row[0] += 1
                    row[4] += 1
    for rows in counts.values():
        for row in rows:
            row[1] = row[0]+row[2]-row[3]-row[4]
        rows.append([sum(col) for col in zip(*rows)])
    return counts, used

def jr_morning(when):
    return (6,0,0) <= (when.hour,when.minute,when.second) <= (7,0,0)

def jr_history_path(day):
    return JR_FILE.with_name("jr_all_morning_" + day.isoformat() + ".json")

from contextlib import contextmanager
@contextmanager
def jr_disk_lock():
    with JR_LOCK, (STATE_DIR / ".jr_morning.lock").open("a") as guard:
        if os.name=="posix":
            import fcntl
            fcntl.flock(guard,fcntl.LOCK_EX)
        yield

def jr_store(when, counts, source, user, updated=None, job_ids=None, entries=None):
    if not jr_morning(when):
        return
    key = when.isoformat(timespec="microseconds")
    path = jr_history_path(when.date())
    with jr_disk_lock():
        prior = load_json_file(path,{})
        if updated is not None and prior:
            raise ValueError("มีข้อมูลเช้าของวันนั้นแล้ว ไม่สามารถใช้ไฟล์ย้อนหลังทับได้")
        if prior.get("key","") >= key:
            return
        origin = "ย้อนหลัง" if updated is not None else "Job Monitor"
        atomic_save_json(path,dict(key=key, origin=origin, entries=entries, stamp=when.strftime("%d/%m/%Y %H:%M:%S"),
            **({"job_ids": job_ids} if job_ids is not None else {}), source=source,user=user,updated=(updated or when).strftime("%d/%m/%Y %H:%M:%S"),values={g:[r[4] for r in counts[g]] for g in JR_GROUPS}))
        if load_json_file(path,{}).get("key") != key:
            raise OSError("Morning snapshot verification failed")
        return True

def pending_monitor(frame):
    if "Zone" not in frame:
        raise ValueError("Job Monitor ต้องมีคอลัมน์ Zone เพื่อกรองงานค้าง")
    zone=frame["Zone"].fillna("").astype(str).str.strip().str.upper()
    status=frame["Status"].fillna("").astype(str).str.normalize("NFKC").str.casefold().str.replace(r"[\s\u200b\ufeff]+", "", regex=True)
    excluded=zone.isin(("", "RC10-BKK","RC10-NTB","RC10-PTT","RC10-SPK","CSL DATA CENTER","ZONE_SILA1"))
    return frame.loc[~excluded & status.ne("done(notleave)")]

def jr_save_monitor(frame, when, source, user, updated=None):
    if not jr_morning(when):
        return
    cols=["Job ID","Priority","Job Title","Status"]
    if not set(cols).issubset(frame.columns):
        raise ValueError("Job Monitor ขาดคอลัมน์ที่ใช้เก็บยอดเช้า")
    frame=pending_monitor(frame)
    counts,used=jr_pivot(frame[cols + (["Group"] if "Group" in frame else [])],pd.DataFrame())
    if not used[0] and len(frame):
        raise ValueError("ไม่พบรหัสงานและ Priority ที่ใช้เก็บยอดเช้า")
    return jr_store(when,counts,source,user,updated,jr_ids(frame),list(jr_entries(frame)))

def jr_entries(frame):
    for r in frame.to_dict("records"):
        jid = jr_id(r.get("Job ID"))
        pri = clean_text(r.get("Priority")).capitalize()
        group = jr_group(r.get("Job Title",""),[r["Group"]] if "Group" in r else [])
        if jid and group and pri in JR_PRI:
            yield [jid,group,JR_PRI.index(pri)]

def jr_auto(frame, received, filename, user):
    if not jr_morning(received):
        return
    try:
        if frame.empty:
            raise ValueError("ไฟล์ว่าง")
        keys = {str(c).strip().casefold():c for c in frame}
        rename = {}
        for k, aliases in {"Job Title":TITLE_COLUMN_CANDIDATES+["Issue Title"],"Job ID":["JobID","JB ID","JB_ID"],"Status":[],"Priority":[],"Zone":[],"Group":[]}.items():
            source = next((keys[c.casefold()] for c in [k]+aliases if c.casefold() in keys),None)
            if source is not None:
                rename[source]=k
        saved = jr_save_monitor(frame.rename(columns=rename).fillna(""), received, filename, user)
        flash("บันทึกยอดเช้า Job Remain All แล้ว" if saved else "มียอดเช้าที่ใหม่กว่าแล้ว","success")
    except Exception:
        app.logger.exception("Morning snapshot failed")
        flash("อัปโหลดสำเร็จ แต่บันทึกยอดเช้าไม่ได้ ตรวจคอลัมน์และพื้นที่จัดเก็บ","error")

def jr_history():
    today = now_local().astimezone(TZ).date()
    for n in range(30):
        day = today-timedelta(days=n)
        item=load_json_file(jr_history_path(day),{})
        yield (day.strftime("%d/%m/%Y"),item)


def jr_apply_old(report, day, monitor):
    active = set(jr_ids(monitor))
    snapshot=load_json_file(jr_history_path(day),{})
    report["old_day"]=day.strftime("%d/%m/%Y")
    report["old_stamp"]=snapshot.get("stamp")
    report["old_source"]=snapshot.get("source")
    report["old_user"]=snapshot.get("user")
    report["old_updated"]=snapshot.get("updated")
    counts=report["counts"]
    entries=snapshot.get("entries")
    cleared=collections.Counter()
    if entries is not None:
        for job,group,i in entries:
            if job not in active:
                for k in (group,"All"):
                    cleared[k,i]+=1
                    cleared[k,3]+=1
        report["by_id"]=True
    report["differences"]=[]
    for group,rows in counts.items():
        for i,row in enumerate(rows):
            row[0]=snapshot["values"][group][i] if snapshot else None
            row[1]=None
            if snapshot:
                estimate=row[0]+row[2]-row[3]-row[4]
                if entries is not None:
                    row[1]=cleared[group,i]
                elif 0<=estimate<=row[0]:
                    row[1]=estimate
                if row[1]!=estimate:
                    report["differences"].append(f"{group} {(*JR_PRI,'Total')[i]} ({estimate:+d})")
    report.pop("legacy", None)
    return report

def jr_id(value):
    return re.sub(r"\s*\(AT\)$", "", clean_text(value).upper()).strip()


def jr_ids(frame):
    return sorted({jr_id(v) for v in frame["Job ID"] if jr_id(v)})


def jr_supplement(frame, income, start, end):
    if "Create Time" not in frame:
        return []
    old = load_json_file(jr_history_path(start.date()), {})
    seen = {jr_id(v) for v in income["JB ID"]}
    seen.update(old.get("job_ids", []))
    # Older snapshots only recorded totals. Avoid overlap with that morning.
    cutoff = None
    if "job_ids" not in old:
        try:
            cutoff = datetime.strptime(old["stamp"], "%d/%m/%Y %H:%M:%S")
        except (ValueError, KeyError, TypeError):
            cutoff = start.replace(hour=7)
        cutoff = cutoff.replace(second=59)
    extra = []
    for row in frame.to_dict("records"):
        job = jr_id(row["Job ID"])
        if not job or job in seen:
            continue
        priority = clean_text(row["Priority"]).capitalize()
        group = jr_group(row["Job Title"], [row["Group"]] if "Group" in row else [])
        if not group or priority not in JR_PRI:
            continue
        raw = clean_text(row["Create Time"])
        for fmt in ("%d-%b-%y %H:%M","%d-%b-%Y %H:%M","%d/%m/%Y %H:%M","%Y-%m-%d %H:%M",
                    "%d-%b-%y %H:%M:%S","%d-%b-%Y %H:%M:%S","%d/%m/%Y %H:%M:%S","%Y-%m-%d %H:%M:%S"):
            try:
                created = datetime.strptime(raw, fmt)
                break
            except ValueError:
                continue
        else:
            continue
        if not start <= created <= end or (cutoff and created <= cutoff):
            continue
        seen.add(job)
        extra.append(dict(job=job, priority=priority, group=group, created=raw))
    return extra


def jr_report(remain, income, user, names, backfill=None):
    received_monitor=len(remain)
    monitor=pending_monitor(remain)
    remain=monitor.drop(columns=["Zone","Create Time"],errors="ignore")
    end = now_local().astimezone(TZ).replace(tzinfo=None)
    start = (end - timedelta(days=1)).replace(hour=7,minute=0,second=0,microsecond=0)
    raw = income["Start Date"].fillna("").astype(str).str.strip()
    dates = pd.to_datetime(raw, format="%d-%b-%Y %H:%M",errors="coerce")
    for fmt in ("%d-%b-%Y %H:%M:%S","%d-%b-%y %H:%M","%d/%m/%Y %H:%M:%S","%d/%m/%Y %H:%M",
                "%Y-%m-%d %H:%M:%S","%Y-%m-%d %H:%M","%d-%m-%Y %H:%M","%d-%m-%Y %H:%M:%S"):
        missing = dates.isna()
        if not missing.any(): break
        dates.loc[missing] = pd.to_datetime(raw[missing],format=fmt,errors="coerce")
    if len(raw) and dates.isna().all():
        raise ValueError("อ่าน Start Date ใน JB Query ไม่ได้ กรุณาตรวจรูปแบบวันที่")
    in_window = dates.between(start,end)
    sites = income["Site Access"].fillna("").astype(str).str.strip().str.upper()
    prefixes = ("01","02","03","04","MME_","ME_")
    excluded = in_window & sites.str.startswith(prefixes)
    site_counts = {key:int((in_window & sites.str.startswith(key)).sum()) for key in prefixes}
    current = income.loc[in_window & ~excluded,["JB ID","Priority","Title","Status"] + (["Group"] if "Group" in income else [])]
    group_info = []
    for label,frame in (("Job Monitor",remain),("JB Query",current)):
        skipped = None
        if "Group" in frame:
            skipped = int((~frame["Group"].astype(str).str.strip().str.upper().isin(JR_GROUPS[1:])).sum())
            if len(frame) and skipped == len(frame):
                raise ValueError(label + " ไม่พบ Group ที่ใช้ได้ โปรดตรวจสูตรและบันทึก Excel อีกครั้ง")
        group_info.append((label,skipped))
    counts,used = jr_pivot(remain,current)
    if (len(remain) and not used[0]) or (len(current) and not used[1]):
        raise ValueError("กรุณาตรวจรหัสงานและ Priority ในไฟล์ที่เลือก")
    if backfill:
        frame,clock,source=backfill
        try:
            when=datetime.combine(start.date(),datetime.strptime(clock,"%H:%M").time())
        except ValueError:
            raise ValueError("ระบุเวลาไฟล์ย้อนหลังเป็น HH:MM")
        if not jr_morning(when):
            raise ValueError("เวลาไฟล์ย้อนหลังต้องอยู่ในช่วง 06:00–07:00 น.")
        jr_save_monitor(frame,when,source,user,end)
    report=dict(counts=counts,used=used,group_info=group_info,received=[received_monitor,len(income)],
                user=user,names=names,stamp=end.strftime("%d/%m/%Y %H:%M:%S"),
                latest_start=dates.max().strftime("%d/%m/%Y %H:%M:%S") if dates.notna().any() else "—",
                window_start=start.strftime("%d/%m/%Y %H:%M"),before=int((dates<start).sum()),
                future=int((dates>end).sum()),invalid=int(dates.isna().sum()),
                site_excluded=int(excluded.sum()),site_counts=site_counts,window_rows=int(in_window.sum()))
    # Allow open jobs scheduled ahead through the monitor Create Time check.
    # Any other query row with the same ID still blocks supplementation.
    closed = income["Status"].fillna("").astype(str).str.strip().str.casefold().isin(JR_CLEAR)
    future_open = dates.gt(end) & ~sites.str.startswith(prefixes) & ~closed
    extra = jr_supplement(monitor, income.loc[~future_open], start, end)
    for item in extra:
        for group in ("All",item["group"]):
            counts[group][JR_PRI.index(item["priority"])][2] += 1
            counts[group][-1][2] += 1
    report["supplemented_jobs"] = extra
    return jr_apply_old(report,start.date(),monitor)

@app.route("/job_remain_all", methods=["GET","POST"])
def job_remain_all():
    if request.method=="POST":
        try:
            files=[request.files.get(k) for k in ("remain","income")]
            a=jr_read(files[0],"Job Monitor",["Job ID","Priority","Job Title","Status","Zone"],("Sub System","Create Time","Assign to","District Name","Reason & Remark","Reason by WF","Site Name"))
            user=dict(g.user or {})
            if request.form.get("morning_only")=="1":
                raise ValueError("กรุณาอัปโหลดที่หน้า Job Monitor เวลา 06:00–07:00 น.")
            b=jr_read(files[1],"JB Query",["JB ID","Priority","Title","Status","Start Date","Site Access"],("Report Date","Network Group","Problem Service"))
            old_file=request.files.get("old_monitor")
            backfill=None
            if old_file and old_file.filename:
                backfill=(jr_read(old_file,"Job Monitor เมื่อวาน",["Job ID","Priority","Job Title","Status","Zone"]),
                          request.form.get("old_time",""),Path(old_file.filename).name)
            base_cols=["Job ID","Priority","Job Title","Status","Zone"]+(["Group"] if "Group" in a else [])
            report=jr_report(a[base_cols + (["Create Time"] if "Create Time" in a else [])],b,user.get("username") or user.get("display_name") or "ไม่ระบุ",
                             [Path(f.filename).name for f in files],backfill)
            form=getattr(request,"form",{})
            leads={k:form.get("lead_"+k,"").strip()[:80] for k in ("AM","PM")}
            report["shift"]=st_build(a,b,report["stamp"],leads)
            report["revision"]=uuid.uuid4().hex
            with JR_LOCK:
                previous=load_json_file(JR_FILE,{})
                report["same_counts"]=previous.get("counts")==report["counts"]
                report["previous_total"]=previous.get("counts",{}).get("All",[None])[-1]
                atomic_save_json(JR_FILE,report)
                if load_json_file(JR_FILE,{}).get("revision")!=report["revision"]:
                    raise OSError("Report verification failed")
            return redirect("/job_remain_all?upload="+report["revision"])
        except ValueError as err:
            flash(str(err),"error")
        except OSError:
            app.logger.exception("Job Remain All save failed")
            flash("บันทึกผลไม่สำเร็จ โปรดตรวจสิทธิ์โฟลเดอร์","error")
        return redirect("/job_remain_all?upload=failed")
    report=load_json_file(JR_FILE,{})
    upload=request.args.get("upload")
    if upload and upload!=report.get("revision"):
        flash("อัปโหลดไม่สำเร็จ กรุณาตรวจไฟล์ทั้งสองแล้วลองอีกครั้ง" if upload=="failed" else
              "รายงานที่โหลดไม่ตรงกับรอบอัปโหลด อาจมีการอัปโหลดรอบใหม่ กรุณาเปิดหน้าล่าสุดอีกครั้ง","error")
        report={}
    if report.get("old_stamp") and "old_user" not in report:
        day=datetime.strptime(report["old_stamp"],"%d/%m/%Y %H:%M:%S").date()
        saved=load_json_file(jr_history_path(day),{})
        if saved.get("stamp")==report["old_stamp"] and saved.get("source")==report.get("old_source"):
            report.update(old_user=saved.get("user"),old_updated=saved.get("updated"))
    if report and "old_day" not in report:
        report={}
        flash("โปรดอัปโหลดข้อมูลอีกครั้งเพื่อใช้ยอดเช้าเมื่อวาน","error")
    if report and not report.get("by_id"):
        for rows in report.get("counts",{}).values():
            for row in rows:
                if row[1] is not None and row[0] is not None and not 0<=row[1]<=row[0]:
                    row[1]=None
                    report["legacy_invalid"]=True
    response=make_response(render_template("job_remain_all.html", history30=list(jr_history()),storage_set=STATE_DIR!=BASE_DIR, morning=load_json_file(jr_history_path(now_local().astimezone(TZ).date()),{}), yesterday=(now_local()-timedelta(days=1)).strftime("%d/%m/%Y"),report=report, groups=JR_GROUPS, priorities=JR_PRI+("Total",)))
    response.headers["Cache-Control"]="private, no-store"
    return response


# Shift Transfer - aggregate only, saved with the same upload as Job Remain All.
ST_TYPES={'AIR/FAN': ['MBB', 'ISP'], 'Airnet-ISP': ['FBB', 'ISP'], 'Airnet-OSP': ['FBB', 'ISP'], 'Datacom': ['MBB', 'ISP'], 'EDS SW NODE-ISP': ['EDS', 'ISP'], 'EDS-ISP': ['EDS', 'ISP'], 'ETS-ISP': ['EDS', 'ISP'], 'Facility-Base Station': ['MBB', 'ISP'], 'FTTB-ISP': ['FBB', 'ISP'], 'FTTH-ISP': ['FBB', 'ISP'], 'FTTX-ISP': ['FBB', 'ISP'], 'Power System': ['MBB', 'ISP'], 'Radio': ['MBB', 'ISP'], 'Radio-ISP': ['MBB', 'ISP'], 'Radio-OSP': ['MBB', 'OSP'], 'Switching': ['MBB', 'ISP'], 'Transmission-ISP': ['MBB', 'ISP'], 'Value added': ['MBB', 'ISP'], 'Wifi Access-ISP': ['WIFI', 'ISP'], 'EDS-OSP': ['EDS', 'OSP'], 'FTTH-OSP': ['FBB', 'OSP'], 'Splitter-OSP': ['FBB', 'OSP'], 'Transmission-OSP': ['MBB', 'OSP'], 'FTTX-OSP': ['FBB', 'OSP'], 'Wifi Access-OSP': ['WIFI', 'ISP'], 'Data Center': ['MBB', 'ISP'], 'FTTB-OSP': ['FBB', 'OSP'], 'Investigate ISP': ['MBB', 'ISP'], 'Transmission': ['MBB', 'ISP'], 'ETS': ['EDS', 'ISP'], 'ETS-OSP': ['EDS', 'OSP'], 'EDS SW NODE-OSP': ['EDS', 'OSP'], 'EDS IPLC-OSP': ['EDS', 'OSP'], 'EDS': ['EDS', 'ISP'], 'Data Network': ['MBB', 'ISP'], 'Facility-Principle Node': ['Fac', 'ISP'], 'Lamp': ['MBB', 'ISP'], 'FBB Core and Wifi Core': ['FBB', 'ISP']}
ST_EVENTS=('AWBMM', 'E256A', 'E632A', 'E633A', 'E634A', 'E660A', 'E661A', 'E662A', 'E663A', 'E664A', 'E667A', 'E880A', 'E881A', 'G342A', 'KSR2A', 'MAHTP', 'MDF1A', 'MDF2A', 'MNSCM', 'NPLTP', 'NTGPP', 'QSMTB', 'RKS1M', 'RY01B', 'RY09B', 'RY21B', 'RYP2P', 'RYPHB', 'SL01A', 'SL02A', 'SL03A', 'SL04A', 'SL05A', 'SL06A', 'SL07A', 'SL08A', 'SL09A', 'SL10A', 'SL11A', 'SL12A', 'SL13A', 'SL14A', 'SL15A', 'SPK7B', 'SPK7M', 'SUCIA', 'SUCOA', 'TPATA', 'TUC1A', 'TUC2A', 'TUTCM', 'WPK1M', 'WPKFP')

def st_dates(values):
    raw=values.astype(str).str.strip()
    result=pd.to_datetime(raw,format="%d-%b-%Y %H:%M",errors="coerce")
    for fmt in ("%d-%b-%y %H:%M","%d-%b-%Y %H:%M:%S","%d-%b-%y %H:%M:%S",
                "%Y-%m-%d %H:%M:%S","%Y-%m-%d %H:%M","%d/%m/%Y %H:%M",
                "%d/%m/%Y %H:%M:%S","%d-%m-%Y %H:%M","%d-%m-%Y %H:%M:%S"):
        missing=result.isna() & raw.ne("")
        if not missing.any(): break
        result.loc[missing]=pd.to_datetime(raw[missing],format=fmt,errors="coerce")
    return result

def watch_matches(title):
    return (is_dwdm_title(title),
                 ("SITE DOWN" in title or "3G DOWN" in title) and bool(re.search(r"SITE\s*PRIORITY\s*=\s*1(?!\d)",title)),
                 any(tag in title for tag in ("[EPL PACK+++]", "[SME PACK]", "[FOCUS AREA]")),
                 title[:5] in ST_EVENTS)

def st_build(a,b,stamp,leads):
    needed=[k for frame,keys in ((a,("Sub System","Create Time","Zone")),(b,("Report Date","Network Group","Problem Service"))) for k in keys if k not in frame]
    if needed:
        return {"error":"ไฟล์ขาดคอลัมน์ " + ", ".join(needed)}
    end=datetime.strptime(stamp,"%d/%m/%Y %H:%M:%S")
    morning=end.replace(hour=8,minute=30,second=0)
    evening=morning.replace(hour=17)
    buckets=["ไม่เกิน 24 ชม.","มากกว่า 1–3 วัน","มากกว่า 3–7 วัน","มากกว่า 7–15 วัน","เกิน 15 วัน","ตรวจสอบเวลา"]
    def zeros():return [0,0,0,0]
    def add(table,label):
        row=table.setdefault(label,zeros())
        row[index]+=1
        row[3]+=1
    status={"รอดำเนินการ":zeros(),"กำลังดำเนินการ":zeros()}
    age={key:zeros() for key in buckets}
    flags={key:zeros() for key in ("DWDM","Site Down / 3G Down (P1)","EPL / SME / Focus")}
    details={key:[] for key in flags}
    wf_reasons={key:[] for key in flags}
    site_names={key:[] for key in flags}
    subs={}
    totals={"All":zeros()}
    monitor_rows=[]
    a=pending_monitor(a)
    created=st_dates(a["Create Time"])
    for i,r in a.iterrows():
        if not clean_text(r["Job ID"]):continue
        if "Group" in a and not jr_group(r["Job Title"],[r["Group"]]):continue
        pri=r["Priority"].strip().capitalize()
        if pri not in JR_PRI: continue
        index=JR_PRI.index(pri)
        add(totals,"All")
        state="กำลังดำเนินการ" if r["Status"].strip().lower() in ("departed","on-site") else "รอดำเนินการ"
        add(status,state)
        hours=(end-created[i]).total_seconds()/3600
        bucket=buckets[5 if pd.isna(hours) or hours<0 else sum(hours>h for h in (24,72,168,360))]
        add(age,bucket)
        title=r["Job Title"].upper()
        sub=r["Sub System"].strip() or "ไม่ระบุ"
        if sub.casefold()=="radio-osp" and re.search(LAMP_TITLE_PATTERN,title):
            sub="Lamp Site"
        add(subs,sub)
        matches=watch_matches(title)
        fields=[r["Job ID"],pri,sub,r["Status"],r.get("Assign to",""),r["Create Time"],r["Zone"],
                r.get("District Name",""),r["Job Title"],r.get("Reason & Remark","").strip()]
        labels=[label for label,match in zip(flags,matches) if match]
        monitor_rows.append(fields+[state,bucket,", ".join(labels)])
        for label in labels:
            add(flags,label)
            details[label].append(fields)
            site_names[label].append(clean_text(r.get("Site Name","")))
            wf_reasons[label].append(clean_text(r.get("Reason by WF","")))
    start=st_dates(b["Start Date"])
    finish=st_dates(b["Report Date"])
    eligible=(b["JB ID"].str.strip().ne("") & b["Priority"].str.strip().str.upper().eq("CRITICAL") &
        ~b["Site Access"].str.strip().str.upper().str.startswith(("01","02","03","04","MME_","ME_")))
    shifts={}
    for key,lo,hi in (("AM",evening-timedelta(days=1),morning),("PM",morning,evening)):
        mask=eligible & (start>lo) & (start<=min(end,hi))
        if key=="AM":
            mask=mask & ~b["Problem Service"].str.strip().str.match(r"^[0-9]{4}")
        rows={g:[0]*5 for g in ("EDS","FBB","MBB","Total")}
        invalid=[]
        jobs=[]
        for i,r in b[mask].iterrows():
            title=r["Title"].upper()
            if "AWN" in title or "CORP" in title:group="EDS"
            elif "FIX" in title:group="FBB"
            elif "OTHER" in r["Network Group"].upper():continue
            else:group="MBB"
            if not r["Report Date"].strip():col=2
            elif pd.isna(finish[i]) or finish[i]<start[i] or finish[i]>end:
                col=3
                invalid.append(r["JB ID"])
            else:col=0 if finish[i]-start[i]<=timedelta(hours=3) else 1
            minutes=round((finish[i]-start[i]).total_seconds()/60,2) if col<2 else None
            jobs.append([r["JB ID"],group,"Critical",r["Status"],r["Start Date"],r["Report Date"],minutes,
                         ("In due","Over due","กำลังดำเนินการ","ตรวจสอบเวลา")[col],r["Site Access"],r["Title"]])
            for name in (group,"Total"):
                rows[name][col]+=1
                rows[name][4]+=1
        for row in rows.values():
            done=sum(row[:2])
            row.append(f"{100*row[0]/done:.2f}%" if done else "—")
        shifts[key]=dict(rows=rows,jobs=jobs,invalid=invalid,lead=leads.get(key) or "ไม่ระบุ",
            period=(lo+timedelta(minutes=1)).strftime("%d/%m/%Y %H:%M")+" – "+hi.strftime("%d/%m/%Y %H:%M"),
            state="ยังไม่เริ่มกะ" if end<=lo else "ระหว่างกะ" if end<hi else "ครบช่วงเวลา")
    return dict(total=totals["All"],status=status,age=age,flags=flags,details=details,wf_reasons=wf_reasons,site_names=site_names,has_sites="Site Name" in a,monitor_rows=monitor_rows,
                subs={k:ST_TYPES.get("Lamp" if k=="Lamp Site" else k,["—","—"])+v for k,v in sorted(subs.items(),key=lambda item:(item[0]=="Lamp Site",item[0].casefold()))},
                shifts=shifts,default="PM" if end>morning else "AM",
                unassigned_jobs=[[r["JB ID"],"—","Critical",r["Status"],r["Start Date"],r["Report Date"],None,
                                  "Start Date ไม่ถูกต้อง",r["Site Access"],r["Title"]] for _,r in b[eligible & start.isna()].iterrows()],
                invalid_start=int((eligible & start.isna()).sum()))

CIN_LABEL = "CIN"
NIN_LABEL = "NIN"
# Site CIN & ISI, columns B:D. Missing values do not qualify.
FOLLOW_REGISTRY = {'A101': (4, 1366),
 'A253': (9, None),
 'ABSD': (15, None),
 'ADLH': (11, None),
 'AIAR': (18, None),
 'AKRA': (None, 1348),
 'AN20': (4, 1144),
 'ANPS': (11, 45),
 'APND': (3, 1303),
 'ARE1': (2, 908),
 'ARST': (None, 1074),
 'ATNT': (14, 17),
 'AVNH': (20, None),
 'AWSK': (6, 1028),
 'BBCT': (15, None),
 'BCBP': (26, None),
 'BCK6': (17, 503),
 'BCLA': (18, None),
 'BCSM': (12, None),
 'BCTN': (24, None),
 'BGTT': (10, None),
 'BHGM': (5, 1770),
 'BHIR': (14, None),
 'BIT4': (64, None),
 'BITC': (70, None),
 'BKCY': (9, None),
 'BKGP': (12, None),
 'BKUM': (None, 901),
 'BLPU': (20, 296),
 'BN15': (10, 107),
 'BN26': (25, 1263),
 'BNTC': (9, 342),
 'BNTW': (9, None),
 'BP91': (1, 1277),
 'BPM3': (9, 844),
 'BPMN': (3, 1729),
 'BPO1': (9, 277),
 'BPU2': (9, 126),
 'BPU5': (10, None),
 'BR62': (11, None),
 'BRNI': (7, 1205),
 'BRSN': (3, 1117),
 'BTHL': (10, None),
 'BTKH': (7, 1452),
 'BTV1': (13, 351),
 'BTYS': (4, 923),
 'C661': (None, 964),
 'CAPT': (31, None),
 'CBWT': (54, None),
 'CDTE': (4, 1055),
 'CFBP': (11, None),
 'CFBY': (11, None),
 'CFCW': (11, None),
 'CFLP': (17, None),
 'CFON': (12, None),
 'CFPS': (13, None),
 'CFR4': (15, None),
 'CFRD': (15, None),
 'CFRS': (12, None),
 'CFSR': (10, None),
 'CFSW': (9, None),
 'CGE2': (30, None),
 'CGW2': (17, None),
 'CHC1': (12, None),
 'CHNP': (2, 1159),
 'CHST': (16, 436),
 'CIS2': (13, None),
 'CKPA': (10, None),
 'CNS1': (23, 369),
 'CP02': (9, 390),
 'CPCH': (13, None),
 'CPKT': (13, None),
 'CPTL': (10, 500),
 'CR22': (26, None),
 'CR23': (16, None),
 'CR9P': (55, None),
 'CRCR': (38, None),
 'CRCT': (25, None),
 'CRM2': (11, None),
 'CRN1': (15, 104),
 'CRS2': (26, None),
 'CRTB': (14, None),
 'CS50': (None, 1589),
 'CSAM': (9, None),
 'CSPK': (16, None),
 'CTBN': (50, None),
 'CTCL': (20, None),
 'CTCW': (44, None),
 'CTE1': (14, None),
 'CTFE': (30, None),
 'CTIP': (15, None),
 'CTLP': (46, None),
 'CTMN': (15, 689),
 'CTPK': (44, None),
 'CTR3': (51, None),
 'CTRT': (23, 53),
 'CTSM': (14, None),
 'CTWP': (64, None),
 'CW12': (14, 187),
 'CW15': (9, 230),
 'CWTH': (18, 96),
 'CYBN': (13, 318),
 'DCTM': (23, None),
 'DGTG': (5, 926),
 'DISC': (18, None),
 'DMCC': (9, 736),
 'DNM1': (10, 646),
 'DPYA': (11, None),
 'DRCH': (10, 557),
 'DS26': (1, 902),
 'DS54': (None, 943),
 'E487': (11, None),
 'EK66': (11, 238),
 'EMPH': (24, None),
 'ENAG': (37, None),
 'EPRM': (35, None),
 'EPT1': (32, None),
 'EQTB': (33, None),
 'ESPC': (15, None),
 'EXCW': (10, None),
 'FKLK': (13, 354),
 'FPRS': (16, 258),
 'FSI2': (30, None),
 'FSIL': (38, None),
 'FYIA': (17, None),
 'GDNR': (None, 1071),
 'GRAM': (12, None),
 'GSB9': (3, 919),
 'GTWR': (11, None),
 'GWBS': (25, None),
 'HAHA': (11, None),
 'HCEW': (12, 227),
 'HKG3': (2, 1042),
 'HR54': (1, 1089),
 'HTR2': (4, 1118),
 'I1B1': (20, None),
 'I21L': (10, None),
 'IAP2': (21, None),
 'IBMT': (19, None),
 'ICSA': (25, None),
 'IMAX': (15, None),
 'INTP': (11, 414),
 'IPWS': (35, None),
 'IT41': (7, 985),
 'ITLT': (17, None),
 'ITRT': (4, 1006),
 'IUPB': (9, None),
 'IW36': (14, 249),
 'JMTW': (25, None),
 'JYMH': (11, None),
 'K7LL': (None, 1499),
 'KBKS': (13, 90),
 'KBPK': (9, 182),
 'KBPR': (13, None),
 'KCS4': (None, 1918),
 'KD12': (9, 793),
 'KG11': (2, 1228),
 'KGNG': (3, 1278),
 'KGSI': (4, 1459),
 'KHR2': (9, 278),
 'KJN5': (12, 354),
 'KKHS': (None, 927),
 'KKL3': (10, 187),
 'KL06': (5, 1568),
 'KN13': (10, 638),
 'KN21': (3, 2665),
 'KNCN': (8, 1851),
 'KNMY': (9, 795),
 'KNT1': (19, 1),
 'KRKO': (2, 1518),
 'KS12': (20, None),
 'KSLK': (9, None),
 'KSLY': (10, 181),
 'KT07': (9, 650),
 'KTBC': (35, None),
 'KTSC': (1, 1132),
 'KWNM': (6, 991),
 'LB20': (20, 2176),
 'LB52': (10, 532),
 'LEPS': (1, 1031),
 'LK31': (9, 535),
 'LK40': (12, 624),
 'LKP2': (2, 914),
 'LKPZ': (17, None),
 'LMC1': (None, 1199),
 'LMET': (9, None),
 'LNLG': (12, 417),
 'LP12': (5, 1387),
 'LRDA': (15, None),
 'LTBL': (9, None),
 'LTBN': (9, None),
 'LTBO': (9, None),
 'LTBP': (16, None),
 'LTBY': (26, None),
 'LTFN': (21, None),
 'LTK2': (9, None),
 'LTLS': (14, 239),
 'LTR3': (10, None),
 'LTR4': (12, None),
 'LTRB': (9, None),
 'LTSK': (20, None),
 'LTSP': (10, None),
 'LTY6': (13, None),
 'LVAR': (12, None),
 'LVPP': (2, 1024),
 'LYK4': (12, 555),
 'LZNW': (15, 617),
 'M239': (9, 1263),
 'MA31': (None, 968),
 'MASN': (9, None),
 'MBGH': (1, 932),
 'MBHR': (9, None),
 'MBKC': (35, None),
 'MBKH': (9, None),
 'MBMK': (8, 1462),
 'MBPS': (17, 333),
 'MBPU': (10, 193),
 'MBWP': (9, 463),
 'MCRT': (19, None),
 'MEBY': (12, 991),
 'MEN1': (10, 150),
 'MFKN': (2, 1271),
 'MHP1': (11, None),
 'MHTP': (14, None),
 'MJTW': (10, None),
 'MKHN': (3, 1009),
 'MLLY': (4, 1451),
 'MLPW': (7, 965),
 'MLUB': (10, 839),
 'MNL1': (1, 943),
 'MNYC': (16, None),
 'MPCR': (11, 866),
 'MPDB': (4, 1149),
 'MPN2': (7, 1573),
 'MPR2': (18, None),
 'MPS5': (16, 1094),
 'MRM5': (2, 1241),
 'MRTB': (5, 1808),
 'MSKS': (9, 384),
 'MSKV': (10, 494),
 'MSSB': (16, 418),
 'MSSN': (5, 1343),
 'MSUA': (3, 912),
 'MTNT': (7, 910),
 'MTNW': (12, None),
 'MTPR': (11, 40),
 'MVCS': (14, None),
 'NB20': (1, 975),
 'NC21': (10, None),
 'NKBP': (11, None),
 'NKCI': (9, 207),
 'NKD2': (2, 1119),
 'NKV2': (9, None),
 'NLK1': (17, None),
 'NLK3': (10, None),
 'NLYC': (16, 575),
 'NMMI': (1, 988),
 'NMV3': (20, None),
 'NPLI': (4, 1090),
 'NRR1': (2, 1003),
 'NSPN': (16, 889),
 'NSTC': (9, None),
 'NTTW': (11, None),
 'NTWP': (54, None),
 'NTWV': (10, 328),
 'NVBK': (11, None),
 'NWLD': (10, None),
 'NWN5': (11, None),
 'O701': (3, 931),
 'ON70': (2, 921),
 'P125': (13, 380),
 'PAKB': (9, None),
 'PB10': (6, 962),
 'PB18': (17, 800),
 'PB34': (23, 1152),
 'PBUT': (2, 1145),
 'PBWN': (6, 1034),
 'PC20': (1, 1524),
 'PCFC': (12, None),
 'PCHC': (19, None),
 'PCNW': (10, 602),
 'PCTU': (8, 946),
 'PD14': (5, 911),
 'PDPK': (29, 212),
 'PEAR': (11, 350),
 'PG49': (None, 1273),
 'PHRN': (2, 1137),
 'PHTN': (10, 505),
 'PIAN': (2, 1134),
 'PJBT': (14, 277),
 'PK12': (1, 2058),
 'PK13': (None, 2133),
 'PKLD': (12, 615),
 'PKS3': (None, 931),
 'PKSH': (15, 2),
 'PLDT': (4, 994),
 'PLDW': (9, None),
 'PLK4': (6, 1088),
 'PNP3': (1, 1296),
 'PNSV': (3, 1782),
 'PNTP': (22, 379),
 'PP15': (5, 903),
 'PRS2': (2, 1221),
 'PRSK': (10, 789),
 'PS18': (2, 1276),
 'PS39': (5, 1015),
 'PS42': (9, 809),
 'PS48': (4, 1284),
 'PS4T': (12, 847),
 'PS54': (2, 1446),
 'PS56': (3, 1367),
 'PSGD': (None, 913),
 'PSOM': (18, None),
 'PSSB': (1, 962),
 'PT15': (13, None),
 'PT38': (2, 1040),
 'PTFS': (11, None),
 'PTTH': (16, None),
 'PTWW': (11, None),
 'PU96': (1, 938),
 'PUTL': (14, None),
 'PY23': (2, 986),
 'PY24': (11, 34),
 'PY52': (12, 1181),
 'PYST': (10, None),
 'PYTP': (18, 48),
 'QHLP': (28, None),
 'R116': (10, 848),
 'R245': (2, 1347),
 'R266': (11, 408),
 'R313': (2, 1229),
 'RAN2': (2, 1063),
 'RAWP': (15, None),
 'RB38': (21, 375),
 'RBBR': (11, None),
 'RBSI': (20, None),
 'RBSL': (21, 89),
 'RBSM': (24, None),
 'RCKP': (6, 1229),
 'RCPN': (None, 1001),
 'RCRN': (7, 1058),
 'RD10': (2, 907),
 'RD32': (6, 1206),
 'RJBT': (5, 1072),
 'RJNK': (10, None),
 'RKKG': (1, 914),
 'RKPS': (6, 1085),
 'RN23': (5, 953),
 'RN28': (12, 1459),
 'RN60': (1, 1089),
 'ROSH': (10, 347),
 'RP15': (7, 979),
 'RRBB': (4, 2118),
 'RRMP': (1, 1285),
 'RRST': (10, None),
 'RS10': (5, 1514),
 'RSPR': (12, 689),
 'RSTM': (13, None),
 'RTTB': (None, 1178),
 'RUSK': (2, 1011),
 'RW45': (1, 1102),
 'S2K2': (None, 936),
 'S539': (18, 858),
 'SAMA': (2, 904),
 'SAS1': (None, 1307),
 'SAWI': (5, 1390),
 'SBKS': (None, 1058),
 'SCBB': (14, None),
 'SCHQ': (21, None),
 'SCK2': (32, None),
 'SCRM': (5, 1233),
 'SCS4': (11, None),
 'SCSQ': (36, None),
 'SCT1': (11, 45),
 'SCT2': (22, 71),
 'SDNT': (12, None),
 'SEK9': (13, 1134),
 'SGPS': (22, 1249),
 'SGSW': (12, None),
 'SIAM': (12, None),
 'SIHC': (11, None),
 'SITC': (14, 268),
 'SK13': (24, None),
 'SK22': (10, None),
 'SK23': (8, 1042),
 'SK34': (8, 1235),
 'SK46': (26, None),
 'SK54': (13, 695),
 'SK64': (16, 407),
 'SK81': (10, 1519),
 'SKDP': (10, 552),
 'SKPW': (1, 1349),
 'SKTR': (2, 1042),
 'SLCX': (24, None),
 'SLDG': (15, 682),
 'SLNW': (10, 264),
 'SLPO': (None, 1586),
 'SMA9': (5, 1040),
 'SMBL': (1, 1055),
 'SMKT': (11, 730),
 'SMRT': (12, 974),
 'SMSV': (11, None),
 'SMTW': (11, None),
 'SNBD': (59, None),
 'SNCW': (2, 1314),
 'SNNW': (20, 317),
 'SOGO': (12, None),
 'SOPA': (15, 1034),
 'SPCI': (None, 1467),
 'SPLG': (16, None),
 'SPNE': (10, 521),
 'SPRG': (60, 232),
 'SPSS': (16, None),
 'SPT1': (1, 978),
 'SPY1': (16, 1185),
 'SR11': (12, 352),
 'SR41': (15, 1099),
 'SRCB': (13, None),
 'SRYO': (11, None),
 'SS27': (10, 299),
 'SSMB': (13, None),
 'SSS6': (11, 244),
 'SSVL': (3, 1276),
 'ST58': (20, 483),
 'STCT': (11, None),
 'STNS': (16, 624),
 'STNT': (16, 114),
 'STQL': (18, None),
 'STRD': (13, None),
 'STWR': (24, None),
 'SUK2': (14, 1067),
 'SUSN': (12, None),
 'SVL1': (None, 1264),
 'SVRB': (15, 407),
 'SW12': (16, 34),
 'SWBP': (1, 1319),
 'SWGA': (2, 1176),
 'SWR2': (14, None),
 'SWRC': (11, None),
 'SWRP': (10, None),
 'SWSB': (2, 1076),
 'SWYI': (4, 1112),
 'SYU3': (11, 1150),
 'TAIT': (1, 1344),
 'TB37': (1, 908),
 'TCRS': (7, 1033),
 'TCYT': (10, None),
 'TFBK': (25, None),
 'THCC': (11, None),
 'THEP': (11, 320),
 'THSM': (20, None),
 'TISC': (18, None),
 'TJRT': (17, None),
 'TKB2': (11, 562),
 'TKM4': (12, 252),
 'TKM5': (3, 1304),
 'TLBS': (10, None),
 'TLC1': (11, 611),
 'TLNT': (19, 514),
 'TLS1': (95, None),
 'TMAP': (16, None),
 'TMBP': (74, 271),
 'TMKE': (47, 199),
 'TMNW': (54, 195),
 'TMRS': (10, 677),
 'TMTP': (42, 106),
 'TN21': (24, None),
 'TN9B': (17, None),
 'TNSL': (12, 662),
 'TNSM': (None, 1092),
 'TNYP': (12, None),
 'TONE': (11, None),
 'TPLT': (23, 175),
 'TRBT': (11, 577),
 'TSMT': (26, None),
 'TSP3': (11, None),
 'TSQE': (14, None),
 'TSV5': (2, 1213),
 'TT26': (1, 1051),
 'TT33': (3, 1052),
 'TURS': (2, 1877),
 'TW46': (11, 287),
 'TWSN': (6, 1231),
 'U428': (13, 285),
 'UBC2': (14, None),
 'UCK1': (None, 1086),
 'UTDC': (20, None),
 'VDE1': (13, 1100),
 'VNTB': (14, None),
 'VP22': (None, 1167),
 'VP32': (21, 49),
 'VPSN': (1, 922),
 'VRWT': (14, None),
 'WBCL': (18, 410),
 'WBKN': (3, 1007),
 'WBPH': (1, 942),
 'WBSK': (6, 1259),
 'WCHR': (10, 310),
 'WCKR': (9, 1110),
 'WCLH': (3, 1384),
 'WKBN': (None, 1167),
 'WKBP': (1, 1188),
 'WKC2': (None, 1048),
 'WKD2': (None, 1034),
 'WKNN': (None, 1062),
 'WKSA': (None, 1082),
 'WLRB': (2, 931),
 'WMDS': (4, 1207),
 'WMPH': (None, 984),
 'WNBL': (1, 974),
 'WNSR': (12, 473),
 'WPNU': (16, 373),
 'WPPK': (None, 975),
 'WPRN': (5, 1256),
 'WPTH': (10, 641),
 'WRPT': (None, 916),
 'WSKL': (8, 1015),
 'WSPS': (10, 773),
 'WSRT': (6, 1054),
 'WSTK': (28, 309),
 'WSTS': (16, 699),
 'WTCN': (2, 1147),
 'WTMG': (1, 1109),
 'XYBY': (38, None),
 'YBKL': (3, 907),
 'ZERS': (16, None)}
FOLLOW_SITES = {
    "CIN":{k:f"EDS {e:,} Links" for k,(e,f) in FOLLOW_REGISTRY.items() if e is not None and e>=10},
    "NIN":{k:f"FBB {f:,} ราย" for k,(e,f) in FOLLOW_REGISTRY.items() if f is not None and f>=900},
}
EDS_LABEL = "EDS Highly Important"
WATCH_LABELS = ("Site Down / 3G Down (P1)", "DWDM", "EPL / SME / Focus")
APPT_LABEL = "EDS นัดหมาย"
FOLLOW_NAMES = {CIN_LABEL:"CIN", NIN_LABEL:"NIN", WATCH_LABELS[0]:"Site Down (P1)",
                EDS_LABEL:"EDS High Important", APPT_LABEL:APPT_LABEL, WATCH_LABELS[1]:"DWDM", WATCH_LABELS[2]:"EPL"}
FOLLOW_LABELS = tuple(FOLLOW_NAMES)

def follow_signal(title):
    text = " ".join(title.upper().replace("_"," ").replace("-"," ").split())
    if re.search(r"(?<![A-Z0-9])(?:SITE|3G) DOWN(?![A-Z0-9])", text):
        return "red"
    if re.search(r"(?<![A-Z0-9])AC FAIL (?:AND|&) BATT(?:ERY)? DISCHARGE(?![A-Z0-9])", text):
        return "orange"
    return ""

def follow_site_refs(title):
    if not follow_signal(title):
        return {}
    text=title.strip().upper()
    code=text[:4]
    if re.match(r"^KBP2M(?![A-Z0-9])",text):
        return {CIN_LABEL:"KBP2M · อ้างอิง CN26-001008 (EDS 15 Links)"}
    if code not in FOLLOW_REGISTRY:
        candidates={token[:4] for token in re.findall(r"[A-Z0-9]+",text)
                    if len(token) in (4,5) and token[:4] in FOLLOW_REGISTRY}
        if len(candidates)!=1:
            return {}
        code=candidates.pop()
    return {kind:code+" ("+sites[code]+")" for kind,sites in FOLLOW_SITES.items() if code in sites}

def follow_impacts(title):
    text=title.upper().replace("_"," ")
    result={}
    for m in re.finditer(r"(?<![A-Z0-9.,])([0-9]{1,3}(?:,[0-9]{3})+|[0-9]{1,8})\s*(LINKS?\b|ลิงก์|CUSTOMERS?\b|SUBSCRIBERS?\b|ราย|ลูกค้า)",text):
        before=text[max(0,m.start()-100):m.start()]
        context=list(re.finditer(r"(?<![A-Z0-9])(EDS|FBB)(?![A-Z0-9])",before))
        network=context[-1][1] if context else ''
        link=m[2].startswith('LINK') or m[2]=='ลิงก์'
        if network!=('EDS' if link else 'FBB'):
            continue
        kind=CIN_LABEL if link else NIN_LABEL
        result[kind]=max(result.get(kind,0),int(m[1].replace(',','')))
    return result

def follow_cin(title):
    return follow_impacts(title).get(CIN_LABEL,0)>=10

def follow_eds(subsystem, title):
    if "EDS" not in subsystem.upper():
        return False
    if re.search(r"(?<![A-Z0-9])(?:HQ|Highly\s+Important)(?![A-Z0-9])", title, re.I):
        return True
    for value,unit in re.findall(r"(?<![0-9.])([0-9]{1,3}(?:,[0-9]{3})+|[0-9]+(?:\.[0-9]+)?)\s*([MG])bps(?![a-z])", title, re.I):
        if float(value.replace(",","")) >= (0.2 if unit.upper()=="G" else 200):
            return True
    return False

def report_match(label, priority, title, include_sme=False):
    if label == WATCH_LABELS[2]:
        return "[EPL PACK+++]" in title.upper() or (include_sme and any(tag in title.upper() for tag in ("[SME PACK]", "[FOCUS AREA]")))
    if label in WATCH_LABELS[:2]:
        return priority == "Critical" and (label != "DWDM" or not re.search(r"high[\s_-]*loss", title, re.I))
    return True

def eds_appointment(subsystem, title, created=""):
    if "EDS" not in subsystem.upper():
        return None
    matches = re.findall(r"\[\s*Appointment\s+Date\s*\]\s*[:：]?\s*(\d{1,2}/\d{1,2}/\d{4})\s+(\d{1,2}:[0-5]\d)(?!\d)",title,re.I)
    # An explicit customer availability with both date and time overrides the original booking.
    customer = re.findall(
        r"ลูกค้า\s*สะดวก\s*[:：]?\s*(?:วันที่|วัน)?\s*(\d{1,2}/\d{1,2}/\d{4})"
        r"\s*(?:ช่วง\s*)?(?:เวลา\s*)?[:：]?\s*(\d{1,2}[:.][0-5]\d)(?!\d)", title)
    # Short Thai appointments use the creation month, never the refresh date.
    short = re.findall(
        r"(?<!ไม่)นัดหมาย\s*(?:เข้า)?\s*วันที่\s*(\d{1,2})\s*เวลา\s*([01]?\d|2[0-3])[:.]([0-5]\d)(?!\d)", title)
    if short and created:
        for fmt in ("%d-%b-%y", "%d-%b-%Y", "%Y-%m-%d", "%d/%m/%Y"):
            try:
                base = datetime.strptime(created.strip().split()[0], fmt)
            except ValueError:
                continue
            for day, hour, minute in short:
                month = base.month + (int(day) < base.day)
                year = base.year + (month > 12)
                matches.append((f"{day}/{1 if month > 12 else month}/{year}", f"{hour}:{minute}"))
            break
    # Explicit Thai bookings may include instructions and a weekday before the date.
    booked = re.findall(
        r"(?<!ไม่)(?<!ยกเลิก)นัดหมาย\s*(?:ให้\s*)?(?:เข้า\s*)?(?:ดำเนิน(?:การ)?\s*)?"
        r"(?:วัน\s*)?(?:(?:จันทร์|อังคาร|พุธ|พฤหัสบดี|ศุกร์|เสาร์|อาทิตย์)\s*)?"
        r"(?:ที่\s*)?[:：]?\s*(\d{1,2}\s*/\s*\d{1,2}\s*/\s*\d{4})"
        r"\s*(?:ช่วง\s*)?(?:เวลา\s*)?[:：]?\s*([01]?\d|2[0-3])[:.]([0-5]\d)(?!\d)", title)
    matches.extend((re.sub(r"\s+", "", day), hour+":"+minute) for day, hour, minute in booked)
    matches.extend((day, clock.replace(".", ":")) for day, clock in customer)
    for day, clock in reversed(matches):
        try:
            when = datetime.strptime(day+" "+clock,"%d/%m/%Y %H:%M").replace(tzinfo=TZ)
        except ValueError:
            continue
        return {"ms":int(when.timestamp()*1000),"text":when.strftime("%d/%m/%Y %H:%M")}
    return None

def follow_booking(record):
    fields = ("Reason by WF","Reason & Remark","Job Title")
    day = r"(?<![\d/])(?P<day>\d{1,2})\s*/\s*(?P<month>\d{1,2})\s*/\s*(?P<year>\d{4}|\d{2})(?!\d)"
    clock = r"(?<![\d.:])(?P<hour>[01]?\d|2[0-3])[:.](?P<minute>[0-5]\d)(?![\d.])"
    gap = r"[\s,]*น?\.?\s*(?:(?:วันที่|เวลา|ช่วง|วัน|ที่|ตอน|at)\s*[:：]?\s*){0,3}"
    for source in fields:
        text = record[source]
        if not text:
            continue
        if re.search(r"ยกเลิก(?:การ)?นัด|ยกเลิกนัดหมาย|appointment cancelled",text,re.I):
            return None
        hits = []
        for pattern in (day+gap+clock,clock+gap+day):
            for m in re.finditer(pattern,text,re.I):
                context=text[max(0,m.start()-110):m.start()]
                if not re.search(r"(?<!ไม่)นัด|สะดวก|เข้าตรวจ|เข้า\s*(?:ตรวจสอบ|ดำเนิน|ไซต์|พื้นที่|วัน|site|แก้ไข)|อนุญาต|ขอเข้า|ลูกค้า|appointment|เข้าพื้นที่",context,re.I):
                    if source=="Job Title" or not re.search("เข้า|ตรวจสอบ|ประสาน",context):
                        continue
                year=int(m["year"])
                if year<100:
                    year+=1957 if year>=50 else 2000
                elif year>=2400:
                    year-=543
                try:
                    at=datetime(year,int(m["month"]),int(m["day"]),int(m["hour"]),int(m["minute"]),tzinfo=TZ)
                except ValueError:
                    continue
                hits.append((m.start(),at))
        if hits:
            at=max(hits)[1]
            return dict(ms=int(at.timestamp()*1000),text=at.strftime("%d/%m/%Y %H:%M"),source=source)
        old=eds_appointment("EDS",text,record["created"])
        if old:
            return dict(old,source=source)
    return None

def follow_primary_code(record, title):
    explicit = next((clean_text(record.get(k)).upper() for k in
                     ("Site Code","SITE_CODE","Site_Code","SiteCode") if clean_text(record.get(k))),"")
    if re.fullmatch(r"[A-Z0-9]{4,5}", explicit):
        return explicit
    # Ignore leading flags, and never match a remote endpoint inside the title.
    m = re.match(r"^\s*(?:\[[^\]]{1,80}\]\s*)*([A-Z0-9]{4,5})\s*[-_]\s*\[\d+\]",title.upper())
    return m[1] if m else ""

def follow_data(frame):
    sources,targets={},[]
    data = {k:{l:[] for l in FOLLOW_LABELS} for k in ("details","site_names","wf_reasons")}
    data["signals"] = {}
    rows = []
    counts = {l:[0,0,0,0] for l in FOLLOW_LABELS}
    for r in frame.fillna("").to_dict("records"):
        def get(*keys):
            return next((clean_text(r.get(k)) for k in keys if clean_text(r.get(k))), "")
        job = get("Job ID","JobID","JB ID")
        pri = get("Priority").capitalize()
        if not job or pri not in JR_PRI:
            continue
        title = get("Job Title",*TITLE_COLUMN_CANDIDATES,"JOB TITLE","Issue Title")
        dw,site,pack,_ = watch_matches(title.upper())
        labels = [l for l,flag in zip(WATCH_LABELS,(site,dw,pack)) if flag and report_match(l,pri,title,include_sme=True)]
        event_down = re.search(r"SITE[\s_-]*DOWN", title, re.I) and re.search(r"EVENT[_-]TEM", title, re.I)
        if event_down:
            labels = [label for label in labels if label != WATCH_LABELS[0]]
        refs = follow_site_refs(title)
        if event_down:
            refs.pop(CIN_LABEL, None)
            refs.pop(NIN_LABEL, None)
        signals = {kind:follow_signal(title) for kind in refs}
        if not event_down:
            for kind,amount in follow_impacts(title).items():
                limit,unit=(10,"EDS Links") if kind==CIN_LABEL else (900,"ราย FBB")
                if amount>=limit:
                    signals[kind]="red"
                    refs[kind]=f"ผลกระทบตาม Title {amount:,} {unit}"
                else:
                    refs.pop(kind,None)
                    signals.pop(kind,None)
        for kind,signal in signals.items():
            if data["signals"].get(kind) != "red":
                data["signals"][kind] = signal
        if refs:
            labels = [k for k in (CIN_LABEL,NIN_LABEL) if k in refs] + labels
        elif follow_eds(get("Sub System"),title):
            labels.append(EDS_LABEL)
        appointment = follow_booking({"Job Title":title,"Reason by WF":get("Reason by WF","WF"),
            "Reason & Remark":get("Reason & Remark","Remark"),"created":get(*CREATE_TIME_COLUMN_CANDIDATES)})
        if appointment and "EDS" in get("Sub System").upper():
            labels.append(APPT_LABEL)
        if not labels:
            continue
        fields = [job,pri,get("Sub System"),get("Status"),get("Assign to"),get(*CREATE_TIME_COLUMN_CANDIDATES),
                  get("Zone"),get("District Name"),title,get("Reason & Remark"),refs,signals,appointment]
        name,wf = get("Site Name"),get("Reason by WF")
        rows.append((fields,name,wf,[FOLLOW_NAMES[k] for k in FOLLOW_LABELS if k in labels]))
        code=follow_primary_code(r,title)
        if code and not event_down:
            amount=follow_impacts(title).get(CIN_LABEL)
            if amount is not None and amount>=10 and fields[3].casefold() not in {"done","closed","close","cancel","cancelled","canceled","done (not leave)"}:
                sources.setdefault(code,[]).append((amount,job))
            if WATCH_LABELS[0] in labels and amount is None:
                targets.append((code,fields,rows[-1][3]))
    for code,fields,tags in targets:
        candidates=[pair for pair in sources.get(code,[]) if jr_id(pair[1])!=jr_id(fields[0])]
        if not candidates:
            continue
        links,source=max(candidates)
        fields[10][CIN_LABEL]=f"{code} · EDS {links:,} Links · จาก {source}"
        fields[11][CIN_LABEL]=data["signals"][CIN_LABEL]="red"
        if FOLLOW_NAMES[CIN_LABEL] not in tags:
            tags.insert(0,FOLLOW_NAMES[CIN_LABEL])
    rows.sort(key=lambda x: (x[0][12]["ms"] if x[0][12] else float("inf"), JR_PRI.index(x[0][1])))
    for fields,name,wf,tags in rows:
        pri = fields[1]
        for label in FOLLOW_LABELS:
            if FOLLOW_NAMES[label] not in tags:
                continue
            counts[label][JR_PRI.index(pri)] += 1
            counts[label][3] += 1
            data["details"][label].append(fields)
            data["site_names"][label].append(name)
            data["wf_reasons"][label].append(wf)
    return rows,{FOLLOW_NAMES[k]:counts[k] for k in FOLLOW_LABELS},data

@app.route("/job_follow_up")
def job_follow_up():
    if not ORIGINAL_DATA:
        load_latest_excel_into_memory()
    net = all_jobs_network()
    with DATA_LOCK:
        frame = all_jobs_frame(net)
        updated, uploader = LAST_UPDATE, LAST_UPLOADER
    rows,counts,data = follow_data(frame)
    stamp = now_local().astimezone(TZ).strftime("%d/%m/%Y %H:%M:%S")
    report = st_line_report(data,stamp,follow=True)
    report = report.replace("Job Follow-up","Job Follow-up · "+{"all":"ทุกเครือข่าย","ais":"AIS","3bb":"3BB"}[net],1)
    response = make_response(render_template("job_follow_up.html",rows=rows,counts=counts,report=report,network=net,signals=data["signals"],
        updated=updated,uploader=uploader,loaded=bool(ORIGINAL_DATA),priorities=JR_PRI))
    response.headers["Cache-Control"]="private, no-store"
    return response

def st_line_report(data,stamp,follow=False):
    rules=[
        ("Site Down / 3G Down (P1)","🔴","SITE P1 DOWN","ไม่มี Site P1 Down"),
        ("DWDM","🟠","DWDM LOS","ไม่มี DWDM LOS"),
        ("EPL / SME / Focus","🟣","ENGLISH PREMIER LEAGUE","ไม่มี Job EPL"),
    ]
    statuses={"on-site":"FE Onsite กำลังตรวจสอบ","departed":"FE กำลังเดินทางเข้าตรวจสอบ",
              "accepted":"FE รับงานแล้ว","assigned":"รอ FE รับงาน"}
    bar="="*19 if not follow else "━"*16
    output=["📋 OSP BKK | Shift Report","📅 "+stamp[:10]+" ⏰ "+stamp[11:16]+" น."]
    if follow:
        output[0]="📋 OSP BKK | Job Follow-up"
        rules=[(k,icon,FOLLOW_NAMES[k],"ไม่มีงาน "+FOLLOW_NAMES[k])
               for k,icon in zip(FOLLOW_LABELS,("🔴","🔴","🔴","🟡","📅","🟠","🟣"))]
    for label,icon,heading,empty in rules:
        if follow and data.get("signals",{}).get(label)=="orange":
            icon="🟠"
        jobs=[]
        names=data.get("site_names",{}).get(label,[])
        reasons=data.get("wf_reasons",{}).get(label,[])
        for i,row in enumerate(data.get("details",{}).get(label,[])):
            job,priority,_,status,team=row[:5]
            title=clean_text(row[8])
            if not report_match(label,priority,title,include_sme=follow):continue
            site=names[i] if i<len(names) else ""
            wf=reasons[i] if i<len(reasons) else ""
            note=(clean_text(row[9]) if len(row)>9 else "") or wf or statuses.get(status.strip().casefold(),status.strip()) or "—"
            team=re.sub(r"^team(?:\s+|$)", "", clean_text(team), flags=re.I) or "—"
            if follow and len(row)>12 and row[12]:
                note="📅 นัดหมาย "+row[12]["text"]+" น.\n"+note
            if follow and len(row)>10 and label in row[10]:
                if len(row)>11 and row[11].get(label)=="orange":
                    note="🟠 AC FAIL and BATT DISCHARGE · เฝ้าระวัง\n"+note
                note += "\nImpact อ้างอิง · "+row[10][label]
            jobs.append("\n".join(["📍 "+(title[:5].upper() or "—")+" | "+(site or "—"),
                                  "🔖 "+job.strip()+" | Priority: "+(clean_text(priority) or "—"),"👷 "+team,"📝 "+note]))
        output.extend(["",bar,(icon+" "+heading+" ("+str(len(jobs))+")") if jobs else "🟢 "+heading,bar,
                       ("\n"+"-"*(35 if not follow else 28)+"\n").join(jobs) if jobs else "✅ "+empty])
    return "\n".join(output+([bar] if follow else ["",bar]))


@app.route("/api/job_done/site_names")
def job_done_site_names():
    names = {}
    try:
        data = json.loads(nm.SITE_MASTER_FILE.read_text(encoding="utf-8-sig"))
        for code, item in data.get("sites", {}).items():
            if isinstance(item, dict) and item.get("name"):
                names[str(code).strip().upper()] = str(item["name"]).strip()
    except (OSError, ValueError, AttributeError):
        app.logger.warning("Job Done: SITE_MASTER unavailable")
    try:
        with (Path(app.root_path) / "templates" / "site_to_site.html").open(encoding="utf-8") as stream:
            for line in stream:
                if "const baseLocations = new Map(" in line:
                    pairs, _ = json.JSONDecoder().raw_decode(line.split("const baseLocations = new Map(",1)[1].lstrip())
                    for code, row in pairs:
                        if row and row[0]:
                            names.setdefault(str(code).strip().upper(), str(row[0]).strip())
                    break
    except (OSError, ValueError, TypeError):
        app.logger.warning("Job Done: site lookup fallback unavailable")
    response = jsonify(names)
    response.headers["Cache-Control"] = "private, no-store"
    return response


@app.route("/job_done")
def job_done_dashboard():
    response = make_response((Path(app.root_path) / "templates" / "job_done.html").read_text(encoding="utf-8"))
    response.headers["Cache-Control"] = "private, no-cache"
    return response


def job_done_sources():
    if not td.EXCEL_DIR or not Path(td.EXCEL_DIR).is_dir():
        return {}
    latest = {}
    for book in Path(td.EXCEL_DIR).resolve().iterdir():
        if (book.name.startswith(("~$", ".")) or book.is_symlink()
                or book.suffix.lower() not in {".xlsx", ".xls", ".xlsm"}
                or not re.search(r"job[ _-]*done", book.stem, re.I)):
            continue
        try:
            if not book.is_file() or not book.stat().st_size:
                continue
            mtime = book.stat().st_mtime_ns
        except OSError:
            continue
        year = re.search(r"(?<!\d)20\d{2}(?!\d)", book.stem)
        key = year.group() if year else "shared"
        latest[key] = max(latest.get(key, ()), (mtime, book.name, book))
    return {key: entry[2] for key, entry in sorted(latest.items(), key=lambda pair:pair[1])}


def job_done_version(book):
    stat = book.stat()
    tag = f"{book.name}:{stat.st_size}:{stat.st_mtime_ns}:{stat.st_ctime_ns}"
    return hashlib.sha256(tag.encode()).hexdigest()


# Job History uses the same annual workbooks and version checks as Job Done.
_history_lock = threading.Lock()
_history_cache = dict(version=None, rows=[], busy=False, errors=[])


def _history_text(value):
    # Excel may encode only the CR part of a CRLF pair.
    return re.sub(r"_x000D_|\r", "\r", value, flags=re.I).replace("\r\n","\n").replace("\r","\n").strip()


def _history_read(path):
    from contextlib import closing
    import openpyxl
    with closing(openpyxl.load_workbook(path, read_only=True, data_only=True)
                 if path.suffix.lower() != ".xls" else pd.ExcelFile(path)) as book:
        legacy = isinstance(book, pd.ExcelFile)
        names = book.sheet_names if legacy else book.sheetnames
        sheets = [n for n in names if re.match(r"Data Job done", n, re.I)] or names[:1]
        for name in sheets:
            if legacy:
                frame = book.parse(name, header=None).fillna("")
                rows = frame.itertuples(index=False, name=None)
            else:
                rows = book[name].values
            for _ in range(30):
                cols = {re.sub(r"[ _-]", "", str(h).upper()): i for i,h in enumerate(next(rows, ()))}
                if all(k in cols for k in ("REPORTDATE","JBID","TITLE","REPORT","ASSIGNTO")):
                    break
            else:
                raise ValueError("Missing Job History columns")
            indexes = [cols.get(k) for k in ("JBID","TITLE","REPORT","ASSIGNTO","SITECODE")]
            for row in rows:
                fields = tuple(str(row[i] or "").strip() if i is not None and i<len(row) else "" for i in indexes)
                if fields[0].lower() in ("", "none", "nan", "jb_id"):
                    continue
                date = row[cols["REPORTDATE"]]
                if isinstance(date,(int,float)):
                    date = openpyxl.utils.datetime.from_excel(date)
                if isinstance(date,str):
                    for fmt in ("%m/%d/%Y %I:%M:%S %p","%Y-%m-%d %H:%M:%S","%d/%m/%Y %H:%M","%d/%m/%Y"):
                        try:
                            date = datetime.strptime(date.strip(),fmt)
                            break
                        except ValueError:
                            continue
                    else:
                        date = pd.to_datetime(date,errors="coerce")
                stamp = date.strftime("%Y-%m-%d %H:%M") if pd.notna(date) and hasattr(date,"strftime") else ""
                yield (stamp, fields[0], _history_text(fields[1]), _history_text(fields[2]), *fields[3:])


def _history_build(version):
    jobs, errors = {}, []
    try:
        for path, _ in version:
            try:
                for item in list(_history_read(path)):
                    key = item[1].upper()
                    if key not in jobs or jobs[key][0] <= item[0]:
                        jobs[key] = item
            except Exception:
                app.logger.exception("Job History read failed")
                errors.append(path.name)
        data = sorted(jobs.values(), reverse=True)
        with _history_lock:
            _history_cache.update(version=version, rows=data, errors=errors)
    finally:
        with _history_lock:
            _history_cache["busy"] = False


@app.route("/job_history")
def job_history():
    return render_template("job_history.html")


@app.route("/api/job_history")
def job_history_search():
    version = tuple((p,job_done_version(p)) for p in job_done_sources().values())
    with _history_lock:
        if version != _history_cache["version"] or (request.args.get("retry") and _history_cache["errors"]):
            if not _history_cache["busy"]:
                _history_cache["busy"] = True
                threading.Thread(target=_history_build,args=(version,),daemon=True).start()
            return jsonify(loading=True), 202, {"Cache-Control":"no-store"}
        data, errors = _history_cache["rows"], _history_cache["errors"]
    terms = request.args.get("q","")[:200].casefold().split()
    start, end = request.args.get("start",""), request.args.get("end","")
    found = []
    for row in data:
        day = row[0][:10]
        if (start and day < start) or (end and (not day or day > end)):
            continue
        if terms:
            haystack = " ".join(row).casefold()
            if not all(t in haystack for t in terms):
                continue
        found.append(row)
    page = max(1,min(request.args.get("page",1,type=int),(len(found)+49)//50))
    return jsonify(rows=[r[:5] for r in found[(page-1)*50:page*50]], page=page,
                   count=len(found),errors=errors,files=len(version)), 200, {"Cache-Control":"private, no-store"}


@app.route("/api/job_done/sources")
def job_done_manifest():
    token = request.cookies.get(acc.SESSION_COOKIE)
    if not token or not g.user:
        return jsonify(error="login_required"), 401
    cache_key = hashlib.sha256(("job-done-cache:v1:" + token).encode()).hexdigest()
    files = []
    for k, p in job_done_sources().items():
        try:
            files.append(dict(key=k, name=p.name, version=job_done_version(p), size=p.stat().st_size,
                              modified=int(p.stat().st_mtime * 1000)))
        except FileNotFoundError:
            continue
    response = jsonify(files=files, cacheKey=cache_key)
    response.headers["Cache-Control"] = "private, no-store"
    return response


@app.route("/api/job_done/workbook")
def job_done_workbook():
    sources = job_done_sources()
    book = sources.get(request.args.get("source", next(reversed(sources), "")))
    if not book:
        return jsonify(error="monthly_workbook_unavailable"), 404
    version = job_done_version(book)
    if request.args.get("version",version) != version:
        return jsonify(error="workbook_changed"), 409
    if "offset" in request.args:
        offset = request.args.get("offset", type=int)
        size = book.stat().st_size
        if offset is None or not 0 <= offset < size:
            return jsonify(error="invalid_offset"), 416
        length = min(2 * 1024 * 1024, size - offset)
        try:
            with book.open("rb") as handle:
                handle.seek(offset)
                block = handle.read(length)
            if len(block) != length or job_done_version(book) != version:
                return jsonify(error="workbook_changed"), 409
        except FileNotFoundError:
            return jsonify(error="workbook_changed"), 409
        response = make_response(block)
        response.headers["Content-Type"] = "application/octet-stream"
        response.headers["Cache-Control"] = "private, no-store, no-transform"
        response.headers["X-Block-Offset"] = str(offset)
        response.headers["X-Block-Version"] = version
        return response
    response = send_file(str(book), mimetype="application/octet-stream",
                         as_attachment=True, conditional=False)
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["X-Workbook"] = quote(book.name)
    return response


@app.route("/site_to_site", methods=["GET"])
def site_to_site():
    response = make_response((Path(app.root_path) / "templates" / "site_to_site.html").read_text(encoding="utf-8"))
    response.headers["Cache-Control"] = "private, no-store"
    return response

@app.route("/fbb_gpon", methods=["GET"])
def fbb_gpon():
    response = make_response((Path(app.root_path) / "templates" / "fbb_gpon.html").read_text(encoding="utf-8"))
    response.headers["Cache-Control"] = "private, no-store"
    return response


def shift_without_event(data):
    radio = data.get("subs", {}).get("Radio-OSP")
    if isinstance(radio, list) and len(radio) >= 2:
        radio[1] = ST_TYPES["Radio-OSP"][1]
    # Filter previously saved snapshots without changing job totals or the source file.
    old = "Special Event · QUEEN SIRIKIT"
    for key in ("flags","details","site_names","wf_reasons"):
        if isinstance(data.get(key),dict):
            data[key].pop(old,None)
    for row in data.get("monitor_rows",[]):
        if len(row)>=13 and isinstance(row[-1],str) and old in row[-1]:
            row[-1] = ", ".join(label for label in row[-1].split(", ") if label != old)
    return data


@app.route("/shift_transfer", methods=["GET"])
def shift_transfer():
    report=load_json_file(JR_FILE,{})
    data=shift_without_event(report.get("shift") or {})
    selected=request.args.get("shift","").upper()
    if selected not in ("AM","PM"):selected=data.get("default","AM")
    response=make_response(render_template("shift_transfer.html",data=data,selected=selected,
        shift=data.get("shifts",{}).get(selected),report=report,
        line_report=st_line_report(data,report.get("stamp","")) if data.get("details") else ""))
    response.headers["Cache-Control"]="private, no-store"
    return response


def st_layout(book):
    import math
    from functools import lru_cache
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.cell import Cell
    from openpyxl.cell.cell import MergedCell
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.properties import PageSetupProperties
    @lru_cache(None)
    def style(bg,fg,size,bold,align,link,fmt):
        sample=Cell(book.worksheets[0],1,1)
        sample.font=Font(name="Tahoma",size=size,bold=bold,color=fg,underline="single" if link else None)
        sample.fill=PatternFill("solid",fgColor=bg)
        sample.alignment=Alignment(horizontal=align,vertical="center",wrap_text=True,indent=int(align=="left"))
        sample.border=Border(bottom=Side(style="hair",color="CADBD6"))
        sample.number_format=fmt
        return sample._style
    @lru_cache(20000)
    def lines(v,width):
        return sum(max(1,math.ceil(len(s)*1.23/(width-4))) for s in v.split('\n'))
    widths={"Overview":[38,86],"Critical SLA":[22,16,16,23,22,14,18],"Sub System":[34,15,16,15,16,15,20],
            "Job Remain":[25,16,26,19,28,24,30,23,103,54,24,24,40],
            "Critical Jobs":[25,15,16,19,25,25,14,23,36,94]}
    widths["Job Details"]=widths["Job Remain"]
    widths["SLA Details"]=widths["Critical Jobs"]
    widths["Follow Up"]=[37]+widths["Job Remain"][:10]
    colors={"Critical":("FDE5E8","9E263A"),"Major":("FFEBD7","944509"),"Minor":("FFF3C9","77560B"),
            "In due":("DDF4E7","116343"),"Over due":("FDE5E8","9E263A"),"ตรวจสอบเวลา":("FFF1D5","86510B")}
    for ws in book:
        name=ws.title
        blocks=name in ("Job Details","SLA Details")
        detail=ws.max_column>=10
        overview=name=="Overview"
        sizes=widths.get(name,[41,17,17,17,22])
        ws.sheet_view.showGridLines=False
        ws.sheet_view.zoomScale=85 if detail else 95
        ws.sheet_properties.tabColor="337A68" if not detail else ("7563A6" if blocks else "38648D")
        ws.sheet_properties.pageSetUpPr=PageSetupProperties(fitToPage=True)
        ws.page_setup.orientation="landscape"
        ws.page_setup.paperSize=ws.PAPERSIZE_A3 if detail else ws.PAPERSIZE_A4
        ws.page_setup.fitToHeight=0
        ws.page_setup.fitToWidth=1
        if not blocks: ws.print_title_rows="1:1"
        ws.oddFooter.center.text="Shift Transfer    |    &A    |    &P / &N"
        for j,size in enumerate(sizes,1):ws.column_dimensions[get_column_letter(j)].width=size
        heads=[]
        for i,row in enumerate(ws.iter_rows(),1):
            tag=row[0].value
            back=blocks and tag=="← กลับตาราง"
            head=(not blocks and i==1) or (blocks and tag in ("Job ID","JB ID"))
            if head:heads=[c.value for c in row]
            if not tag and blocks:ws.row_dimensions[i].height=10;continue
            total=tag in ("Total","Grand Total")
            height=38 if head else 32 if back else 30 if detail else 34
            for j,c in enumerate(row):
                if isinstance(c,MergedCell):continue
                v=c.value
                col=heads[j] if heads else ""
                link=bool(c.hyperlink)
                fg="203B3A";bg="F1F7F5" if i%2==0 else "FFFFFF"
                bold=link or total
                size=10 if detail else 11
                align="center"
                if head or back:
                    bg,fg=("174D42","FFFFFF") if not blocks or back else ("326D65","FFFFFF")
                    bold=True;size=14 if overview else 11
                    if back:
                        if j==0:bg="DCEEF9"
                        else:align="left"
                elif overview:
                    align="left" if j==0 or i in (13,15,16,17) else "center"
                    if j==0:bg,fg,bold="E3F0EA","215843",True
                    if i in (7,11,12):bg,bold,size="CFE9DE",True,13
                    if i in (13,15,16,17):height=50
                    if j==0 and tag in colors:bg,fg=colors[tag]
                elif detail:
                    if col in ("Job Title","Title","Reason & Remark","Assign to","Site Access","งานที่ต้องติดตาม","หมวด","Sub System","Zone","District"):align="left"
                    if col in ("Job ID","JB ID"):fg,bold="185B56",True
                    if col in ("Priority","SLA") and v in colors:
                        bg,fg=colors[v];bold=True
                    if col=="Reason & Remark" and v:bg="FFF5DF"
                    if v:height=max(height,min(405,12+17*lines(str(v),sizes[j])))
                else:
                    if j==0:align="left";bold=True
                    if j==len(row)-1:bg,bold="E3F3EC",True
                    if name=="Sub System" and tag in ("EDS SW NODE-OSP","EDS-OSP","ETS-OSP","FTTB-OSP","FTTH-OSP","Splitter-OSP","Transmission-OSP"):bg="FFCB05"
                    if name=="Sub System" and tag=="Lamp Site":bg="FFE5EB"
                    if total:bg="D9ECFF";height=38
                    if v==0:fg="657B78"
                if head and col in colors:bg,fg=colors[col]
                if link:fg="07549A"
                c._style=style(bg,fg,size,bold,align,link,c.number_format)
            ws.row_dimensions[i].height=height

def st_workbook(report,key):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    data=shift_without_event(report["shift"])
    part=data["shifts"][key]
    book=Workbook()
    book.remove(book.active)
    def sheet(name,headers,rows,widths):
        ws=book.create_sheet(name)
        ws.freeze_panes="B2"
        ws.sheet_view.showGridLines=False
        for j,width in enumerate(widths,1):
            ws.column_dimensions[get_column_letter(j)].width=width
        for i,row in enumerate([headers]+list(rows),1):
            bg="204D40" if i==1 else ("F1F7F4" if i%2==0 else "FFFFFF")
            if row[0] in ("Total","Grand Total"):bg="D9ECFF"
            if name=="Sub System":
                if row[0]=="Lamp Site":bg="FFE5EB"
                elif row[0] in ("EDS SW NODE-OSP","EDS-OSP","ETS-OSP","FTTB-OSP","FTTH-OSP","Splitter-OSP","Transmission-OSP"):bg="FFCB05"
            ws.row_dimensions[i].height=28 if i==1 else (72 if name in ("Job Remain","Follow Up","Critical Jobs") else 25)
            for j,v in enumerate(row,1):
                cell=ws.cell(i,j)
                if isinstance(v,str):
                    cell.value=ILLEGAL_CHARACTERS_RE.sub("",v)
                    cell.data_type="s"
                else:
                    cell.value=v
                    if isinstance(v,int) and name in ("Overview","Critical SLA","Status","Job Aging","Tracking","Sub System"):
                        cell.number_format='#,##0;-#,##0;"-";@' 
                cell.font=Font(name="Tahoma",size=10,bold=i==1 or row[0] in ("Total","Grand Total"),color="FFFFFF" if i==1 else "193D35")
                cell.fill=PatternFill("solid",fgColor=bg)
                cell.alignment=Alignment(vertical="center",wrap_text=True,horizontal="center" if isinstance(v,(int,float)) else "left")
        if ws.max_row>1 and name!="Overview":
            last=ws.max_row-int(name in ("Sub System","Critical SLA"))
            ws.auto_filter.ref="A1:"+get_column_letter(len(headers))+str(max(last,1))
    sheet("Overview",["Shift Transfer",key],[
        ["ช่วงเวลากะ",part["period"]],["สถานะกะ",part["state"]],["Shift Lead",part["lead"]],
        ["อัปเดตเมื่อ (ไทย)",report["stamp"]],["อัปเดตโดย",report["user"]],["Job Remain",data["total"][3]],
        *list(zip(JR_PRI,data["total"])),["Critical ในกะ",part["rows"]["Total"][4]],["SLA",part["rows"]["Total"][5]],
        ["เกณฑ์ SLA","Report Date − Start Date ไม่เกิน 180 นาที นับเฉพาะงานที่มีเวลาถูกต้อง"],
        ["Critical ที่อ่าน Start Date ไม่ได้",data["invalid_start"]],["ขอบเขต","งานค้าง ณ เวลาอัปโหลด ส่วน Critical Jobs เป็นข้อมูลเฉพาะกะที่เลือก"]],
        [36,85])
    sheet("Critical SLA",["Group","In due","Over due","กำลังดำเนินการ","ตรวจสอบเวลา","รวม","SLA"],
          [[g]+r for g,r in part["rows"].items()],[18,14,15,21,20,12,16])
    cols=["Critical","Major","Minor","Grand Total"]
    for name,field in [("Status","status"),("Job Aging","age"),("Tracking","flags")]:
        sheet(name,[name]+cols,[[g]+r for g,r in data[field].items()],[40,15,15,15,18])
    sheet("Sub System",["Sub System","กลุ่ม","ประเภท"]+cols,
          [[k]+v for k,v in sorted(data["subs"].items(),key=lambda item:(-item[1][-1],item[0].casefold()))]+[["Grand Total","",""]+data["total"]],
          [32,14,14,15,15,15,18])
    fields=["Job ID","Priority","Sub System","Status","Assign to","Create Time","Zone","District","Job Title","Reason & Remark"]
    widths=[24,14,26,19,30,24,32,24,75,58]
    sheet("Job Remain",fields+["สถานะงานค้าง","Job Aging","งานที่ต้องติดตาม"],data["monitor_rows"],widths+[24,24,40])
    sheet("Follow Up",["หมวด"]+fields,[[k]+row for k,rows in data["details"].items() for row in rows],[36]+widths)
    sheet("Critical Jobs",["JB ID","Group","Priority","Status","Start Date","Report Date","นาที","SLA","Site Access","Title"],
          part["jobs"],[24,13,15,20,24,24,13,24,38,80])
    # Static in-workbook links work without macros, external files or dynamic arrays.
    from openpyxl.worksheet.hyperlink import Hyperlink
    from openpyxl.utils import quote_sheetname
    from copy import copy
    monitor=data["monitor_rows"]
    critical=part["jobs"]
    def link(cell,target,tip):
        cell.hyperlink=Hyperlink(ref=cell.coordinate,
            location=quote_sheetname(target.parent.title)+"!"+target.coordinate,tooltip=tip)
        font=copy(cell.font)
        font.color="07549A"
        font.underline="single"
        cell.font=font
    tabs={}
    def drill(cell,selected,source="Job Remain"):
        if not cell.value:return
        if len(selected)!=cell.value:
            raise ValueError("จำนวนงานไม่ตรงกับรายละเอียด "+cell.parent.title+" "+cell.coordinate)
        parent=cell.parent
        label=str(parent.cell(cell.row,1).value)
        if parent.title!="Overview":
            label+="  /  "+str(parent.cell(1,cell.column).value)
        if source not in tabs:
            detail=book.create_sheet("Job Details" if source=="Job Remain" else "SLA Details")
            tabs[source]=detail
            detail.sheet_view.showGridLines=False
            detail.freeze_panes="B1"
            for k,dim in book[source].column_dimensions.items():
                detail.column_dimensions[k].width=dim.width
        detail=tabs[source]
        start=detail.max_row+2 if detail["A1"].value else 1
        endcol=book[source].max_column
        detail.merge_cells(start_row=start,start_column=2,end_row=start,end_column=endcol)
        back=detail.cell(start,1,"← กลับตาราง")
        back.fill=PatternFill("solid",fgColor="DBEDFA")
        back.alignment=Alignment(horizontal="center",vertical="center")
        link(back,cell,"กลับ "+parent.title)
        link(cell,back,"ดูรายละเอียด "+str(len(selected))+" งาน")
        title=detail.cell(start,2,"  "+parent.title+"   /   "+label+"   •   "+str(len(selected))+" งาน")
        title.font=Font(name="Tahoma",size=12,bold=True,color="FFFFFF")
        title.fill=PatternFill("solid",fgColor="204D40")
        title.alignment=Alignment(vertical="center")
        detail.row_dimensions[start].height=30
        for col,head in enumerate(book[source][1],1):
            h=detail.cell(start+1,col,head.value)
            h._style=head._style
        detail.row_dimensions[start+1].height=25
        for offset,record in enumerate(selected,2):
            detail.row_dimensions[start+offset].height=70
            for j,v in enumerate(record,1):
                dest=detail.cell(start+offset,j)
                if isinstance(v,str):
                    dest.value=ILLEGAL_CHARACTERS_RE.sub("",v)
                    dest.data_type="s"
                else:dest.value=v
                dest._style=styles[offset%2]
        bottom=detail.cell(start+len(selected)+2,1,"← กลับตาราง")
        link(bottom,cell,"กลับ "+parent.title)
    styles=[]
    for shade in ("F1F7F4","FFFFFF"):
        from openpyxl.cell import Cell
        sample=Cell(book["Overview"],1,1)
        sample.font=Font(name="Tahoma",size=10,color="193D35")
        sample.alignment=Alignment(vertical="center",wrap_text=True)
        sample.fill=PatternFill("solid",fgColor=shade)
        styles.append(sample._style)
    overview=book["Overview"]
    overview["A16"]="วิธีดูรายละเอียด"
    overview["B16"]="คลิกจำนวนที่ขีดเส้นใต้เพื่อดูรายการ แล้วคลิก ← กลับตาราง เพื่อกลับช่องเดิม"
    overview.row_dimensions[16].height=30
    drill(overview["B7"],monitor)
    for i,pri in enumerate(JR_PRI,8):
        drill(overview.cell(i,2),[r for r in monitor if r[1]==pri])
    drill(overview["B11"],critical,"Critical Jobs")
    if "unassigned_jobs" in data:
        drill(overview["B14"],data["unassigned_jobs"],"Critical Jobs")
    elif data.get("invalid_start"):
        overview["B17"]="อัปโหลดใหม่เพื่อดูรายละเอียดงานที่อ่าน Start Date ไม่ได้"
    for tab,field in [("Status",10),("Job Aging",11),("Sub System",2),("Tracking",12)]:
        ws=book[tab]
        for row in ws.iter_rows(min_row=2):
            name=row[0].value
            if tab=="Tracking":
                base=[r for r in monitor if name in r[12].split(", ")]
            elif tab=="Sub System" and name=="Grand Total":
                base=monitor
            else:
                base=[r for r in monitor if r[field]==name]
            for i,cell in enumerate(row[-4:]):
                drill(cell,base if i==3 else [r for r in base if r[1]==JR_PRI[i]])
    ws=book["Critical SLA"]
    for row in ws.iter_rows(min_row=2):
        base=[r for r in critical if row[0].value=="Total" or r[1]==row[0].value]
        for cell in row[1:6]:
            category=ws.cell(1,cell.column).value
            drill(cell,base if category=="รวม" else [r for r in base if r[7]==category],"Critical Jobs")
    output=BytesIO()
    st_layout(book)
    book.save(output)
    output.seek(0)
    return output

@app.route("/shift_transfer/excel",methods=["GET"])
def shift_excel():
    current=load_json_file(JR_FILE,{})
    key=request.args.get("shift")
    if not current.get("revision") or request.args.get("rev")!=current["revision"]:
        return "ข้อมูลเปลี่ยนแล้ว กรุณารีเฟรชหน้า Shift Transfer",409
    if key not in ("AM","PM") or "monitor_rows" not in current.get("shift",{}):
        return "กรุณาอัปโหลดข้อมูลใหม่",400
    output=st_workbook(current,key)
    response=send_file(output,as_attachment=True,download_name="Shift_Transfer_"+key+".xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    response.headers["Cache-Control"]="private, no-store"
    return response


@app.route("/export_excel")
def export_excel():
    if not ORIGINAL_DATA and not RAW_DATA: load_latest_excel_into_memory()
    if not ORIGINAL_DATA and not RAW_DATA: return "ยังไม่มีข้อมูล Job สำหรับ Export กรุณา Upload Excel ก่อน",400
    is_3bb = request.args.get("mode") == "3bb"
    if request.args.get("mode") == "all":
        # All Jobs page: export what is ticked (Sub System list, optional priority)
        df = all_jobs_frame(all_jobs_network())
        subs = [s for s in request.args.get("subs", "").split("|") if s]
        if "subs" in request.args:
            df = df[df["Sub System"].fillna("").astype(str).str.strip().replace("", "(ไม่ระบุ)").isin(subs)]
        pri = request.args.get("pri", "").strip().lower()
        if pri:
            df = df[normalize_priority_series(df).eq(pri)]
    else:
        df = job_monitor_rows(is_3bb)
    if "Assign to" in df:
        for field in ("Remark","Contact"):
            if field in df.columns:
                original_name = field + " (Excel)"
                while original_name in df.columns:
                    original_name += "_"
                df = df.rename(columns={field: original_name})
        df.insert(0,"Remark",[REMARKS.get(clean_text(u),"") for u in df["Assign to"]])
        df.insert(0,"Contact",[CONTACTS.get(clean_text(u),"") for u in df["Assign to"]])
    all_mode = request.args.get("mode") == "all"
    if all_mode:
        return excel_response(df,"All Jobs","all_jobs")
    return excel_response(df,"Job 3BB" if is_3bb else "Job AIS","job_3bb" if is_3bb else "job_ais")

@app.route("/export_dashboard_excel")
def export_dashboard_excel():
    rows=dashboard_area_rows()
    df=pd.DataFrame([{"Zone":r["zone"],"User":r["user"],"Contact":r.get("contact",""),"Area":r.get("area",""),
        "Work Status":r.get("work_status",""),"Job Count":r.get("job_count",0),"Status":r.get("status_text",""),"Remark":r.get("remark","")} for r in rows])
    return excel_response(df,"Dashboard","dashboard")

# ---------------------------------------------------------------- Team Done
# Closed jobs per team (Monthly Report's "Data Job done" workbook) next to what each team
# still holds now (latest JobMonitor upload).

def upload_osp_jobs():
    """Every OSP job in the current upload (open and Done(Not Leave)) for the closure ledger."""
    jobs = {}
    for r in ORIGINAL_DATA:
        if clean_text(r.get("Sub System", "")) not in VALID_SUBSYSTEMS:
            continue
        p = td.PRIORITY_KEY.get(clean_text(r.get("Priority", "")).lower())
        jid = clean_text(r.get("Job ID", ""))
        if p and jid:
            jobs[jid] = [clean_text(r.get("Assign to", "")), p,
                         SUB_GROUP.get(clean_text(r.get("Sub System", "")).casefold(), ""), clean_text(r.get("Status", ""))]
    return jobs

def record_team_closures():
    stamp = now_local().strftime("%Y-%m-%d %H:%M")
    td.mark_since(TEAM_DONE_LEDGER, stamp)
    return td.record_upload(TEAM_DONE_LEDGER, upload_osp_jobs(), stamp)

def team_done_sources():
    """Monthly Report counts (exact, but uploaded now and then) and upload-ledger counts,
    plus the day after which the ledger takes over."""
    data, status = td.snapshot(SUB_GROUP)
    upload_rows, up = td.upload_closures(TEAM_DONE_LEDGER)
    monthly_last = data["last"][:10] if data and data["last"] else ""
    return data, status, upload_rows, up, monthly_last

def team_done_payload(day_from, day_to):
    """Done counts in [day_from, day_to] per dashboard team, plus jobs closed by names
    outside the team list (shown as a note, not in the table). Days up to the workbook's
    last close date use the workbook; later days use closures seen between uploads."""
    data, status, upload_rows, up, monthly_last = team_done_sources()
    index = {t["user"].casefold(): i for i, t in enumerate(dashboard_teams())}
    done, other = collections.Counter(), collections.Counter()
    def add(rows, keep):
        for (name, day, p, g), n in rows.items():
            if day_from <= day <= day_to and keep(day):
                i = index.get(name)
                if i is None:
                    other[(day, p, g)] += n
                else:
                    done[(i, day, p, g)] += n
    if data:
        add(data["rows"], lambda day: True)
    add(upload_rows, lambda day: day > monthly_last)
    latest_upload = up["latest"][:10]
    return {
        "done": [[*k, n] for k, n in done.items()], "other": [[*k, n] for k, n in other.items()],
        "first": data["first"] if data else (up["since"][:10] if up["since"] else ""),
        "last": max(monthly_last, latest_upload), "monthly_last": data["last"] if data else "",
        "upload_since": up["since"], "upload_latest": up["latest"],
        "file": data["file"] if data else "", "loading": status["loading"] and not data,
        "error": status["error"] if not up["latest"] else "",
    }

def team_remain():
    index = {t["user"].casefold(): i for i, t in enumerate(dashboard_teams())}
    remain = collections.Counter()
    for r in RAW_DATA:
        i = index.get(clean_text(r.get("Assign to", "")).casefold())
        p = td.PRIORITY_KEY.get(clean_text(r.get("Priority", "")).lower())
        if i is not None and p:
            remain[(i, p, SUB_GROUP.get(clean_text(r.get("Sub System", "")).casefold(), ""))] += 1
    return [[*k, n] for k, n in remain.items()]

def default_done_range():
    """This month up to the newest day with closures (the page's default view)."""
    data, _, _, up, monthly_last = team_done_sources()
    last = max(monthly_last, up["latest"][:10]) or now_local().strftime("%Y-%m-%d")
    return last[:8] + "01", last

@app.route("/team_done")
def team_done():
    if not RAW_DATA: load_latest_excel_into_memory()
    day_from, day_to = default_done_range()
    payload = team_done_payload(day_from, day_to)
    payload.update(teams=[[t["user"], t["zone"], zone_company(t["zone"])] for t in dashboard_teams()],
                   remain=team_remain(), updated=LAST_UPDATE or "", range=[day_from, day_to])
    return render_template("team_done.html", payload=payload, last_update=LAST_UPDATE)

@app.route("/api/team_done")
def api_team_done():
    day_from, day_to = request.args.get("from", ""), request.args.get("to", "")
    if not (re.fullmatch(r"\d{4}-\d{2}-\d{2}", day_from) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", day_to)):
        day_from, day_to = default_done_range()
    return jsonify(team_done_payload(min(day_from, day_to), max(day_from, day_to)))

@app.route("/health")
def health():
    return jsonify(ok=True, loaded_jobs=len(RAW_DATA), teams=len(dashboard_teams()), last_update=LAST_UPDATE)

if __name__ == "__main__":
    load_latest_excel_into_memory()
    if not RESOURCE_HISTORY and RAW_DATA:
        try: save_resource_snapshot()
        except Exception: app.logger.exception("Initial resource snapshot failed")
    if os.environ.get("WERKZEUG_RUN_MAIN") == "true" or os.environ.get("FLASK_DEBUG") != "1":
        threading.Thread(target=background_scheduler,name="dashboard-scheduler",daemon=True).start()
        # first start, or a newer site list / drawing set dropped in: rebuild the table now
        if nm.KMZ_DIR.is_dir() and (not nm.SITE_TABLE_FILE.exists() or
                (nm.SITE_MASTER_FILE.exists() and nm.SITE_MASTER_FILE.stat().st_mtime > nm.SITE_TABLE_FILE.stat().st_mtime)):
            threading.Thread(target=rebuild_site_table, name="site-table", daemon=True).start()
        td.snapshot(SUB_GROUP)   # start reading the done workbook now, not on the first page view
        if RAW_DATA and not td.upload_closures(TEAM_DONE_LEDGER)[1]["latest"]:
            try: record_team_closures()   # first run: today's upload is the baseline to compare against
            except Exception: app.logger.exception("Team Done baseline failed")
    app.run(host="0.0.0.0",port=int(os.environ.get("PORT",5000)),debug=os.environ.get("FLASK_DEBUG")=="1")

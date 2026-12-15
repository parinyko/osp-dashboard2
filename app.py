<!doctype html>
<html lang="th">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{{ "All Jobs" if mode == "all" else "Job Monitor" }}</title>

<style>
*{
  box-sizing:border-box
}

html,
body{
  width:100%;
  height:100%;
  margin:0;
  font-family:Arial,sans-serif;
  background:linear-gradient(180deg,#f7fbf3 0%,#eef7e9 100%);
  color:#20351f
}

body{
  display:flex;
  flex-direction:column;
  overflow:hidden
}

/* =========================
   HEADER (same look as Job Map: green app bar + page menu, KPI tiles, tool row)
========================= */
.jh{font-family:"IBM Plex Sans Thai",Tahoma,sans-serif;color:#1F3322;box-shadow:0 3px 14px rgba(73,128,37,.10);position:relative;z-index:30}
.jh .i{width:16px;height:16px;flex:none;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}
.jh-grow{flex:1}

.jh-kpis{display:grid;grid-template-columns:repeat(4,minmax(0,1fr)) minmax(0,1.6fr);gap:1px;background:#D6E6CE;border-bottom:1px solid #D6E6CE}
/* All Jobs: Sub System picker (tick boxes + presets) */
.ss-pick{position:relative}
.ss-btn{display:inline-flex;align-items:center;gap:7px;height:36px;padding:0 12px;border:1px solid #CFE0C5;border-radius:9px;background:#F7FBF5;color:#315A28;font:inherit;font-size:13px;font-weight:600;cursor:pointer;white-space:nowrap}
.ss-btn b{font-family:"IBM Plex Mono",ui-monospace,monospace;color:#1F3322}
.ss-btn[aria-expanded="true"]{background:#E3F1D6;border-color:#A9CF8A}
.ss-panel{position:absolute;left:0;top:calc(100% + 6px);z-index:50;width:min(520px,92vw);background:#fff;border:1px solid #D6E6CE;border-radius:12px;box-shadow:0 14px 36px rgba(30,60,20,.18);padding:12px}
.ss-panel[hidden]{display:none}
.ss-presets{display:flex;flex-wrap:wrap;gap:6px;margin-bottom:10px}
.ss-presets button{height:30px;padding:0 11px;border:1px solid #CFE0C5;border-radius:999px;background:#fff;color:#315A28;font:inherit;font-size:12.5px;font-weight:600;cursor:pointer}
.ss-presets button.on{background:#4F8F18;border-color:#4F8F18;color:#fff}
.ss-list{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:2px 12px;max-height:46vh;overflow:auto;border-top:1px solid #EEF2EC;padding-top:8px}
.ss-list label{display:flex;align-items:center;gap:7px;padding:4px 4px;border-radius:6px;font-size:12.5px;color:#1F3322;cursor:pointer}
.ss-list label:hover{background:#F7FBF5}
.ss-list label span{flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.ss-list label em{font-style:normal;font-family:"IBM Plex Mono",ui-monospace,monospace;font-size:11.5px;color:#637361}
.ss-foot{display:flex;justify-content:space-between;align-items:center;margin-top:8px;font-size:12px;color:#637361}
.ss-foot button{border:0;background:none;color:#4F8F18;font:inherit;font-weight:600;cursor:pointer;padding:2px 4px}
.jh-kpi{all:unset;box-sizing:border-box;background:#fff;padding:9px 16px;display:flex;flex-direction:column;gap:6px;cursor:pointer;min-width:0}
.jh-kpi:hover{background:#FAFDF8}
.jh-kpi.active{box-shadow:inset 0 -3px 0 var(--c);background:#FAFDF8}
.jh-kpi:focus-visible{outline:2px solid #4F8F18;outline-offset:-2px}
.jh-kpi .t{font-size:12px;color:#637361;display:flex;align-items:center;gap:6px}
.jh-kpi .v{font-family:"IBM Plex Mono",ui-monospace,monospace;font-size:26px;font-weight:600;color:var(--c);line-height:1}
.jh-kpi .v small{font-family:"IBM Plex Sans Thai",sans-serif;font-size:12px;color:#637361;font-weight:500;margin-left:6px}
.jh-meter{height:4px;border-radius:2px;background:#EEF2EC;overflow:hidden}
.jh-meter i{display:block;height:100%;width:0;background:var(--c);transition:width .25s}
.jh-tri{width:0;height:0;border-left:5px solid transparent;border-right:5px solid transparent;border-bottom:9px solid #DC2626}
.jh-dia{width:8px;height:8px;background:#EA580C;transform:rotate(45deg)}
.jh-cir{width:9px;height:9px;border-radius:50%;background:#CA8A04}
.jh-zones{background:#fff;padding:9px 16px;display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px;align-content:center}
.jh-zone{all:unset;box-sizing:border-box;border:1px solid #D6E6CE;border-radius:9px;padding:5px 10px;display:flex;flex-direction:column;gap:2px;cursor:pointer}
.jh-zone:hover{background:#FAFDF8}
.jh-zone.active{border-color:var(--c);box-shadow:inset 0 0 0 1px var(--c);background:#FAFDF8}
.jh-zone:focus-visible{outline:2px solid #4F8F18;outline-offset:1px}
.jh-zone .t{font-size:11.5px;color:#637361;display:flex;align-items:center;gap:5px}
.jh-zone .t i{width:8px;height:8px;border-radius:2px;background:var(--c)}
.jh-zone .v{font-family:"IBM Plex Mono",ui-monospace,monospace;font-size:17px;font-weight:600;color:#1F3322}

.jh-tools{display:flex;align-items:center;gap:10px;padding:8px 18px;background:#fff;border-bottom:1px solid #D6E6CE;flex-wrap:wrap}
.jh-search{display:flex;align-items:center;gap:8px;height:36px;padding:0 11px;border:1px solid #CFE0C5;border-radius:9px;background:#fff;color:#637361;flex:0 1 320px;min-width:220px}
.jh-search:focus-within{border-color:#79BD2D;box-shadow:0 0 0 3px rgba(121,189,45,.18)}
.jh-search input{flex:1;border:0;outline:none;background:transparent;font:inherit;font-size:13px;color:#1F3322;min-width:0}
.jh-seg{display:flex;gap:2px;padding:3px;background:#F7FBF5;border:1px solid #CFE0C5;border-radius:10px;align-items:center}
.jh-seg .lbl{font-size:11px;letter-spacing:.06em;color:#637361;padding:0 6px 0 5px}
.jh-seg button{display:inline-flex;align-items:center;gap:5px;height:28px;padding:0 10px;border:0;border-radius:7px;background:transparent;
  color:#315A28;font:inherit;font-size:12.5px;font-weight:600;cursor:pointer;white-space:nowrap}
.jh-seg button:hover{background:#EDF7E8}
.jh-seg button.active{background:#fff;color:#1F3322;box-shadow:0 1px 2px rgba(30,60,20,.18),inset 0 0 0 1px #A9CF8A}
.jh-seg .n{font-family:"IBM Plex Mono",ui-monospace,monospace;font-size:12px;color:#637361}
.jh-active{font-size:12px;color:#637361;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:320px}
.jh-tool{display:inline-flex;align-items:center;gap:6px;height:34px;padding:0 11px;border:1px solid #CFE0C5;border-radius:9px;background:#fff;
  color:#315A28;font:inherit;font-size:12.5px;font-weight:600;white-space:nowrap;text-decoration:none;cursor:pointer}
.jh-tool:hover{background:#F7FBF5}
.jh-tool.primary{background:#4F8F18;border-color:#4F8F18;color:#fff}
.jh-tool.primary:hover{background:#467F15}
.jh-refresh{display:inline-flex;align-items:center;gap:6px;height:34px;padding:0 4px 0 10px;border:1px solid #CFE0C5;border-radius:9px;background:#fff;font-size:12px;color:#637361;white-space:nowrap}
.jh-refresh b{font-family:"IBM Plex Mono",ui-monospace,monospace;color:#1F3322;font-size:12.5px;min-width:38px}
.jh-refresh button{width:26px;height:26px;border:0;border-radius:6px;background:#F7FBF5;color:#315A28;display:flex;align-items:center;justify-content:center;cursor:pointer}
.jh-refresh button.paused{background:#4F8F18;color:#fff}

.table-container{
  flex:1;
  overflow:auto;
  border-top:1px solid #ccc
}

table{
  border-collapse:collapse;
  width:max-content;
  min-width:100%;
  font-size:11px
}

thead th{
  position:sticky;
  top:0;
  z-index:10;
  background:linear-gradient(180deg,#8fca32 0%,#5f9f20 100%);
  box-shadow:inset 0 -1px rgba(0,0,0,.08)
  color:#fff;
  border:1px solid #ccc;
  padding:5px;
  white-space:nowrap
}

td{
  border:1px solid #d7e6d0;
  padding:5px 6px;
  white-space:nowrap
}

tbody tr:nth-child(even){
  background:#fcfefb
}

tbody tr:hover{
  background:#edf8e5!important
}

.col-age{
  min-width:110px;
  text-align:center
}

.col-assign{
  min-width:165px;
  text-align:center
}

.col-status{
  min-width:105px;
  text-align:center
}

.col-jobid{
  min-width:125px;
  text-align:center
}

.col-subsystem{
  min-width:125px;
  text-align:center
}
.subsystem-badge{
  display:inline-flex;
  align-items:center;
  justify-content:center;
  min-width:110px;
  padding:3px 8px;
  border-radius:999px;
  background:#edf8df;
  color:#47751e;
  border:1px solid #cfe5b8;
  font-weight:800;
}


.col-priority{
  min-width:90px;
  text-align:center
}

.col-district{
  min-width:110px;
  text-align:center
}

.col-zone{
  min-width:160px;
  text-align:center
}

.col-title{
  min-width:300px
}

.col-createtime{
  min-width:150px
}


/* =========================
   ZONE COLORS
========================= */

.zone-dmp{
  background:#ead7cc
}

.zone-origin{
  background:#c7cfde
}

.zone-sct{
  background:#ebc5a7
}

.zone-bpl{
  background:#a9c98e
}

.zone-tlc{
  background:#eedb95
}

.zone-cwt{
  background:#aab9d8
}

.zone-eds{
  background:#ecd991
}

.zone-spare{
  background:#d984dc
}

.zone-bkk2{
  background:#e9c4a9
}

.zone-spk{
  background:#aab9d8
}

.zone-ntb{
  background:#ffc000
}

.zone-ais{
  background:#92d050
}

.zone-workforce{
  background:#ffff00
}


/* =========================
   STATUS COLORS
========================= */

.status-onsite{
  background:#c6efce
}

.status-accepted,
.status-assigned{
  background:#ffc7ce
}

.status-departed{
  background:#ffe699
}

.status-held{
  background:#9fd5ff
}


/* =========================
   PRIORITY COLORS
========================= */

.priority-critical{
  background:#f36c60;
  color:#fff
}

.priority-major{
  background:#ffca28
}

.priority-minor{
  background:#ffff00
}


/* =========================
   AREA COLORS
========================= */

.area-st2{
  background:#ffc7ce
}

.area-cwt{
  background:#9fd5ff
}

.area-ont{
  background:#fff2cc
}

.area-tlc{
  background:#d9ead3
}


/* =========================
   STATUS BLINK
========================= */

.status-created,
.status-transfered{
  background:#f00!important;
  color:#fff!important;
  font-weight:700!important;
  animation:blink 1s infinite!important
}

@keyframes blink{
  0%,100%{
    opacity:1
  }

  50%{
    opacity:.25
  }
}


/* =========================
   AGE BLINK
========================= */

.blink-red{
  animation:blinkAge 1s infinite!important
}

@keyframes blinkAge{
  0%,100%{
    opacity:1
  }

  50%{
    opacity:.25
  }
}


/* =========================
   TITLE COLORS
========================= */

.title-site-down,
.title-down,
.title-los{
  background:#ffc7ce!important
}

.title-bbu,
.title-rru{
  background:#d9ead3!important
}


/* =========================
   REASON TOOLTIP
========================= */

.reason-cell{
  position:relative;
  cursor:pointer
}

.reason-tooltip{
  display:none;
  position:absolute;
  left:0;
  top:100%;
  background:#222;
  color:#fff;
  padding:9px;
  border-radius:7px;
  min-width:320px;
  max-width:600px;
  white-space:normal;
  text-align:left;
  z-index:1000;
  box-shadow:0 4px 12px rgba(0,0,0,.3)
}

.reason-cell:hover .reason-tooltip{
  display:block
}

/* =========================
   SMARTPHONE VIEW
   Keep the original job table; keep header/menu controls out of the way.
========================= */
@media(max-width:700px){
  body{overflow:hidden;}
  /* phones: keep the brand + page menu, hide counters and tools so the table gets the space */
  .jh-kpis,.jh-tools{display:none}
  .table-container{
    display:block!important;
    flex:1 1 auto!important;
    width:100%!important;
    min-height:0!important;
    overflow:auto!important;
    -webkit-overflow-scrolling:touch;
  }
  .table-container table{
    display:table!important;
    width:max-content!important;
    min-width:100%!important;
  }
  .table-container thead th{
    position:sticky!important;
    top:0!important;
    z-index:20!important;
  }
}

.st-tools{display:flex;align-items:center;gap:10px;flex-wrap:wrap;padding:8px 18px;margin-bottom:0;background:#fff;border-bottom:1px solid #D6E6CE;
  font-family:"IBM Plex Sans Thai",Tahoma,sans-serif;color:#315A28;font-size:13px}
.st-tools svg{width:16px;height:16px;flex:none;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}
.st-upload{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin:0}
.st-upload label{font-weight:600}
.st-upload input[type=file]{height:34px;padding:4px 6px;border:1px solid #CFE0C5;border-radius:9px;background:#F7FBF5;color:#637361;font:inherit;font-size:12.5px;max-width:260px}
.st-btn{display:inline-flex;align-items:center;gap:6px;height:34px;padding:0 12px;border:1px solid #CFE0C5;border-radius:9px;background:#fff;color:#315A28;font:inherit;font-size:13px;font-weight:600;cursor:pointer;white-space:nowrap}
.st-btn.primary{background:#4F8F18;border-color:#4F8F18;color:#fff}
.st-btn.primary:hover{background:#467F15}

.st-upload{min-width:0;max-width:100%}
.st-upload input[type=file]{min-width:0;box-sizing:border-box}
.job-msg{color:#276218;overflow-wrap:anywhere}
.job-msg.error{color:#ae2817}
@media(max-width:700px){.st-tools{padding:6px 10px}.st-upload{width:100%}.st-upload input[type=file]{flex:1 1 130px}}
</style>
</head>

<body>

<svg width="0" height="0" style="position:absolute" aria-hidden="true">
  <symbol id="i-list" viewBox="0 0 24 24"><path d="M8 6h13M8 12h13M8 18h13M3.5 6h.01M3.5 12h.01M3.5 18h.01"/></symbol>
  <symbol id="i-home" viewBox="0 0 24 24"><path d="M3 11 12 4l9 7"/><path d="M5 10v10h14V10"/></symbol>
  <symbol id="i-team" viewBox="0 0 24 24"><circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c1-3.5 3.5-5.5 6.5-5.5s5.5 2 6.5 5.5"/><path d="M16 4.5a3.5 3.5 0 0 1 0 7M18 14.8c1.8.8 3 2.6 3.5 5.2"/></symbol>
  <symbol id="i-chart" viewBox="0 0 24 24"><path d="M3 20h18"/><path d="m4 16 5-5 4 3 7-7"/></symbol>
  <symbol id="i-clock" viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></symbol>
  <symbol id="i-map" viewBox="0 0 24 24"><path d="M3 7l6-3 6 3 6-3v13l-6 3-6-3-6 3V7Z"/><path d="M9 4v13M15 7v13"/></symbol>
  <symbol id="i-doc" viewBox="0 0 24 24"><path d="M6 3h8l4 4v14H6z"/><path d="M14 3v4h4M9 12h6M9 16h6"/></symbol>
  <symbol id="i-search" viewBox="0 0 24 24"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></symbol>
  <symbol id="i-down" viewBox="0 0 24 24"><path d="M12 4v11M7 10l5 5 5-5M5 20h14"/></symbol>
  <symbol id="i-wave" viewBox="0 0 24 24"><path d="M2 15c2.5 0 2.5-2 5-2s2.5 2 5 2 2.5-2 5-2 2.5 2 5 2"/><path d="M2 20c2.5 0 2.5-2 5-2s2.5 2 5 2 2.5-2 5-2 2.5 2 5 2"/><path d="M12 3s-4 4.5-4 7a4 4 0 0 0 8 0c0-2.5-4-7-4-7Z"/></symbol>
  <symbol id="i-pause" viewBox="0 0 24 24"><path d="M9 6v12M15 6v12"/></symbol>
  <symbol id="i-play" viewBox="0 0 24 24"><path d="M8 5v14l11-7z"/></symbol>
  <symbol id="i-reset" viewBox="0 0 24 24"><path d="M4 12a8 8 0 1 0 2.5-5.8"/><path d="M4 4v4h4"/></symbol>
</svg>

<div class="jh">
  {% if mode == 'all' %}{% set ab_page = 'all' %}{% set ab_title = 'All Jobs' %}{% set ab_icon = 'list' %}{% set ab_sub = 'งานค้างทุก Sub System · เลือกได้หลายอัน' %}
  {% else %}{% set ab_page = 'jobs' %}{% set ab_title = 'Job Monitor' %}{% set ab_icon = 'list' %}{% endif %}{% set ab_updated = last_update or '-' %}
  {% include "_app_bar.html" %}
{% if mode != 'all' %}
<div class="st-tools">
  <form class="st-upload" action="/job_monitor" method="post" enctype="multipart/form-data">
    <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 3h8l4 4v14H6z"/><path d="M14 3v4h4M9 13h6M9 17h6"/></svg>
    <label for="excelFile">อัปโหลด Excel</label>
    <input id="excelFile" type="file" name="file" accept=".xlsx,.xls" required>
    <button class="st-btn primary" type="submit"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 20V9M7 14l5-5 5 5M5 4h14"/></svg>Upload / Update</button>
  </form>
  {% for category, message in get_flashed_messages(with_categories=true) %}
  <span role="status" class="job-msg {{ category }}">{{ message|e }}</span>
  {% endfor %}
</div>
{% endif %}

  <section class="jh-kpis" aria-label="สรุปงาน กดเพื่อกรอง">
    <button type="button" class="jh-kpi priority-filter" data-priority="" style="--c:#334155">
      <span class="t">งานทั้งหมด</span><span class="v"><span id="totalJobsCount">{{ total_jobs }}</span><small>งาน</small></span>
      <span class="jh-meter"><i style="width:100%"></i></span>
    </button>
    <button type="button" class="jh-kpi priority-filter" data-priority="critical" style="--c:#DC2626">
      <span class="t"><i class="jh-tri"></i>Critical</span><span class="v"><span id="criticalCount">{{ total_critical }}</span><small id="criticalPct"></small></span>
      <span class="jh-meter"><i id="criticalBar"></i></span>
    </button>
    <button type="button" class="jh-kpi priority-filter" data-priority="major" style="--c:#EA580C">
      <span class="t"><i class="jh-dia"></i>Major</span><span class="v"><span id="majorCount">{{ total_major }}</span><small id="majorPct"></small></span>
      <span class="jh-meter"><i id="majorBar"></i></span>
    </button>
    <button type="button" class="jh-kpi priority-filter" data-priority="minor" style="--c:#CA8A04">
      <span class="t"><i class="jh-cir"></i>Minor</span><span class="v"><span id="minorCount">{{ total_minor }}</span><small id="minorPct"></small></span>
      <span class="jh-meter"><i id="minorBar"></i></span>
    </button>
    <div class="jh-zones" role="group" aria-label="โซน">
      <button type="button" class="jh-zone zone-filter" data-zone="Bangkok-ST2" style="--c:#2563EB"><span class="t"><i></i>SCT</span><span class="v">{{ total_sct }}</span></button>
      <button type="button" class="jh-zone zone-filter" data-zone="Bangkok-ONT" style="--c:#DB2777"><span class="t"><i></i>ONT</span><span class="v">{{ total_ont }}</span></button>
      <button type="button" class="jh-zone zone-filter" data-zone="Bangkok-TLC" style="--c:#7C3AED"><span class="t"><i></i>TLC</span><span class="v">{{ total_tlc }}</span></button>
      <button type="button" class="jh-zone zone-filter" data-zone="Bangkok-CWT" style="--c:#EA580C"><span class="t"><i></i>CWT</span><span class="v">{{ total_cwt }}</span></button>
    </div>
  </section>

  <div class="jh-tools">
    <label class="jh-search">
      <svg class="i" aria-hidden="true"><use href="#i-search"/></svg>
      <input id="searchInput" type="search" name="job-monitor-search" autocomplete="off" placeholder="ค้นหา Job ID, ทีม, สถานะ, เขต, โซน" aria-label="ค้นหางาน">
    </label>
    {% if mode == 'all' %}
    <div class="ss-pick">
      <button type="button" class="ss-btn" id="ssBtn" aria-haspopup="true" aria-expanded="false" aria-controls="ssPanel">Sub System <b id="ssLabel">ทั้งหมด</b>
        <svg class="i" aria-hidden="true" viewBox="0 0 24 24"><path d="m6 9 6 6 6-6"/></svg></button>
      <div class="ss-panel" id="ssPanel" hidden>
        <div class="ss-presets" id="ssPresets">
          {% for pr in presets %}<button type="button" data-preset="{{ pr.key }}">{{ pr.label }}</button>{% endfor %}
        </div>
        <div class="ss-list" id="ssList">
          {% for s in subsystem_counts %}<label><input type="checkbox" value="{{ s.name }}"><span title="{{ s.name }}">{{ s.name }}</span><em>{{ s.count }}</em></label>{% endfor %}
        </div>
        <div class="ss-foot"><span id="ssSummary"></span><span><button type="button" id="ssAll">เลือกทั้งหมด</button><button type="button" id="ssNone">ล้าง</button></span></div>
      </div>
    </div>
    {% else %}
    <div class="jh-seg" role="group" aria-label="Sub System">
      <span class="lbl">SUB SYSTEM</span>
      <button type="button" class="subsystem-filter" data-subsystem-group="mbb" title="Transmission-OSP">MBB <span class="n" id="mbbCount">0</span></button>
      <button type="button" class="subsystem-filter" data-subsystem-group="eds" title="EDS 4 Sub Systems">EDS <span class="n" id="edsCount">0</span></button>
      <button type="button" class="subsystem-filter" data-subsystem-group="fbb" title="FTTB · FTTH · FTTX">FBB <span class="n" id="fbbCount">0</span></button>
      <button type="button" class="subsystem-filter" data-subsystem-group="splitter" title="Splitter-OSP">Splitter <span class="n" id="splitterCount">0</span></button>
    </div>
    {% endif %}
    <span id="activeFilterText" class="jh-active">แสดงทั้งหมด</span>
    <button type="button" class="jh-tool" id="showAllBtn"><svg class="i" aria-hidden="true"><use href="#i-reset"/></svg>ล้างตัวกรอง</button>
    <span class="jh-grow"></span>
    <span class="jh-refresh">รีเฟรชใน <b id="refreshCountdown">05:00</b>
      <button id="refreshToggle" type="button" aria-label="หยุดรีเฟรชอัตโนมัติ"><svg class="i" aria-hidden="true"><use href="#i-pause"/></svg></button>
    </span>
    <a class="jh-tool" href="https://script.google.com/macros/s/AKfycbxrLAv4qHBnri9y48ClB08sXiYdQ81-zF63TMkozR2norOQcxR3xHpB0YgRfrlBJAym/exec" target="_blank" rel="noopener noreferrer"><svg class="i" aria-hidden="true"><use href="#i-wave"/></svg>เช็กน้ำท่วม</a>
    <a class="jh-tool primary" id="exportLink" href="/export_excel{% if mode == 'all' %}?mode=all{% endif %}"><svg class="i" aria-hidden="true"><use href="#i-down"/></svg>Export Excel</a>
  </div>
</div>


<div class="table-container">

<table>

<thead>

<tr>

<th class="col-age">
  Age (Hrs)
</th>

<th class="col-assign">
  Assign To
</th>

<th class="col-status">
  Status
</th>

<th class="col-jobid">
  Job ID
</th>

<th class="col-subsystem">
  Sub System
</th>

<th class="col-priority">
  Priority
</th>

<th class="col-district">
  District Name
</th>

<th class="col-zone">
  Zone
</th>

<th class="col-title">
  Job Title
</th>

<th class="col-createtime">
  Create Time
</th>

</tr>

</thead>


<tbody>

{% for row in jobs %}

{% set assign=row.get('Assign to','') %}

{% set status=row.get('Status','')|string %}

{% set priority=row.get('Priority','')|string %}

{% set zone=row.get('Zone','')|string %}

{% set title=row.get(
  'Job Title',
  row.get(
    'Title',
    row.get(
      'JOB TITLE',
      row.get(
        'Issue Title',
        row.get(
          'Description',
          ''
        )
      )
    )
  )
)|string %}


<tr
  class="job-row"
  data-priority="{{ (priority|lower|trim) or 'none' }}"
  data-zone="{{ zone|e }}"
  data-subsystem="{{ row.get('Sub System','')|e }}"
>


<td
  class="col-age age-cell"
  data-priority="{{ priority|e }}"
  data-time="{{ row.get(
    'Create Time',
    row.get(
      'Created Time',
      row.get(
        'Create Date',
        ''
      )
    )
  )|e }}"
>
  -
</td>


<td
  class="col-assign
  {% if assign in [
    'Dmplocallatkrabang A',
    'Dmplocallatkrabang B',
    'Dmplocallatkrabang C',
    'Dmplocalpathumthani A',
    'Dmplocalpathumthani B',
    'Dmplocalpathumthani C'
  ] %}
    zone-dmp

  {% elif assign in [
    'Originlocal Center',
    'Originlocalthungkhru A',
    'Originlocalthungkhru B',
    'Originlocalthungkhru C',
    'Originlocalnonthaburi A',
    'Originlocalnonthaburi B',
    'Originlocalnonthaburi C'
  ] %}
    zone-origin

  {% elif assign in [
    'Exeds A',
    'Exeds B'
  ] %}
    zone-eds

  {% elif assign in [
    'Exsct A',
    'Exsct B',
    'Exsct C',
    'Extrsct E'
  ] %}
    zone-sct

  {% elif assign in [
    'Exbpl A',
    'Exbpl B',
    'Exbpl C',
    'Exbpl D',
    'Exbpl E',
    'Extrbpl F',
    'Extrbpl G'
  ] %}
    zone-bpl

  {% elif assign in [
    'Extlc A',
    'Extlc B',
    'Extlc C',
    'Extlc D',
    'Extlc E',
    'Extrtlc F'
  ] %}
    zone-tlc

  {% elif assign in [
    'Excwt A',
    'Excwt B',
    'Excwt C',
    'Excwt D',
    'Excwt E',
    'Extrcwt F',
    'Extrcwt G',
    'Extrcwt H'
  ] %}
    zone-cwt

  {% elif assign == 'Exspare A' %}
    zone-spare

  {% elif assign in [
    'Kitsada Wiraphan',
    'Poolsak Saenmee',
    'Chawalit Bunrod'
  ] %}
    zone-bkk2

  {% elif assign in [
    'Sittikorn Pantanoo',
    'Phongsakron Topradit',
    'Preecha Ruamsungneon'
  ] %}
    zone-spk

  {% elif assign in [
    'Piriya Sripoon',
    'Cherdchai Wandee',
    'Piyanut Wattanonda'
  ] %}
    zone-ntb

  {% elif assign in [
    'Ruj Chalanun',
    'Parinya Khoonkrong',
    'Songwat Sintanarot',
    'Boonsom Duangjun',
    'Nares Vongkasigum'
  ] %}
    zone-ais

  {% elif assign == 'Workforce BKK Pool' %}
    zone-workforce

  {% endif %}
"
>
  {{ assign }}
</td>


<td
  class="col-status
  {% if 'created' in status|lower %}
    status-created

  {% elif 'transfered' in status|lower %}
    status-transfered

  {% elif 'on-site' in status|lower or 'onsite' in status|lower %}
    status-onsite

  {% elif 'departed' in status|lower %}
    status-departed

  {% elif 'accepted' in status|lower %}
    status-accepted

  {% elif 'assigned' in status|lower %}
    status-assigned

  {% elif 'held' in status|lower %}
    status-held

  {% endif %}
"
  title="{{ row.get('Reason by WF','')|e }}"
>
  {{ status }}
</td>


<td class="col-jobid reason-cell">

  {{ row.get(
    'Job ID',
    row.get(
      'Job No',
      row.get(
        'JB No',
        ''
      )
    )
  ) }}

  <div class="reason-tooltip">
    {{ row.get('Reason by WF','') }}
  </div>

</td>


<td class="col-subsystem">
  {% set ss = row.get('Sub System','')|string %}
  <span class="subsystem-badge">{{ ss }}</span>
</td>


<td
  class="col-priority
  {% if priority|lower == 'critical' %}
    priority-critical

  {% elif priority|lower == 'major' %}
    priority-major

  {% elif priority|lower == 'minor' %}
    priority-minor

  {% endif %}
"
>
  {{ priority }}
</td>


<td class="col-district">
  {{ row.get(
    'District Name',
    row.get(
      'District',
      row.get(
        'DistrictName',
        ''
      )
    )
  ) }}
</td>


<td
  class="col-zone
  {% if 'Bangkok-ST2' in zone %}
    area-st2

  {% elif 'Bangkok-CWT' in zone %}
    area-cwt

  {% elif 'Bangkok-ONT' in zone %}
    area-ont

  {% elif 'Bangkok-TLC' in zone %}
    area-tlc

  {% endif %}
"
>
  {{ zone }}
</td>


<td
  class="col-title
  {% if 'site down' in title|lower %}
    title-site-down

  {% elif 'optic los' in title|lower %}
    title-los

  {% elif 'down' in title|lower %}
    title-down

  {% elif 'bbu' in title|lower %}
    title-bbu

  {% elif 'rru' in title|lower %}
    title-rru

  {% endif %}
"
>
  {{ title }}
</td>


<td class="col-createtime">

  {{ row.get(
    'Create Time',
    row.get(
      'Created Time',
      row.get(
        'Create Date',
        ''
      )
    )
  ) }}

</td>


</tr>

{% endfor %}

</tbody>

</table>

</div>


<script>

/* ==========================================
   AUTO REFRESH
========================================== */

const REFRESH_SECONDS = 300;

let refreshRemaining =
  REFRESH_SECONDS;

let refreshPaused =
  localStorage.getItem(
    'jobRefreshPaused'
  ) === '1';


const countdown =
  document.getElementById(
    'refreshCountdown'
  );

const toggle =
  document.getElementById(
    'refreshToggle'
  );


function renderRefresh(){

  const m =
    String(
      Math.floor(
        refreshRemaining / 60
      )
    ).padStart(2,'0');


  const s =
    String(
      refreshRemaining % 60
    ).padStart(2,'0');


  countdown.textContent =
    refreshPaused
      ? 'หยุด'
      : `${m}:${s}`;


  toggle.innerHTML =
    `<svg class="i" aria-hidden="true"><use href="#i-${refreshPaused ? 'play' : 'pause'}"/></svg>`;
  toggle.setAttribute('aria-label', refreshPaused ? 'เริ่มรีเฟรชอัตโนมัติ' : 'หยุดรีเฟรชอัตโนมัติ');


  toggle.classList.toggle(
    'paused',
    refreshPaused
  );

}


toggle.addEventListener(
  'click',
  () => {

    refreshPaused =
      !refreshPaused;


    localStorage.setItem(
      'jobRefreshPaused',
      refreshPaused
        ? '1'
        : '0'
    );


    if(
      !refreshPaused &&
      refreshRemaining <= 0
    ){

      refreshRemaining =
        REFRESH_SECONDS;

    }


    renderRefresh();

  }
);


renderRefresh();


setInterval(
  () => {

    if(refreshPaused || document.getElementById('excelFile')?.files.length){
      return;
    }


    refreshRemaining--;


    if(refreshRemaining <= 0){

      location.reload();

      return;

    }


    renderRefresh();

  },
  1000
);


/* ==========================================
   DATE / AGE
========================================== */

function parseDateTime(raw){

  if(!raw){
    return null;
  }


  let s =
    String(raw).trim();


  let d =
    new Date(s);


  if(!isNaN(d.getTime())){
    return d;
  }


  let m =
    s.match(
      /^(\d{1,2})[\/\-.](\d{1,2})[\/\-.](\d{4})(?:\s+(\d{1,2}):(\d{2})(?::(\d{2}))?)?/
    );


  if(m){

    let day =
      +m[1];

    let mon =
      +m[2] - 1;

    let year =
      +m[3];

    let hh =
      +(m[4] || 0);

    let mm =
      +(m[5] || 0);

    let ss =
      +(m[6] || 0);


    return new Date(
      year,
      mon,
      day,
      hh,
      mm,
      ss
    );

  }


  return null;

}


/* ==========================================
   UPDATE AGE
========================================== */

function updateAge(){

  const now =
    new Date();


  document
    .querySelectorAll('.age-cell')
    .forEach(
      cell => {

        const dt =
          parseDateTime(
            cell.dataset.time
          );


        const p =
          (
            cell.dataset.priority ||
            ''
          )
          .toLowerCase()
          .trim();


        cell.classList.remove(
          'blink-red'
        );


        if(!dt){

          cell.textContent =
            '-';

          return;

        }


        const h =
          (
            now - dt
          ) / 3600000;


        if(h < 0){

          cell.textContent =
            '0H 00m';

          return;

        }


        const mins =
          Math.floor(
            h * 60
          );


        const days =
          Math.floor(
            mins / 1440
          );


        const hours =
          Math.floor(
            (mins % 1440) / 60
          );


        const minutes =
          mins % 60;


        cell.textContent =
          days
            ? `${days}D ${hours}H ${String(minutes).padStart(2,'0')}m`
            : `${hours}H ${String(minutes).padStart(2,'0')}m`;


        cell.style.background =
          '';

        cell.style.color =
          '#000';


        /* =========================
           CRITICAL
           เกิน 24 ชั่วโมง = กระพริบ
        ========================= */

        if(p === 'critical'){

          if(h > 24){

            cell.style.background =
              '#f00';

            cell.style.color =
              '#fff';

            cell.classList.add(
              'blink-red'
            );

          }

          else if(h >= 6){

            cell.style.background =
              '#f00';

            cell.style.color =
              '#fff';

          }

          else if(h >= 3){

            cell.style.background =
              '#ffc7ce';

          }

        }


        /* =========================
           MAJOR
           เกิน 24 ชั่วโมง = กระพริบ
        ========================= */

        else if(p === 'major'){

          if(h > 24){

            cell.style.background =
              '#f00';

            cell.style.color =
              '#fff';

            cell.classList.add(
              'blink-red'
            );

          }

          else if(h >= 18){

            cell.style.background =
              '#f00';

            cell.style.color =
              '#fff';

          }

          else if(h >= 10){

            cell.style.background =
              '#ffc7ce';

          }

        }

      }
    );

}


updateAge();


setInterval(
  updateAge,
  60000
);


/* ==========================================
   FILTER
========================================== */

const ALL_MODE = {{ (mode == 'all')|tojson }};
const PRESETS = {{ (presets or [])|tojson }};
const filterState = {
  zone:'',
  priority:'',
  subsystem:'',
  subsystems:null,   // All Jobs: Set of ticked Sub Systems
  search:''
};

// รับตัวกรอง Zone จาก Dashboard OSP BKK
const zoneHash = window.location.hash.match(/^#zone=(.*)$/);
if(zoneHash){
  try { filterState.zone = decodeURIComponent(zoneHash[1]); }
  catch(e) { filterState.zone = zoneHash[1]; }
}

/* ==========================================
   SUB SYSTEM GROUPS
   MBB = Transmission-OSP
   EDS = EDS-OSP, ETS-OSP, EDS SW NODE-OSP, EDS IPLC-OSP
   FBB = FTTB-OSP, FTTH-OSP, FTTX-OSP, Splitter-OSP
========================================== */

const subsystemGroups = {
  mbb: [
    'transmission-osp'
  ],
  eds: [
    'eds-osp',
    'ets-osp',
    'eds sw node-osp',
    'eds iplc-osp'
  ],
  fbb: [
    'fttb-osp',
    'ftth-osp',
    'fttx-osp'
  ],
  splitter: [
    'splitter-osp'
  ]
};

function normalizeSubsystem(value){
  return String(value || '')
    .trim()
    .toLowerCase()
    .replace(/\s+/g,' ');
}

function getSubsystemGroup(value){
  const normalized = normalizeSubsystem(value);

  for(const [group, values] of Object.entries(subsystemGroups)){
    if(values.includes(normalized)){
      return group;
    }
  }

  return '';
}


function applyFilters(){

  document
    .querySelectorAll('.job-row')
    .forEach(
      row => {

        const okZone =
          !filterState.zone ||
          (
            row.dataset.zone || ''
          )
          .toLowerCase()
          .includes(
            filterState.zone
              .toLowerCase()
          );


        const okPriority =
          !filterState.priority ||
          row.dataset.priority ===
            filterState.priority;

        const okSubsystem = ALL_MODE
          ? (filterState.subsystems || new Set()).has(row.dataset.subsystem || '(ไม่ระบุ)')
          : (!filterState.subsystem ||
             getSubsystemGroup(row.dataset.subsystem) === filterState.subsystem);


        const okSearch =
          !filterState.search ||
          row.innerText
            .toLowerCase()
            .includes(
              filterState.search
            );


        // All Jobs: zone tiles count what the other filters leave
        row.dataset.nz = (okPriority && okSubsystem && okSearch) ? '1' : '';

        row.style.display =
          (
            okZone &&
            okPriority &&
            okSubsystem &&
            okSearch
          )
            ? ''
            : 'none';

      }
    );


  updateSummary();

}


/* ==========================================
   SUMMARY
========================================== */

function updateSummary(){

  let c = 0;
  let m = 0;
  let n = 0;
  let t = 0;


  document
    .querySelectorAll('.job-row')
    .forEach(
      r => {

        if(
          r.style.display === 'none'
        ){
          return;
        }


        t++;


        if(
          r.dataset.priority ===
          'critical'
        ){

          c++;

        }

        else if(
          r.dataset.priority ===
          'major'
        ){

          m++;

        }

        else if(
          r.dataset.priority ===
          'minor'
        ){

          n++;

        }

      }
    );


  const set = (key, n) => {
    document.getElementById(key + 'Count').textContent = n;
    const pct = t ? Math.round(n / t * 100) : 0;
    document.getElementById(key + 'Pct').textContent = pct + '%';
    document.getElementById(key + 'Bar').style.width = pct + '%';
  };
  set('critical', c);
  set('major', m);
  set('minor', n);
  if(ALL_MODE){
    document.querySelectorAll('.zone-filter').forEach(z => {
      const token = (z.dataset.zone || '').toLowerCase();
      z.querySelector('.v').textContent = [...document.querySelectorAll('.job-row[data-nz="1"]')]
        .filter(r => (r.dataset.zone || '').toLowerCase().includes(token)).length;
    });
  }
  document.getElementById('totalJobsCount').textContent = t;

}


function updateSubsystemCounts(){
  const counts = {mbb:0, eds:0, fbb:0, splitter:0};

  document.querySelectorAll('.job-row').forEach(row => {
    const group = getSubsystemGroup(row.dataset.subsystem);
    if(group){
      counts[group]++;
    }
  });

  Object.keys(counts).forEach(group => {
    const el = document.getElementById(group + 'Count');
    if(el) el.textContent = counts[group];
  });
}


/* ==========================================
   FILTER BUTTONS
========================================== */

document
  .querySelectorAll('.subsystem-filter')
  .forEach(
    b =>
      b.addEventListener(
        'click',
        () => {
          filterState.subsystem =
            filterState.subsystem === b.dataset.subsystemGroup
              ? ''
              : b.dataset.subsystemGroup;

          applyFilters();
        }
      )
  );

document
  .querySelectorAll(
    '.zone-filter'
  )
  .forEach(
    b =>
      b.addEventListener(
        'click',
        () => {

          filterState.zone =
            filterState.zone ===
            b.dataset.zone
              ? ''
              : b.dataset.zone;


          applyFilters();

        }
      )
  );


document
  .querySelectorAll(
    '.priority-filter'
  )
  .forEach(
    b =>
      b.addEventListener(
        'click',
        () => {

          filterState.priority =
            filterState.priority ===
            b.dataset.priority
              ? ''
              : b.dataset.priority;


          applyFilters();

        }
      )
  );


document
  .getElementById(
    'showAllBtn'
  )
  .addEventListener(
    'click',
    () => {

      filterState.zone = '';
      filterState.priority = '';
      filterState.subsystem = '';
      filterState.search = '';
      if(ALL_MODE) setSubsystems(allSubsystems());


      document.getElementById(
        'searchInput'
      ).value = '';


      applyFilters();

    }
  );


document
  .getElementById(
    'searchInput'
  )
  .addEventListener(
    'input',
    e => {

      filterState.search =
        e.target.value
          .toLowerCase()
          .trim();


      applyFilters();

    }
  );


/* ==========================================
   ACTIVE FILTER
========================================== */

function updateActiveFilters(){

  const activeText = document.getElementById('activeFilterText');
  if(activeText){
    const parts = [];
    if(filterState.subsystem){
      const names = {mbb:'MBB', eds:'EDS', fbb:'FBB', splitter:'Splitter'};
      parts.push('Sub System: ' + (names[filterState.subsystem] || filterState.subsystem));
    }
    if(ALL_MODE) parts.push('Sub System: ' + subsystemLabel());
    if(filterState.priority) parts.push('Priority: ' + filterState.priority.toUpperCase());
    if(filterState.zone) parts.push('Zone: ' + filterState.zone);
    if(filterState.search) parts.push('ค้นหา: ' + filterState.search);
    activeText.textContent = parts.length ? 'กรอง: ' + parts.join(' • ') : 'แสดงทั้งหมด';
  }

  document
    .querySelectorAll(
      '.priority-filter'
    )
    .forEach(
      b =>
        b.classList.toggle(
          'active',
          b.dataset.priority ===
            filterState.priority
        )
    );


  document
    .querySelectorAll(
      '.subsystem-filter'
    )
    .forEach(
      b =>
        b.classList.toggle(
          'active',
          b.dataset.subsystemGroup ===
            filterState.subsystem
        )
    );


  document
    .querySelectorAll(
      '.zone-filter'
    )
    .forEach(
      b =>
        b.classList.toggle(
          'active',
          b.dataset.zone ===
            filterState.zone
        )
    );

}


const oldApplyFilters =
  applyFilters;


applyFilters =
  function(){

    oldApplyFilters();

    updateActiveFilters();

  };


/* ==========================================
   ALL JOBS: Sub System picker
   Selection lives in the URL (?subs=a|b or ?preset=radio, &pri=critical) so a link
   shows the same view, and in localStorage as the default for the next visit.
========================================== */
function allSubsystems(){
  return [...document.querySelectorAll('#ssList input')].map(i => i.value);
}
function subsystemLabel(){
  const sel = filterState.subsystems || new Set(), all = allSubsystems();
  const pr = PRESETS.find(p => p.subs.length === sel.size && p.subs.every(s => sel.has(s)));
  if(pr) return pr.label;
  if(sel.size === 1) return [...sel][0];
  return sel.size + ' รายการ';
}
function setSubsystems(list){
  filterState.subsystems = new Set(list);
  document.querySelectorAll('#ssList input').forEach(i => i.checked = filterState.subsystems.has(i.value));
  const label = subsystemLabel(), sel = filterState.subsystems;
  document.getElementById('ssLabel').textContent = label;
  document.querySelectorAll('#ssPresets button').forEach(b => {
    const p = PRESETS.find(x => x.key === b.dataset.preset);
    b.classList.toggle('on', !!p && p.subs.length === sel.size && p.subs.every(s => sel.has(s)));
  });
  const jobs = [...document.querySelectorAll('#ssList label')].filter(l => l.querySelector('input').checked)
    .reduce((a, l) => a + (+l.querySelector('em').textContent || 0), 0);
  document.getElementById('ssSummary').textContent = `เลือก ${sel.size} จาก ${allSubsystems().length} · ${jobs} งาน`;
  saveSelection();
}
function saveSelection(){
  const sel = [...(filterState.subsystems || [])];
  const pr = PRESETS.find(p => p.subs.length === sel.length && p.subs.every(s => sel.includes(s)));
  const q = new URLSearchParams();
  if(pr && pr.key !== 'all') q.set('preset', pr.key);
  else if(!pr) q.set('subs', sel.join('|'));
  if(filterState.priority) q.set('pri', filterState.priority);
  history.replaceState(null, '', '/all_jobs' + (q.toString() ? '?' + q : '') + location.hash);
  try { localStorage.setItem('allJobsSubs', JSON.stringify(sel)); } catch(e) {}
  const ex = new URLSearchParams({mode: 'all', subs: sel.join('|')});
  if(filterState.priority) ex.set('pri', filterState.priority);
  document.getElementById('exportLink').href = '/export_excel?' + ex;
}
if(ALL_MODE){
  const q = new URLSearchParams(location.search), all = allSubsystems();
  let start = all;
  if(q.get('preset')) start = (PRESETS.find(p => p.key === q.get('preset')) || {subs: all}).subs;
  else if(q.get('subs')) start = q.get('subs').split('|').filter(s => all.includes(s));
  else { try { const saved = JSON.parse(localStorage.getItem('allJobsSubs') || 'null'); if(Array.isArray(saved)) start = saved.filter(s => all.includes(s)); } catch(e) {} }
  if(['critical','major','minor'].includes(q.get('pri'))) filterState.priority = q.get('pri');
  setSubsystems(start);

  const btn = document.getElementById('ssBtn'), panel = document.getElementById('ssPanel');
  const show = (open) => { panel.hidden = !open; btn.setAttribute('aria-expanded', String(open)); };
  btn.addEventListener('click', e => { e.stopPropagation(); show(panel.hidden); });
  panel.addEventListener('click', e => e.stopPropagation());
  document.addEventListener('click', () => show(false));
  document.addEventListener('keydown', e => { if(e.key === 'Escape' && !panel.hidden){ show(false); btn.focus(); } });
  document.getElementById('ssList').addEventListener('change', () => {
    setSubsystems([...document.querySelectorAll('#ssList input:checked')].map(i => i.value)); applyFilters();
  });
  document.getElementById('ssPresets').addEventListener('click', e => {
    const b = e.target.closest('[data-preset]'); if(!b) return;
    setSubsystems((PRESETS.find(p => p.key === b.dataset.preset) || {subs: []}).subs); applyFilters();
  });
  document.getElementById('ssAll').addEventListener('click', () => { setSubsystems(allSubsystems()); applyFilters(); });
  document.getElementById('ssNone').addEventListener('click', () => { setSubsystems([]); applyFilters(); });
  // priority tiles also update the link / export
  document.querySelectorAll('.priority-filter').forEach(b => b.addEventListener('click', () => setTimeout(saveSelection)));
}

updateSubsystemCounts();
updateSummary();
if(filterState.zone || ALL_MODE){
  applyFilters();
}

</script>

</body>
</html>

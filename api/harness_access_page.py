"""Musashi — /access admin page: map Splunk users AND roles to agent profiles."""
from __future__ import annotations


_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Musashi — Agent Access</title>
<link rel="icon" href="static/favicon.svg">
<style>
*{box-sizing:border-box;margin:0;padding:0}
body{background:#070b18;color:#dbe4f5;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",system-ui,sans-serif;padding:32px 20px;min-height:100vh}
.wrap{max-width:760px;margin:0 auto}
h1{font-size:20px;background:linear-gradient(90deg,#22d3ee,#6366f1);-webkit-background-clip:text;background-clip:text;color:transparent;margin-bottom:4px}
h2{font-size:14px;color:#7dd3fc;margin-bottom:10px;text-transform:uppercase;letter-spacing:.05em}
.sub{font-size:12.5px;color:#8ea3c4;margin-bottom:22px}
.card{background:rgba(13,19,38,.92);border:1px solid rgba(56,189,248,.14);border-radius:14px;padding:20px;margin-bottom:16px}
.row{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin-bottom:14px}
label{font-size:12px;color:#7dd3fc}
input,select{background:rgba(2,6,23,.6);border:1px solid rgba(148,163,184,.22);color:#e2e8f0;border-radius:8px;padding:8px 10px;font-size:13px;outline:none}
input:focus{border-color:rgba(34,211,238,.5)}
.profs{display:flex;gap:8px;flex-wrap:wrap;margin:6px 0 14px}
.pchip{display:inline-flex;align-items:center;gap:6px;background:rgba(2,6,23,.55);border:1px solid rgba(148,163,184,.2);border-radius:8px;padding:7px 11px;font-size:13px;cursor:pointer}
.pchip input{accent-color:#22d3ee}
.pchip.checked{border-color:rgba(34,211,238,.55);background:rgba(34,211,238,.08)}
button{background:linear-gradient(90deg,rgba(34,211,238,.16),rgba(99,102,241,.16));border:1px solid rgba(34,211,238,.4);color:#a5f3fc;border-radius:9px;padding:9px 16px;font-size:13px;font-weight:600;cursor:pointer}
button:hover{filter:brightness(1.25)}
button.small{padding:5px 10px;font-size:12px}
button.danger{border-color:rgba(251,113,133,.35);color:#fb7185;background:rgba(251,113,133,.08)}
table{width:100%;border-collapse:collapse;font-size:13px}
td,th{text-align:left;padding:7px 10px;border-bottom:1px solid rgba(148,163,184,.12)}
th{color:#7dd3fc;font-weight:600;font-size:11.5px;text-transform:uppercase;letter-spacing:.05em}
.msg{font-size:12.5px;margin-top:10px;min-height:16px}
.msg.ok{color:#6fd6a4}.msg.err{color:#fb7185}
a{color:#22d3ee;font-size:12.5px}
.topbar{display:flex;justify-content:space-between;align-items:baseline;margin-bottom:18px}
.badge{display:inline-block;background:rgba(34,211,238,.12);border:1px solid rgba(34,211,238,.3);color:#a5f3fc;border-radius:6px;padding:2px 8px;font-size:11px;margin-left:6px}
</style></head><body><div class="wrap">
<div class="topbar"><div><h1>Agent Access</h1><div class="sub">Assign agents by <b>Splunk role</b> (recommended) or per user, and set the default bot. Splunk users get every agent mapped to a role they hold.</div></div>
<a href="index">← back to app</a></div>

<div class="card">
  <h2>Splunk role → agents <span class="badge">role-based</span></h2>
  <div class="row"><label for="role">Splunk role</label>
    <input id="role" list="roleList" placeholder="e.g. soc" style="width:200px">
    <datalist id="roleList"></datalist>
    <button id="roleRefresh" class="small" title="Pull roles from Splunk">↻ roles</button>
    <button id="roleLoad" class="small">Load</button></div>
  <label>Visible agents</label>
  <div class="profs" id="roleProfs"><span style="font-size:12px;color:#64748b">Loading profiles…</span></div>
  <div class="row"><label for="roleDefault">Default agent for this role</label>
    <select id="roleDefault"><option value="">(none)</option></select>
    <button id="roleSave">Save role mapping</button>
    <button id="roleDelete" class="danger">Delete mapping</button></div>
  <table><thead><tr><th>Splunk role</th><th>Agents</th><th>Default</th><th></th></tr></thead>
  <tbody id="roleTable"><tr><td colspan="4" style="color:#64748b">none yet</td></tr></tbody></table>
</div>

<div class="card">
  <h2>Splunk user → agents <span class="badge">overrides</span></h2>
  <div class="row"><label for="user">Splunk username</label>
    <input id="user" placeholder="e.g. soc_bot" style="width:200px">
    <button id="loadBtn">Load</button></div>
  <label>Visible agents</label>
  <div class="profs" id="profs"><span style="font-size:12px;color:#64748b">Loading profiles…</span></div>
  <div class="row"><label for="default">Default agent</label>
    <select id="default"><option value="">(none)</option></select></div>
  <div class="row"><button id="saveBtn">Save assignment</button>
    <button id="clearBtn" class="danger">Clear (all access)</button>
    <span class="msg" id="msg"></span></div>
</div>

<div class="card"><h2>Per-user assignments</h2>
  <table><thead><tr><th>User</th><th>Agents</th><th>Default</th></tr></thead>
  <tbody id="assignTable"><tr><td colspan="3" style="color:#64748b">none yet</td></tr></tbody></table>
  <div class="sub" style="margin:10px 0 0">Users with neither a role mapping nor a row see every enabled agent. Logins refresh role membership from Splunk automatically.</div>
</div>
</div>
<script>
var CSRF=(window.__LS_CSRF__||'');
async function api(path,opts){opts=opts||{};opts.headers=Object.assign({'X-Hermes-CSRF-Token':CSRF},opts.headers||{});opts.credentials='include';var r=await fetch(path,opts);var d=await r.json().catch(function(){return{};});if(!r.ok)throw new Error(d.error||('HTTP '+r.status));return d;}
var PROFILE_NAMES=[];
function msg(t,ok){var m=document.getElementById('msg');m.textContent=t;m.className='msg '+(ok?'ok':'err');}
function chips(containerId,sel){
  var box=document.getElementById(containerId);box.innerHTML='';
  PROFILE_NAMES.forEach(function(n){
    var lab=document.createElement('label');lab.className='pchip'+(sel.indexOf(n)>=0?' checked':'');
    var cb=document.createElement('input');cb.type='checkbox';cb.value=n;cb.checked=sel.indexOf(n)>=0;
    cb.onchange=function(){lab.classList.toggle('checked',cb.checked);refreshDefault(containerId,containerId==='profs'?'default':'roleDefault');};
    lab.appendChild(cb);lab.appendChild(document.createTextNode(n));box.appendChild(lab);
  });
  refreshDefault(containerId,containerId==='profs'?'default':'roleDefault');
}
function refreshDefault(profsId,defaultId){
  var sel=document.getElementById(defaultId);var cur=sel.value;sel.innerHTML='<option value="">(none)</option>';
  var checked=checkedFrom(profsId);
  var list=checked.length?checked:PROFILE_NAMES;
  list.forEach(function(n){var o=document.createElement('option');o.value=o.textContent=n;sel.appendChild(o);});
  if(list.indexOf(cur)>=0)sel.value=cur;
}
function checkedFrom(profsId){return [].slice.call(document.querySelectorAll('#'+profsId+' input:checked')).map(function(c){return c.value;});}
async function init(){
  var me=await api('api/harness/me');
  if(!me.admin){document.body.innerHTML='<div class="wrap"><h1>Agent Access</h1><p class="sub">Administrator access required. Sign in as an admin.</p><a href="index">← back</a></div>';return;}
  PROFILE_NAMES=(me.all_profiles||[]).slice().sort();
  chips('profs',[]);chips('roleProfs',[]);
  await Promise.all([loadTables(),refreshRoles(true)]);
}
async function refreshRoles(silent){
  try{
    var d=await api('api/harness/splunk/roles');
    var dl=document.getElementById('roleList');dl.innerHTML='';
    (d.roles||[]).forEach(function(r){var o=document.createElement('option');o.value=r;dl.appendChild(o);});
    if(!silent)msg('roles from Splunk: '+(d.roles||[]).join(', '),true);
    if(d.error&&!silent)msg(d.error,false);
  }catch(e){if(!silent)msg(e.message,false);}
}
async function loadTables(){
  var data=await api('api/harness/access');
  var users=(data&&data.users)||{},roles=(data&&data.roles)||{};
  var tb=document.getElementById('assignTable');tb.innerHTML='';
  var un=Object.keys(users).sort();
  if(!un.length){tb.innerHTML='<tr><td colspan="3" style="color:#64748b">none yet</td></tr>';}
  un.forEach(function(u){var e=users[u]||{};var tr=document.createElement('tr');
    tr.innerHTML='<td>'+u+(e.roles&&e.roles.length?' <span class="badge">'+e.roles.join(',')+'</span>':'')+'</td><td>'+(e.profiles||[]).join(', ')+'</td><td>'+(e.default_profile||'—')+'</td>';
    tr.style.cursor='pointer';tr.onclick=function(){document.getElementById('user').value=u;doLoad(true);};
    tb.appendChild(tr);});
  var rb=document.getElementById('roleTable');rb.innerHTML='';
  var rn=Object.keys(roles).sort();
  if(!rn.length){rb.innerHTML='<tr><td colspan="4" style="color:#64748b">none yet</td></tr>';}
  rn.forEach(function(r){var e=roles[r]||{};var tr=document.createElement('tr');
    tr.innerHTML='<td>'+r+'</td><td>'+(e.profiles||[]).join(', ')+'</td><td>'+(e.default_profile||'—')+'</td>';
    var td=document.createElement('td');var del=document.createElement('button');del.className='small danger';del.textContent='delete';
    del.onclick=async function(){try{await api('api/harness/access',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({role:r,role_delete:true})});await loadTables();}catch(err){msg(err.message,false);}};
    td.appendChild(del);tr.appendChild(td);
    tr.style.cursor='pointer';tr.onclick=function(ev){if(ev.target.tagName==='BUTTON')return;document.getElementById('role').value=r;doRoleLoad(true);};
    rb.appendChild(tr);});
}
async function doLoad(presetDefault){
  var u=document.getElementById('user').value.trim();if(!u)return msg('enter a username',false);
  var data=await api('api/harness/access');var e=((data&&data.users)||{})[u]||{};
  chips('profs',e.profiles||[]);
  if(presetDefault&&e.default_profile){setTimeout(function(){document.getElementById('default').value=e.default_profile;},0);}
  msg('loaded assignment for '+u,true);
}
async function doRoleLoad(presetDefault){
  var r=document.getElementById('role').value.trim();if(!r)return msg('enter a role',false);
  var data=await api('api/harness/access');var e=((data&&data.roles)||{})[r]||{};
  chips('roleProfs',e.profiles||[]);
  if(presetDefault&&e.default_profile){setTimeout(function(){document.getElementById('roleDefault').value=e.default_profile;},0);}
  msg('loaded mapping for role '+r,true);
}
document.getElementById('loadBtn').onclick=function(){doLoad(true).catch(function(e){msg(e.message,false);});};
document.getElementById('roleLoad').onclick=function(){doRoleLoad(true).catch(function(e){msg(e.message,false);});};
document.getElementById('roleRefresh').onclick=function(){refreshRoles(false);};
document.getElementById('roleSave').onclick=async function(){
  try{
    var r=document.getElementById('role').value.trim();if(!r)return msg('enter a role',false);
    var profiles=checkedFrom('roleProfs');var def=document.getElementById('roleDefault').value||null;
    if(def&&profiles.length&&profiles.indexOf(def)<0)return msg('default must be a visible agent',false);
    await api('api/harness/access',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({role:r,profiles:profiles,default_profile:def})});
    msg('saved mapping for role '+r,true);await loadTables();
  }catch(e){msg(e.message,false);}
};
document.getElementById('roleDelete').onclick=async function(){
  try{var r=document.getElementById('role').value.trim();if(!r)return msg('enter a role',false);
    await api('api/harness/access',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({role:r,role_delete:true})});
    chips('roleProfs',[]);msg('deleted mapping for role '+r,true);await loadTables();
  }catch(e){msg(e.message,false);}
};
document.getElementById('saveBtn').onclick=async function(){
  try{
    var u=document.getElementById('user').value.trim();if(!u)return msg('enter a username',false);
    var profiles=checkedFrom('profs');var def=document.getElementById('default').value||null;
    if(def&&profiles.length&&profiles.indexOf(def)<0)return msg('default must be a visible agent',false);
    await api('api/harness/access',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({username:u,profiles:profiles,default_profile:def})});
    msg('saved for '+u,true);await loadTables();
  }catch(e){msg(e.message,false);}
};
document.getElementById('clearBtn').onclick=async function(){
  try{var u=document.getElementById('user').value.trim();if(!u)return msg('enter a username',false);
    await api('api/harness/access',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({username:u,profiles:[],default_profile:null})});
    chips('profs',[]);msg('cleared — '+u+' now sees all agents',true);await loadTables();
  }catch(e){msg(e.message,false);}
};
init().catch(function(e){msg(e.message,false);});
</script></body></html>"""


def serve_access_page(handler) -> bool:
    import json
    from api.routes import _security_headers  # local import avoids circulars
    csrf = ""
    try:
        from api.auth import (csrf_token_for_session, is_auth_enabled,
                              parse_cookie, verify_session)
        if is_auth_enabled():
            cv = parse_cookie(handler) or getattr(
                handler, "_trusted_auth_session_cookie_value", None)
            if cv and verify_session(cv):
                csrf = csrf_token_for_session(cv) or ""
    except Exception:
        csrf = ""
    body = (_PAGE
            .replace("</head>",
                     '<script>window.__LS_CSRF__=' + json.dumps(csrf) + ';</script></head>')
            .encode("utf-8"))
    handler.send_response(200)
    handler.send_header("Content-Type", "text/html; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Cache-Control", "no-store")
    _security_headers(handler)
    handler.end_headers()
    handler.wfile.write(body)
    return True

"use strict";
const $ = id => document.getElementById(id);
let csrf = "", lastActions = "", editing = false, selected = new Set(), settingsLoaded = false;
const previews=new Map();
function el(tag, text, cls) { const n=document.createElement(tag); if(text!==undefined)n.textContent=text; if(cls)n.className=cls; return n; }
function notice(s) { $("notice").textContent=s || ""; }
async function api(path, body) {
  const res=await fetch("/api/"+path,{method:body===undefined?"GET":"POST",
    headers:{"Content-Type":"application/json","X-CSRF-Token":csrf},
    body:body===undefined?undefined:JSON.stringify(body)});
  const data=await res.json();
  if(!res.ok)throw Error(data.error||data.detail||"Request failed");
  return data;
}
function button(text, fn) { const b=el("button",text); b.type="button"; b.onclick=()=>Promise.resolve().then(fn).catch(e=>notice(e.message)); return b; }
function describe(a, parent, controls, auto=true) {
  const info=el("div",undefined,"action-info"); parent.append(info);
  const technical=el("details"), summary=el("summary","Technical details");
  technical.append(summary,el("pre",JSON.stringify(a.args,null,2))); parent.append(technical);
  if(a.function==="create_tag") {
    info.append(el("p","Create tag: "+a.args.name+" ("+a.args.color+")")); return;
  }
  if(a.function!=="change_tags" || a.status!=="pending")return;
  for(const c of controls)c.disabled=true;
  const key=a.id+":"+a.version;
  async function load() {
    info.replaceChildren(el("p","Loading email details…"));
    try {
      if(!previews.has(key))previews.set(key,api("preview",{id:a.id,version:a.version}));
      const p=await previews.get(key);
      if(!p.tags_known)throw Error("A proposed tag no longer exists.");
      info.replaceChildren(el("strong",p.subject),el("div","From: "+p.sender),
        el("div","Folder: "+(p.folder||"Unavailable")),
        el("div","Date: "+(p.date?new Date(p.date).toLocaleString():"Unavailable")),
        el("p","Add tags: "+(p.add.join(", ")||"None")),
        el("p","Remove tags: "+(p.remove.join(", ")||"None")));
      for(const c of controls)c.disabled=false;
    } catch(e) {
      previews.delete(key);
      info.replaceChildren(el("p","Cannot verify this proposal. "+e.message),
        button("Retry details",load));
    }
  }
  if(auto)load(); else info.append(button("Load email details",load));
}
async function approve(items) {
  if(!items.length)return notice("Select pending actions first.");
  const errors=[];
  for(let i=0;i<items.length;i+=200) {
    const r=await api("approve",{actions:items.slice(i,i+200)});
    errors.push(...r.results.filter(x=>x.error).map(x=>x.error));
  }
  notice(errors.join("; ")||"Approved. Execution started.");
  selected.clear(); lastActions=""; await refresh();
}
function renderActions(actions) {
  const root=$("actions"); root.replaceChildren();
  const valid=new Set(actions.filter(a=>a.status==="pending").map(a=>a.id+":"+a.version));
  selected=new Set([...selected].filter(k=>valid.has(k)));
  if(!actions.length)root.append(el("p","No actions yet."));
  let autoPreviews=0;
  for(const a of actions) {
    const card=el("div",undefined,"card"), key=a.id+":"+a.version;
    const title=a.function==="change_tags"?"Email tag change":a.function==="create_tag"?"Create Thunderbird tag":a.function;
    card.append(el("strong",title+" · "+a.status));
    if(a.status!=="pending")describe(a,card,[]);
    if(a.result!==null)card.append(el("pre",JSON.stringify(a.result,null,2)));
    if(a.status==="pending") {
      const label=el("label"), box=el("input"); box.type="checkbox"; box.checked=selected.has(key);
      box.onchange=()=>box.checked?selected.add(key):selected.delete(key);
      label.append(box,document.createTextNode(" Select")); card.append(label);
      const approveButton=button("Approve and execute",()=>approve([{id:a.id,version:a.version}]));
      describe(a,card,[box,approveButton],autoPreviews++<5);
      card.append(approveButton);
      card.append(button("Edit",()=>{
        if(editing)return; editing=true;
        const area=el("textarea"); area.rows=6; area.value=JSON.stringify(a.args,null,2);
        const save=button("Save pending action",async()=>{await api("edit",{id:a.id,version:a.version,arguments:JSON.parse(area.value)});editing=false;lastActions="";await refresh();});
        const cancel=button("Cancel",async()=>{editing=false;lastActions="";await refresh();});
        card.append(area,save,cancel);
      }));
      card.append(button("Remove",async()=>{await api("edit",{id:a.id,version:a.version,remove:true});lastActions="";await refresh();}));
    }
    root.append(card);
  }
  const chatRoot=$("chatActions"); chatRoot.replaceChildren();
  for(const a of actions.filter(x=>x.status==="pending")) {
    const card=el("div",undefined,"card");
    card.append(el("strong",a.function==="change_tags"?"Pending email tag change":"Pending "+a.function));
    const approveButton=button("Approve this action",()=>approve([{id:a.id,version:a.version}]));
    describe(a,card,[approveButton],autoPreviews++<5);
    card.append(approveButton);
    chatRoot.append(card);
  }
}
async function refresh() {
  const s=await api("state");
  $("login").hidden=true; $("workspace").hidden=false;
  $("mode").textContent=s.demo?"Synthetic demo mailbox":s.bridge_connected?
    "Thunderbird bridge connected":"Thunderbird bridge disconnected. Install and pair the extension in Thunderbird.";
  $("indexStatus").textContent=JSON.stringify(s.index);
  const turns=$("turns"); turns.replaceChildren();
  for(const t of s.turns)turns.append(el("div",t.role+": "+t.content,"turn "+t.role));
  const key=JSON.stringify(s.actions);
  if(!editing && key!==lastActions){renderActions(s.actions);lastActions=key;}
  if(!settingsLoaded) {
    $("model").value=s.model; $("days").value=s.retention_days; $("precision").value=s.decision_precision;
    $("mbox").value=JSON.stringify(s.local_mbox||{},null,2);
    $("policies").replaceChildren();
    for(const [name,value] of Object.entries(s.policies)){
      const label=el("label",name+" "), select=el("select"); select.dataset.name=name;
      for(const v of (["change_tags","create_tag"].includes(name)?["approval","disabled"]:["auto","approval","disabled"])){
        const opt=el("option",v);opt.value=v;select.append(opt);
      }
      select.value=value; label.append(select);$("policies").append(label);
    }
    settingsLoaded=true;
  }
}
$("loginForm").onsubmit=async e=>{e.preventDefault();try{const r=await api("login",{token:$("token").value});csrf=r.csrf;$("token").value="";await refresh();}catch(err){alert(err.message);}};
$("chatForm").onsubmit=async e=>{e.preventDefault();const m=$("message").value;$("send").disabled=true;notice("Working…");
  try{await api("chat",{message:m});$("message").value="";notice("");await refresh();}catch(err){notice(err.message);}finally{$("send").disabled=false;}};
$("approveBatch").onclick=()=>approve([...selected].map(k=>{const [id,v]=k.split(":");return {id,version:Number(v)};})).catch(e=>notice(e.message));
$("selectAll").onclick=()=>{for(const box of $("actions").querySelectorAll('input[type="checkbox"]')) {
  if(box.disabled)continue;
  box.checked=true;box.dispatchEvent(new Event("change"));
}};
$("refresh").onclick=()=>refresh().catch(e=>notice(e.message));
$("settingsForm").onsubmit=async e=>{e.preventDefault();try{
  const policies={};for(const s of $("policies").querySelectorAll("select"))policies[s.dataset.name]=s.value;
  await api("settings",{policies,model:$("model").value,decision_precision:$("precision").value,retention_days:Number($("days").value),local_mbox:JSON.parse($("mbox").value)});settingsLoaded=false;await refresh();notice("Settings saved.");
}catch(err){notice(err.message);}};
$("clearHistory").onclick=async()=>{if(confirm("Delete companion and Open WebUI chats and completed action records?"))try{const r=await api("cleanup",{});await refresh();if(!r.webui_cleared)notice("Open WebUI cleanup failed. Check its history separately.");}catch(e){notice(e.message);}};
$("buildIndex").onclick=async()=>{if(confirm("Copy readable email bodies into the local index? This can take time and may use substantial disk space."))try{await api("index",{operation:"start"});await refresh();}catch(e){notice(e.message);}};
$("clearIndex").onclick=async()=>{if(confirm("Delete the local email index?"))try{await api("index",{operation:"clear"});await refresh();}catch(e){notice(e.message);}};
api("session").then(r=>{csrf=r.csrf;return refresh();}).catch(()=>{});
setInterval(()=>{if(csrf)refresh().catch(()=>{});},4000);

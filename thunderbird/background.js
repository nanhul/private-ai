"use strict";
function bridgeBase(port) {
  if(port === undefined) port=8765;
  if(!Number.isInteger(port) || port<1024 || port>65535 || [8766,8088,11435].includes(port))
    throw Error("Invalid assistant port");
  return "http://127.0.0.1:"+port;
}
const refs = new Map(), byIdentity = new Map(), cursors = new Map();
const randomId = () => Array.from(crypto.getRandomValues(new Uint8Array(16)),
  x => x.toString(16).padStart(2,"0")).join("");
const instance=randomId();
async function getBody(m) {
  const account=m.folder?.accountId ? await browser.accounts.get(m.folder.accountId) : null;
  const options=await browser.storage.local.get("allowRemoteBodies");
  if(account?.type!=="none" && !options.allowRemoteBodies)
    throw Error("Remote body access is disabled. See the bridge options in Thunderbird.");
  return bodyText(await browser.messages.getFull(m.id));
}
function identity(m) {
  return JSON.stringify([m.folder?.accountId, m.folder?.id, m.headerMessageId,
    String(m.date), m.subject, m.author, m.id]);
}
function reference(m) {
  const key=identity(m);
  if(byIdentity.has(key)) return byIdentity.get(key);
  const ref=randomId(); refs.set(ref,{id:m.id,key}); byIdentity.set(key,ref);
  if(refs.size>50000) {
    const oldest=refs.keys().next().value, old=refs.get(oldest);
    refs.delete(oldest); byIdentity.delete(old.key);
  }
  return ref;
}
async function resolve(ref) {
  const r=refs.get(ref);
  if(!r) throw Error("Stale message reference. Search again.");
  const m=await browser.messages.get(r.id);
  if(identity(m)!==r.key) throw Error("Message changed or moved. Search again.");
  return m;
}
function summary(m) {
  return {reference:reference(m),folder_id:m.folder?.id||null,subject:m.subject||"",
    author:m.author||"",date:m.date,tags:m.tags||[],junk:!!m.junk,
    header_message_id:m.headerMessageId||null};
}
function bodyText(part) {
  const plain=[], html=[];
  function walk(p) {
    if(!p || p.name || p.contentType==="message/rfc822")return;
    if(p.contentType==="text/plain" && p.body) plain.push(p.body);
    if(p.contentType==="text/html" && p.body) html.push(p.body);
    for(const child of p.parts||[])walk(child);
  }
  walk(part);
  if(plain.length)return plain.join("\n").slice(0,60000);
  return html.join("\n").replace(/<(script|style)[^>]*>[\s\S]*?<\/\1>/gi," ")
    .replace(/<[^>]*>/g," ").replace(/&nbsp;/gi," ").replace(/&amp;/gi,"&")
    .replace(/&lt;/gi,"<").replace(/&gt;/gi,">").slice(0,60000);
}
function searchDate(value, end=false) {
  if(!value)return undefined;
  if(!/^\d{4}-\d{2}-\d{2}$/.test(value))throw Error("Invalid search date");
  const [year,month,day]=value.split("-").map(Number);
  const date=new Date(year,month-1,day);
  if(date.getFullYear()!==year || date.getMonth()!==month-1 || date.getDate()!==day)
    throw Error("Invalid search date");
  // Thunderbird's toDate is exclusive. Use the next local midnight, including DST changes.
  if(end)date.setDate(date.getDate()+1);
  else date.setTime(date.getTime()-1); // Include messages at local midnight.
  return date;
}
function sortPage(page) {
  if(!page)return page;
  return {...page,messages:[...page.messages].sort((a,b)=>new Date(b.date)-new Date(a.date))};
}
async function search(args) {
  let state;
  const filters=JSON.stringify([args.query||"",args.folder_id||null,args.sender||null,
    args.from_date||null,args.to_date||null,!!args.metadata_only]);
  if(args.cursor) {
    state=cursors.get(args.cursor); cursors.delete(args.cursor);
    if(!state || state.filters!==filters)
      throw Error("Search cursor expired or does not match");
  } else {
    const queryInfo=args.folder_id?{folderId:args.folder_id}:{};
    if(args.sender)queryInfo.author=args.sender;
    const from=searchDate(args.from_date), to=searchDate(args.to_date,true);
    if(from)queryInfo.fromDate=from;
    if(to)queryInfo.toDate=to;
    const page=sortPage(await browser.messages.query(queryInfo));
    state={filters,page,index:0,skipped:0};
  }
  const messages=[], q=(args.query||"").toLocaleLowerCase();
  let scanned=0;
  // Metadata-only searches can scan more records without requesting message bodies.
  const scanLimit=q?20:200;
  while(state.page && messages.length<args.limit && scanned<scanLimit) {
    if(state.index>=state.page.messages.length) {
      state.page=state.page.id?sortPage(await browser.messages.continueList(state.page.id)):null;
      state.index=0; continue;
    }
    const m=state.page.messages[state.index++]; scanned++;
    // Exclude synthetic unified folders and external messages without a real folder.
    if(!m.folder?.id)continue;
    let text=(m.subject+" "+m.author).toLocaleLowerCase();
    if(q && !text.includes(q) && !args.metadata_only) {
      try { text+=" "+(await getBody(m)).toLocaleLowerCase(); }
      catch(e) { state.skipped++; continue; }
    }
    if(!q || text.includes(q))messages.push(summary(m));
  }
  if(state.page && state.index>=state.page.messages.length && !state.page.id)state.page=null;
  let cursor=null;
  if(state.page) {
    cursor=randomId(); cursors.set(cursor,state);
    if(cursors.size>100)cursors.delete(cursors.keys().next().value);
  }
  return {messages,cursor,scanned,unreadable_so_far:state.skipped};
}
async function perform(op,args) {
  if(op==="list_folders") {
    const accounts=await browser.accounts.list(true), out=[];
    function walk(folder,account) {
      if(!folder)return;
      if(folder.id)out.push({id:folder.id,name:folder.name,path:folder.path,
        account_id:account.id,account_name:account.name,type:folder.type||null});
      for(const sub of folder.subFolders||[])walk(sub,account);
    }
    for(const account of accounts)walk(account.rootFolder,account);
    return out;
  }
  if(op==="search_messages")return await search(args);
  if(op==="scan_page") {
    const page=await search({query:"",folder_id:null,limit:5,cursor:args.cursor});
    const messages=[]; let skipped=0;
    for(const item of page.messages) {
      try {
        const m=await resolve(item.reference);
        messages.push({...item,body:await getBody(m)});
      } catch(e) { messages.push({...item,body_unavailable:true}); skipped++; }
    }
    return {...page,messages,unreadable_so_far:skipped};
  }
  if(op==="list_tags")return await browser.messages.tags.list();
  if(op==="create_tag") {
    const name=args.name.trim();
    const tags=await browser.messages.tags.list();
    if(tags.some(t=>t.tag.toLocaleLowerCase()===name.toLocaleLowerCase()))
      throw Error("A tag with this name already exists");
    const key=await browser.messages.tags.create("private-ai-"+randomId(),name,args.color.toUpperCase());
    return {key,name,color:args.color};
  }
  if(op==="read_message") {
    const m=await resolve(args.reference);
    try {return {...summary(m),body:await getBody(m)};}
    catch(e) {return {...summary(m),body_unavailable:true};}
  }
  if(op==="change_tags") {
    const m=await resolve(args.reference), tags=await browser.messages.tags.list();
    const valid=new Set(tags.map(t=>t.key));
    if([...args.add,...args.remove].some(t=>!valid.has(t)))throw Error("Unknown tag key");
    const current=await browser.messages.get(m.id);
    if(identity(current)!==refs.get(args.reference).key)throw Error("Message changed");
    const next=new Set(current.tags||[]);
    for(const t of args.add)next.add(t);
    for(const t of args.remove)next.delete(t);
    await browser.messages.update(m.id,{tags:[...next]});
    const updated=await browser.messages.get(m.id);
    return {reference:args.reference,tags:updated.tags||[]};
  }
  throw Error("Unsupported operation");
}
async function poll() {
  try {
    const {bridgeToken,assistantPort}=await browser.storage.local.get(["bridgeToken","assistantPort"]);
    if(!bridgeToken)return;
    const base=bridgeBase(assistantPort);
    const keys=await bridgeKeys(bridgeToken);
    const {epoch}=await bridgeRequest(base,keys,"/bridge/challenge","-",{});
    if(typeof epoch!=="string" || !/^[0-9a-f]{32}$/.test(epoch))return;
    const {request}=await bridgeRequest(base,keys,"/bridge/poll",epoch,{instance});
    if(!request)return;
    let reply={id:request.id};
    try {reply.result=await perform(request.operation,request.args);}
    catch(e){reply.error=String(e).slice(0,500);}
    await bridgeRequest(base,keys,"/bridge/reply",epoch,reply);
  } catch(e) {
    // A disconnected server or failed reply must never cause a write to be replayed.
  } finally {setTimeout(poll,1000);}
}
poll();

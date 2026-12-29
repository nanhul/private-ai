const test=require("node:test");
const assert=require("node:assert/strict");
const vm=require("node:vm");
const fs=require("node:fs");
const path=require("node:path");
const {webcrypto}=require("node:crypto");
const bridgeCrypto=fs.readFileSync(path.join(__dirname,"../thunderbird/bridge-security.js"),"utf8");
const background=fs.readFileSync(path.join(__dirname,"../thunderbird/background.js"),"utf8");
const globals={crypto:webcrypto,TextEncoder,TextDecoder,URL,btoa,atob};

function fixture() {
  const m={id:1,folder:{id:"folder",accountId:"account"},headerMessageId:"x",
    date:"2026-01-01",subject:"Rechnung",author:"A",tags:["Work"]};
  const browser={storage:{local:{get:async()=>({allowRemoteBodies:false})}},
    accounts:{get:async()=>({type:"none"}),list:async()=>[]},
    messages:{get:async()=>({...m}),update:async(id,props)=>Object.assign(m,props),
      getFull:async()=>({contentType:"text/plain",body:"Ihre Rechnung."}),
      tags:{list:async()=>["Work","Invoice"].map(key=>({key,tag:key}))},
      query:async()=>({id:null,messages:[{...m}]})}};
  const ctx=vm.createContext({browser,...globals,setTimeout:()=>{},fetch:async()=>({ok:true,json:async()=>({request:null})})});
  vm.runInContext(bridgeCrypto,ctx);
  vm.runInContext(background,ctx);
  return {ctx,m,browser,run:code=>vm.runInContext(code,ctx)};
}

test("bridge only accepts valid loopback assistant ports",()=>{
  const {run}=fixture();
  assert.equal(run("bridgeBase()"),"http://127.0.0.1:8765");
  assert.equal(run("bridgeBase(8767)"),"http://127.0.0.1:8767");
  for(const port of [80,8766,8088,11435,65536,"8767"])
    assert.throws(()=>run("bridgeBase("+JSON.stringify(port)+")"),/Invalid assistant port/);
});

test("bridge never sends a token or plaintext to an untrusted listener",async()=>{
  const calls=[];
  const browser={storage:{local:{get:async()=>({bridgeToken:"synthetic",assistantPort:8767})}}};
  const fetch=async(url,options)=>{
    calls.push({url,options});
    return {ok:true,status:200,json:async()=>({iv:"",data:"",mac:"0".repeat(64)})};
  };
  const ctx=vm.createContext({browser,fetch,...globals,setTimeout:()=>{}});
  vm.runInContext(bridgeCrypto,ctx);
  vm.runInContext(background,ctx);
  for(let i=0;i<50 && calls.length===0;i++)await new Promise(resolve=>setTimeout(resolve,10));
  await new Promise(resolve=>setTimeout(resolve,30));
  assert.equal(calls.length,1);
  assert.equal(calls[0].url,"http://127.0.0.1:8767/bridge/challenge");
  assert.equal(calls[0].options.redirect,"error");
  assert.equal(calls[0].options.credentials,"omit");
  assert.ok(!JSON.stringify(calls[0].options).includes("synthetic"));
  assert.equal(calls[0].options.headers.Authorization,undefined);
});

test("bridge crypto interoperates with the Python test vector and binds context",async()=>{
  const {run,ctx}=fixture();
  ctx.vector={iv:"AAECAwQFBgcICQoL",data:"XS2R2WSzJzzWCtkEuCQfkEw87FrlAArivwLjZO3Per5sQ0tqCYI=",
    mac:"0060aff1d2d682643b533fa50619e280ca6a3c7bc58865de6ebcc57b7cf81835"};
  const keys=await run('bridgeKeys("synthetic-token")');
  ctx.keys=keys;
  const aad='bridgeAAD("request",8767,"/bridge/poll","1700000000","00112233445566778899aabbccddeeff","11223344556677889900aabbccddeeff")';
  const result=await run("bridgeUnseal(keys,"+aad+",vector)");
  assert.equal(result.instance,"Grüße");
  await assert.rejects(run("bridgeUnseal(keys,"+aad.replace('"request"','"response"')+",vector)"));
  const sealed=await run('bridgeSeal(keys,'+aad+',{instance:"synthetic"})');
  ctx.sealed=sealed;
  assert.equal((await run("bridgeUnseal(keys,"+aad+",sealed)")).instance,"synthetic");
});
test("tag changes preserve unrelated tags and reject stale identities",async()=>{
  const {run,m,ctx}=fixture();
  ctx.ref=run("reference("+JSON.stringify(m)+")");
  await run('perform("change_tags",{reference:ref,add:["Invoice"],remove:[]})');
  assert.deepEqual(Array.from(m.tags),["Work","Invoice"]);
  m.subject="Changed";
  await assert.rejects(run('perform("change_tags",{reference:ref,add:[],remove:["Work"]})'),/changed or moved/);
});
test("remote bodies require explicit opt in",async()=>{
  const {run,m,ctx,browser}=fixture();
  browser.accounts.get=async()=>({type:"imap"});
  ctx.ref=run("reference("+JSON.stringify(m)+")");
  let fetched=false;
  browser.messages.getFull=async()=>{fetched=true;return {contentType:"text/plain",body:"Test"};};
  const result=await run('perform("read_message",{reference:ref})');
  assert.equal(result.body_unavailable,true);
  assert.equal(fetched,false);
  browser.storage.local.get=async()=>({allowRemoteBodies:true});
  const allowed=await run('perform("read_message",{reference:ref})');
  assert.equal(allowed.body,"Test");
  assert.equal(fetched,true);
});

test("tag creation rejects duplicates and uses Thunderbird tag API",async()=>{
  const {run,browser}=fixture();
  let created;
  browser.messages.tags.create=async(key,name,color)=>{created={key,name,color};return key;};
  await assert.rejects(run('perform("create_tag",{name:"work",color:"#123456"})'),/already exists/);
  const result=await run('perform("create_tag",{name:"Family",color:"#abcdef"})');
  assert.equal(created.name,"Family");
  assert.equal(created.color,"#ABCDEF");
  assert.equal(result.key,created.key);
});

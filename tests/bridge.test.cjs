const test=require("node:test");
const assert=require("node:assert/strict");
const vm=require("node:vm");
const fs=require("node:fs");
const path=require("node:path");
const {webcrypto}=require("node:crypto");

function fixture() {
  const m={id:1,folder:{id:"folder",accountId:"account"},headerMessageId:"x",
    date:"2026-01-01",subject:"Rechnung",author:"A",tags:["Work"]};
  const browser={storage:{local:{get:async()=>({allowRemoteBodies:false})}},
    accounts:{get:async()=>({type:"none"}),list:async()=>[]},
    messages:{get:async()=>({...m}),update:async(id,props)=>Object.assign(m,props),
      getFull:async()=>({contentType:"text/plain",body:"Ihre Rechnung."}),
      tags:{list:async()=>["Work","Invoice"].map(key=>({key,tag:key}))},
      query:async()=>({id:null,messages:[{...m}]})}};
  const ctx=vm.createContext({browser,crypto:webcrypto,setTimeout:()=>{},fetch:async()=>({ok:true,json:async()=>({request:null})})});
  vm.runInContext(fs.readFileSync(path.join(__dirname,"../thunderbird/background.js"),"utf8"),ctx);
  return {ctx,m,browser,run:code=>vm.runInContext(code,ctx)};
}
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

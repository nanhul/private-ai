"use strict";
// The token stays in Thunderbird. Both directions use distinct authenticated
// metadata and fresh AES-GCM IVs. The server epoch invalidates requests on restart.
const bridgeEncoder=new TextEncoder(), bridgeDecoder=new TextDecoder();
function bridgeHex(bytes) {
  return Array.from(bytes,x=>x.toString(16).padStart(2,"0")).join("");
}
function bridgeB64(bytes) {
  let text="";
  for(let i=0;i<bytes.length;i+=8192)
    text+=String.fromCharCode(...bytes.subarray(i,i+8192));
  return btoa(text);
}
function bridgeUnb64(text) {
  return Uint8Array.from(atob(text),c=>c.charCodeAt(0));
}
function bridgeAAD(direction,port,path,stamp,nonce,epoch,status=0) {
  return bridgeEncoder.encode(["v1",direction,port,"POST",path,stamp,nonce,epoch,status].join("\n"));
}
async function bridgeKeys(token) {
  const root=await crypto.subtle.importKey("raw",bridgeEncoder.encode(token),
    {name:"HMAC",hash:"SHA-256"},false,["sign"]);
  const derive=async purpose=>crypto.subtle.sign("HMAC",root,
    bridgeEncoder.encode("private-ai-bridge-"+purpose+"-v1"));
  const encryption=await crypto.subtle.importKey("raw",await derive("encryption"),"AES-GCM",false,["encrypt","decrypt"]);
  const authentication=await crypto.subtle.importKey("raw",await derive("authentication"),
    {name:"HMAC",hash:"SHA-256"},false,["sign","verify"]);
  return {encryption,authentication};
}
function bridgeMacData(aad,iv,data) {
  const tail=bridgeEncoder.encode("\n"+iv+"\n"+data);
  const out=new Uint8Array(aad.length+tail.length);
  out.set(aad); out.set(tail,aad.length);
  return out;
}
async function bridgeSeal(keys,aad,payload) {
  const iv=crypto.getRandomValues(new Uint8Array(12));
  const ciphertext=await crypto.subtle.encrypt({name:"AES-GCM",iv,additionalData:aad},
    keys.encryption,bridgeEncoder.encode(JSON.stringify(payload)));
  const ivText=bridgeB64(iv), data=bridgeB64(new Uint8Array(ciphertext));
  const mac=bridgeHex(new Uint8Array(await crypto.subtle.sign("HMAC",keys.authentication,
    bridgeMacData(aad,ivText,data))));
  return {iv:ivText,data,mac};
}
async function bridgeUnseal(keys,aad,envelope) {
  if(!envelope || typeof envelope.iv!=="string" || typeof envelope.data!=="string" ||
    typeof envelope.mac!=="string" || !/^[0-9a-f]{64}$/.test(envelope.mac))throw Error("Invalid bridge response");
  const mac=Uint8Array.from(envelope.mac.match(/../g),x=>parseInt(x,16));
  if(!await crypto.subtle.verify("HMAC",keys.authentication,mac,bridgeMacData(aad,envelope.iv,envelope.data)))
    throw Error("Invalid bridge authentication");
  const plain=await crypto.subtle.decrypt({name:"AES-GCM",iv:bridgeUnb64(envelope.iv),additionalData:aad},
    keys.encryption,bridgeUnb64(envelope.data));
  return JSON.parse(bridgeDecoder.decode(plain));
}
async function bridgeRequest(base,keys,path,epoch,payload) {
  const port=Number(new URL(base).port), stamp=String(Math.floor(Date.now()/1000));
  const nonce=bridgeHex(crypto.getRandomValues(new Uint8Array(16)));
  const envelope=await bridgeSeal(keys,bridgeAAD("request",port,path,stamp,nonce,epoch),payload);
  const response=await fetch(base+path,{method:"POST",redirect:"error",credentials:"omit",
    headers:{"Content-Type":"application/json","X-Bridge-Time":stamp,"X-Bridge-Nonce":nonce,"X-Bridge-Epoch":epoch},
    body:JSON.stringify(envelope)});
  if(!response.ok)throw Error("Bridge request failed");
  return bridgeUnseal(keys,bridgeAAD("response",port,path,stamp,nonce,epoch,response.status),await response.json());
}

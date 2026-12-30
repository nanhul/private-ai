"use strict";
browser.storage.local.get(["allowRemoteBodies","assistantPort"]).then(s=>{
  document.getElementById("remote").checked=!!s.allowRemoteBodies;
  document.getElementById("port").value=s.assistantPort||8765;
});
document.getElementById("portForm").addEventListener("submit",async event=>{
  event.preventDefault();
  const port=Number(document.getElementById("port").value);
  if(!Number.isInteger(port)||port<1024||port>65535||[8766,8088,11435].includes(port)) {
    document.getElementById("status").textContent="Choose a valid assistant port distinct from other services.";
    return;
  }
  await browser.storage.local.set({assistantPort:port});
  document.getElementById("status").textContent="Assistant port saved.";
});
document.getElementById("saveRemote").onclick=async()=>{
  await browser.storage.local.set({allowRemoteBodies:document.getElementById("remote").checked});
  document.getElementById("status").textContent="Body access setting saved.";
};
document.getElementById("pair").addEventListener("submit", async event => {
  event.preventDefault();
  await browser.storage.local.set({bridgeToken: document.getElementById("token").value});
  document.getElementById("token").value = "";
  document.getElementById("status").textContent = "Token saved. Test the connection to verify pairing.";
});
document.getElementById("testConnection").onclick=async()=>{
  const status=document.getElementById("status"), button=document.getElementById("testConnection");
  const {bridgeToken,assistantPort}=await browser.storage.local.get(["bridgeToken","assistantPort"]);
  const port=assistantPort===undefined?8765:assistantPort;
  if(!bridgeToken || !Number.isInteger(port) || port<1024 || port>65535 || [8766,8088,11435].includes(port)) {
    status.textContent="Save a bridge token and a valid assistant port first."; return;
  }
  button.disabled=true; status.textContent="Testing the local connection…";
  let timer;
  try {
    const test=async()=>{
      const keys=await bridgeKeys(bridgeToken);
      const reply=await bridgeRequest("http://127.0.0.1:"+port,keys,"/bridge/challenge","-",{});
      if(typeof reply.epoch!=="string" || !/^[0-9a-f]{32}$/.test(reply.epoch))throw Error("Invalid response");
    };
    await Promise.race([test(),new Promise((_,reject)=>{timer=setTimeout(()=>reject(Error("Timeout")),7000);})]);
    status.textContent="Connected. The local assistant accepted the bridge credentials.";
  } catch(_) {
    status.textContent="Connection failed. Start Private AI, check the assistant port and bridge token, and update the extension if needed.";
  } finally { clearTimeout(timer); button.disabled=false; }
};

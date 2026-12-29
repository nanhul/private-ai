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
  document.getElementById("status").textContent = "Saved. The bridge will connect on its next poll.";
});

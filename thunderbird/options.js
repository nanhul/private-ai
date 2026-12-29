"use strict";
browser.storage.local.get("allowRemoteBodies").then(s=>{
  document.getElementById("remote").checked=!!s.allowRemoteBodies;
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

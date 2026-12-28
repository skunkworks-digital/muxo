"use strict";
const el = id => document.getElementById(id);
let pending;
function request() {
  const path = el("op").value;
  const audit = path === "/sandbox/events";
  const swap = path === "/sim-swap/v2/check";
  el("device").hidden = audit;
  el("window").hidden = !swap;
  const body = audit ? undefined : {phoneNumber: el("phone").value};
  if (swap) body.maxAge = el("hours").valueAsNumber;
  const method = audit ? "GET" : "POST";
  el("preview").textContent = method + " " + path + (body ? "\n" + JSON.stringify(body,null,2) : "");
  return {path, method, body, swap};
}
for (const id of ["op","phone","hours"]) el(id).oninput = request;
request();
function clearSession(){
  pending?.abort();
  el("key").value = el("result").textContent = "";
  el("status").textContent = "Session cleared";
}
el("clear").onclick = clearSession;
window.addEventListener("pagehide", clearSession);
el("run").onclick = async () => {
  const {path,method,body,swap} = request();
  if (swap && !el("hours").reportValidity()) return;
  const token = el("key").value.trim();
  el("result").textContent = "";
  if (!token) { el("status").textContent = "Enter a sandbox key first."; return; }
  pending = new AbortController();
  el("run").disabled = true;
  el("status").textContent = "Sending…";
  try {
    const response = await fetch(path, {method, redirect:"error", mode:"same-origin",
      signal:pending.signal,headers:{Authorization:"Bearer "+token,"Content-Type":"application/json"},
      body:JSON.stringify(body)});
    const data = await response.json();
    el("status").textContent = method+" "+path+" · HTTP "+response.status+" · "+response.headers.get("x-request-id");
    el("result").textContent = JSON.stringify(data,null,2);
  } catch (e) {
    if (!pending.signal.aborted) el("status").textContent = "Sandbox unavailable. Check the service.";
  } finally { el("run").disabled = false; }
};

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
async function initialiseManagement() {
  const config = await fetch("/identity/config");
  if (!config.ok) return;
  const {tenant, spa, api} = await config.json();
  const authority = "https://login.microsoftonline.com/"+tenant+"/oauth2/v2.0/";
  const scope = "api://"+api+"/applications.manage";
  const redirect_uri = location.origin+"/";
  const encode = bytes => btoa(String.fromCharCode(...bytes)).replaceAll("+","-").replaceAll("/","_").replaceAll("=","");
  const random = () => encode(crypto.getRandomValues(new Uint8Array(32)));
  let access = "";
  const notify = message => { el("notice").textContent = message; };
  el("manage").hidden = false;
  el("login").onclick = async () => {
    const verifier = random(), state = random();
    const challenge = await crypto.subtle.digest("SHA-256",new TextEncoder().encode(verifier));
    sessionStorage.setItem("muxo-flow",JSON.stringify({verifier,state,at:Date.now()}));
    location.assign(authority+"authorize?"+new URLSearchParams({
      client_id:spa,response_type:"code",scope,redirect_uri,state,
      code_challenge_method:"S256",code_challenge:encode(new Uint8Array(challenge))
    }));
  };
  el("logout").onclick = () => { access=""; clearSession(); location.replace("/"); };
  async function call(path="/applications",method="GET",body) {
    const res=await fetch(path,{method,mode:"same-origin",redirect:"error",
      headers:{Authorization:"Bearer "+access,"Content-Type":"application/json"},
      body:method==="POST"?JSON.stringify(body||{}):undefined});
    if(!res.ok) throw Error("Request rejected ("+res.status+"). Check permissions or sign in again.");
    return res.json();
  }
  function run(fn) {
    return async event => {
      const btn=event.currentTarget;
      btn.disabled=true;
      try { await fn(); } catch(e) { notify(e.message); }
      finally { btn.disabled=false; }
    };
  }
  async function usage() {
    const res=await fetch("/subscription",{mode:"same-origin",redirect:"error",headers:{Authorization:"Bearer "+access}});
    if(!res.ok) throw Error("Unable to read subscription ("+res.status+")");
    const data=await res.json();
    el("subscription").textContent=data.enabled ? data.period+" UTC · "+data.used+" / "+data.quota+" calls · Verification "+data.numberVerification+" · SIM swap "+data.simSwap+" · billing disabled" : data.period+" UTC · No active sandbox entitlement. Contact your administrator.";
  }
  el("refresh-usage").onclick=run(usage);
  el("number-validation").onsubmit=async event=>{
    event.preventDefault();
    const input=el("validate-phone");
    const button=el("validate-number");
    const result=el("validation-result");
    const phoneNumber=input.value.trim();
    button.disabled=true;
    result.textContent="Checking format…";
    try {
      const data=await call("/phone-number/validate","POST",{phoneNumber});
      result.textContent=data.valid
        ? "Valid format · "+data.e164+" · Region: "+(data.region||"Unavailable")+" · Original carrier: "+(data.originalCarrier||"Unavailable")+" · Line status: unchecked"
        : "The number does not match a valid numbering plan.";
    } catch(e) {
      result.textContent=e.message;
    } finally {
      button.disabled=false;
    }
  };
  async function list(){
    const records=await call();
    el("list").replaceChildren();
    for(const record of records){
      const row=document.createElement("p");
      row.textContent=record.name+" · "+record.id+" ";
      for(const action of ["Rotate","Revoke"]){
        const button=document.createElement("button");
        button.textContent=action+" key";
        button.onclick=run(async()=>{
          if(!confirm(action+" the key for "+record.name+"? Existing access will stop.")) return;
          const rotate=action==="Rotate";
          const data=await call("/applications/"+record.id+(rotate?"/rotate":"/key"),rotate?"POST":"DELETE");
          clearSession();
          el("key").value=data.key||"";
          notify(rotate?"New key loaded in the sandbox bearer field. Select and copy it now.":"Key revoked.");
        });
        row.append(button);
      }
      el("list").append(row);
    }
  }
  el("register").onclick=run(async()=>{
    await call("/applications","POST",{name:el("name").value.trim()});
    el("name").value="";
    notify("Registered. Rotate to generate a key.");
    await list();
  });
  const query=new URLSearchParams(location.search);
  if(!query.has("code")&&!query.has("error")) return;
  history.replaceState(null,"","/");
  const flow=JSON.parse(sessionStorage.getItem("muxo-flow")||"null");
  sessionStorage.removeItem("muxo-flow");
  if(!flow||flow.state!==query.get("state")||Date.now()-flow.at>600000||!query.has("code"))
    return notify("Sign-in cancelled or expired. Start again.");
  const response=await fetch(authority+"token",{method:"POST",redirect:"error",
    body:new URLSearchParams({client_id:spa,code:query.get("code"),code_verifier:flow.verifier,
      grant_type:"authorization_code",scope,redirect_uri})});
  if(!response.ok) return notify("Microsoft sign-in failed. Check the SPA registration.");
  access=(await response.json()).access_token;
  await list();
  await usage();
  el("apps").hidden=false;
  el("login").hidden=true;
}
initialiseManagement().catch(()=>{el("notice").textContent="Unable to open application management. Check your sign-in and developer role.";});

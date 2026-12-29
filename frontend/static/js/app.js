"use strict";
const $ = id => document.getElementById(id);
const role = document.body.dataset.role, mode = document.body.dataset.mode;
// The mobile menu uses the same role-filtered links as the desktop sidebar.
const menuButton = $("nav-toggle");
function setMenu(open) {
  menuButton.setAttribute("aria-expanded", String(open));
  $("navigation").classList.toggle("open", open);
}
menuButton.addEventListener("click", () => setMenu(menuButton.getAttribute("aria-expanded") !== "true"));
document.querySelector(".sidebar").addEventListener("keydown", event => {
  if (event.key === "Escape" && $("navigation").classList.contains("open")) {
    event.stopPropagation();
    setMenu(false);
    menuButton.focus();
  }
});
function closeOutsideMenu(event) {
  if (!event.target.closest(".sidebar")) setMenu(false);
}
document.addEventListener("click", closeOutsideMenu);
document.addEventListener("focusin", closeOutsideMenu);
matchMedia("(max-width: 768px)").addEventListener("change", () => setMenu(false));

const currency = value => value == null ? "Unavailable" : new Intl.NumberFormat("en-IN", {style:"currency",currency:"INR"}).format(Number(value));
const dateTime = value => {
  if (!value) return "Unavailable";
  let raw = String(value).replace(" ", "T");
  if (!/(Z|[+-]\d\d:\d\d)$/.test(raw)) raw += "Z";
  const parsed = new Date(raw);
  return Number.isNaN(parsed.getTime()) ? String(value) : parsed.toLocaleString();
};
function node(tag,text,className) {
  const element=document.createElement(tag);
  if(text!=null) element.textContent=String(text);
  if(className) element.className=className;
  return element;
}
function feedback(target,message,kind="success") {
  const box=typeof target==="string"?$(target):target;
  box.className="feedback"+(kind==="error"?" error":kind==="warning"?" warning":"");
  box.textContent=message;box.hidden=false;
}
function pageError(error){feedback("page-error",error.message||String(error),"error");}
function clearError(){$("page-error").hidden=true;}
async function api(path,options={}) {
  const controller=new AbortController(),timeout=setTimeout(()=>controller.abort(),30000);
  try {
    const response=await fetch("/api/v1"+path,{...options,signal:controller.signal,
      headers:{"Content-Type":"application/json","X-User-Role":role,...options.headers}});
    const data=await response.json().catch(()=>{throw new Error("The server returned an invalid response. A transfer may already have been recorded; retry the same details safely.");});
    if(!response.ok) {
      const detail=Array.isArray(data.detail)?data.detail.map(item=>(item.loc?.slice(1).join(".")||"Request")+": "+item.msg).join("\n"):data.detail||"Request failed.";
      const error=new Error(detail);error.status=response.status;throw error;
    }
    return data;
  }catch(error){
    if(error.name==="AbortError") throw new Error("Request timed out. For transfers, retry the same details to recover the result safely.");
    throw error;
  }finally{clearTimeout(timeout);}
}
function busy(button,state,label="Working…") {
  if(state){button.dataset.original=button.textContent;button.textContent=label;}
  else button.textContent=button.dataset.original||button.textContent;
  button.disabled=state;
}
function pill(text,kind="neutral"){return node("span",text,"pill "+kind);}
function outcome(row){
  if(row.status==="ROLLED_BACK")return pill("Declined","red");
  if(row.status==="COMMITTED"&&row.decision==="REVIEW")return pill("Completed · review","amber");
  if(row.status==="COMMITTED")return pill("Completed","green");
  return pill("Processing","neutral");
}
function table(target,columns,rows,empty="No records match this view."){
  const host=typeof target==="string"?$(target):target;host.replaceChildren();
  if(!rows.length){host.append(node("p",empty,"empty"));return;}
  const grid=node("table"),head=node("thead"),headings=node("tr"),body=node("tbody");
  // Preserve native table semantics when small screens use CSS grid for rows.
  grid.setAttribute("role","table");
  head.setAttribute("role","rowgroup");
  body.setAttribute("role","rowgroup");
  headings.setAttribute("role","row");
  for(const column of columns){const th=node("th",column.title);th.scope="col";th.setAttribute("role","columnheader");
    th.className=column.className||"";
    headings.append(th);}
  head.append(headings);
  rows.forEach(row=>{
    const tr=node("tr");tr.setAttribute("role","row");columns.forEach(column=>{
      const td=node("td"),value=column.render?column.render(row):row[column.key];
      if(value instanceof Node)td.append(value);else td.textContent=value==null?"Unavailable":String(value);
      td.setAttribute("role","cell");
      td.dataset.label=column.title;
      if(column.className)td.className=column.className;
      tr.append(td);
    });body.append(tr);
  });grid.append(head,body);host.append(grid);
}
function action(text,handler){const button=node("button",text,"button quiet");button.type="button";button.addEventListener("click",handler);return button;}
const transactionColumns=[
  {title:"Transaction",render:r=>"#"+r.txn_id},
  {title:"From → To",render:r=>r.source_account_id?"#"+r.source_account_id+" → #"+r.destination_account_id:"Legacy record"},
  {title:"Amount",render:r=>currency(r.amount),className:"amount"},
  {title:"Outcome",render:outcome},{title:"Time",render:r=>dateTime(r.initiated_at)},
  {title:"Details",render:r=>action("View",()=>showTransaction(r.txn_id))}
];
function keyValues(target,values){
  const grid=node("div",null,"kv-grid");
  Object.entries(values).forEach(([label,value])=>{
    const item=node("div",null,"kv");item.append(node("span",label),node("strong",value==null?"Unavailable":value));grid.append(item);
  });target.append(grid);
}
async function showTransaction(id){
  const dialog=$("detail-dialog"),host=$("dialog-body");
  $("dialog-title").textContent="Transaction #"+id;host.replaceChildren(node("p","Loading details…","muted"));dialog.showModal();
  try{
    const data=await api("/transactions/"+id),t=data.transaction;host.replaceChildren();
    keyValues(host,{"Status":t.status,"Decision":data.fraud_result?.decision||"Unavailable",
      "Requested amount":currency(t.requested_amount),"Source account":t.source_account_id?"#"+t.source_account_id:null,
      "Recipient account":t.destination_account_id?"#"+t.destination_account_id:null,"Created":dateTime(t.initiated_at)});
    host.append(node("h3","Posted ledger entries"));const legs=node("div",null,"table-wrap");host.append(legs);
    table(legs,[{title:"Account",render:r=>"#"+r.account_id},{title:"Direction",key:"direction"},{title:"Amount",render:r=>currency(r.amount),className:"amount"}],
      data.ledger_entries,"No money movement was posted for this attempt.");
  }catch(error){host.replaceChildren(node("p",error.message,"feedback error"));}
}
$("close-dialog").addEventListener("click",()=>$("detail-dialog").close());
$("role-select").addEventListener("change",async event=>{
  event.target.disabled=true;
  try{await api("/auth/role",{method:"POST",body:JSON.stringify({role:event.target.value})});location.reload();}
  catch(error){pageError(error);event.target.value=role;event.target.disabled=false;}
});
function options(select,rows,valueField,label,placeholder){
  select.replaceChildren();
  if(placeholder){const option=node("option",placeholder);option.value="";select.append(option);}
  rows.forEach(row=>{const option=node("option",label(row));option.value=row[valueField];select.append(option);});
}
function queryString(values){
  const params=new URLSearchParams();
  for(const [key,value]of Object.entries(values))if(value!==""&&value!=null)params.set(key,value);
  return params.toString();
}
async function dashboard(){
  let failures=0;
  async function load(){
    try{
      const [accounts,txns]=await Promise.all([api("/accounts"),api("/transactions?limit=20")]);clearError();
      const total=accounts.reduce((sum,a)=>sum+BigInt(a.balance.replace(".","")),0n);
      $("total-balance").textContent=currency((total/100n).toString()+"."+(total%100n).toString().padStart(2,"0"));
      $("account-count").textContent=accounts.length;$("active-count").textContent=accounts.filter(a=>a.status==="ACTIVE").length+" active accounts";
      $("attempt-count").textContent=txns.length;$("freshness").textContent="Updated "+new Date().toLocaleTimeString();
      table("recent-table",transactionColumns,txns.slice(0,8),"No transfer attempts yet. Create your first transfer.");
      table("accounts-table",[{title:"Account",render:r=>"#"+r.account_id},{title:"Customer",key:"customer_name"},
        {title:"Type",key:"account_type"},{title:"Balance",render:r=>currency(r.balance),className:"amount"},
        {title:"Status",render:r=>pill(r.status,r.status==="ACTIVE"?"green":"red")}],accounts,
        "No accounts have been created. Initialize an empty demo database with the documented CLI.");
      failures=0;
    }catch(error){pageError(error);$("freshness").textContent="Data unavailable or stale — retrying";failures++;}
    setTimeout(()=>{if(!document.hidden)load();else setTimeout(load,15000);},Math.min(60000,15000*(failures+1)));
  }await load();
}
async function transfer(){
  let accounts=[],deviceLoad=0,inFlight=false,devicePending=false,accountsReady=false,pending=null;
  const form=$("transfer-form"),button=$("transfer-submit");
  function syncControls(){
    form.setAttribute("aria-busy",String(inFlight||devicePending));
    form.querySelectorAll("input,select").forEach(control=>{
      control.disabled=inFlight || !accountsReady || (control.id==="isolation"&&mode==="sqlite") || (control.id==="device"&&devicePending);
    });
    button.disabled=inFlight||devicePending||!accountsReady||accounts.filter(a=>a.status==="ACTIVE").length<2;
  }
  async function sourceChanged(){
    const selected=accounts.find(a=>String(a.account_id)===$("source-account").value);
    $("source-balance").textContent=selected?"Available: "+currency(selected.balance):"Select an active source account.";
    const seq=++deviceLoad;devicePending=true;
    options($("device"),[],"device_id",r=>r,"Unknown device");syncControls();
    try{
      const devices=selected?await api("/accounts/"+selected.account_id+"/devices"):[];
      if(seq!==deviceLoad)return;
      options($("device"),devices,"device_id",r=>"Device #"+r.device_id,"Unknown device");
      if(devices.length)$("device").value=devices[0].device_id;
    }finally{if(seq===deviceLoad){devicePending=false;syncControls();}}
  }
  async function loadAccounts(){
    const previous=$("source-account").value,destination=$("destination-account").value;
    accounts=await api("/accounts");const active=accounts.filter(a=>a.status==="ACTIVE");
    for(const id of ["source-account","destination-account"]){
      options($(id),active,"account_id",r=>"#"+r.account_id+" · "+r.customer_name+" · "+currency(r.balance));$(id).disabled=!active.length;
    }
    if(active.some(a=>String(a.account_id)===previous))$("source-account").value=previous;
    if(active.some(a=>String(a.account_id)===destination))$("destination-account").value=destination;
    else if(active.length>1)$("destination-account").value=active[1].account_id;
    accountsReady=true;await sourceChanged();
    $("transfer-availability").hidden=active.length>=2;
    if(active.length<2)feedback("transfer-availability","At least two active accounts are required.","warning");
    syncControls();
  }
  $("source-account").addEventListener("change",()=>sourceChanged().catch(pageError));
  $("transfer-form").addEventListener("submit",async event=>{
    event.preventDefault();if(button.disabled||inFlight)return;
    const raw=$("amount").value.trim();
    if(!/^\d+(\.\d{1,2})?$/.test(raw)||Number(raw)<=0||Number(raw)>999999999999.99){
      feedback("transfer-result","Enter a positive amount with at most two decimal places.","error");return;
    }
    const [whole,cents=""]=raw.split(".");
    const body={source_account_id:Number($("source-account").value),destination_account_id:Number($("destination-account").value),
      amount:BigInt(whole).toString()+"."+cents.padEnd(2,"0"),device_id:$("device").value?Number($("device").value):null,
      merchant_id:$("merchant").value?Number($("merchant").value):null,isolation_level:$("isolation").value};
    if(body.source_account_id===body.destination_account_id){feedback("transfer-result","Choose a different recipient account.","error");return;}
    const signature=role+":"+JSON.stringify(body);
    try{pending=JSON.parse(sessionStorage.getItem("ledgerguard-pending")||"null")||pending;}catch{/* In-memory retry key still works when storage is blocked. */}
    if(!pending||pending.signature!==signature)pending={signature,key:crypto.randomUUID()};
    try{sessionStorage.setItem("ledgerguard-pending",JSON.stringify(pending));}catch{/* Keep pending in memory. */}
    clearError();inFlight=true;busy(button,true,"Processing transfer…");syncControls();
    try{
      const result=await api("/transactions",{method:"POST",headers:{"Idempotency-Key":pending.key},body:JSON.stringify(body)});
      if(!["COMMITTED","ROLLED_BACK"].includes(result.status))throw new Error("Transfer outcome is not confirmed. Retry the same request to retrieve its result.");
      const kind=result.status==="ROLLED_BACK"?"error":result.decision==="REVIEW"?"warning":"success";
      feedback("transfer-result",result.message+"\nTransaction #"+result.txn_id+" · "+currency(result.amount)+
        "\nSource balance: "+currency(result.source_balance)+" · Recipient balance: "+currency(result.destination_balance),kind);
      pending=null;try{sessionStorage.removeItem("ledgerguard-pending");}catch{/* No persistent state available. */}
      try{await loadAccounts();}catch(error){
        accountsReady=false;
        pageError(new Error("The transfer result below is recorded, but account refresh failed. Reload before making another transfer. "+error.message));
      }
    }catch(error){feedback("transfer-result",error.message,"error");}
    finally{inFlight=false;busy(button,false);syncControls();}
  });
  const merchants=await api("/merchants");options($("merchant"),merchants,"merchant_id",r=>r.name+" · "+r.country,"No merchant");
  await loadAccounts();syncControls();
}
async function history(){
  let offset=0;const accounts=await api("/accounts");
  options($("history-account"),accounts,"account_id",r=>"#"+r.account_id+" · "+r.customer_name,"All accounts");
  const initial=new URLSearchParams(location.search).get("account_id");if(initial)$("history-account").value=initial;
  async function load(){
    clearError();const params=queryString({account_id:$("history-account").value,status:$("history-status").value,
      date_from:$("history-from").value,date_to:$("history-to").value,limit:20,offset});
    const rows=await api("/transactions?"+params);table("history-table",transactionColumns,rows);
    $("history-page").textContent="Page "+(offset/20+1);$("history-prev").disabled=offset===0;$("history-next").disabled=rows.length<20;
  }
  $("history-filter").addEventListener("submit",event=>{event.preventDefault();offset=0;load().catch(pageError);});
  $("history-prev").onclick=()=>{offset=Math.max(0,offset-20);load().catch(pageError);};
  $("history-next").onclick=()=>{offset+=20;load().catch(pageError);};await load();
}
async function alerts(){
  let offset=0,selected=null,saving=false;const analysts=await api("/fraud/analysts");options($("analyst"),analysts,"analyst_id",r=>r.name);
  function showAlert(row){
    selected=row;$("review-section").hidden=false;$("review-heading").textContent="Alert #"+row.alert_id;$("alert-context").replaceChildren();
    keyValues($("alert-context"),{"Transaction":"#"+row.txn_id,"Risk":row.risk_score+" / 100","Amount":currency(row.amount),
      "Decision":row.decision,"Account":row.source_account_id?"#"+row.source_account_id:null,"Evidence":row.evidence_state});
    $("alert-evidence").replaceChildren(node("pre",row.evidence?JSON.stringify(row.evidence,null,2):
      "Evidence delivery is pending or unavailable. The transaction context above comes from SQL.","evidence"));
    $("review-history").replaceChildren();
    row.reviews.forEach(review=>$("review-history").append(node("p",review.analyst_name+" · "+review.decision+
      " · "+dateTime(review.reviewed_at)+"\n"+review.notes,"review-note")));
    $("review-form").hidden=row.status!=="OPEN";$("review-notes").value="";$("review-result").hidden=true;
    $("review-section").scrollIntoView({behavior:matchMedia("(prefers-reduced-motion: reduce)").matches?"instant":"smooth",block:"start"});
  }
  async function load(){
    const rows=await api("/fraud/alerts?"+queryString({status_filter:$("alert-status").value,severity:$("alert-severity").value,limit:20,offset}));
    table("alerts-table",[{title:"Alert",render:r=>"#"+r.alert_id},{title:"Transaction",render:r=>"#"+r.txn_id},
      {title:"Amount",render:r=>currency(r.amount),className:"amount"},{title:"Risk",className:"numeric",render:r=>r.risk_score+" / 100"},
      {title:"Severity",render:r=>pill(r.severity,r.severity==="HIGH"?"red":"amber")},{title:"Queue state",key:"status"},
      {title:"Investigation",render:r=>action("Inspect",()=>showAlert(r))}],rows,"No alerts match this queue.");
    $("alerts-prev").disabled=offset===0;$("alerts-next").disabled=rows.length<20;$("alerts-page").textContent="Page "+(offset/20+1);
  }
  $("alert-filter").onsubmit=event=>{event.preventDefault();offset=0;load().catch(pageError);};
  $("alerts-prev").onclick=()=>{offset=Math.max(0,offset-20);load().catch(pageError);};
  $("alerts-next").onclick=()=>{offset+=20;load().catch(pageError);};
  $("review-form").onsubmit=async event=>{
    event.preventDefault();if(!selected||saving)return;const button=$("review-submit");saving=true;busy(button,true,"Saving review…");
    $("review-form").setAttribute("aria-busy","true");
    $("review-form").querySelectorAll("select,textarea").forEach(control=>control.disabled=true);
    try{
      await api("/fraud/alerts/"+selected.alert_id+"/review",{method:"POST",body:JSON.stringify({
        analyst_id:Number($("analyst").value),decision:$("review-decision").value,notes:$("review-notes").value})});
      $("review-section").hidden=true;selected=null;$("toast").textContent="Review saved.";$("toast").hidden=false;
      setTimeout(()=>$("toast").hidden=true,5000);
      try{await load();}catch(error){pageError(new Error("Review saved, but the queue could not refresh. "+error.message));}
    }catch(error){feedback("review-result",error.message,"error");}finally{
      saving=false;busy(button,false);$("review-form").setAttribute("aria-busy","false");
      $("review-form").querySelectorAll("select,textarea").forEach(control=>control.disabled=false);
    }
  };await load();
}
async function audit(){
  let offset=0;
  async function load(){
    const name=$("audit-table-name").value.trim()||"ALL",rows=await api("/audit/"+encodeURIComponent(name)+"?limit=20&offset="+offset);
    table("audit-table",[{title:"Audit ID",render:r=>"#"+r.audit_id},{title:"Table",key:"table_name"},{title:"Operation",key:"operation"},
      {title:"Row hash",render:r=>{const code=node("code",r.row_hash.slice(0,18)+"…");code.title=r.row_hash;return code;}},
      {title:"Time",render:r=>dateTime(r.created_at)}],rows);
    $("audit-prev").disabled=offset===0;$("audit-next").disabled=rows.length<20;$("audit-page").textContent="Page "+(offset/20+1);
  }
  $("audit-filter").onsubmit=event=>{event.preventDefault();offset=0;load().catch(pageError);};
  $("audit-prev").onclick=()=>{offset=Math.max(0,offset-20);load().catch(pageError);};
  $("audit-next").onclick=()=>{offset+=20;load().catch(pageError);};
  $("verify-chain").onclick=async()=>{
    const button=$("verify-chain");busy(button,true,"Verifying…");
    try{const result=await api("/audit/verify/chain");feedback("audit-result",result.message,result.is_valid?"success":"error");}
    catch(error){feedback("audit-result","Verification unavailable: "+error.message,"warning");}finally{busy(button,false);}
  };
  if(mode==="sqlite"){
    table("audit-table",[],[],"Database audit verification requires PostgreSQL.");
    $("audit-filter").querySelectorAll("input,button").forEach(el=>el.disabled=true);$("audit-prev").disabled=true;$("audit-next").disabled=true;
  }else await load();
}
async function operations(){
  async function health(){
    const data=await api("/admin/status");$("service-health").replaceChildren();
    keyValues($("service-health"),{Database:data.services.database,Redis:data.services.redis,MongoDB:data.services.mongodb,
      Mode:data.database_mode,"Evidence delivery":data.auxiliary_mode,
      "Fraud model":data.model_status==="LOADED"?data.model_version:"FAILSAFE fallback",
      "Model status":data.model_status});
  }
  async function outbox(){
    const data=await api("/admin/outbox/status");
    $("outbox-summary").textContent=data.pending+" pending · "+data.sent+" delivered · "+data.failed+" failed · "+data.delivery_mode+" mode";
    $("process-outbox").disabled=data.delivery_mode!=="durable";
    table("outbox-table",[{title:"Event",key:"outbox_id"},{title:"Transaction",key:"txn_id"},{title:"State",key:"status"},
      {title:"Attempts",key:"attempts"},{title:"Next attempt",render:r=>dateTime(r.next_attempt_at)},
      {title:"Last error",render:r=>r.last_error||"—"}],data.recent,"No outbox events.");
  }
  $("refresh-health").onclick=()=>health().catch(pageError);
  $("process-outbox").onclick=async()=>{
    const button=$("process-outbox");busy(button,true);
    try{const data=await api("/admin/outbox/process",{method:"POST"});feedback("outbox-result",data.processed+" events delivered. Check the queue for retrying or failed events.");await outbox();}
    catch(error){feedback("outbox-result",error.message,"error");}finally{busy(button,false);}
  };
  $("reconcile").onclick=async()=>{
    const button=$("reconcile");busy(button,true);
    try{const rows=await api("/accounts/reconcile/all");
      table("reconciliation-table",[{title:"Account",key:"account_id"},{title:"Current balance",className:"amount",render:r=>currency(r.cached_balance)},
        {title:"Expected balance",className:"amount",render:r=>currency(r.expected_balance)},{title:"Difference",className:"amount",render:r=>currency(r.discrepancy)},
        {title:"Result",render:r=>pill(r.verdict,r.verdict==="MATCH"?"green":r.verdict==="MISMATCH"?"red":"amber")}],rows);
    }catch(error){pageError(error);}finally{busy(button,false);}
  };
  $("refresh-views").onclick=async()=>{
    const button=$("refresh-views");busy(button,true);
    try{const data=await api("/admin/materialized-views/refresh",{method:"POST"});
      const ok=Object.values(data.views).every(value=>value==="REFRESHED");
      feedback("views-result",Object.entries(data.views).map(([name,value])=>name+": "+value).join("\n"),ok?"success":"warning");
    }catch(error){feedback("views-result",error.message,"error");}finally{busy(button,false);}
  };
  async function benchmarks(){
  const report=await api("/admin/benchmarks");$("benchmark-bars").replaceChildren();
  report.isolation_levels.forEach(item=>{
    const row=node("div",null,"bar-row"),track=node("div",null,"bar-track"),bar=node("div",null,"bar");
    bar.style.width=(item.estimated_tps/1240*100)+"%";track.append(bar);
    row.append(node("span",item.level),track,node("span","~"+item.estimated_tps.toLocaleString("en-IN")+" TPS"));$("benchmark-bars").append(row);
  });$("benchmark-bars").append(node("p",report.provenance,"muted"));
  }
  const results=await Promise.allSettled([health(),outbox(),benchmarks()]);
  for(const result of results)if(result.status==="rejected")pageError(result.reason);
}
const pages={index:dashboard,transfer,history,alerts,audit,benchmarks:operations};
if(document.querySelector(".panel")&&!document.querySelector(".panel").textContent.includes("Access restricted")){
  const init=pages[document.body.dataset.page];if(init)init().catch(pageError);
}

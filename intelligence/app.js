"use strict";
const $ = id => document.getElementById(id);
const fmt = v => typeof v === "number" && Number.isFinite(v) ? v.toLocaleString("pt-BR") : "—";
const pct = v => typeof v === "number" ? (v*100).toLocaleString("pt-BR",{maximumFractionDigits:2})+"%" : "—";
const hour = v => typeof v === "number" ? new Intl.DateTimeFormat("pt-BR",{timeZone:"America/Sao_Paulo",hour:"2-digit",minute:"2-digit",second:"2-digit"}).format(new Date(v*1000)) : "—";
const stages = {ticks_recebidos:"Ticks recebidos",ticks_aceitos:"Ticks aceitos",bins_emitidos:"Bins emitidos",features_construidas:"Features construídas",predict_calls:"Inferências chamadas",journal_acks:"ACKs persistidos"};
const statuses = {waiting:"Aguardando dados",observed:"Observação recente",stale:"Dados históricos / desatualizados",invalid:"Integridade não confirmada",blocked:"Origem bloqueada"};
let snapshot = null, busy = false;
function el(tag, value, cls) {const n=document.createElement(tag);if(value!==undefined)n.textContent=value;if(cls)n.className=cls;return n;}
function draw() {
 const canvas=$("chart"), r=canvas.getBoundingClientRect(), d=Math.min(devicePixelRatio||1,2);
 canvas.width=Math.max(1,r.width*d);canvas.height=Math.max(1,r.height*d);
 const ctx=canvas.getContext("2d");ctx.scale(d,d);
 const data=(snapshot?.decisions||[]).filter(e=>e.kind==="prediction"&&e.model==="paired_original"&&typeof e.probability==="number").slice(-80);
 $("chart-empty").hidden=data.length>0;
 const w=r.width,h=r.height,left=38,right=w-12,top=14,bottom=h-20;
 if(right<=left||bottom<=top)return;
 const y=p=>bottom-p*(bottom-top);
 ctx.font="10px system-ui";ctx.textAlign="right";
 for(const p of [0,.25,.5,.75,1]){ctx.fillStyle="#96a9bf";ctx.fillText(Math.round(p*100)+"%",left-6,y(p)+3);ctx.strokeStyle="#24354b";ctx.beginPath();ctx.moveTo(left,y(p));ctx.lineTo(right,y(p));ctx.stroke();}
 ctx.strokeStyle="#f4bd73";ctx.setLineDash([5,5]);ctx.beginPath();ctx.moveTo(left,y(.53));ctx.lineTo(right,y(.53));ctx.stroke();ctx.setLineDash([]);
 const x=i=>data.length===1?(left+right)/2:left+i*(right-left)/(data.length-1);
 ctx.strokeStyle="#55d9e6";ctx.lineWidth=2;ctx.beginPath();data.forEach((e,i)=>i?ctx.lineTo(x(i),y(e.probability)):ctx.moveTo(x(i),y(e.probability)));ctx.stroke();
 for(let i=0;i<data.length;i++){ctx.fillStyle="#55d9e6";ctx.beginPath();ctx.arc(x(i),y(data[i].probability),2.7,0,2*Math.PI);ctx.fill();}
}
function renderHistory() {
 const kind=$("filter").value;
 const rows=(snapshot?.decisions||[]).filter(e=>kind==="all"||(kind==="candidate"?e.candidate:e.kind===kind)).slice().reverse();
 const body=$("events");body.replaceChildren();
 if(!rows.length){const tr=el("tr"), td=el("td","Nenhum registro disponível");td.colSpan=6;tr.append(td);body.append(tr);return;}
 for(const e of rows){const tr=el("tr");for(const v of [hour(e.timestamp),e.contract||"—",e.kind==="prediction"?(e.candidate?"Candidata":"Previsão"):"Abstenção",e.side===1?"Compra":e.side===-1?"Venda":"—",pct(e.probability),[e.ack?(e.eligible?"ACK no prazo":"ACK registrado"):"Sem ACK",e.reason].filter(Boolean).join(" · ")])tr.append(el("td",v));body.append(tr);}
}
function render(s) {
 snapshot=s;
 $("dot").className="dot "+s.status;$("status").textContent=statuses[s.status]||"Indisponível";$("detail").textContent=s.detail+(s.partial_tail?" Última linha incompleta ignorada.":"");
 $("session").textContent=s.session?"Sessão "+s.session+" · "+(s.contracts||[]).filter(Boolean).join(" / "):"Sessão não disponível";
 $("heartbeat").textContent=hour(s.heartbeat?.timestamp);$("age").textContent=typeof s.heartbeat?.age==="number"?fmt(Math.round(s.heartbeat.age))+" s atrás":"";
 for(const k of ["predictions","abstentions","eligible","candidates"])$(k).textContent=fmt(s.totals?.[k]);
 $("poll").textContent="Poll "+fmt(s.heartbeat?.poll);$("version").textContent=s.version? "· "+s.version:"";
 $("reasons").replaceChildren();for(const r of s.reasons||[]){const row=el("div",undefined,"reason");row.append(el("span",r.reason),el("strong",fmt(r.count)));$("reasons").append(row);}if(!s.reasons?.length)$("reasons").append(el("p","Sem motivos registrados.","empty"));
 $("feedcards").replaceChildren();for(const f of s.feed||[]){const card=el("div",undefined,"feed-card");card.append(el("h3",f.symbol||"Contrato"));for(const [k,l] of Object.entries({received:"Recebidos",accepted:"Aceitos",buffered:"Em buffer",rejected:"Rejeitados"})){const row=el("div",undefined,"feed-line");row.append(el("span",l),el("b",fmt(f[k])));card.append(row);}$("feedcards").append(card);}if(!s.feed?.length)$("feedcards").append(el("p","Aguardando journal.","empty"));
 $("funnel").replaceChildren();for(const [key,l] of Object.entries(stages)){const a=el("div",undefined,"stage");a.append(el("small",l),el("strong",fmt(s.funnel?.find(f=>f.stage===key)?.count)));$("funnel").append(a);}
 renderHistory();draw();
}
async function refresh(){if(busy)return;busy=true;$("refresh").disabled=true;try{const r=await fetch("/api/snapshot",{cache:"no-store",signal:AbortSignal.timeout(30000)});if(!r.ok)throw Error("HTTP");render(await r.json());}catch{render({status:"invalid",detail:"Leitor local indisponível. Nenhum dado anterior exibido."});}finally{busy=false;$("refresh").disabled=false;}}
$("refresh").addEventListener("click",refresh);$("filter").addEventListener("change",renderHistory);window.addEventListener("resize",draw);refresh();setInterval(refresh,15000);

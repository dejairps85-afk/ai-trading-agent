"use strict";
const $ = id => document.getElementById(id);
const fmt = v => typeof v === "number" && Number.isFinite(v) ? v.toLocaleString("pt-BR") : "—";
const pct = v => typeof v === "number" ? (v*100).toLocaleString("pt-BR",{maximumFractionDigits:2})+"%" : "—";
const hour = v => typeof v === "number" ? new Intl.DateTimeFormat("pt-BR",{timeZone:$("timezone")?.value||"America/Porto_Velho",hour:"2-digit",minute:"2-digit",second:"2-digit"}).format(new Date(v*1000)) : "—";
const stages = {ticks_recebidos:"Ticks recebidos",ticks_aceitos:"Ticks aceitos",bins_emitidos:"Bins emitidos",features_construidas:"Features construídas",predict_calls:"Inferências chamadas",journal_acks:"ACKs persistidos"};
const statuses = {catching_up:"Validando registros",waiting:"Aguardando dados",observed:"Observação recente",stale:"Dados históricos / desatualizados",invalid:"Integridade não confirmada",blocked:"Origem bloqueada"};
let snapshot = null, busy = false, auto = true;
let plottedPredictions=[], plottedMarket=[], marketIsRenko=false;
function el(tag, value, cls) {const n=document.createElement(tag);if(value!==undefined)n.textContent=value;if(cls)n.className=cls;return n;}
function draw() {
 const canvas=$("chart"), r=canvas.getBoundingClientRect(), d=Math.min(devicePixelRatio||1,2);
 canvas.width=Math.max(1,r.width*d);canvas.height=Math.max(1,r.height*d);
 const ctx=canvas.getContext("2d");ctx.scale(d,d);
 const data=(snapshot?.decisions||[]).filter(e=>e.kind==="prediction"&&e.model==="paired_original"&&typeof e.probability==="number").slice(-Number($("prediction-window").value));
 plottedPredictions=data;
 $("chart-empty").hidden=data.length>0;
 const w=r.width,h=r.height,left=38,right=w-12,top=14,bottom=h-20;
 if(right<=left||bottom<=top)return;
 const y=p=>bottom-p*(bottom-top);
 ctx.font="10px system-ui";ctx.textAlign="right";
 for(const p of [0,.25,.5,.75,1]){ctx.fillStyle="#96a9bf";ctx.fillText(Math.round(p*100)+"%",left-6,y(p)+3);ctx.strokeStyle="#24354b";ctx.beginPath();ctx.moveTo(left,y(p));ctx.lineTo(right,y(p));ctx.stroke();}
 ctx.strokeStyle="#f4bd73";ctx.setLineDash([5,5]);ctx.beginPath();ctx.moveTo(left,y(.53));ctx.lineTo(right,y(.53));ctx.stroke();ctx.setLineDash([]);
 const x=i=>data.length===1?(left+right)/2:left+i*(right-left)/(data.length-1);
 ctx.strokeStyle="#55d9e6";ctx.lineWidth=2;ctx.beginPath();data.forEach((e,i)=>i?ctx.lineTo(x(i),y(e.probability)):ctx.moveTo(x(i),y(e.probability)));ctx.stroke();
 for(let i=0;i<data.length;i++){ctx.fillStyle=data[i].candidate?"#8ff0c5":data[i].eligible?"#55d9e6":"#f4bd73";ctx.beginPath();ctx.arc(x(i),y(data[i].probability),data[i].candidate?4:2.7,0,2*Math.PI);ctx.fill();}
}
function renderHistory() {
 const kind=$("filter").value;
 const rows=(snapshot?.decisions||[]).filter(e=>kind==="all"||(kind==="candidate"?e.candidate:e.kind===kind)).slice().reverse();
 const body=$("events");body.replaceChildren();
 const cards=$("event-cards");cards.replaceChildren();
 for(const e of rows.slice(0,40)){
   const c=el("article",undefined,"event-card "+(e.candidate?"candidate":e.kind==="abstention"?"abstained":""));
   const a=el("div",undefined,"event-top");a.append(el("strong",e.candidate?"Candidata":e.kind==="prediction"?"Previsão":"Abstenção"),el("small",hour(e.timestamp)));
   c.append(a,el("div",(e.contract||"—")+" · "+(e.side===1?"Compra":e.side===-1?"Venda":"Sem lado")+" · "+pct(e.probability)),el("small",[(e.ack?(e.eligible?"ACK no prazo":"ACK registrado"):"Sem ACK"),e.reason].filter(Boolean).join(" · ")));cards.append(c);
 }
 if(!rows.length)cards.append(el("p","Sem decisões registradas.","empty"));
 if(!rows.length){const tr=el("tr"), td=el("td","Nenhum registro disponível");td.colSpan=6;tr.append(td);body.append(tr);return;}
 for(const e of rows){const tr=el("tr");for(const v of [hour(e.timestamp),e.contract||"—",e.kind==="prediction"?(e.candidate?"Candidata":"Previsão"):"Abstenção",e.side===1?"Compra":e.side===-1?"Venda":"—",pct(e.probability),[e.ack?(e.eligible?"ACK no prazo":"ACK registrado"):"Sem ACK",e.reason].filter(Boolean).join(" · ")])tr.append(el("td",v));body.append(tr);}
}
function render(s) {
 snapshot=s;
 const o=s.observation||{},scan=s.scan;
 $("obs-stage").textContent=o.stage||"Aguardando confirmação";
 $("obs-time").textContent=o.timestamp?"Evento às "+hour(o.timestamp):"Sem evento registrado";
 $("scan-progress").textContent=scan?fmt(Math.round(scan.bytes_read/1024/1024*10)/10)+" MB":"—";
 $("scan-note").textContent=scan?(scan.catching_up?"Validando "+fmt(Math.round(scan.bytes_available/1024/1024*10)/10)+" MB disponíveis":"Cadeia verificada até o limite lido. Prefixo histórico não revalidado a cada leitura."):"Aguardando journal.";
 $("witness-wdo").textContent=fmt(o.witness?.WDOF27?.files);
 $("witness-dol").textContent=fmt(o.witness?.DOLF27?.files);
 $("heartbeat-label").textContent="Último heartbeat · "+($("timezone").value==="America/Porto_Velho"?"Rondônia":"Brasília");
 $("dot").className="dot "+s.status;$("status").textContent=statuses[s.status]||"Indisponível";$("detail").textContent=s.detail+(s.partial_tail?" Última linha incompleta ignorada.":"");
 $("session").textContent=s.session?"Sessão "+s.session+" · "+(s.contracts||[]).filter(Boolean).join(" / "):"Sessão não disponível";
 $("heartbeat").textContent=hour(s.heartbeat?.timestamp);$("age").textContent=typeof s.heartbeat?.age==="number"?fmt(Math.round(s.heartbeat.age))+" s atrás":"";
 for(const k of ["predictions","abstentions","eligible","candidates"])$(k).textContent=fmt(s.totals?.[k]);
 $("poll").textContent="Poll "+fmt(s.heartbeat?.poll);$("version").textContent=s.version? "· "+s.version:"";
 $("reasons").replaceChildren();for(const r of s.reasons||[]){const row=el("div",undefined,"reason");row.append(el("span",r.reason),el("strong",fmt(r.count)));$("reasons").append(row);}if(!s.reasons?.length)$("reasons").append(el("p","Sem motivos registrados.","empty"));
 $("feedcards").replaceChildren();for(const f of s.feed||[]){const card=el("div",undefined,"feed-card");card.append(el("h3",f.symbol||"Contrato"));for(const [k,l] of Object.entries({received:"Recebidos",accepted:"Aceitos",buffered:"Em buffer",rejected:"Rejeitados"})){const row=el("div",undefined,"feed-line");row.append(el("span",l),el("b",fmt(f[k])));card.append(row);}$("feedcards").append(card);}if(!s.feed?.length)$("feedcards").append(el("p","Aguardando journal.","empty"));
 $("funnel").replaceChildren();for(const [key,l] of Object.entries(stages)){const a=el("div",undefined,"stage");a.append(el("small",l),el("strong",fmt(s.funnel?.find(f=>f.stage===key)?.count)));$("funnel").append(a);}
 renderHistory();draw();renderMarket();renderFinance();
}
async function refresh(){
 if(busy)return;busy=true;$("refresh").disabled=true;
 const controller=new AbortController();const timeout=setTimeout(()=>controller.abort(),30000);
 try{const r=await fetch("/api/snapshot",{cache:"no-store",signal:controller.signal});if(!r.ok)throw Error("HTTP");render(await r.json());$("last-refresh").textContent="Leitura às "+hour(Date.now()/1000);}
 catch{render({status:"invalid",detail:"Leitor local indisponível. Nenhum dado anterior exibido."});$("last-refresh").textContent="Falha de leitura";}
 finally{clearTimeout(timeout);busy=false;$("refresh").disabled=false;}
}
$("refresh").addEventListener("click",refresh);$("filter").addEventListener("change",renderHistory);window.addEventListener("resize",draw);
$("autorefresh").addEventListener("click",()=>{auto=!auto;$("autorefresh").setAttribute("aria-pressed",String(auto));$("autorefresh").textContent=auto?"Auto: ligado":"Auto: pausado";if(auto)refresh();});
$("timezone").addEventListener("change",()=>{if(snapshot)render(snapshot);$("prediction-detail").textContent="Toque em um ponto para consultar a previsão registrada.";});
$("prediction-window").addEventListener("change",()=>{draw();$("prediction-detail").textContent="Toque em um ponto para consultar a previsão registrada.";});
$("chart").addEventListener("pointerdown",ev=>{if(!plottedPredictions.length)return;const r=ev.currentTarget.getBoundingClientRect(),v=(ev.clientX-r.left-38)/(r.width-50),i=Math.max(0,Math.min(plottedPredictions.length-1,Math.round(v*(plottedPredictions.length-1)))),e=plottedPredictions[i];$("prediction-detail").textContent=[hour(e.timestamp),e.contract,pct(e.probability),e.side===1?"Compra":e.side===-1?"Venda":"Sem lado",e.candidate?"Candidata observacional":e.eligible?"ACK no prazo":"Não elegível",e.reason].filter(Boolean).join(" · ");});


const brl=v=>typeof v==="number"&&Number.isFinite(v)?v.toLocaleString("pt-BR",{style:"currency",currency:"BRL"}):"—";
const dateTime=v=>typeof v==="number"?new Intl.DateTimeFormat("pt-BR",{timeZone:"America/Sao_Paulo",dateStyle:"short",timeStyle:"short"}).format(new Date(v*1000)):"—";
function options(id, values){const select=$(id),last=select.value;select.replaceChildren();for(const val of values){const o=el("option",val);o.value=val;select.append(o);}if(values.includes(last))select.value=last;}
function canvasPlot(id, values, candles=false){
 const c=$(id),r=c.getBoundingClientRect(),d=Math.min(devicePixelRatio||1,2);
 c.width=Math.max(1,r.width*d);c.height=Math.max(1,r.height*d);
 const ctx=c.getContext("2d");ctx.scale(d,d);if(!values.length)return;
 const left=66,right=r.width-9,top=14,bottom=r.height-16;
 if(right<=left||bottom<=top)return;
 let min=candles?Math.min(...values.map(x=>x.low)):Math.min(0,...values),max=candles?Math.max(...values.map(x=>x.high)):Math.max(0,...values);
 if(max===min){max+=1;min-=1;}
 const y=p=>bottom-(p-min)/(max-min)*(bottom-top);
 ctx.font="10px system-ui";ctx.textAlign="right";
 for(let i=0;i<5;i++){const p=min+(max-min)*i/4;ctx.fillStyle="#96a9bf";ctx.fillText(fmt(Math.round(p*100)/100),left-4,y(p)+3);ctx.strokeStyle="#24354b";ctx.beginPath();ctx.moveTo(left,y(p));ctx.lineTo(right,y(p));ctx.stroke();}
 const width=(right-left)/values.length;const x=i=>left+width*(i+.5);
 if(candles){values.forEach((b,i)=>{ctx.strokeStyle=ctx.fillStyle=b.close>=b.open?"#55d9e6":"#f28e9a";ctx.beginPath();ctx.moveTo(x(i),y(b.high));ctx.lineTo(x(i),y(b.low));ctx.stroke();ctx.fillRect(x(i)-Math.max(1,width*.32),Math.min(y(b.open),y(b.close)),Math.max(2,width*.64),Math.max(1,Math.abs(y(b.close)-y(b.open))));});}
 else{ctx.strokeStyle="#55d9e6";ctx.lineWidth=2;ctx.beginPath();ctx.moveTo(left,y(0));values.forEach((v,i)=>ctx.lineTo(x(i),y(v)));ctx.stroke();}
}
function renderMarket(){
 const markets=snapshot?.market?.symbols||{};options("market-symbol",Object.keys(markets));const m=markets[$("market-symbol").value];
 const renko=$("market-type").value==="renko",bars=(renko?m?.renko:m?.candles)||[]; plottedMarket=bars;marketIsRenko=renko;
 $("market-empty").hidden=bars.length>0;
 $("market-empty").textContent=snapshot?.market?.status==="invalid"?"Amostra inválida.":renko?"Sem tijolos completos nesta amostra.":"Sem amostra observada disponível.";
 $("market-note").textContent=m?("Últimos "+fmt(m.ticks)+" ticks observados · "+pct(m.side_coverage)+" com lado indicado pelo provedor · "+(renko?"tijolo "+m.brick_points+" pontos, sem equivalência comprovada com Profit":"minutos do relógio bruto do feed")+"."):"";
 for(const [id,key] of Object.entries({"market-last":"last","market-buy":"buy_observed","market-sell":"sell_observed","market-unknown":"unknown_observed","market-delta":"delta_observed","market-vwap":"vwap_sample"}))$(id).textContent=fmt(m?.[key]);
 canvasPlot("market-chart",bars,true);
}
function row(table,values){const tr=el("tr");values.forEach(v=>tr.append(el("td",v)));table.append(tr);}
function noRows(table,n){const tr=el("tr"),td=el("td","Sem registros disponíveis");td.colSpan=n;tr.append(td);table.append(tr);}
function selectedMetrics(){const f=snapshot?.financial;if(f?.status!=="captured")return null;const k=$("financial-filter").value;return k==="all"?f.metrics:f.groups[k]||null;}
function renderCalendar(){
 const data=selectedMetrics();const days=data?.days||[];const months=[...new Set(days.map(d=>d.date.slice(0,7)))];options("calendar-month",months);
 const month=$("calendar-month").value,grid=$("calendar-grid");grid.replaceChildren();$("calendar-total").textContent="";
 if(!month){grid.append(el("p","Sem registros no período.","empty"));return;}
 for(const day of ["Dom","Seg","Ter","Qua","Qui","Sex","Sáb"])grid.append(el("span",day,"weekday"));
 const [year,m]=month.split("-").map(Number);const first=new Date(Date.UTC(year,m-1,1)).getUTCDay(),last=new Date(Date.UTC(year,m,0)).getUTCDate();
 for(let i=0;i<first;i++)grid.append(el("div",undefined,"day blank"));
 let sum=0,n=0;for(let i=1;i<=last;i++){const date=month+"-"+String(i).padStart(2,"0"),d=days.find(v=>v.date===date);const a=el("div",undefined,"day "+(d?(d.net>0?"positive":d.net<0?"negative":"neutral"):"no-data"));a.append(el("small",i));if(d){a.append(el("b",brl(d.net)));a.tabIndex=0;a.setAttribute("role","button");const show=()=>{$("calendar-detail").textContent=date+" · "+brl(d.net)+" · "+fmt(d.trades)+" operações fechadas";};a.addEventListener("click",show);a.addEventListener("keydown",e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();show();}});a.title=fmt(d.trades)+" operações";sum+=d.net;n+=d.trades;}grid.append(a);}
 $("calendar-total").textContent="Total registrado no mês: "+brl(sum)+" · "+fmt(n)+" operações";
}
function renderFinance(){
 const f=snapshot?.financial,m=selectedMetrics();const valid=f?.status==="captured";
 $("financial-status").textContent=valid?("Captura histórica: "+dateTime(f.captured)+" · período "+dateTime(f.start)+" até "+dateTime(f.end)+" (exclusivo) · magic "+f.magic+" · excluídas: "+fmt(Object.values(f.excluded||{}).reduce((a,b)=>a+b,0))+" posições; "+fmt(f.unattributed)+" negócios magic sem atribuição."):(f?.status==="invalid"?"Snapshot inválido; dados ocultados.":"Aguardando histórico Demo reconciliado.");
 $("fin-net").textContent=brl(m?.net);$("fin-win").textContent=pct(m?.win_rate);$("fin-pf").textContent=fmt(m?.profit_factor);$("fin-dd").textContent=brl(m?.drawdown_closed);$("fin-trades").textContent=fmt(m?.trades);$("fin-payoff").textContent=fmt(m?.payoff);
 const curve=m?.curve||[];$("equity-empty").hidden=curve.length>0;canvasPlot("equity",curve.map(v=>v.net));
 const groups=$("comparison");groups.replaceChildren();if(valid)for(const [k,v] of Object.entries(f.groups))row(groups,[k,fmt(v.trades),brl(v.net),pct(v.win_rate),brl(v.drawdown_closed)]);if(!groups.children.length)noRows(groups,5);
 const closed=$("closed-trades");closed.replaceChildren();const filter=$("financial-filter").value;if(valid)for(const t of f.recent.slice().reverse().filter(t=>filter==="all"||t.symbol.startsWith(filter)))row(closed,[dateTime(t.closed),t.symbol,t.side==="buy"?"Compra":"Venda",fmt(t.volume),brl(t.gross),brl(t.charges),brl(t.net)]);if(!closed.children.length)noRows(closed,7);
 renderCalendar();
}
$("market-symbol").addEventListener("change",renderMarket);$("market-type").addEventListener("change",renderMarket);$("financial-filter").addEventListener("change",renderFinance);$("calendar-month").addEventListener("change",renderCalendar);window.addEventListener("resize",()=>{renderMarket();renderFinance();});

$("market-chart").addEventListener("pointerdown",ev=>{if(!plottedMarket.length)return;const r=ev.currentTarget.getBoundingClientRect(),q=(ev.clientX-r.left-66)/(r.width-75),i=Math.max(0,Math.min(plottedMarket.length-1,Math.floor(q*plottedMarket.length))),b=plottedMarket[i];$("market-detail").textContent=(marketIsRenko?"Tijolo experimental":"Candle 1 min")+" · Abertura "+fmt(b.open)+" · Máxima "+fmt(b.high)+" · Mínima "+fmt(b.low)+" · Fechamento "+fmt(b.close);});
if("IntersectionObserver" in window){const links=Array.from(document.querySelectorAll("nav a"));const watcher=new IntersectionObserver(entries=>{for(const e of entries)if(e.isIntersecting){links.forEach(a=>a.classList.toggle("active",a.getAttribute("href")==="#"+e.target.id));}},{rootMargin:"-130px 0px -55% 0px"});for(const a of links){const n=document.querySelector(a.getAttribute("href"));if(n)watcher.observe(n);}}
document.addEventListener("visibilitychange",()=>{if(auto&&!document.hidden)refresh();});
refresh();setInterval(()=>{if(auto&&!document.hidden)refresh();},15000);

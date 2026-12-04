/* Native KVNRadar Reports module. Renders in #page-reports, no iframe. */
(()=>{
'use strict';
const dict={
 en:{overview:'Overview',hosts:'Hosts',agents:'Agents',blocklists:'Blocklists',inspect:'Inspect',history:'History',reports:'Reports',settings:'Settings',demo:'LIVE DATA',title:'Reports',lead:'Operational statistics, network blocks and service health in one place.',export:'Export CSV',period:'Period',resource:'Resource',agent:'Probe agent',search:'Quick search',allResources:'All resources',allAgents:'All agents',apply:'Apply',reset:'Reset',agentTitle:'Agent performance',agentSub:'Check results by monitoring location · select a row to filter the report',agentSamples:'Checks',agentOK:'Successful',agentWarnings:'Warnings',agentFailures:'Failures',agentSLA:'SLA',agentResultSplit:'Check results',allAgentButton:'All agents',agentClickHint:'Click a row to inspect that agent across the report.',agentCentralHint:'RIP/RDO are scanned by Central, not by an agent.',agentCount:'agents',agentTotalChecks:'Total agent checks',agentSelected:'Selected agent',agentLocations:'Agent locations',searchPlaceholder:'Filter by server name',kBlock:'RIP / RDO block observations',kBlockSub:'BAN results · not unique incidents',kOutage:'Outage episodes',kOutageSub:'Consecutive failed probes grouped',kIssue:'Other problematic samples',kIssueSub:'Degraded / inconclusive probe results',kSuccess:'Successful checks',kSuccessSub:'Successful probe measurements',kSla:'SLA',kSlaSub:'Successful checks / all checks in period',chartBlocks:'Blocklist detections',chartBlocksSub:'Daily RIP and RDO BAN observations, from Central checks',legendSuccess:'Successful',legendFail:'Failures',legendWarning:'Warnings',chartChecks:'Check results by day',chartChecksSub:'Share of successful, warning and failed checks each day',blocksChartFoot:'A repeated BAN is an observation, not a new block',checksChartFoot:'Hover a day to see the breakdown',tableTitle:'Recent notable events',tableSub:'Grouped transitions and warnings from stored checks',thTime:'Time',thResource:'Resource',thEvent:'Event',thAgent:'Agent',details:'Details',impacted:'Most affected resources',impactedSub:'By failed measurement count in the period',impactExplain:'These rankings use recorded probe outcomes, not real-world downtime minutes. Missing agent data does not equal an outage.',footerLeft:'KVNRadar Reports · Stored monitoring history',footerRight:'',close:'Close ✕',eventOutage:'Outage',eventRecovered:'Recovered',eventBlock:'Blocklist BAN',eventIssue:'Degraded check',time:'Time',count:'Samples',agentShort:'Agent',detailIntro:'Observed status transitions for this resource.',noRows:'No matching records',days:'days',local:'local',rip:'RIP observations',rdo:'RDO observations',failures:'Failures',warnings:'Warnings',episodes:'episodes',metrics:'check samples',demoOnly:'Demo data only',check:'Check'},
 ru:{overview:'Обзор',hosts:'Хосты',agents:'Агенты',blocklists:'Блоклисты',inspect:'Проверка',history:'История',reports:'Отчёты',settings:'Настройки',demo:'ДАННЫЕ МОНИТОРИНГА',title:'Отчёты',lead:'Статистика проверок, сетевых блокировок и доступности сервисов.',export:'Экспорт CSV',period:'Период',resource:'Ресурс',agent:'Агент проверок',search:'Быстрый поиск',allResources:'Все ресурсы',allAgents:'Все агенты',apply:'Применить',reset:'Сбросить',agentTitle:'Статистика по агентам',agentSub:'Результаты проверок по площадкам · нажмите строку для фильтрации отчёта',agentSamples:'Проверок',agentOK:'Успешно',agentWarnings:'Предупреждения',agentFailures:'Ошибки',agentSLA:'SLA',agentResultSplit:'Результаты проверок',allAgentButton:'Все агенты',agentClickHint:'Нажмите на агента, чтобы отфильтровать весь отчёт.',agentCentralHint:'RIP/RDO проверяет Central, а не агенты.',agentCount:'агентов',agentTotalChecks:'Всего проб агентов',agentSelected:'Выбранный агент',agentLocations:'Площадок с агентами',searchPlaceholder:'Поиск по названию сервера',kBlock:'Наблюдения RIP / RDO BAN',kBlockSub:'Результаты BAN · не отдельные инциденты',kOutage:'Эпизоды недоступности',kOutageSub:'Последовательные отказы объединены',kIssue:'Другие проблемные пробы',kIssueSub:'Предупреждения и неопределённые результаты',kSuccess:'Успешные проверки',kSuccessSub:'Успешные измерения',kSla:'SLA',kSlaSub:'Успешные проверки / все проверки за период',chartBlocks:'Наблюдения блокировок',chartBlocksSub:'Результаты RIP и RDO BAN по дням из Central',legendSuccess:'Успешные',legendFail:'Ошибки',legendWarning:'Предупреждения',chartChecks:'Результаты проверок по дням',chartChecksSub:'Доля успешных, предупреждающих и ошибочных проверок по дням',blocksChartFoot:'Повторный BAN — наблюдение, а не новая блокировка',checksChartFoot:'Наведите на день для детализации',tableTitle:'Последние значимые события',tableSub:'Изменения состояния и предупреждения по сохранённым проверкам',thTime:'Время',thResource:'Ресурс',thEvent:'Событие',thAgent:'Агент',details:'Подробнее',impacted:'Наиболее проблемные ресурсы',impactedSub:'По количеству неуспешных измерений',impactExplain:'Рейтинг основан на результатах проб, а не на фактических минутах простоя. Отсутствие данных от агента не равно недоступности.',footerLeft:'KVNRadar Отчёты · История мониторинга',footerRight:'',close:'Закрыть ✕',eventOutage:'Недоступность',eventRecovered:'Восстановлено',eventBlock:'Блокировка BAN',eventIssue:'Проблемная проверка',time:'Время',count:'Проб',agentShort:'Агент',detailIntro:'Зафиксированные изменения состояния ресурса.',noRows:'Нет подходящих записей',days:'дней',local:'местное время',rip:'Наблюдения RIP',rdo:'Наблюдения RDO',failures:'Ошибки',warnings:'Предупреждения',episodes:'эпизодов',metrics:'результатов проб',demoOnly:'Только демо-данные',check:'Проверка'}
};
let servers=[];
let agents=[];
let aliases={};
let language='en',days=30,server='all',agent='all',query='';
const defaults={days:30,server:'all',agent:'all',query:''};
let draft={...defaults};
const currentFilters=()=>({days,server,agent,query});
const equalFilters=(a,b)=>Object.keys(defaults).every(key=>a[key]===b[key]);
function refreshFilterButton(){
 const pending=!equalFilters(draft,currentFilters());
 const applied=!equalFilters(currentFilters(),defaults);
 const mode=pending||!applied?'apply':'reset';
 const button=el('filter-action');
 button.dataset.mode=mode;
 button.textContent=tr(mode);
 button.classList.toggle('is-reset',mode==='reset');
 button.setAttribute('aria-label',tr(mode));
}
function syncFilterInputs(){
 root.querySelectorAll('.period-btn').forEach(button=>button.classList.toggle('active',+button.dataset.days===draft.days));
 el('resource').value=draft.server;
 el('agent').value=draft.agent;
 el('search').value=draft.query;
 refreshFilterButton();
}
function applyFilters(override={}){
 const prevDays=days;
 draft={...draft,...override};
 ({days,server,agent,query}=draft);
 syncFilterInputs();
 if(days!==prevDays)loadReport();else render();
}
function resetFilters(){
 const prevDays=days;
 draft={...defaults};
 ({days,server,agent,query}=draft);
 syncFilterInputs();
 if(days!==prevDays)loadReport();else render();
}

let now=new Date();
const dayIso=n=>{const x=new Date(now);x.setUTCDate(x.getUTCDate()-n);return x.toISOString().slice(0,10)};
// Data come only from the authenticated Central Reports API.
let records=[];
let centralRecords=[];
let events=[];
const esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;','\'':'&#39;'}[c]));
let requestSeq=0;
function reportError(error){
 const text=(language==='ru'?'Не удалось загрузить отчёт: ':'Unable to load reports: ')+String(error.message||error);
 el('report-error').textContent=text;
 el('report-error').hidden=false;
}
async function loadReport(){
 const serial=++requestSeq;
 el('report-error').hidden=true;
 try {
  const response=await fetch('/ui/api/reports?days='+encodeURIComponent(days),{cache:'no-store',credentials:'same-origin'});
  if(!response.ok)throw Error('HTTP '+response.status);
  const data=await response.json();
  if(serial!==requestSeq)return;
  now=new Date(data.generated_at);
  records=Array.isArray(data.records)?data.records:[];
  centralRecords=Array.isArray(data.centralRecords)?data.centralRecords:[];
  events=Array.isArray(data.events)?data.events:[];
  servers=Array.isArray(data.resources)?data.resources:[];
  agents=(data.agents||[]).map(x=>x.id);
  aliases=Object.fromEntries((data.agents||[]).map(x=>[x.id,x.label]));
  // Refresh dropdowns with real resource IDs; never send display names as IDs.
  if(server!=='all' && !servers.some(x=>x.id===server)){server='all';draft.server='all'}
  if(agent!=='all' && !agents.includes(agent)){agent='all';draft.agent='all'}
  updateLang();

 } catch(error){if(serial===requestSeq){reportError(error);records=[];centralRecords=[];events=[];render();}}
}
function tr(k){return Object.prototype.hasOwnProperty.call(dict[language],k)?dict[language][k]:k}function format(n){return n.toLocaleString(language==='ru'?'ru-RU':'en-US')}
function dateFmt(str){return new Date(str+'T12:00:00Z').toLocaleDateString(language==='ru'?'ru-RU':'en-US',{day:'2-digit',month:'short'})}
const eventDate=e=>new Date(e.timestamp).toLocaleDateString(language==='ru'?'ru-RU':'en-US',{day:'2-digit',month:'short'});
const eventClock=e=>new Date(e.timestamp).toLocaleTimeString(language==='ru'?'ru-RU':'en-US',{hour:'2-digit',minute:'2-digit',hour12:false});
const root=document.getElementById('reports-root');
const el=id=>document.getElementById('reports-'+id);
const sum=(rows,key)=>rows.reduce((acc,row)=>acc+row[key],0);
function inSelection(x){return (server==='all'||x.resource_id===server)&&(!query||String(x.server||'').toLocaleLowerCase().includes(query.toLocaleLowerCase()))}
function inPeriod(x){return new Date(x.date+'T00:00:00Z').getTime()>=new Date(dayIso(days-1)+'T00:00:00Z').getTime()}
function rowsFiltered(){return records.filter(x=>inPeriod(x)&&inSelection(x)&&(agent==='all'||x.agent===agent))}
function centralFiltered(){return centralRecords.filter(x=>inPeriod(x)&&inSelection(x))}
function allAgentRows(){return records.filter(x=>inPeriod(x)&&inSelection(x))}
function metricDaily(rows){const map=new Map();for(let i=days-1;i>=0;i--)map.set(dayIso(i),{date:dayIso(i),rip:0,rdo:0,fail:0,warn:0,success:0,episodes:0});for(let r of rows){let d=map.get(r.date);if(d)for(const k of ['rip','rdo','fail','warn','success','episodes'])d[k]+=r[k]||0}return [...map.values()]}
function agentSummary(){const d=allAgentRows(),total=sum(d,'success')+sum(d,'warn')+sum(d,'fail');const stats=agents.map(name=>{const a=d.filter(x=>x.agent===name),ok=sum(a,'success'),warn=sum(a,'warn'),fail=sum(a,'fail'),n=ok+warn+fail;return {name,ok,warn,fail,n,sla:n?100*ok/n:0}});return {total,stats}}
function renderAgents(){const {total,stats}=agentSummary();const current=stats.filter(x=>x.n>0);el('agent-count').textContent=current.length+' '+tr('agentCount');el('agent-all').classList.toggle('active',agent==='all');el('agent-summary').innerHTML=`<div class="agent-stat">${tr('agentLocations')}: <strong>${format(current.length)}</strong></div><div class="agent-stat">${tr('agentTotalChecks')}: <strong>${format(total)}</strong></div>${agent!=='all'?`<div class="agent-stat">${tr('agentSelected')}: <strong>${esc(agent)}</strong></div>`:''}`;
 el('agent-body').innerHTML=stats.map(x=>{const p=x.n||1;return `<tr data-agent-row="${esc(x.name)}" tabindex="0" role="button" aria-pressed="${agent===x.name}" class="${agent===x.name?'selected':''}" title="${tr('agentClickHint')}"><td><div class="agent-id"><span class="agent-icon">${esc(aliases[x.name]||x.name.slice(0,2).toUpperCase())}</span><div><div class="agent-name">${esc(x.name)}</div><div class="agent-helper">${tr('agentSelected')==='Selected agent'?'Probe location':'Площадка проверок'}</div></div></div></td><td class="numeric">${format(x.n)}</td><td class="numeric num-good">${format(x.ok)}</td><td class="numeric num-warn">${format(x.warn)}</td><td class="numeric num-fail">${format(x.fail)}</td><td class="agent-percent">${x.n?x.sla.toLocaleString(language==='ru'?'ru-RU':'en-US',{minimumFractionDigits:2,maximumFractionDigits:2})+'%':'—'}</td><td><div class="agent-distribution" role="img" aria-label="${format(x.ok)} ${tr('agentOK')}, ${format(x.warn)} ${tr('agentWarnings')}, ${format(x.fail)} ${tr('agentFailures')}"><i class="ok" style="width:${100*x.ok/p}%"></i><i class="warn" style="width:${100*x.warn/p}%"></i><i class="fail" style="width:${100*x.fail/p}%"></i></div></td></tr>`}).join('');
 el('agent-body').querySelectorAll('[data-agent-row]').forEach(row=>{const select=()=>applyFilters({agent:agent===row.dataset.agentRow?'all':row.dataset.agentRow});row.addEventListener('click',select);row.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();select()}})});
}
function drawChart(id,data,keys,colors,mode){const root=el(id),tt=root.querySelector('.chart-tooltip');const w=Math.max(520,root.clientWidth||720),h=270,l=42,r=12,t=13,b=33;const pw=w-l-r,ph=h-t-b;const max=Math.max(4,...data.map(d=>keys.reduce((a,k)=>a+d[k],0)));const cap=mode==='share'?100:Math.ceil(max/5)*5;const scale=v=>t+ph-v/cap*ph;let out=`<svg viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" role="img" aria-label="${tr(id==='blocks-chart'?'chartBlocks':'chartChecks')}">`;
for(let i=0;i<=4;i++){let val=Math.round(cap*(4-i)/4),y=t+ph*i/4;out+=`<line x1="${l}" x2="${w-r}" y1="${y}" y2="${y}" stroke="#eef1ee" stroke-width="1"/><text x="${l-10}" y="${y+4}" font-size="10" text-anchor="end" fill="#a4ada5">${val}${mode==='share'?'%':''}</text>`;}
const step=pw/data.length;
for(let i=0;i<data.length;i++){const d=data[i];if(mode==='stack'||mode==='share'){let base=0;const dayTotal=keys.reduce((a,k)=>a+d[k],0);for(let j=0;j<keys.length;j++){let v=mode==='share'?(dayTotal?100*d[keys[j]]/dayTotal:0):d[keys[j]];let barh=(v/cap)*ph;let y=t+ph-(base+v)/cap*ph;out+=`<rect x="${l+i*step+Math.max(1,step*.14)}" y="${y}" width="${Math.max(2,step*.72)}" height="${barh}" rx="${Math.min(3,step*.14)}" fill="${colors[j]}"/>`;base+=v;}}
else{for(let j=0;j<keys.length;j++){let x=l+(i+.5)*step+(j-.5)*(step*.18),v=d[keys[j]],barh=(v/cap)*ph;out+=`<rect x="${x-Math.max(2,step*.24)}" y="${scale(v)}" width="${Math.max(2,step*.36)}" height="${barh}" rx="2" fill="${colors[j]}"/>`;}}
}
const div=Math.max(1,Math.ceil(data.length/6));for(let i=0;i<data.length;i+=div){let x=l+(i+.5)*step;out+=`<text x="${x}" y="${h-10}" fill="#9ea79e" font-size="10" text-anchor="middle">${dateFmt(data[i].date)}</text>`;}
out+=`</svg>`;let interactive=`<div style="position:absolute;inset:0 0 22px ${l}px;display:grid;grid-template-columns:repeat(${data.length},1fr)">`;for(let i=0;i<data.length;i++)interactive+=`<div data-day="${i}" tabindex="0" aria-label="${data[i].date}" style="min-width:0;outline-offset:-2px"></div>`;interactive+='</div>';root.innerHTML=out+interactive+'<div class="chart-tooltip"></div>';const tooltip=root.querySelector('.chart-tooltip');root.querySelectorAll('[data-day]').forEach(x=>{function show(){const index=+x.dataset.day,v=data[index];tooltip.innerHTML=`<b>${dateFmt(v.date)}</b>`+keys.map((key,i)=>`<br><span style="color:${colors[i]}">●</span> ${tr(key==='rip'?'rip':key==='rdo'?'rdo':key==='success'?'legendSuccess':key==='warn'?'warnings':'failures')}: <b>${format(v[key])}</b>`).join('');tooltip.style.display='block';let left=(l+((index+.5)/data.length)*(w-l-r));tooltip.style.left=Math.max(0,Math.min(root.clientWidth-158,left-70))+'px';tooltip.style.top='12px';}x.addEventListener('mouseenter',show);x.addEventListener('focus',show);x.addEventListener('mouseleave',()=>tooltip.style.display='none');x.addEventListener('blur',()=>tooltip.style.display='none')});}
function render(){const d=rowsFiltered(),central=centralFiltered(),daily=metricDaily(d),centralDaily=metricDaily(central);const nSuccess=sum(d,'success'),nFail=sum(d,'fail'),nWarn=sum(d,'warn');el('kblock').textContent=format(sum(central,'rip')+sum(central,'rdo'));el('koutage').textContent=format(sum(d,'episodes'));el('kissue').textContent=format(nWarn);el('ksuccess').textContent=format(nSuccess);const denom=nSuccess+nFail+nWarn;el('ksla').textContent=denom?(100*nSuccess/denom).toLocaleString(language==='ru'?'ru-RU':'en-US',{minimumFractionDigits:2,maximumFractionDigits:2})+'%':'—';
 drawChart('blocks-chart',centralDaily,['rip','rdo'],['#9b2948','#d25b76'],'group');drawChart('checks-chart',daily,['success','warn','fail'],['#94d94d','#dbaa2d','#e45851'],'share');for(let id of ['blocks-period','checks-period'])el(id).textContent=days+' '+tr('days');
 renderAgents();
 const eventRows=events.filter(x=>inPeriod(x)&&inSelection(x)&&(x.agent==='Central'||agent==='all'||x.agent===agent)).slice(0,6);el('events-body').innerHTML=eventRows.map((e,i)=>{const badge=e.type==='eventOutage'?'red':e.type==='eventBlock'?'block':e.type==='eventIssue'?'amber':'green';return `<tr><td>${eventDate(e)}<span class="sub">${eventClock(e)}</span></td><td><b>${esc(e.server)}</b><span class="sub">${tr('check')}: ${esc(e.check)}</span></td><td><span class="pill ${badge}">${tr(e.type)}</span></td><td>${esc(e.agent)}</td><td><button class="row-action" data-detail="${i}">${tr('details')}</button></td></tr>`}).join('')||`<tr><td colspan="5" class="empty">${tr('noRows')}</td></tr>`;
 el('events-body').querySelectorAll('[data-detail]').forEach(button=>button.onclick=()=>openDrawer(eventRows[+button.dataset.detail]));
 const impacted=servers.map(resource=>({name:resource.name,fail:sum(d.filter(r=>r.resource_id===resource.id),'fail'),warn:sum(d.filter(r=>r.resource_id===resource.id),'warn')})).filter(x=>x.fail+x.warn>0).sort((a,b)=>b.fail-a.fail).slice(0,5);const max=impacted[0]?.fail||1;el('impact-list').innerHTML=impacted.map((x,i)=>`<div class="impact-item"><div class="impact-no">${i+1}</div><div class="impact-text"><b>${esc(x.name)}</b><span>${format(x.warn)} ${tr('warnings').toLowerCase()}</span><div class="bar-bg" style="margin-top:7px"><div class="bar-fill" style="--bar:#e96e66;width:${Math.max(1,100*x.fail/max)}%"></div></div></div><div class="impact-num">${format(x.fail)}</div></div>`).join('')||`<div class="empty">${tr('noRows')}</div>`;
}
function openDrawer(event){
 const related=events.filter(x=>x.resource_id===event.resource_id && inPeriod(x) &&
   (agent==='all'||x.agent==='Central'||x.agent===agent)).slice(0,100);
 document.dispatchEvent(new CustomEvent('kvnradar:reports-detail', {
   detail:{resource:String(event.server||'').slice(0,160),
     events:related.map(x=>({timestamp:x.timestamp,agent:x.agent,check:x.check,
       type:x.type,server:x.server}))}
 }));
}
function updateLang(){root.querySelectorAll('[data-i18n]').forEach(x=>{x.textContent=tr(x.dataset.i18n)});root.querySelectorAll('[data-nav]').forEach(x=>x.textContent=tr(x.dataset.nav));el('search').placeholder=tr('searchPlaceholder');const res=el('resource'),agentEl=el('agent');res.innerHTML=`<option value="all">${tr('allResources')}</option>`+servers.map(s=>`<option value="${esc(s.id)}">${esc(s.name)}</option>`).join('');res.value=server;agentEl.innerHTML=`<option value="all">${tr('allAgents')}</option>`+agents.map(s=>`<option value="${esc(s)}">${esc(aliases[s]||s)} · ${esc(s)}</option>`).join('');agentEl.value=draft.agent;syncFilterInputs();render()}
root.querySelectorAll('.period-btn').forEach(button=>button.onclick=()=>{draft.days=+button.dataset.days;syncFilterInputs()});
el('resource').onchange=e=>{draft.server=e.target.value;refreshFilterButton()};
el('agent').onchange=e=>{draft.agent=e.target.value;refreshFilterButton()};
el('agent-all').onclick=()=>applyFilters({agent:'all'});
el('search').oninput=e=>{draft.query=e.target.value.trim();refreshFilterButton()};
el('search').addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();applyFilters()}});
el('filter-action').onclick=()=>{if(el('filter-action').dataset.mode==='reset')resetFilters();else applyFilters()};
el('export').onclick=()=>{const data=[...rowsFiltered(),...centralFiltered().map(x=>({...x,success:0,warn:0,fail:0,episodes:0}))],cols=['date','resource_id','server','agent','rip','rdo','fail','warn','success','episodes'];const cell=v=>JSON.stringify(typeof v==='string'&&/^[=+@-]/.test(v)?'\''+v:v);const csv=[cols.join(','),...data.map(row=>cols.map(k=>cell(row[k])).join(','))].join('\r\n');const blob=new Blob(['\ufeff'+csv],{type:'text/csv;charset=utf-8'});const url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download='kvnradar-reports-'+days+'d.csv';a.click();URL.revokeObjectURL(url)};
window.addEventListener('resize',()=>{if(root.closest('.page.active'))render()});
let initialized=false;
language=window.KVNI18N?.lang()==='ru'?'ru':'en';
updateLang();
window.KVNReports={
 load(){if(!initialized){initialized=true;loadReport()}},
 languageChanged(){language=window.KVNI18N?.lang()==='ru'?'ru':'en';updateLang()}
};
if(location.hash==='#reports')window.KVNReports.load();
})();

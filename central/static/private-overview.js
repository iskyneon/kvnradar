// Native admin Overview. No iframe, no public proxy.
(()=>{
// KVNRadar v0.5.0.3: no removed hero banner dependency; compact infrastructure icon; RIP/RDO labels.
'use strict';
const $=id=>document.getElementById(id);
const T=value=>window.KVNI18N?.translate(value)||value;
const labels={healthy:['Все активные сервисы работают','Состояние подтверждено актуальными измерениями'],degraded:['Наблюдаются неполадки','Некоторые проверки требуют внимания'],outage:['Есть недоступные сервисы','Зафиксированы отказы сервисов'],unknown:['Нет подтверждённого состояния','Недостаточно актуальных измерений']};
const stateText={healthy:'Работает',degraded:'Нестабильно',outage:'Недоступно',unknown:'Нет данных'};
let overviewFilter='',overviewQuery='',lastOverview=null;
const overviewLabels={healthy:['Operational','Работает'],degraded:['Degraded','Нестабильно'],outage:['Outage','Недоступно'],unknown:['No data','Нет данных'],excluded:['Excluded','Исключение']};
const overviewText=(en,ru)=>window.KVNI18N?.lang()==='ru'?ru:en;
function hasExcluded(s){return (s.checks||[]).some(c=>String(c.code).toUpperCase()==='RIP'&&(c.hosting||[]).some(h=>String(h.status).toLowerCase()==='exc'));}
function updateOverviewControls(){document.querySelectorAll('[data-overview-filter]').forEach(b=>{const active=b.dataset.overviewFilter===overviewFilter;b.setAttribute('aria-pressed',String(active));const span=b.querySelector('[data-filter-label]');if(span)span.textContent=overviewLabels[b.dataset.overviewFilter][window.KVNI18N?.lang()==='ru'?1:0];});const title=$('overview-search-label'),input=$('overview-search');if(title)title.textContent=overviewText('Search servers','Поиск серверов');if(input)input.placeholder=overviewText('Server name','Название сервера');const group=document.querySelector('#page-overview .legend');if(group)group.setAttribute('aria-label',overviewText('Filter services','Фильтр серверов'));}
function esc(x){return String(x??'').replace(/[&<>"']/g,ch=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[ch]))}
function state(s){return Object.prototype.hasOwnProperty.call(stateText,s)?s:'unknown'}
function render(data){
 lastOverview=data;updateOverviewControls();
 const services=Array.isArray(data.services)?data.services:[];
 const timelineEnd=new Date(data.generated_at);
 const timelineNow=Number.isNaN(timelineEnd.getTime())?new Date():timelineEnd;
 const timelineStart=timelineNow.getTime()-24*60*60*1000;
 const timeLocale=window.KVNI18N?.locale()||'en-US';
 const clockAt=ms=>new Date(ms).toLocaleTimeString(timeLocale,{hour:'2-digit',minute:'2-digit',hour12:false});
 const datedAt=ms=>new Date(ms).toLocaleString(timeLocale,{day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false});
 const axisLabels=Array.from({length:9},(_,i)=>`<span class="axis-time" style="left:${i*12.5}%">${esc(clockAt(timelineStart+i*3*3600000))}</span>`).join('');
 const visible=services.filter(s=>(!overviewFilter || (overviewFilter==='excluded'?hasExcluded(s):state(s.status)===overviewFilter)) && (!overviewQuery || String(s.name||'').toLocaleLowerCase().includes(overviewQuery) || String(s.description||'').toLocaleLowerCase().includes(overviewQuery)));
 const overall=services.length?state(data.overall):'unknown';
 const [title,subtitle]=services.length?labels[overall]:['Нет активных сервисов','Нет активных ресурсов мониторинга'];
 const banner=$('overall');
 if (banner) { banner.className='overall '+overall; banner.innerHTML=`<div class="overall-symbol">${overall==='healthy'?'✓':overall==='unknown'?'—':'!'}</div><div><h2>${T(title)}</h2><p>${T(subtitle)}</p></div>`; }
 const mark=document.querySelector('.brand-mark');
 if (mark) { const glyph=overall==='healthy' ? '<path d="M5 12h4l2-5 4 10 2-5h2"/>' : overall==='degraded' ? '<circle cx="12" cy="12" r="9"/><path d="M12 7v6m0 4h.01"/>' : overall==='outage' ? '<path d="M12 3 22 20H2L12 3z"/><path d="M12 9v5m0 3h.01"/>' : '<circle cx="12" cy="12" r="9"/><path d="M12 7v6m0 4h.01"/>'; const palette={healthy:['#e1f4e9','#22a95f'],degraded:['#fff0c8','#b78312'],outage:['#ffe0dd','#d3423b'],unknown:['#e9eeea','#87918a']}[overall]; mark.innerHTML=`<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${glyph}</svg>`; mark.dataset.status=overall; mark.style.backgroundColor=palette[0]; mark.style.color=palette[1]; }

 $('services').innerHTML=visible.map(s=>{
  const current=state(s.status);
  const ticks=(Array.isArray(s.timeline)?s.timeline:[]).slice(0,48);
  const checks=Array.isArray(s.checks)?s.checks:[];
  const matrix=checks.map(c=>{
   const rawCode=String(c.code||'').toUpperCase();
   const code=esc(rawCode.slice(0,8));
   const hosting=Array.isArray(c.hosting)?c.hosting:[];
   // Central blocklist checks are not hosting/agent checks: show exact RIP/RDO result.
   if ((rawCode==='RIP'||rawCode==='RDO') && hosting.some(h=>['CENTRAL','CENTRA'].includes(String(h.code||'').toUpperCase()))) {
    const h=hosting.find(x=>['CENTRAL','CENTRA'].includes(String(x.code||'').toUpperCase()));
    const rawState=String(h.status||'');
    const t=rawState==='exc'?'exc':state(rawState);
    const value=t==='healthy'?'OK':t==='outage'?'BAN':t==='exc'?'EXC':'—';
    const excluded=t==='exc';
    const cls=excluded?'excluded':t==='healthy'?'healthy':t==='outage'?'outage':'unknown';
    const shown=excluded?'EXC':value;
    return `<span class="check-group central-result"><strong>${code}</strong><span class="hosting-chip ${cls}" title="${T(excluded?'Исключено из RIP':rawCode==='RIP'?'Проверка IP по локальным спискам':'Проверка домена по локальным спискам')}"><b>${shown}</b></span></span>`;
   }
   return `<span class="check-group"><strong>${code}</strong>${hosting.map(h=>{const t=state(h.status); const symbol=t==='healthy'?'✓':t==='degraded'?'!':t==='outage'?'×':'–'; return `<span class="hosting-chip ${t}" title="${T(stateText[t])}">${esc(String(h.code||'').slice(0,6))} <b>${symbol}</b></span>`}).join('')||'<span class="hosting-chip unknown">—</span>'}</span>`;
  }).join('');
  return `<article class="service"><div class="service-head"><div><h3>${esc(s.name)}</h3><p>${esc(s.description)}</p></div><div class="service-controls"><div class="status ${current}">${T(stateText[current])}</div>${s.id!=null?`<button type="button" class="service-details-btn" data-action="details" data-id="${esc(s.id)}" aria-label="${esc(T('Details')+' — '+s.name)}">${T('Details')}</button>`:''}</div></div>${matrix?`<div class="check-matrix" aria-label="${T('Проверки по хостингам')}">${matrix}</div>`:''}<div class="timeline" aria-label="${T('История за 24 часа')}">${ticks.map((v,i)=>{const start=timelineStart+i*1800000;const end=timelineStart+(i+1)*1800000;const period=i===47?`${overviewText('Now','Сейчас')}: ${datedAt(timelineNow.getTime())}`:`${datedAt(start)} – ${datedAt(end)}`;return `<span class="tick ${state(v)}" title="${esc(period+' · '+T(stateText[state(v)]))}"></span>`}).join('')}</div><div class="axis" aria-label="${overviewText('Local time','Местное время')}">${axisLabels}</div></article>`;
 }).join('')||`<div class="empty">${overviewFilter||overviewQuery?overviewText('No matching servers','Серверы не найдены'):T('Нет активных ресурсов')}</div>`;
 const d=new Date(data.generated_at);$('updated-at').textContent=isNaN(d.getTime())?T('Данные получены'):T('Обновлено ')+d.toLocaleTimeString(window.KVNI18N?.locale()||'en-US',{hour:'2-digit',minute:'2-digit'});
 $('live-dot').className='dot ok';
}
async function refresh(){try{const r=await fetch('/ui/api/private-status',{cache:'no-store'});if(!r.ok)throw new Error('HTTP '+r.status);render(await r.json())}catch(e){$('live-dot').className='dot error';$('updated-at').textContent=T('Ошибка обновления');const banner=$('overall');if(banner){banner.className='overall unknown';banner.innerHTML=`<div class="overall-symbol">!</div><div><h2>${T('Нет связи с мониторингом')}</h2><p>${T('Не удалось получить актуальные данные')}</p></div>`;}const mark=document.querySelector('.brand-mark');if(mark){mark.dataset.status='unknown';mark.innerHTML='<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="M12 7v6m0 4h.01"/></svg>';}}}
const searchInput=$('overview-search');if(searchInput)searchInput.addEventListener('input',e=>{overviewQuery=e.target.value.trim().toLocaleLowerCase();if(lastOverview)render(lastOverview)});document.querySelectorAll('[data-overview-filter]').forEach(button=>button.addEventListener('click',()=>{overviewFilter=overviewFilter===button.dataset.overviewFilter?'':button.dataset.overviewFilter;if(lastOverview)render(lastOverview)}));
refresh();setInterval(refresh,60000);document.addEventListener('kvnradar:language', refresh);document.addEventListener('kvnradar:agents-changed', refresh);

})();

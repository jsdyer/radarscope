import{trafficHighlights,COUNTRIES,COLORS,safeURL,validate,latestPair,trimSeries,chartSegments,filterOutages,trafficCSV,ipCSV,outageCSV,parseSnapshot}from'./model.mjs';
const $=s=>document.querySelector(s),$$=s=>[...document.querySelectorAll(s)],NS='http://www.w3.org/2000/svg';let published=null,data=null,mode='published',visibleTraffic=[],visibleIP=null,visibleEvents=[],loadId=0;
function text(tag,value,cls){const e=document.createElement(tag);e.textContent=value??'';if(cls)e.className=cls;return e;}
function link(url,label){const a=text('a',label),safe=safeURL(url);if(safe){a.href=safe;a.target='_blank';a.rel='noopener noreferrer';}return a;}
function utc(value){return value&&Number.isFinite(Date.parse(value))?new Date(value).toISOString().replace('T',' ').replace(/\.\d{3}Z$/,' UTC'):'Not supplied';}
function svgEl(tag,attrs={}){const e=document.createElementNS(NS,tag);for(const[k,v]of Object.entries(attrs))e.setAttribute(k,v);return e;}
function chart(target,series,{max=1,unit='index',title='Traffic'}={}){
  const ip=unit==='percent', readout=$(ip?'#ip-readout':'#chart-readout');
  target.resize?.disconnect();
  target.replaceChildren();
  readout.textContent='';
  const jumps=$('#hours');
  if(!ip){jumps.replaceChildren();jumps.hidden=true;}
  if(!series.some(s=>s.values.some(v=>v!==null)))return false;
  const times=[...new Set(series.flatMap(s=>s.timestamps.map(Date.parse)))].sort((a,b)=>a-b);
  const xMin=times[0], xMax=times.at(-1);
  const values=series.map(s=>new Map(s.timestamps.map((t,i)=>[Date.parse(t),s.values[i]])));
  const axis=ip?'Share of this hour’s HTTP requests':'Hourly HTTP requests as a share of each country’s peak';
  const svg=svgEl('svg',{role:'img','aria-label':axis+'. Vertical scale from 0% to 100%. Time runs left to right in UTC. Gaps indicate missing data. Use the slider for hourly figures.'});
  // Keep the chosen UTC hour through changes elsewhere on the page.
  const retained=target.capture===data ? times.indexOf(target.selectedTime) : -1;
  target.capture=data;
  const slider=document.createElement('input');
  slider.type='range';slider.min=0;slider.max=times.length-1;slider.value=retained>=0?retained:slider.max;
  slider.setAttribute('aria-label',title+' · inspect an hour');
  const line=svgEl('line',{class:'cursor'});
  const dots=series.map(s=>svgEl('circle',{r:4,fill:s.color,stroke:'#12181f','stroke-width':1.5}));
  const pad=46,height=252;
  let width;
  const position=t=>pad+(width-2*pad)*(xMax===xMin ? .5 : (t-xMin)/(xMax-xMin));
  function show(i){
    slider.value=i;
    target.selectedTime=times[i];
    const t=times[i],x=position(t),labels=[utc(new Date(t).toISOString())];
    line.setAttribute('x1',x);line.setAttribute('x2',x);
    series.forEach((s,j)=>{
      const v=values[j].get(t),dot=dots[j];
      dot.style.display=v==null?'none':'';
      if(v!=null){
        dot.setAttribute('cx',x);
        dot.setAttribute('cy',height-pad-v/max*(height-2*pad));
      }
      labels.push(s.name+' '+(v==null?'missing':(100*v/max).toFixed(2)+'%'+(ip?' of requests':' of peak')));
    });
    readout.textContent=labels.join(' · ');
    slider.setAttribute('aria-valuetext',readout.textContent);
  }
  function draw(){
    const next=Math.max(200,Math.round(target.clientWidth));
    if(next===width)return;
    width=next;
    svg.replaceChildren();svg.setAttribute('viewBox',`0 0 ${width} ${height}`);
    function label(x,y,anchor,value){
      const node=svgEl('text',{x,y,'text-anchor':anchor});node.textContent=value;svg.append(node);
    }
    for(let i=0;i<=4;i++){
      const y=height-pad-i/4*(height-pad*2);
      svg.append(svgEl('line',{x1:pad,y1:y,x2:width-pad,y2:y,class:'grid'}));
      label(pad-6,y+4,'end',i*25+'%');
    }
    const ticks=xMin===xMax?[xMin]:width<510?[xMin,xMax]:[xMin,(xMin+xMax)/2,xMax];
    for(const t of ticks){
      const anchor=xMin===xMax?'middle':t===xMin?'start':t===xMax?'end':'middle';
      const at=width<290&&xMin!==xMax?(t===xMin?6:width-6):position(t);
      label(at,height-22,anchor,new Date(t).toISOString().slice(5,16).replace('T',' '));
    }
    label(width/2,height-1,'middle','Time (UTC)');
    for(const s of series){
      const {groups}=chartSegments(s.timestamps,s.values,{width,height,pad,yMax:max,xMin,xMax});
      for(const group of groups){
        if(group.length>1)svg.append(svgEl('path',{d:group.map((p,i)=>`${i?'L':'M'}${p.x.toFixed(2)},${p.y.toFixed(2)}`).join(' '),class:'series',stroke:s.color}));
        else svg.append(svgEl('circle',{cx:position(Date.parse(group[0].timestamp)),cy:group[0].y,r:3,fill:s.color}));
      }
    }
    line.setAttribute('y1',pad);line.setAttribute('y2',height-pad);
    svg.append(line,...dots);show(Number(slider.value));
  }
  function point(event){
    const box=svg.getBoundingClientRect(),x=(event.clientX-box.left)*width/box.width;
    const time=xMin+(x-pad)/(width-2*pad)*(xMax-xMin);
    const i=times.reduce((best,t,k)=>Math.abs(time-t)<Math.abs(time-times[best])?k:best,0);
    if(i!==Number(slider.value))show(i);
  }
  svg.addEventListener('pointermove',point);
  svg.addEventListener('pointerdown',point);
  slider.addEventListener('input',()=>show(Number(slider.value)));
  target.append(text('strong','↑ '+axis,'axis'),svg,slider);
  target.hidden=false;
  draw();
  if(!ip){
    const marks=trafficHighlights(series);
    function jump(label,point,unit='%'){
      const button=text('button',label);
      button.type='button';
      if (point){
        const detail=(point.value*100).toFixed(1)+unit;
        button.append(' ',text('strong',detail));
        button.title=utc(new Date(point.time).toISOString());
        button.addEventListener('click',()=>show(times.indexOf(point.time)));
      } else {
        button.disabled=true;
      }
      jumps.append(button);
    }
    const name=COUNTRIES[marks.country];
    jump(name+' high',marks.high);
    jump(name+' low',marks.low);
    const checked=$$('.countries input:checked').length;
    if(checked>1){
      const gap=checked===series.length ? marks.gap : null;
      jump(gap?'Widest gap':'No shared hours',gap,' pp');
    }
    const latest=text('button','Latest hour');
    latest.type='button';
    latest.onclick=()=>show(times.length-1);
    jumps.append(latest);
    jumps.hidden=false;
  }
  target.resize=new ResizeObserver(draw);target.resize.observe(target);
  return true;
}
function setTypeOptions(){const selected=$('#outage-type').value;$('#outage-type').replaceChildren(new Option('All event types','all'));for(const type of [...new Set(data.outages.map(e=>e.event_type).filter(Boolean))].sort())$('#outage-type').add(new Option(type,type));if([...$('#outage-type').options].some(o=>o.value===selected))$('#outage-type').value=selected;}
// Show an answer before the visitor touches the chart. The peak buttons
// use the time control but always include all available countries.
function peakHours(hours){
  const group=$('#peak-hours');
  if(group.capture===data && group.hours===hours)return;
  group.capture=data;
  group.hours=hours;
  const peaks=$('#peak-times');
  peaks.replaceChildren();
  const series=data.traffic.map(row=>trimSeries(row,['values'],hours));
  const times=series.flatMap(row=>row.timestamps.map(Date.parse));
  group.hidden=!series.some(row=>row.values.some(Number.isFinite));
  if(group.hidden)return;
  const day=t=>new Date(t).toLocaleDateString('en-GB',{timeZone:'UTC',day:'numeric',month:'short',year:'numeric'});
  const first=day(Math.min(...times)),last=day(Math.max(...times));
  $('#peak-range').textContent=(first===last?first:first+' – '+last)+' · UTC';
  for(const [code,label] of [['CA','Canada'],['US','US'],['GB','UK']]){
    const peak=trafficHighlights(series.filter(row=>row.country===code)).high;
    const button=text('button','');
    button.type='button';
    button.className='peak-'+code;
    button.append(text('span',label));
    if(peak){
      const when=new Date(peak.time);
      button.append(text('strong',when.toISOString().slice(11,16)),
        text('small',when.toLocaleDateString('en-GB',{timeZone:'UTC',day:'numeric',month:'short'})+' ↓'));
      button.setAttribute('aria-label',COUNTRIES[code]+' peak at '+utc(when.toISOString())+'. Compare this hour on the chart.');
      button.setAttribute('data-coolcode-action','');
      button.onclick=()=>{
        for(const box of $$('.countries input'))box.checked=true;
        const plot=$('#traffic-chart');
        plot.capture=data;
        plot.selectedTime=peak.time;
        render();
        plot.querySelector('input').focus({preventScroll:true});
        plot.scrollIntoView({block:'start'});
      };
    }else{
      button.disabled=true;
      button.append(text('strong','—'),text('small','No data'));
    }
    peaks.append(button);
  }
}
function render(){
  if(!data)return;const ready=data.status==='ready',hours=$('#window').value,countries=$$('.countries input:checked').map(i=>i.value);visibleTraffic=data.traffic.filter(s=>countries.includes(s.country)).map(s=>trimSeries(s,['values'],hours));const chosen=data.ip_versions.find(s=>s.country===$('#ip-country').value);visibleIP=chosen?trimSeries(chosen,['ipv4','ipv6'],hours):null;
  peakHours(hours);
  const ca=latestPair(data.traffic.find(s=>s.country==='CA')),v6=latestPair(data.ip_versions.find(s=>s.country==='CA'),'ipv6');$('#traffic-stat').textContent=ca?(ca.value*100).toFixed(1)+'%':'—';$('#traffic-time').textContent=ca?utc(ca.timestamp):'No source point available';$('#ipv6-stat').textContent=v6?v6.value.toFixed(1)+'%':'—';$('#ipv6-time').textContent=v6?utc(v6.timestamp):'No source point available';$('#outage-stat').textContent=ready?data.outages.filter(e=>e.countries.includes('CA')).length:'—';
  const stale=ready&&(Date.now()-Date.parse(data.captured_at)>2*86400000);$('#status').classList.toggle('ready',ready);$('#status').textContent=ready?`${mode==='local'?'LOCAL FILE · ':mode==='archive'?'ARCHIVED CAPTURE · ':''}${stale?'OLDER CAPTURE · ':''}Captured ${utc(data.captured_at)}. ${mode==='local'?'Local file provenance has not been verified.':stale?'Follow the source links for newer conditions.':'Saved Cloudflare Radar data. Conditions may have changed.'}`:'Awaiting the first Cloudflare Radar capture. No traffic values or outage events have been invented. You can open a saved Radar Scope JSON file below.';
  $('#compare').textContent=countries.length===3?'Canada only':'Compare all';
  const trafficPresent=chart($('#traffic-chart'),visibleTraffic.map(s=>({...s,name:COUNTRIES[s.country],color:COLORS[s.country]})),{title:'Traffic patterns'});$('#traffic-chart').hidden=!trafficPresent;$('#traffic-empty').hidden=trafficPresent;$('#traffic-empty').textContent=countries.length?'No measured traffic points are available for these countries in this saved window.':'Select at least one country to view its curve.';$('#traffic-csv').disabled=!visibleTraffic.some(s=>s.timestamps.length);$('#traffic-table').replaceChildren();for(const s of visibleTraffic)for(let i=Math.max(0,s.timestamps.length-48);i<s.timestamps.length;i++){const tr=document.createElement('tr');for(const value of[COUNTRIES[s.country],utc(s.timestamps[i]),s.values[i]===null?'Missing':(100*s.values[i]).toFixed(2)+'%',s.values[i]===null?'Missing':s.values[i].toFixed(4)])tr.append(text('td',value));$('#traffic-table').append(tr);}
  const ip4=latestPair(visibleIP,'ipv4'),ip6=latestPair(visibleIP,'ipv6');$('#ipv4-value').textContent=ip4?ip4.value.toFixed(1)+'%':'—';$('#ipv6-value').textContent=ip6?ip6.value.toFixed(1)+'%':'—';$('#ip-latest').textContent=ip4&&ip6&&ip4.timestamp===ip6.timestamp?utc(ip4.timestamp):'Latest nonmissing point for each protocol; timestamps may differ';const ipPresent=chart($('#ip-chart'),visibleIP?['ipv4','ipv6'].map(k=>({timestamps:visibleIP.timestamps,values:visibleIP[k],name:k.replace('ip','IP'),color:COLORS[k]})):[],{max:100,unit:'percent',title:'IP version shares'});$('#ip-chart').hidden=!ipPresent;$('#ip-empty').hidden=ipPresent;$('#ip-csv').disabled=!visibleIP?.timestamps.length;
  visibleEvents=filterOutages(data,{country:$('#outage-country').value,query:$('#outage-query').value,type:$('#outage-type').value});$('#event-count').textContent=ready?`${visibleEvents.length} matching ${visibleEvents.length===1?'event':'events'} in saved feed`:'No event capture available';$('#events').replaceChildren();for(const e of visibleEvents){const article=text('article','','event'),timing=document.createElement('div'),start=text('time',utc(e.start_at));start.dateTime=e.start_at;timing.append(start,text('span',e.end_at?'Ended '+utc(e.end_at):'End time not supplied','end'));const content=document.createElement('div');content.append(text('p',e.description||'No description supplied','event-title'));const tags=text('div','','tags');for(const t of[...e.countries.map(c=>COUNTRIES[c]||c),e.event_type,e.scope].filter(Boolean))tags.append(text('span',t,'tag'));content.append(tags);const details=[e.cause&&'Cause: '+e.cause,e.outage_type&&'Type: '+e.outage_type,e.asns.length&&'ASNs: '+e.asns.join(', ')].filter(Boolean);if(details.length)content.append(text('p',details.join(' · '),'metadata'));article.append(timing,content,link(e.source_url,'Source event ↗'));$('#events').append(article);}
  $('#outage-empty').hidden=visibleEvents.length>0;$('#outage-empty').textContent=ready?'No events match this view in the saved source feed. Try another country, event type, or search. This does not establish that no outages occurred.':'The event list will appear after a successful source capture. There are no demonstration events in this view.';$('#outage-csv').disabled=!visibleEvents.length;$('#snapshot-json').disabled=!ready;$('#restore').hidden=mode==='published';$('#captured').textContent=utc(data.captured_at);$('#checked').textContent=utc(data.checked_at);$('#coverage').textContent=typeof data.coverage==='string'?data.coverage:JSON.stringify(data.coverage||{});$('#warnings').replaceChildren();for(const warning of data.warnings||[])$('#warnings').append(text('li',typeof warning==='string'?warning:JSON.stringify(warning)));$('#sources').replaceChildren();for(const s of data.sources||[]){const url=s.url||s.source_url;if(!safeURL(url))continue;const li=document.createElement('li');li.append(link(url,s.label||s.name||url));if(s.retrieved_at)li.append(text('span',' · '+utc(s.retrieved_at)));const meta=s.meta||s.metadata||s.parameters;if(meta)li.append(text('p',JSON.stringify(meta)));$('#sources').append(li);}
  for(const [kind,items] of [['Traffic',data.traffic],['IP versions',data.ip_versions]])for(const s of items){const li=document.createElement('li');li.append(link(s.source_url||'https://radar.cloudflare.com/',`${kind} · ${COUNTRIES[s.country]}`));const range=s.date_range;li.append(text('p',`Normalization: ${s.normalization} · Aggregation: ${s.aggregation||'not supplied'} · Source updated: ${utc(s.last_updated)}${range?' · Range: '+JSON.stringify(range):''}`));$('#sources').append(li);}
}
function download(name,body,type){const url=URL.createObjectURL(new Blob([body],{type}));const a=document.createElement('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
function restore(){if(!published)return;loadId++;data=published;mode='published';$('#snapshot').value='current';$('#import-status').textContent='Restored the latest published capture.';setTypeOptions();render();}
$('#compare').addEventListener('click',()=>{
  const all=$$('.countries input:checked').length===3;
  for(const box of $$('.countries input'))box.checked=!all||box.value==='CA';
  render();
});
for(const input of $$('.countries input'))input.addEventListener('change',render);for(const id of['window','ip-country','outage-query','outage-country','outage-type'])$('#'+id).addEventListener('input',render);$('#outage-filters').addEventListener('submit',e=>e.preventDefault());$('#reset-events').addEventListener('click',()=>{$('#outage-filters').reset();render();});$('#restore').addEventListener('click',restore);
$('#traffic-csv').addEventListener('click',()=>download('radarscope-traffic.csv',trafficCSV(visibleTraffic,data.captured_at),'text/csv;charset=utf-8'));$('#ip-csv').addEventListener('click',()=>download('radarscope-ip-shares.csv',ipCSV(visibleIP,data.captured_at),'text/csv;charset=utf-8'));$('#outage-csv').addEventListener('click',()=>download('radarscope-outages.csv',outageCSV(visibleEvents,data.captured_at),'text/csv;charset=utf-8'));$('#snapshot-json').addEventListener('click',()=>download('radarscope-snapshot.json',JSON.stringify(data,null,2),'application/json'));
$('#import-file').addEventListener('change',async e=>{const file=e.target.files[0];if(!file)return;const request=++loadId;try{if(file.size>8_000_000)throw Error('Choose a JSON file smaller than 8 MB.');const candidate=parseSnapshot(await file.text());if(request!==loadId)return;data=candidate;mode='local';setTypeOptions();$('#import-status').textContent=`Opened ${file.name} locally. Nothing was uploaded.`;render();}catch(error){$('#import-status').textContent='Could not open file: '+error.message;}e.target.value='';});
$('#snapshot').addEventListener('change',async()=>{if($('#snapshot').value==='current'){restore();return;}const file=$('#snapshot').value;if(!/^archive\/(?:\d{4}-\d{2}\/)?[A-Za-z0-9_.-]+\.json$/.test(file))return;const request=++loadId;try{$('#import-status').textContent='Loading the selected saved capture…';const response=await fetch('./'+file);if(!response.ok)throw Error('Snapshot could not be loaded.');const candidate=validate(await response.json());if(request!==loadId)return;data=candidate;mode='archive';setTypeOptions();$('#import-status').textContent='Opened the archived capture. Charts and events now use its saved window.';render();}catch(error){$('#import-status').textContent=error.message;}});
try{const response=await fetch('./data/current.json');if(!response.ok)throw Error('Capture unavailable');published=validate(await response.json());data=published;setTypeOptions();render();}catch{$('#status').textContent='The saved capture could not be loaded. Open a Radar Scope JSON file below, or follow the source links.';$('#event-count').textContent='Data unavailable';}
try{const response=await fetch('./data/history.json');if(response.ok){const history=await response.json();for(const h of history.slice().reverse()){if(!/^archive\/(?:\d{4}-\d{2}\/)?[A-Za-z0-9_.-]+\.json$/.test(h.file)||!Number.isFinite(Date.parse(h.captured_at)))continue;$('#snapshot').add(new Option(utc(h.captured_at),h.file));}}}catch{$('#import-status').textContent='The capture archive could not be loaded. The current capture remains available.';}

try{const response=await fetch('./data/build.json');const build=await response.json();$('#built').textContent=utc(build.built_at);}catch{$('#built').textContent='Not supplied';}

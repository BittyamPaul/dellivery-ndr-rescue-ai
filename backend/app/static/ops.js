import {$,element,pretty,time,api,transcript} from './common.js';
let token=sessionStorage.getItem('ndr-ops')||'',selected='',offset=0,busy=false,revision=0,detailRevision=0,limit=20;
const filterKeys=['state','reason','language','brand','owner','tenant'];
const params=()=>new URLSearchParams(filterKeys.filter(x=>$(x).value).map(x=>[x,$(x).value]));
const auth=(path,method='GET',body)=>api(path,token,method,body);
function fail(e){$('error').textContent=e.message}
function lock(){token='';sessionStorage.removeItem('ndr-ops');$('login').hidden=false;$('dashboard').hidden=true;$('logout').hidden=true;$('live').textContent='Locked';$('token').value='';selected='';$('voice-panel').open=false;$('voice-to').value='';$('voice-consent').checked=false;$('voice-result').textContent='';$('brand-config').open=false;$('policy-brand').replaceChildren(element('option','Select a brand'));$('policy-result').textContent='';$('messages').replaceChildren();$('queue-list').replaceChildren();$('timeline').replaceChildren();$('operations').replaceChildren();$('link').value='';$('link-box').hidden=true;$('selected').hidden=true;$('empty').hidden=false;++revision;++detailRevision}
function options(id,list){let current=$(id).value;const first=$(id).firstElementChild;$(id).replaceChildren(first);for(const value of list){const o=element('option',id==='tenant'?value.slice(0,8):pretty(value));o.value=value;$(id).append(o)}$(id).value=current}
function metrics(d){
 const vals=[['Contacted',d.contacted,'Opening created'],['Resolved',d.resolved,'Confirmed TMS outcome'],['Rescued',d.rescued_pct+'%','Confirmed recovery / contacted'],['Median time',d.median_resolution_minutes===null?'—':d.median_resolution_minutes+'m','To confirmed action'],['Human queue',d.awaiting_human,'Awaiting specialist']];
 $('kpis').replaceChildren(...vals.map(([label,value,note])=>{let card=element('div','','card kpi');card.append(element('span',label,'muted'),element('strong',String(value)),element('small',note));return card}));
}
async function reload(){
 if(!token||busy)return;const my=++revision;const q=params(),p=new URLSearchParams(q);p.set('offset',offset);p.set('limit',limit);
 try{
  const [data,m]=await Promise.all([auth('/api/admin/conversations?'+p),auth('/api/admin/metrics?'+q)]);
  if(my!==revision)return;
  $('login').hidden=true;$('dashboard').hidden=false;$('logout').hidden=false;$('live').textContent='● Live · '+new Date().toLocaleTimeString();$('error').textContent='';
  for(const key of filterKeys.filter(x=>x!=='owner'))options(key,data.filters[key]||[]);
  metrics(m);$('count').textContent=data.total+' matching conversations';
  $('queue-list').replaceChildren(...data.items.map(r=>{const b=element('button','','queue-item'+(r.id===selected?' selected':''));const top=element('div','','queue-top');top.append(element('strong',r.shipment_ref),element('span',pretty(r.state),'badge'));b.append(top,element('p',pretty(r.reason)),element('small',pretty(r.language)+' · '+pretty(r.owner)+' · '+(r.brand||'Unbranded')));b.addEventListener('click',()=>{selected=r.id;$('voice-panel').open=false;$('voice-to').value='';$('voice-consent').checked=false;$('voice-result').textContent='';$('link-box').hidden=true;$('link').value='';$('reply-text').value='';show();reload()});return b}));
  if(!data.items.length)$('queue-list').append(element('p','No conversations match. Import a sandbox queue below.','empty'));
  $('prev').disabled=offset===0;$('next').disabled=offset+limit>=data.total;
  if(selected)show();
 }catch(e){if(my!==revision)return;if($('dashboard').hidden){$('login-error').textContent=e.message;sessionStorage.removeItem('ndr-ops');token=''}else fail(e)}
}
async function show(){
 if(!selected||!token||busy)return;const id=selected,my=++detailRevision;
 try{
 const [d,t]=await Promise.all([auth('/api/admin/conversations/'+id),auth('/api/admin/conversations/'+id+'/timeline')]);
 if(my!==detailRevision||id!==selected)return;
 $('empty').hidden=true;$('selected').hidden=false;$('detail-title').textContent='Shipment '+d.shipment_ref;$('detail-meta').textContent=pretty(d.reason)+' · '+pretty(d.language)+' · '+(d.brand||'Unbranded');
 $('badge').textContent=pretty(d.state)+' / '+pretty(d.owner);transcript($('messages'),d.messages);
 const terminal=['OPTED_OUT','RESOLVED','RTO_CONFIRMED','CLOSED_NO_ACTION'].includes(d.state)||d.suppressed;
 $('invite').disabled=d.suppressed;$('takeover').disabled=terminal||d.owner==='human';$('release').disabled=terminal||d.owner!=='human'||d.operations.some(x=>['QUEUED','DISPATCHING','UNKNOWN','NEEDS_REVIEW'].includes(x.status));
 $('reply-send').disabled=$('reply-text').disabled=terminal||d.owner!=='human';
 $('timeline').replaceChildren(...t.events.map(r=>{const li=element('li');li.append(element('strong',pretty(r.kind)),element('small',time(r.created)+(r.detail?' · '+r.detail:'')));return li}));
 $('operations').replaceChildren(...d.operations.map(r=>element('p',pretty(r.action)+' · '+pretty(r.status)+(r.error?' · '+pretty(r.error):''),'ledger')));if(!d.operations.length)$('operations').append(element('p','No TMS actions yet.','muted'));
 }catch(e){if(id===selected)fail(e)}
}
$('login-form').onsubmit=e=>{e.preventDefault();token=$('token').value.trim();sessionStorage.setItem('ndr-ops',token);$('token').value='';reload()};
$('logout').onclick=lock;$('refresh').onclick=reload;
for(const key of filterKeys)$(key).onchange=()=>{offset=0;reload()};
$('prev').onclick=()=>{offset=Math.max(0,offset-limit);reload()};$('next').onclick=()=>{offset+=limit;reload()};
async function action(name,body){if(busy||!selected)return;busy=true;++detailRevision;++revision;const id=selected;
 try{const result=await auth('/api/admin/conversations/'+id+'/'+name,'POST',body);if(id===selected&&name==='invite'){const link=new URL(result.url,location.origin).href;$('link').value=link;$('open-chat').href=link;$('link-box').hidden=false}if(name==='reply')$('reply-text').value=''}
 catch(e){fail(e)}finally{busy=false;await show();reload()}}
$('invite').onclick=()=>action('invite');$('takeover').onclick=()=>action('takeover');$('release').onclick=()=>action('release');
$('copy').onclick=async()=>{try{await navigator.clipboard.writeText($('link').value);$('copy').textContent='Copied'}catch{$('link').select()}};
$('reply').onsubmit=e=>{e.preventDefault();const text=$('reply-text').value.trim();if(text)action('reply',{text})};
async function utility(name,body){
 try{const d=await auth('/api/admin/'+name,'POST',body);$('utility-result').textContent=JSON.stringify(d);reload()}catch(e){fail(e)}}
$('poll-form').onsubmit=e=>{e.preventDefault();const key=$('tms-key').value;$('tms-key').value='';utility('poll',{tms_api_key:key,max_pages:2})};
$('reminders').onclick=()=>utility('reminders');$('recover').onclick=()=>utility('recover');
if(token)reload();setInterval(reload,5000);

let brandRows=[];
function selectedBrand(){return brandRows[Number($('policy-brand').value)-1]||null}
function checked(id){return Array.from($(id).querySelectorAll('input:checked')).map(x=>x.value)}
function choices(id,list,checkedValues){
 $(id).replaceChildren(...list.map(value=>{const l=element('label');const i=element('input');i.type='checkbox';i.value=value;i.checked=checkedValues.includes(value);l.append(i,element('span',pretty(value)));return l}));
}
function languageOptions(preferred){
 const values=checked('policy-languages');$('policy-default').replaceChildren(...values.map(v=>{const o=element('option',v);o.value=v;return o}));$('policy-default').value=values.includes(preferred)?preferred:(values[0]||'');
}
function fillPolicy(){
 const r=selectedBrand();$('policy-save').disabled=!r;if(!r)return;
 $('policy-tone').value=r.tone;choices('policy-languages',['English','Hindi','Hinglish','Tamil'],r.languages);
 choices('policy-actions',['REATTEMPT','ADDRESS','PREPAID','RTO'],r.allowed_actions);
 languageOptions(r.default_language);$('policy-result').textContent=r.revision?'Saved revision '+r.revision:'Default policy (not customized)';
}
async function loadPolicies(){
 if(!token)return;
 try{const current=selectedBrand();const data=await auth('/api/admin/brand-policies');brandRows=data.items;$('policy-brand').replaceChildren(element('option','Select a brand'));$('policy-brand').firstChild.value='';
 brandRows.forEach((r,i)=>{const o=element('option',r.brand+' · '+r.tenant.slice(0,8));o.value=String(i+1);$('policy-brand').append(o)});
 if(current){const index=brandRows.findIndex(r=>r.tenant===current.tenant&&r.brand===current.brand);if(index>=0)$('policy-brand').value=String(index+1)}
 fillPolicy();
 }catch(e){$('policy-result').textContent=e.message}
}
$('brand-config').ontoggle=()=>{if($('brand-config').open)loadPolicies()};
$('policy-brand').onchange=fillPolicy;
$('policy-languages').onchange=()=>languageOptions($('policy-default').value);
$('policy-form').onsubmit=async e=>{
 e.preventDefault();const r=selectedBrand();if(!r)return;
 $('policy-save').disabled=true;
 try{const result=await auth('/api/admin/brand-policies','PUT',{tenant:r.tenant,brand:r.brand,tone:$('policy-tone').value,languages:checked('policy-languages'),default_language:$('policy-default').value,allowed_actions:checked('policy-actions')});Object.assign(r,result);fillPolicy();$('policy-result').textContent='Saved brand policy · revision '+result.revision;
 }catch(e){$('policy-result').textContent=e.message}finally{$('policy-save').disabled=false}
};

let voiceBusy=false;
async function refreshVoice(){
 if(!selected||!token||voiceBusy||!$('voice-panel').open)return;
 const id=selected;
 try{
 const [cfg,data]=await Promise.all([auth('/api/admin/voice/config'),auth('/api/admin/voice/calls/'+id)]);
 if(id!==selected)return;
 $('voice-status').textContent=!cfg.enabled?'Voice disabled; configure telephony credentials and HTTPS callback privately.':data.call?'Call status: '+pretty(data.call.status)+' · '+pretty(data.call.stage):'Test-only. The recipient must expressly consent; only one call attempt per synthetic case.';
 $('voice-start').disabled=!cfg.enabled||Boolean(data.call);
 }catch(e){$('voice-result').textContent=e.message;$('voice-start').disabled=true}
}
$('voice-panel').ontoggle=()=>{if($('voice-panel').open)refreshVoice()};
$('voice-form').onsubmit=async e=>{
 e.preventDefault();if(voiceBusy||!selected)return;
 const id=selected;voiceBusy=true;$('voice-start').disabled=true;
 const to=$('voice-to').value.trim();$('voice-to').value='';
 try{const r=await auth('/api/admin/voice/calls','POST',{conversation_id:id,to,consent_confirmed:$('voice-consent').checked});$('voice-result').textContent='Provider dispatch: '+pretty(r.status)+'. This does not confirm that a phone was answered.'}
 catch(e){$('voice-result').textContent=e.message}
 finally{voiceBusy=false;$('voice-consent').checked=false;refreshVoice()}
};
setInterval(refreshVoice,5000);

export const $ = id => document.getElementById(id);
export function element(tag, text='', cls='') {
  const n=document.createElement(tag); n.textContent=text; if(cls)n.className=cls; return n;
}
export function pretty(s){return (s||'—').replaceAll('_',' ').toLowerCase().replace(/\b\w/g,c=>c.toUpperCase())}
export function time(n){return new Date(n*1000).toLocaleString([], {dateStyle:'short',timeStyle:'short'})}
export async function api(path,token,method='GET',body) {
  const headers={'Authorization':'Bearer '+token};
  if(body!==undefined)headers['Content-Type']='application/json';
  const r=await fetch(path,{method,headers,body:body===undefined?undefined:JSON.stringify(body),cache:'no-store'});
  const d=await r.json().catch(()=>({detail:'Unexpected server reply'}));
  if(!r.ok)throw new Error(d.detail||'Request failed');
  return d;
}
export function transcript(container,messages) {
  const near=container.scrollHeight-container.scrollTop-container.clientHeight<75;
  container.replaceChildren();
  for(const m of messages){
    const bubble=element('article','', 'bubble '+(m.sender==='customer'?'customer':m.sender==='human'?'human':'agent'));
    bubble.append(element('small',m.sender==='customer'?'Customer':m.sender==='human'?'Support specialist':'Rescue assistant'),element('p',m.text),element('time',time(m.created)));
    container.append(bubble);
  }
  if(near)container.scrollTop=container.scrollHeight;
}

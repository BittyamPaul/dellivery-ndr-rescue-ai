import {$,api,pretty,transcript} from './common.js';
let token=location.hash.slice(1)||sessionStorage.getItem('ndr-chat')||'', busy=false, closed=false, serial=0;
if(location.hash){sessionStorage.setItem('ndr-chat',token);history.replaceState(null,'',location.pathname)}
async function refresh(){
  if(!token){$('status').textContent='Link required';$('error').textContent='Ask your delivery support team for a private chat link.';return;}
  if(busy)return;
  const mine=++serial;
  try{const d=await api('/api/chat',token);if(mine===serial)render(d)}
  catch(e){if(mine===serial){$('error').textContent=e.message;$('status').textContent='Unable to connect';$('submit').disabled=true;$('text').disabled=true}}
}
function render(d){
  $('error').textContent='';closed=d.suppressed||['OPTED_OUT','RESOLVED','RTO_CONFIRMED','CLOSED_NO_ACTION'].includes(d.state);
  $('status').textContent=d.suppressed?'Opted out':d.owner==='human'?'Connected to a support specialist':pretty(d.state);
  $('note').textContent=d.suppressed?'You have opted out. No further outreach will be sent.':'Your conversation is private. Type STOP to opt out anytime.';
  transcript($('messages'),d.messages);
  // Even after resolution a customer may opt out; the backend treats other messages as closed.
  $('text').disabled=busy||d.suppressed;$('submit').disabled=busy||d.suppressed;
  $('text').placeholder=closed&&!d.suppressed?'Conversation closed. Type STOP to opt out.':'Type a message…';
}
$('send').addEventListener('submit',async e=>{
  e.preventDefault();const text=$('text').value.trim();if(!text||busy)return;busy=true;++serial;$('submit').disabled=true;$('text').disabled=true;
  try{const d=await api('/api/chat/messages',token,'POST',{text});$('text').value='';busy=false;render(d);$('messages').scrollTop=$('messages').scrollHeight}
  catch(e){busy=false;$('error').textContent=e.message;$('submit').disabled=false;$('text').disabled=false}
});
refresh();setInterval(refresh,4000);

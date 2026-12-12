/* Shared drawing helpers for every report page but nekzali and rouse_spawns.
 * page.with_shared() puts this where a template's main <script> says
 * __SHARED_JS__. A page that needs a different txt() may declare its own
 * after it (coiled_altar does: left-aligned by default). */
const NS='http://www.w3.org/2000/svg';
function mk(p,t,a){const e=document.createElementNS(NS,t);for(const k in a)e.setAttribute(k,a[k]);p.appendChild(e);return e;}
function txt(p,x,y,s,o={}){const e=mk(p,'text',Object.assign({x,y,fill:o.fill||'var(--muted)','font-size':o.size||11,
  'font-family':'IBM Plex Mono, monospace','text-anchor':o.anchor||'middle'},o.attr||{}));e.textContent=s;return e;}
const esc=s=>String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
/* the tooltip: follows the pointer, flips left or up at the window's edge. Mouse
   events, not pointer ones: a tap on a phone sends them too, and the tip stays up */
const tip=document.getElementById('tip');
function hook(el,html){
  el.addEventListener('mousemove',ev=>{tip.innerHTML=html;tip.style.opacity=1;
    const w=tip.offsetWidth;let x=ev.clientX+14;if(x+w>innerWidth-8)x=ev.clientX-w-14;
    const hh=tip.offsetHeight;let y=ev.clientY+14;if(y+hh>innerHeight-8)y=Math.max(8,ev.clientY-hh-14);
    tip.style.left=x+'px';tip.style.top=y+'px';});
  el.addEventListener('mouseleave',()=>tip.style.opacity=0);
}

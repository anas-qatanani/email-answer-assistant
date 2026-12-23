function route(r,b){ // same rule as assistant.route() + the draft check in run.py
 const s=r.sort, top=r.hits[0]?.score??0, d=r.draft||{};
 if(s.confidence<b) return ["person",`sorter unsure (${s.confidence.toFixed(2)})`];
 if(s.kind==="other") return ["skip","not a customer email"];
 if((s.wants_person??0)>=0.5) return ["person","asks for a person"];
 if(s.kind==="complaint") return ["person","complaint: a person replies"];
 if(s.kind==="order") return ["order","goes to the order flow (email -> sheet)"];
 if(top<MIN_MATCH) return ["person",`no document matches well (${top.toFixed(2)})`];
 if(!d.found) return ["person","documents do not answer it"];
 if((d.grounded??0)<0.5) return ["person",`draft check failed (${(d.grounded??0).toFixed(2)})`];
 return ["draft","draft ready for a person to send"];
}
const reviews=new Map();
const MIN_MATCH=.4, runs=window.RUNS.runs;
const names={all:'All emails',draft:'Draft',person:'Human review',order:'Order',skip:'Skipped'};
const el=id=>document.getElementById(id);
const esc=value=>String(value).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
const pct=n=>Math.round(n*100)+'%';
let current=runs[0], visible=[], filter='all';
const decision=x=>route(x.result, Number(el('threshold').value));
const badge=a=>`<span class="badge ${a}">${names[a]}</span>`;
function update(){
  const counts={all:runs.length,draft:0,order:0,skip:0,person:0};
  let errors=0, correct=0;
  for(const x of runs){
    const [a]=decision(x);
    counts[a]++;
    if(a===x.result.want) correct++;
    else if(a!=='person') errors++;
  }
  el('filter').innerHTML=Object.entries(names).map(([k,n])=>`<option value="${k}">${n} (${counts[k]})</option>`).join('');
  el('filter').value=filter;
  el('summary').innerHTML=`<b>${counts.all-counts.person}</b> handled &nbsp;·&nbsp; <b>${counts.person}</b> for review &nbsp;·&nbsp; <b>${errors}</b> errors in handled routes`;
  el('bar').style.setProperty('--split',pct(counts.person/counts.all));
  el('metrics').textContent=`${counts.draft} drafts, ${counts.order} orders, ${counts.skip} skipped and ${counts.person} routed to people. Across all four routes, ${correct} of 100 decisions matched the test labels. The expected source was retrieved in 38 of 42 source tests.`;
  const q=el('search').value.toLowerCase().trim();
  visible=runs.filter(x=>(filter==='all'||decision(x)[0]===filter)&&[x.email.frm,x.email.subj,x.email.body].some(s=>s.toLowerCase().includes(q)));
  if(!visible.includes(current)) current=visible[0];
  el('list').innerHTML=visible.map((x,i)=>`<button class="mail" data-index="${i}"><span class="row"><strong>${esc(x.email.frm.split(',')[0])}</strong>${badge(decision(x)[0])}</span><span class="subject">${esc(x.email.subj)}</span></button>`).join('')||'<p>No matching messages.</p>';
  el('list').scrollTop=0;
  show(false);
}
function show(moved){
  const panel=el('detail'), index=visible.indexOf(current);
  if(!current){panel.innerHTML='<button data-reset>Clear search and filters</button>';return}
  const mail=el('list').children[index];
  el('list').querySelector('[aria-current]')?.removeAttribute('aria-current');
  mail.setAttribute('aria-current','true');
  if(mail.offsetTop<el('list').scrollTop||mail.offsetTop+mail.offsetHeight>el('list').scrollTop+el('list').clientHeight) el('list').scrollTop=mail.offsetTop;
  const {email:e,result:r}=current, [a,why]=decision(current), d=r.draft;
  const sources=r.hits.map(h=>`<details><summary>${esc(h.id.split('#').pop().replaceAll('-',' '))} <small>${d?.used?.includes(h.id)?'Cited · ':''}${h.score.toFixed(2)} match</small></summary><p class="copy">${esc(h.text.replace(/^#+ [^\n]*\n/,''))}</p></details>`).join('');
  panel.innerHTML=`
    <div class="row"><span class="label">Message ${index+1} of ${visible.length}</span>
    <div><button data-step="-1" aria-label="Previous message" ${index===0?'disabled':''}>←</button> <button data-step="1" aria-label="Next message" ${index===visible.length-1?'disabled':''}>→</button></div></div>
    <h2>${esc(e.subj)}</h2><div class="sender">${esc(e.frm)} · ${e.lang==='sv'?'Swedish':'English'}</div>
    <p class="copy" lang="${e.lang}">${esc(e.body)}</p>
    <section class="response ${a}"><div class="row">${badge(a)}<span>${esc(r.sort.kind)} · ${pct(r.sort.confidence)} confidence</span></div>
    ${a==='draft'?`<p class="copy" lang="${e.lang}">${esc(d.draft)}</p><small>Check against sources · ${pct(d.grounded)} model confidence</small>`:`<p>${esc(why.charAt(0).toUpperCase()+why.slice(1))}.</p>`}
    ${a==='draft'?`<div class="review">${reviews.has(e.id)?`<strong>${reviews.get(e.id)}</strong> <button data-review="undo">Undo</button>`:'<button data-review="approve">Approve draft</button> <button data-review="flag">Flag for review</button>'} <small>Practice only. Nothing is sent.</small></div>`:''}
    </section>
    ${sources?`<h3>Source documents</h3>${sources}`:''}
    <details><summary>Decision details</summary><p>Classification confidence: ${pct(r.sort.confidence)}. Minimum: ${pct(+el('threshold').value)}. Expected route: ${names[r.want]}. Recorded model time: ${Object.values(r.seconds).reduce((a,b)=>a+b,0).toFixed(1)} s.</p></details>`;
  panel.scrollTop=0;
  if(moved){
    panel.focus({preventScroll:true});
    if(matchMedia('(max-width:760px)').matches) panel.scrollIntoView({block:'start'});
  }
}
el('detail').onclick=event=>{
  const button=event.target.closest('button');
  if(!button)return;
  if(button.dataset.review){
    const action=button.dataset.review;
    if(action==='undo') reviews.delete(current.email.id);
    else reviews.set(current.email.id,action==='approve'?'Draft approved':'Flagged for review');
    const scroll=el('detail').scrollTop;
    const opened=[...el('detail').querySelectorAll('details')].map(d=>d.open);
    show(false);
    el('detail').querySelectorAll('details').forEach((d,i)=>d.open=opened[i]);
    el('detail').scrollTop=scroll;
    el('detail').querySelector('[data-review]').focus({preventScroll:true});
    return;
  }
  if(button.hasAttribute('data-reset')){filter='all';el('search').value='';update();el('search').focus();return}
  current=visible[visible.indexOf(current)+Number(button.dataset.step)];show(true);
  if(button.dataset.step) el('detail').querySelector('[data-step="'+button.dataset.step+'"]:not(:disabled)')?.focus({preventScroll:true});
};
el('list').onclick=event=>{
 const item=event.target.closest('button');
 if(item){current=visible[Number(item.dataset.index)];show(true)}
};
el('theme').onclick=()=>{el('theme').textContent=document.body.classList.toggle('dark')?'Light':'Dark'};
el('filter').onchange=e=>{filter=e.target.value;update()};
el('threshold').onchange=el('search').oninput=update;
update();

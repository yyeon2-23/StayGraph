import { createGraphEditor } from "/static/graph-editor.js";
const $ = (id) => document.getElementById(id);
const esc = (value) => String(value ?? '').replace(/[&<>"']/g, (c) => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const won = (n) => new Intl.NumberFormat('ko-KR').format(n);
const previewPhotos = ['premier-room.webp','hero-room.webp','250818-1-1920-mai-GLOBAL.webp'];
const sources = {hotel:'롯데호텔', members:'롯데멤버스', shopping:'롯데ON', world:'롯데월드'};
const state = {scenarios:[], selected:null, result:null, ontology:null, validated:null, samples:null, sequence:0};
const editor = createGraphEditor(document.getElementById("ontology-editor"), {api, toast, esc});
let toastTimer;
function toast(message, error=false) { $('toast').textContent=message; $('toast').className=error?'error':''; $('toast').hidden=false; clearTimeout(toastTimer); toastTimer=setTimeout(()=>$('toast').hidden=true, 5000); }
async function api(path, options={}) {
  const response = await fetch(path, {headers:{'Content-Type':'application/json'}, ...options});
  const data = await response.json();
  if (!response.ok) { const detail=data.detail; throw new Error(Array.isArray(detail)?detail.map(x=>`${x.loc.slice(1).join('.')}: ${x.msg}`).join(' / '):detail||'요청을 처리하지 못했습니다.'); }
  return data;
}
function guard(fn) { return async (...args)=>{try {await fn(...args);} catch(e) {toast(e.message,true);} }; }
function setTab(name) {
  document.querySelectorAll('.tab-page').forEach(el=>el.classList.toggle('active',el.id===name));
  document.querySelectorAll('[data-tab]').forEach(el=>{el.classList.toggle('active',el.dataset.tab===name);el.setAttribute('aria-pressed',String(el.dataset.tab===name));});
  $('page-title').textContent={recommend:'맞춤 추천',data:'데이터 통합',ontology:'온톨로지 관리',evaluation:'모델 평가'}[name];
  if(name==='ontology') return loadOntology();
  if(name==='data') return loadSamples();
  if(name==='evaluation') return loadEvaluation();
}
document.querySelectorAll('[data-tab]').forEach(el=>el.addEventListener('click',guard(()=>setTab(el.dataset.tab))));
$('source-toggles').innerHTML=Object.entries(sources).map(([key,label])=>`<label><input type="checkbox" value="${key}" checked>${label}</label>`).join('');
$('ingest-source').innerHTML=Object.entries(sources).map(([key,label])=>`<option value="${key}">${label}</option>`).join('');

function syncPet() { const active=$('pet').value==='yes'; $('pet-details').hidden=!active; }
$('pet').addEventListener('change',syncPet);
function selectScenario(scenario) {
  state.selected=scenario;
  const c=scenario.request.context;
  for(const [id,value] of Object.entries({'check-in':c.check_in,'check-out':c.check_out,region:c.region,adults:c.adults,children:c.children,budget:c.budget_per_night,purpose:c.purpose,pet:'unknown',ranking:'hybrid'})) $(id).value=value;
  $('pet-weight').value=''; $('pet-count').value=''; $('aggregate').checked=false;
  document.querySelectorAll('#source-toggles input').forEach(el=>el.checked=scenario.request.enabled_sources.includes(el.value));
  document.querySelectorAll('.scenario').forEach(el=>el.classList.toggle('selected',el.dataset.id===scenario.id));
  syncPet();
  return recommend();
}
function currentRequest() {
  return {
    guest_key:state.selected.request.guest_key,
    context:{check_in:$('check-in').value,check_out:$('check-out').value,region:$('region').value,adults:Number($('adults').value),children:Number($('children').value),budget_per_night:Number($('budget').value),purpose:$('purpose').value,preferences:[],pet_attending:$('pet').value==='unknown'?null:$('pet').value==='yes',pet_weight_kg:$('pet').value==='yes'&&$('pet-weight').value?Number($('pet-weight').value):null,pet_count:$('pet').value==='yes'&&$('pet-count').value?Number($('pet-count').value):null},
    enabled_sources:[...document.querySelectorAll('#source-toggles input:checked')].map(el=>el.value),ranking:$('ranking').value,top_k:3,use_aggregate_prior:$('aggregate').checked
  };
}
async function recommend() {
  const sequence=++state.sequence;
  $('recommend-button').disabled=true; $('recommend-button').textContent='추천을 계산하고 있습니다…'; $('results-area').classList.add('loading');
  try {
    const result=await api('/api/recommend',{method:'POST',body:JSON.stringify(currentRequest())});
    if(sequence!==state.sequence) return;
    state.result=result; renderResult(result);
  } finally {
    if(sequence===state.sequence) {$('recommend-button').disabled=false; $('recommend-button').innerHTML='맞춤 추천 실행 <span>↗</span>'; $('results-area').classList.remove('loading');}
  }
}
$('booking-form').addEventListener('submit',guard(async event=>{event.preventDefault();await recommend();}));
$('booking-form').addEventListener('change',()=>{if(state.result) $('model-note').textContent='조건이 변경되었습니다. 맞춤 추천 실행을 눌러 결과를 갱신하세요.';});
$('sources-none').addEventListener('click',guard(async()=>{document.querySelectorAll('#source-toggles input').forEach(el=>el.checked=false);await recommend();}));

function renderResult(r) {
  const p=r.pipeline;
  $('metrics').innerHTML=[['활성 데이터 출처',p.active_sources,'/ 4'],['통합 이벤트',p.normalized_events,'건'],['조건 통과 후보',p.eligible_count,`/ ${p.catalog_count}`],['추천 처리 시간',Math.round(r.latency_ms),'ms']].map(([label,value,unit])=>`<div class="metric"><span>${label}</span><strong>${value}<small>${unit}</small></strong></div>`).join('');
  renderGraph(r.graph);
  $('result-count').textContent=`${r.recommendations.length}`;
  const name={hybrid:'관계형 GNN + 콘텐츠',content:'콘텐츠 기반',popularity:'인기순 기준선'}[r.model.name];
  $('model-note').textContent=`${name} · 온톨로지 v${r.ontology_version}${r.model.fallback_reason?' · '+r.model.fallback_reason:''} · 경로는 입력 근거이며 점수의 인과적 기여도가 아닙니다.`;
  $('question-area').innerHTML=r.questions.map(q=>`<div class="question"><b>${esc(q.text)}</b><p>${esc(q.reason)}</p>${q.id==='pet_attending'?'<div class="question-actions"><button data-pet-answer="yes">네, 함께 가요</button><button data-pet-answer="no">아니요</button></div>':''}</div>`).join('');
  document.querySelectorAll('[data-pet-answer]').forEach(el=>el.addEventListener('click',guard(async()=>{$('pet').value=el.dataset.petAnswer;syncPet();if(el.dataset.petAnswer==='no') await recommend();else {$('pet-weight').focus();toast('동반 무게와 마릿수를 입력한 후 추천을 실행하세요.');}})));
  $('recommendations').innerHTML=r.recommendations.length?r.recommendations.map((p,i)=>`<article class="product-card"><div class="card-visual tone-${i}"><img class="card-photo" loading="lazy" src="/static/assets/lotte/${previewPhotos[i % previewPhotos.length]}" alt="호텔 공간 디자인 참고 이미지, 추천 상품의 실제 사진이 아닙니다"><span class="rank-badge">0${i+1} · ${p.kind==='package'?'PACKAGE':'ROOM'}</span><span class="visual-caption">디자인 참고 이미지</span></div><div class="card-body"><div class="hotel-name">${esc(p.hotel_name)}</div><h3>${esc(p.name)}</h3><p class="product-meta">${esc(p.region)} · 최대 ${p.capacity}인 · ${p.eligibility.nightly_prices.length}박</p><ul class="reasons">${p.reasons.map(reason=>`<li>${esc(reason)}</li>`).join('')}</ul><div class="product-price"><div><strong>₩${won(p.eligibility.total_price)}</strong><small>숙박 총액 · 합성 요금</small></div><button class="save-button" data-save="${esc(p.id)}" aria-label="${esc(p.hotel_name+' '+p.name)} 관심 저장">♡ 저장</button></div>${p.eligibility.warnings.length?`<p class="product-warning">${p.eligibility.warnings.map(esc).join('<br>')}</p>`:''}</div></article>`).join(''):`<div class="empty-state">${esc(r.empty_message)}</div>`;
  window.StayGraphExplain?.mount(r);
  document.querySelectorAll('[data-save]').forEach(el=>el.addEventListener('click',guard(async()=>{const saved=await api('/api/feedback',{method:'POST',body:JSON.stringify({request_id:r.request_id,product_id:el.dataset.save,action:'save'})});el.textContent='♥ 저장됨';el.disabled=true;toast(saved.duplicate?'이미 저장한 피드백입니다.':'관심 피드백을 로컬에 저장했습니다.');})));
  $('exclusion-count').textContent=`${r.excluded.length}개 상품`;
  $('exclusions').innerHTML=r.excluded.map(p=>`<div class="exclusion-row"><span>${esc(p.hotel_name)}<br><small>${esc(p.id)}</small></span><span>${p.reasons.map(esc).join(' · ')}</span></div>`).join('');
}

function renderGraph(graph) {
  const positions=new Map();
  positions.set('customer',{x:65,y:215,w:105}); positions.set('context',{x:265,y:32,w:138});
  let si=0, fi=0, pi=0;
  for(const node of graph.nodes) {
    if(node.type==='source') positions.set(node.id,{x:265,y:108+si++*76,w:138});
    if(node.type==='preference') positions.set(node.id,{x:535,y:35+fi++*39,w:134});
    if(node.type==='product') positions.set(node.id,{x:850,y:105+pi++*115,w:220});
  }
  let markup='<text x="12" y="12" fill="#9ba292" font-size="8" letter-spacing="1.6">CUSTOMER</text><text x="205" y="12" fill="#9ba292" font-size="8" letter-spacing="1.6">AVAILABLE SIGNALS</text><text x="480" y="12" fill="#9ba292" font-size="8" letter-spacing="1.6">PREFERENCES</text><text x="774" y="12" fill="#9ba292" font-size="8" letter-spacing="1.6">RECOMMENDATIONS</text>';
  // Put inactive paths behind active ones for legibility.
  const edges=[...graph.edges].sort((a,b)=>Number(a.active)-Number(b.active));
  for(const edge of edges) {
    const a=positions.get(edge.source),b=positions.get(edge.target); if(!a||!b)continue;
    const ax=a.x+a.w/2,bx=b.x-b.w/2,mid=(ax+bx)/2;
    markup+=`<path class="edge ${edge.active?'active':''}" data-from="${esc(edge.source)}" data-to="${esc(edge.target)}" d="M${ax},${a.y} C${mid},${a.y} ${mid},${b.y} ${bx},${b.y}"><title>${esc(edge.label)}</title></path>`;
  }
  for(const node of graph.nodes) {
    const p=positions.get(node.id);if(!p)continue;
    const height=node.type==='product'?48:28;
    const fill=node.type==='customer'?'#405541':node.active?'#f0ecdf':'#f8f8f2';
    const stroke=node.active?'#c6b68e':'#e4e6da';const color=node.type==='customer'?'#fff':node.active?'#696341':'#abb29f';
    const parts=node.type==='product'?node.label.split(' · '):[node.label];
    markup+=`<g class="graph-node" data-node="${esc(node.id)}" role="button" tabindex="0" aria-label="${esc(node.label)}"><rect x="${p.x-p.w/2}" y="${p.y-height/2}" width="${p.w}" height="${height}" rx="5" fill="${fill}" stroke="${stroke}"/><text x="${p.x}" y="${p.y+(parts.length>1?-4:4)}" fill="${color}" text-anchor="middle" font-size="10">${esc(parts[0])}${parts.length>1?`<tspan x="${p.x}" dy="15" font-size="9">${esc(parts.slice(1).join(' · '))}</tspan>`:''}</text><title>${esc(node.label+' · '+(node.detail||(node.active?'활성':'미사용')))}</title></g>`;
  }
  $('graph').innerHTML=markup;
  $('graph-detail').textContent=graph.note;
  const select=nodeEl=>{const id=nodeEl.dataset.node,node=graph.nodes.find(n=>n.id===id);let count=0;document.querySelectorAll('#graph .edge').forEach(el=>{const active=el.classList.contains('active')&&(el.dataset.from===id||el.dataset.to===id);el.classList.toggle('highlight',active);if(active)count++;});$('graph-detail').textContent=`${node.label} · ${node.detail||(node.active?'활성':'미사용')} · 활성 연결 ${count}개. ${node.type==='preference'?'관측 신호 또는 고객이 명시한 조건으로 활성화됩니다.':''}`;};
  document.querySelectorAll('.graph-node').forEach(el=>{el.addEventListener('click',()=>select(el));el.addEventListener('keydown',event=>{if(event.key==='Enter'||event.key===' '){event.preventDefault();select(el);}});});
}
$('download').addEventListener('click',()=>{if(!state.result)return;const url=URL.createObjectURL(new Blob([JSON.stringify(state.result,null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download=`staygraph-${state.selected.id}.json`;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);});

async function loadSamples() {state.samples=await api('/api/data-samples');fillSample();}
function fillSample() {if(!state.samples)return;$('raw-data').value=JSON.stringify(state.samples.source_events[$('ingest-source').value],null,2);}
$('ingest-source').addEventListener('change',fillSample);
$('ingest-preview').addEventListener('click',guard(async()=>{const result=await api('/api/ingest/preview',{method:'POST',body:JSON.stringify({source:$('ingest-source').value,records:JSON.parse($('raw-data').value)})});$('ingest-summary').textContent=`입력 ${result.report.input_count}건 → 정상 ${result.report.accepted_count}건 · 제외 ${result.report.rejected_count}건 (미리보기, 저장 안 함)`;$('ingest-result').textContent=JSON.stringify(result,null,2);}));

function loadOntology() { return editor.open(); }

async function loadEvaluation() {
  const r=await api('/api/evaluation');if(!r.results){$('evaluation-summary').textContent=r.message;return;}
  $('evaluation-summary').innerHTML=`<h2>합성 데이터 오프라인 평가</h2><p class="muted">학습 ${won(r.train_samples)}건 · 평가 ${r.test_samples}건 · ${r.epochs}회 학습 · 고정 시드 ${r.seed} · 온톨로지 v${r.ontology_version}<br>서로 다른 합성 고객 집합으로 평가했습니다. 실제 시계열 로그 검증은 포함되지 않습니다.</p>${r.matches_current_ontology===false?'<div class="notice">현재 온톨로지가 평가 당시와 다릅니다. 이 지표는 이전 구조의 결과이며 재학습·재평가가 필요합니다.</div>':''}`;
  const modes={all:'전체 가용 출처',hotel_only:'호텔만',members_only:'멤버스만',cold_start:'이력 없음'};const rankers={popularity:'인기순',content:'콘텐츠',hybrid:'GNN + 콘텐츠'};
  $('evaluation-table').innerHTML=`<table><thead><tr><th>사용 가능한 정보</th><th>추천 방식</th><th>NDCG@3</th><th>Recall@3</th></tr></thead><tbody>${r.results.map(row=>`<tr class="${row.ranker==='hybrid'?'best':''}"><td>${modes[row.mode]}</td><td>${rankers[row.ranker]}</td><td><span class="bar-track"><i style="width:${row.ndcg_at_3*100}%"></i></span>${row.ndcg_at_3.toFixed(3)}</td><td>${row.recall_at_3.toFixed(3)}</td></tr>`).join('')}</tbody></table><p class="muted" style="margin-top:20px">${r.limitations.map(esc).join(' · ')}<br>정답은 합성 선호 함수가 선택한 단일 상품입니다. NDCG는 정답 순위, Recall은 상위 3개 안에 정답이 포함된 비율을 측정합니다.</p>`;
}

await guard(async()=>{state.scenarios=await api('/api/scenarios');$('scenarios').innerHTML=state.scenarios.map(s=>`<button class="scenario" data-id="${esc(s.id)}"><b>${esc(s.title)}</b><small>${esc(s.description)}</small></button>`).join('');document.querySelectorAll('.scenario').forEach(el=>el.addEventListener('click',guard(()=>selectScenario(state.scenarios.find(s=>s.id===el.dataset.id)))));await selectScenario(state.scenarios[0]); await setTab('ontology');})();

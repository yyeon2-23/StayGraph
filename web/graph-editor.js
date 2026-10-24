// A typed graph editor, backed by executable server-side rules. No diagram-only saves.
export function createGraphEditor(root, {api, toast, esc}) {
  const W=196,H=72;
  const s={loaded:false,version:0,graph:{nodes:[],edges:[]},bindings:null,selected:null,undo:[],redo:[],baseline:'',validated:null,zoom:1,pan:{x:0,y:0},gesture:null,connecting:null,busy:false,dirty:false};
  const clone=value=>structuredClone(value);
  const fingerprint=()=>JSON.stringify(s.graph);
  const uid=prefix=>`${prefix}_${crypto.randomUUID().replaceAll('-','').slice(0,16)}`;
  const q=id=>root.querySelector(`#${id}`);
  const safe=fn=>async(...args)=>{try{await fn(...args);}catch(e){toast(e.message,true);}};
  root.innerHTML=`
    <div class="editor-toolbar"><div class="editor-status"><span id="ed-version" class="version-badge">v1</span><span id="ed-status">불러오는 중…</span></div><div class="editor-actions"><button id="ed-undo" class="tool-button" title="되돌리기 · Ctrl+Z" aria-label="되돌리기">↶</button><button id="ed-redo" class="tool-button" title="다시 실행 · Ctrl+Shift+Z" aria-label="다시 실행">↷</button><span class="toolbar-divider"></span><button id="ed-reload" class="tool-button" title="서버에 저장된 버전 불러오기">불러오기</button><button id="ed-validate" class="secondary">변경 검증</button><button id="ed-save" class="primary" disabled>저장·적용 ↗</button></div></div>
    <div class="editor-grid">
      <aside class="block-library"><div class="editor-section-label">BLOCK LIBRARY</div><h3>블록 추가</h3><p>캔버스로 끌어 놓거나<br>버튼을 눌러 추가하세요.</p>
        <button class="palette-block source" id="add-source" draggable="true" data-kind="source"><span class="block-symbol">▤</span><strong>데이터 출처</strong><small>고객 행동·관심 신호</small><span class="palette-plus">+</span></button>
        <button class="palette-block preference" id="add-preference" draggable="true" data-kind="preference"><span class="block-symbol">◇</span><strong>추천 선호</strong><small>객실·상품의 추천 속성</small><span class="palette-plus">+</span></button>
        <div class="library-divider"></div><button id="ed-add-edge" class="secondary full-width">＋ 관계 추가</button>
        <div class="editor-help"><b>연결은 이렇게</b><div class="port-guide"><i></i><span>→</span><i></i></div><p>출처 블록 오른쪽 점에서<br>선호 블록 왼쪽 점으로<br>선을 끌어 연결하세요.</p><p>점을 차례로 클릭하거나<br>‘관계 추가’도 가능합니다.</p></div>
        <div class="keyboard-help"><span>Delete</span> 선택 삭제<br><span>Ctrl Z</span> 되돌리기<br><span>휠</span> 확대·축소<br><span>빈 공간 드래그</span> 화면 이동</div>
      </aside>
      <div class="editor-stage" id="ed-stage"><div class="stage-heading"><span><i class="dot"></i>ONTOLOGY CANVAS</span><span id="ed-counts"></span></div>
        <svg id="ed-canvas" tabindex="0" role="application" aria-label="온톨로지 편집 캔버스. 블록을 드래그해 이동하고 연결점을 드래그해 관계를 추가합니다."><defs><pattern id="ed-dots" width="20" height="20" patternUnits="userSpaceOnUse"><circle cx="2" cy="2" r="1" fill="#dfe2d7"/></pattern><marker id="ed-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M 0 0 L 10 5 L 0 10 z" fill="#a1a883"/></marker></defs><rect width="100%" height="100%" fill="url(#ed-dots)"/><g id="ed-world"></g><path id="ed-wire" class="pending-wire" hidden/></svg>
        <div id="ed-hint" class="canvas-hint">블록을 선택하면 오른쪽에서 속성을 수정할 수 있습니다.</div><div class="canvas-controls"><button id="ed-zoom-out" aria-label="축소">−</button><span id="ed-zoom">100%</span><button id="ed-zoom-in" aria-label="확대">+</button><i></i><button id="ed-fit">전체 보기</button><button id="ed-layout" title="블록을 유형별로 자동 정렬">정렬</button></div>
      </div>
      <aside class="block-inspector"><div class="inspector-heading"><span class="editor-section-label">INSPECTOR</span><h3>선택한 항목</h3></div><div id="ed-inspector"></div></aside>
    </div>
    <div class="editor-bottom"><section class="editor-validation"><div class="editor-section-label">VALIDATION & PUBLISH</div><h3>변경을 확인하고 적용하세요</h3><div id="ed-review" class="muted" role="status">편집 중인 변경은 저장·적용 전까지 고객 추천에 반영되지 않습니다.</div><label>변경 메모 <input id="ed-note" maxlength="300" placeholder="예: 반려동물 용품 → 반려동물 관심 관계 추가"></label></section><section class="editor-history"><div class="editor-section-label">VERSION HISTORY</div><h3>저장 이력</h3><div id="ed-history"></div></section></div>`;
  const svg=q('ed-canvas');
  const nodeBy=id=>s.graph.nodes.find(n=>n.id===id);
  const edgeBy=id=>s.graph.edges.find(e=>e.id===id);
  function snapshot(){return {graph:clone(s.graph),selected:clone(s.selected)};}
  function pushUndo(before){s.undo.push(before);if(s.undo.length>60)s.undo.shift();s.redo=[];}
  function changed(){s.validated=null;s.dirty=fingerprint()!==s.baseline;q('ed-review').textContent=s.dirty?'변경 내용을 검증한 뒤 저장·적용하세요.':'저장된 버전과 일치합니다. 새로운 변경이 없습니다.';updateStatus();}
  function mutate(fn){if(s.busy)return;const before=snapshot();fn();if(JSON.stringify(before.graph)!==fingerprint()){pushUndo(before);changed();}render();}
  function updateStatus(){q('ed-version').textContent=`v${s.version}`;q('ed-status').textContent=s.dirty?'저장하지 않은 변경':'저장된 버전';q('ed-status').classList.toggle('unsaved',s.dirty);q('ed-counts').textContent=`블록 ${s.graph.nodes.length} · 관계 ${s.graph.edges.length}`;q('ed-undo').disabled=!s.undo.length||s.busy;q('ed-redo').disabled=!s.redo.length||s.busy;q('ed-save').disabled=s.busy||!s.dirty||s.validated!==fingerprint();q('ed-validate').disabled=s.busy||!s.loaded;q('ed-reload').disabled=s.busy;q('ed-zoom').textContent=`${Math.round(s.zoom*100)}%`;root.classList.toggle('editor-busy',s.busy);root.setAttribute('aria-busy',String(s.busy));}
  function setSelection(kind,id){s.selected=id?{kind,id}:null;render();}
  function categoryName(edge){const source=nodeBy(edge.source);return s.bindings?.categories[source?.binding]?.[edge.category]||edge.category;}
  function pathFor(edge){const a=nodeBy(edge.source),b=nodeBy(edge.target);if(!a||!b)return '';const start={x:a.x+W,y:a.y+H/2},end={x:b.x,y:b.y+H/2};const bend=Math.max(90,Math.abs(end.x-start.x)*.48);const siblings=s.graph.edges.filter(e=>e.source===edge.source&&e.target===edge.target);const offset=(siblings.findIndex(e=>e.id===edge.id)-(siblings.length-1)/2)*24;return `M ${start.x} ${start.y} C ${start.x+bend} ${start.y+offset}, ${end.x-bend} ${end.y+offset}, ${end.x} ${end.y}`;}
  function renderScene(){
    const selected=s.selected;
    let html='';
    for(const edge of s.graph.edges){const isSelected=selected?.kind==='edge'&&selected.id===edge.id;html+=`<g class="editor-edge ${isSelected?'selected':''} ${edge.enabled?'':'disabled'}" data-edge="${esc(edge.id)}"><path d="${pathFor(edge)}" class="edge-stroke" marker-end="url(#ed-arrow)"/><path d="${pathFor(edge)}" class="edge-hit" tabindex="0" role="button" aria-label="${esc(categoryName(edge))} 관계 선택"/><title>${esc(categoryName(edge))} · 강도 ${edge.strength}</title></g>`;if(isSelected){const a=nodeBy(edge.source),b=nodeBy(edge.target);html+=`<g class="edge-badge" pointer-events="none" transform="translate(${(a.x+W+b.x)/2},${(a.y+b.y)/2+H/2-18})"><rect x="-78" y="-12" width="156" height="25" rx="12"/><text text-anchor="middle" y="4">${esc(categoryName(edge).slice(0,18))} · ${edge.strength}</text></g>`;}}
    for(const n of s.graph.nodes){const isSelected=selected?.kind==='node'&&selected.id===n.id;const binding=(n.kind==='source'?s.bindings?.sources:s.bindings?.features)?.[n.binding]||n.binding;const related=s.graph.edges.filter(e=>e.source===n.id||e.target===n.id).length;html+=`<g class="editor-node ${n.kind} ${isSelected?'selected':''} ${s.connecting&&n.kind==='preference'?'can-connect':''}" data-node="${esc(n.id)}" transform="translate(${n.x},${n.y})" tabindex="0" role="button" aria-label="${esc(n.label)} 블록"><rect class="node-shadow" x="0" y="3" width="${W}" height="${H}" rx="9"/><rect class="node-body" width="${W}" height="${H}" rx="9"/><rect class="node-accent" width="4" height="${H-18}" x="0" y="9" rx="2"/><text class="node-kind" x="15" y="18">${n.kind==='source'?'DATA SOURCE':'PREFERENCE'}</text><text class="node-label" x="15" y="39">${esc(n.label.length>15?n.label.slice(0,14)+'…':n.label)}</text><text class="node-binding" x="15" y="58">${esc(binding)} · ${related}개 관계</text><circle class="node-port" data-port="${n.kind==='source'?'out':'in'}" data-node="${esc(n.id)}" cx="${n.kind==='source'?W:0}" cy="${H/2}" r="7" role="button" tabindex="0" aria-label="${esc(n.label)} ${n.kind==='source'?'출력':'입력'} 연결점"/><title>${esc(n.label)}</title></g>`;}
    if(!s.graph.nodes.length)html='<text x="80" y="130" class="empty-canvas-title">첫 번째 블록을 추가해보세요.</text><text x="80" y="160" class="empty-canvas-text">왼쪽의 블록을 캔버스로 끌어 놓으면 시작할 수 있습니다.</text>';
    q('ed-world').innerHTML=html;q('ed-world').setAttribute('transform',`translate(${s.pan.x},${s.pan.y}) scale(${s.zoom})`);updateStatus();
  }
  function options(values,selected){return Object.entries(values).map(([id,label])=>`<option value="${esc(id)}" ${id===selected?'selected':''}>${esc(label)}</option>`).join('');}
  function renderInspector(){
    const selection=s.selected;
    if(!selection){q('ed-inspector').innerHTML='<div class="inspector-empty"><span>⌘</span><h4>연결의 의미를 편집하세요</h4><p>블록 또는 선을 선택하면<br>이름, 연결 대상, 관측 항목과<br>관계 강도를 수정할 수 있습니다.</p></div>';return;}
    if(selection.kind==='node'){
      const n=nodeBy(selection.id);if(!n){s.selected=null;return renderInspector();}
      const linked=s.graph.edges.filter(e=>e.source===n.id||e.target===n.id);
      q('ed-inspector').innerHTML=`<span class="inspector-type ${n.kind}">${n.kind==='source'?'데이터 출처':'추천 선호'}</span><label>블록 이름<input id="ed-node-label" maxlength="30" value="${esc(n.label)}"></label><label>${n.kind==='source'?'연결할 데이터 출처':'연결할 추천 속성'}<select id="ed-node-binding">${options(n.kind==='source'?s.bindings.sources:s.bindings.features,n.binding)}</select></label><p class="inspector-note">${n.kind==='source'?'해당 출처의 관측 항목을 선호 블록과 연결합니다.':'이 블록의 신호가 선택한 객실·상품 속성에 반영됩니다.'}</p><div class="inspector-divider"></div><h4>연결된 관계 <span>${linked.length}</span></h4><div class="inspector-edges">${linked.map(e=>`<button data-inspect-edge="${esc(e.id)}"><b>${esc(categoryName(e))}</b><small>→ ${esc(nodeBy(e.target).label)} <span>${e.strength}</span></small></button>`).join('')||'<p class="inspector-note">아직 연결된 관계가 없습니다.</p>'}</div><button id="ed-node-connect" class="secondary full-width">＋ 이 블록에 관계 추가</button><button id="ed-delete" class="danger-button">블록 삭제${linked.length?` · 연결 ${linked.length}개 함께 삭제`:''}</button><p class="inspector-note">삭제 후 되돌리기로 복구할 수 있습니다.</p>`;
      q('ed-node-label').onchange=()=>{const label=q('ed-node-label').value.trim();if(!label){toast('블록 이름을 입력하세요.',true);return;}mutate(()=>n.label=label);};
      q('ed-node-binding').onchange=()=>{const binding=q('ed-node-binding').value;mutate(()=>n.binding=binding);};
      root.querySelectorAll('[data-inspect-edge]').forEach(el=>el.onclick=()=>setSelection('edge',el.dataset.inspectEdge));
      q('ed-node-connect').onclick=()=>showConnectionForm(n);
    } else {
      const e=edgeBy(selection.id);if(!e){s.selected=null;return renderInspector();}
      const source=nodeBy(e.source),target=nodeBy(e.target);const cats=s.bindings.categories[source.binding]||{};
      q('ed-inspector').innerHTML=`<span class="inspector-type relation">관계</span><div class="connection-summary"><b>${esc(source.label)}</b><span>↓</span><b>${esc(target.label)}</b></div><label>관측 항목<select id="ed-category-choice">${options(cats,e.category)}<option value="__custom" ${e.category in cats?'':'selected'}>직접 입력</option></select></label><label id="ed-custom-wrap" ${e.category in cats?'hidden':''}>새 관측 항목 코드<input id="ed-category-code" value="${esc(e.category)}" maxlength="60" placeholder="예: pet_supplies"></label><label>관계 강도 <output id="ed-strength-value">${e.strength.toFixed(2)}</output><input id="ed-strength" type="range" min="0" max="1" step="0.05" value="${e.strength}"></label><div class="range-labels"><span>약하게</span><span>강하게</span></div><label class="checkbox-line"><input id="ed-enabled" type="checkbox" ${e.enabled?'checked':''}> 이 관계 사용</label><p class="inspector-note">데이터가 관측되고 이용 권한을 충족한 경우에만 추천에 사용됩니다.</p><button id="ed-reconnect" class="secondary full-width">연결 대상 변경</button><button id="ed-delete" class="danger-button">관계 삭제</button>`;
      q('ed-category-choice').onchange=()=>{const value=q('ed-category-choice').value;if(value==='__custom'){q('ed-custom-wrap').hidden=false;q('ed-category-code').focus();}else mutate(()=>e.category=value);};
      q('ed-category-code').onchange=()=>{const value=q('ed-category-code').value.trim();if(!/^[a-zA-Z0-9_-]{1,60}$/.test(value)){toast('코드는 영문·숫자·밑줄로 입력하세요.',true);return;}mutate(()=>e.category=value);};
      q('ed-strength').oninput=()=>q('ed-strength-value').textContent=Number(q('ed-strength').value).toFixed(2);
      q('ed-strength').onchange=()=>{const value=Number(q('ed-strength').value);mutate(()=>e.strength=value);};
      q('ed-enabled').onchange=()=>{const value=q('ed-enabled').checked;mutate(()=>e.enabled=value);};
      q('ed-reconnect').onclick=()=>showConnectionForm(null,e);
    }
    q('ed-delete').onclick=deleteSelected;
  }
  function render(){renderScene();renderInspector();}
  function undo(){if(s.busy||!s.undo.length)return;s.redo.push(snapshot());const value=s.undo.pop();s.graph=value.graph;s.selected=value.selected;changed();render();}
  function redo(){if(s.busy||!s.redo.length)return;s.undo.push(snapshot());const value=s.redo.pop();s.graph=value.graph;s.selected=value.selected;changed();render();}
  function deleteSelected(){if(!s.selected)return;mutate(()=>{const {kind,id}=s.selected;if(kind==='node'){s.graph.nodes=s.graph.nodes.filter(n=>n.id!==id);s.graph.edges=s.graph.edges.filter(e=>e.source!==id&&e.target!==id);}else s.graph.edges=s.graph.edges.filter(e=>e.id!==id);s.selected=null;});toast('삭제했습니다. 되돌리기로 복구할 수 있습니다.');}
  function worldPoint(clientX,clientY){const rect=svg.getBoundingClientRect();return {x:(clientX-rect.left-s.pan.x)/s.zoom,y:(clientY-rect.top-s.pan.y)/s.zoom};}
  function center(){const r=svg.getBoundingClientRect();return worldPoint(r.left+r.width/2,r.top+r.height/2);}
  function addNode(kind,point=center()){
    if(s.graph.nodes.length>=80){toast('블록은 최대 80개까지 추가할 수 있습니다.',true);return;}
    const id=uid('block');const nodes=s.graph.nodes;const allowed=kind==='source'?s.bindings.sources:s.bindings.features;const binding=Object.keys(allowed).find(b=>!nodes.some(n=>n.kind===kind&&n.binding===b))||Object.keys(allowed)[0];
    mutate(()=>{s.graph.nodes.push({id,kind,label:kind==='source'?'새 데이터 출처':'새 추천 선호',binding,x:Math.max(0,Math.min(10000,Math.round(point.x-W/2))),y:Math.max(0,Math.min(10000,Math.round(point.y-H/2)))});s.selected={kind:'node',id};});q('ed-node-label')?.focus();q('ed-node-label')?.select();
  }
  function connect(sourceId,targetId,category=null,replacing=null){
    const source=nodeBy(sourceId),target=nodeBy(targetId);s.connecting=null;q('ed-hint').textContent='블록을 선택하면 오른쪽에서 속성을 수정할 수 있습니다.';
    if(!source||!target||source.kind!=='source'||target.kind!=='preference'){toast('데이터 출처에서 추천 선호로 연결하세요.',true);renderScene();return;}
    if(!replacing&&s.graph.edges.length>=100){toast('관계는 최대 100개까지 추가할 수 있습니다.',true);return;}
    const duplicates=c=>s.graph.edges.some(e=>e.id!==replacing?.id&&nodeBy(e.source).binding===source.binding&&nodeBy(e.target).binding===target.binding&&e.category===c);
    if(!category)category=Object.keys(s.bindings.categories[source.binding]||{}).find(c=>!duplicates(c))||'new_signal';
    if(duplicates(category)){toast('같은 출처·관측 항목·추천 속성의 관계가 이미 있습니다.',true);return;}
    const id=replacing?.id||uid('rel');mutate(()=>{if(replacing){replacing.source=sourceId;replacing.target=targetId;replacing.category=category;}else s.graph.edges.push({id,source:sourceId,target:targetId,category,strength:.7,enabled:true});s.selected={kind:'edge',id};});toast('관계를 연결했습니다. 오른쪽에서 관측 항목과 강도를 확인하세요.');
  }
  function showConnectionForm(preselected=null,replacing=null){
    const sourceNodes=s.graph.nodes.filter(n=>n.kind==='source'),targetNodes=s.graph.nodes.filter(n=>n.kind==='preference');
    if(!sourceNodes.length||!targetNodes.length){toast('데이터 출처와 추천 선호 블록을 먼저 추가하세요.',true);return;}
    const sourceId=replacing?.source||(preselected?.kind==='source'?preselected.id:sourceNodes[0].id);const targetId=replacing?.target||(preselected?.kind==='preference'?preselected.id:targetNodes[0].id);
    q('ed-inspector').innerHTML=`<span class="inspector-type relation">${replacing?'연결 변경':'새 관계'}</span><label>시작 · 데이터 출처<select id="ed-connect-source">${options(Object.fromEntries(sourceNodes.map(n=>[n.id,n.label])),sourceId)}</select></label><label>도착 · 추천 선호<select id="ed-connect-target">${options(Object.fromEntries(targetNodes.map(n=>[n.id,n.label])),targetId)}</select></label><p class="inspector-note">연결 후 관측 항목과 관계 강도를 조정할 수 있습니다.</p><button id="ed-connect-submit" class="primary full-width">${replacing?'연결 변경':'관계 만들기'}</button><button id="ed-connect-cancel" class="text-button">취소</button>`;
    q('ed-connect-submit').onclick=()=>connect(q('ed-connect-source').value,q('ed-connect-target').value,replacing?.category||null,replacing);q('ed-connect-cancel').onclick=renderInspector;
  }
  function fit(){if(!s.graph.nodes.length){s.zoom=1;s.pan={x:0,y:0};renderScene();return;}const r=svg.getBoundingClientRect();if(!r.width||!r.height)return;const minX=Math.min(...s.graph.nodes.map(n=>n.x)),minY=Math.min(...s.graph.nodes.map(n=>n.y)),maxX=Math.max(...s.graph.nodes.map(n=>n.x+W)),maxY=Math.max(...s.graph.nodes.map(n=>n.y+H));s.zoom=Math.max(.15,Math.min(1.25,(r.width-60)/(maxX-minX),(r.height-80)/(maxY-minY)));s.pan={x:(r.width-(maxX-minX)*s.zoom)/2-minX*s.zoom,y:(r.height-(maxY-minY)*s.zoom)/2-minY*s.zoom};renderScene();}
  function zoom(factor,clientX=null,clientY=null){const rect=svg.getBoundingClientRect();const x=clientX??rect.left+rect.width/2,y=clientY??rect.top+rect.height/2;const before=worldPoint(x,y);s.zoom=Math.min(2,Math.max(.15,s.zoom*factor));s.pan={x:x-rect.left-before.x*s.zoom,y:y-rect.top-before.y*s.zoom};renderScene();}
  function wire(point){if(!s.connecting)return;const n=nodeBy(s.connecting);const rect=svg.getBoundingClientRect();const ax=(n.x+W)*s.zoom+s.pan.x,ay=(n.y+H/2)*s.zoom+s.pan.y;const bx=point.x-rect.left,by=point.y-rect.top;q('ed-wire').setAttribute('d',`M${ax},${ay} C${ax+70},${ay} ${bx-70},${by} ${bx},${by}`);q('ed-wire').removeAttribute('hidden');}
  function cancelConnect(){s.connecting=null;q('ed-wire').setAttribute('hidden','');q('ed-hint').textContent='블록을 선택하면 오른쪽에서 속성을 수정할 수 있습니다.';renderScene();}
  svg.addEventListener('pointerdown',e=>{
    if(s.busy||e.button!==0)return;
    const port=e.target.closest('[data-port]'),node=e.target.closest('g[data-node]'),edge=e.target.closest('[data-edge]');
    if(port){e.preventDefault();const id=port.dataset.node;if(port.dataset.port==='in'){if(s.connecting)connect(s.connecting,id);q('ed-wire').setAttribute('hidden','');return;}s.connecting=id;s.gesture={kind:'connect',startX:e.clientX,startY:e.clientY};q('ed-hint').textContent='추천 선호 블록의 왼쪽 점으로 끌거나 점을 클릭하세요. Esc로 취소';wire({x:e.clientX,y:e.clientY});svg.setPointerCapture(e.pointerId);renderScene();return;}
    if(s.connecting&&node&&nodeBy(node.dataset.node).kind==='preference'){connect(s.connecting,node.dataset.node);q('ed-wire').setAttribute('hidden','');return;}
    if(node){e.preventDefault();const n=nodeBy(node.dataset.node);s.selected={kind:'node',id:n.id};s.gesture={kind:'node',id:n.id,before:snapshot(),startX:e.clientX,startY:e.clientY,x:n.x,y:n.y,moved:false};svg.setPointerCapture(e.pointerId);svg.focus({preventScroll:true});render();return;}
    if(edge){s.selected={kind:'edge',id:edge.dataset.edge};render();svg.focus({preventScroll:true});return;}
    s.gesture={kind:'pan',startX:e.clientX,startY:e.clientY,pan:{...s.pan},moved:false};svg.setPointerCapture(e.pointerId);svg.focus({preventScroll:true});
  });
  svg.addEventListener('pointermove',e=>{if(s.connecting)wire({x:e.clientX,y:e.clientY});const g=s.gesture;if(!g)return;const dx=e.clientX-g.startX,dy=e.clientY-g.startY;
    if(g.kind==='node'){if(Math.abs(dx)+Math.abs(dy)>3)g.moved=true;const n=nodeBy(g.id);n.x=Math.max(0,Math.min(10000,Math.round(g.x+dx/s.zoom)));n.y=Math.max(0,Math.min(10000,Math.round(g.y+dy/s.zoom)));renderScene();}
    if(g.kind==='pan'){if(Math.abs(dx)+Math.abs(dy)>3)g.moved=true;s.pan={x:g.pan.x+dx,y:g.pan.y+dy};renderScene();}
  });
  function finishGesture(e,canceled=false){const g=s.gesture;s.gesture=null;if(!g)return;if(svg.hasPointerCapture(e.pointerId))svg.releasePointerCapture(e.pointerId);
    if(g.kind==='node'){if(canceled)s.graph=g.before.graph;else if(g.moved&&JSON.stringify(g.before.graph)!==fingerprint()){pushUndo(g.before);changed();}render();}
    if(g.kind==='pan'&&!g.moved){setSelection(null,null);cancelConnect();}
    if(g.kind==='connect'){q('ed-wire').setAttribute('hidden','');if(canceled){cancelConnect();return;}const target=document.elementFromPoint(e.clientX,e.clientY)?.closest('[data-node]');if(target&&target.dataset.node!==s.connecting){connect(s.connecting,target.dataset.node);}else if(Math.abs(e.clientX-g.startX)+Math.abs(e.clientY-g.startY)>5){cancelConnect();}}
  }
  svg.addEventListener('pointerup',e=>finishGesture(e));svg.addEventListener('pointercancel',e=>finishGesture(e,true));
  svg.addEventListener('wheel',e=>{e.preventDefault();zoom(e.deltaY<0?1.1:1/1.1,e.clientX,e.clientY);},{passive:false});
  svg.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){const port=e.target.closest('[data-port]');if(port){e.preventDefault();if(port.dataset.port==='out'){s.connecting=port.dataset.node;q('ed-hint').textContent='입력 연결점을 선택하고 Enter를 누르세요.';renderScene();}else if(s.connecting)connect(s.connecting,port.dataset.node);return;}const node=e.target.closest('g[data-node]'),edge=e.target.closest('[data-edge]');if(node||edge){e.preventDefault();setSelection(node?'node':'edge',node?node.dataset.node:edge.dataset.edge);}}});
  root.querySelectorAll('.palette-block').forEach(el=>{el.onclick=()=>addNode(el.dataset.kind);el.addEventListener('dragstart',e=>{e.dataTransfer.setData('application/x-staygraph-block',el.dataset.kind);e.dataTransfer.effectAllowed='copy';});});
  q('ed-stage').addEventListener('dragover',e=>{e.preventDefault();e.dataTransfer.dropEffect='copy';q('ed-stage').classList.add('drop-target');});
  q('ed-stage').addEventListener('dragleave',e=>{if(!q('ed-stage').contains(e.relatedTarget))q('ed-stage').classList.remove('drop-target');});
  q('ed-stage').addEventListener('drop',e=>{e.preventDefault();q('ed-stage').classList.remove('drop-target');const kind=e.dataTransfer.getData('application/x-staygraph-block');if(['source','preference'].includes(kind))addNode(kind,worldPoint(e.clientX,e.clientY));});
  q('ed-undo').onclick=undo;q('ed-redo').onclick=redo;q('ed-add-edge').onclick=()=>showConnectionForm();q('ed-zoom-in').onclick=()=>zoom(1.2);q('ed-zoom-out').onclick=()=>zoom(1/1.2);q('ed-fit').onclick=fit;
  q('ed-layout').onclick=()=>{mutate(()=>{let a=0,b=0;for(const n of s.graph.nodes){if(n.kind==='source'){n.x=40;n.y=100+a++*170;}else {n.x=380+Math.floor(b/5)*270;n.y=45+(b++%5)*145;}}});fit();};
  function renderHistory(history){q('ed-history').innerHTML=history.slice(0,5).map(h=>`<div class="editor-history-entry"><b>v${h.version}</b><div>${esc(h.note)}<small>${esc(new Date(h.created_at).toLocaleString('ko-KR',{timeZone:'Asia/Seoul'}))}</small></div></div>`).join('');}
  async function load(){const payload=await api('/api/admin/graph');if(s.loaded&&s.dirty)pushUndo(snapshot());s.version=payload.version;s.graph=payload.graph;s.bindings=payload.bindings;s.baseline=fingerprint();s.dirty=false;s.validated=null;s.selected=null;s.connecting=null;s.loaded=true;renderHistory(payload.history);render();requestAnimationFrame(fit);q('ed-review').textContent='편집 중인 변경은 저장·적용 전까지 고객 추천에 반영되지 않습니다.';}
  async function validate(){const raw=fingerprint(),version=s.version;s.busy=true;updateStatus();try{const result=await api('/api/admin/graph/validate',{method:'POST',body:JSON.stringify({expected_version:version,graph:s.graph})});if(raw!==fingerprint()||version!==s.version)return;s.validated=raw;q('ed-review').innerHTML=`<div class="validation-ok">✓ 블록 ${result.node_count}개 · 관계 ${result.edge_count}개 검증 통과</div><p>${result.structure_changed?'추천 관계가 변경됩니다. 저장 후 기본 추천을 사용하며 GNN 재학습이 필요합니다.':'추천 규칙이 유지됩니다. 위치·표시명 변경은 모델에 영향을 주지 않습니다.'}</p>${result.unconnected_blocks.length?`<p>연결 없는 블록 ${result.unconnected_blocks.length}개는 추천에 영향을 주지 않습니다.</p>`:''}${result.deterministic_notes.map(n=>`<p>${esc(n)}</p>`).join('')}${result.llm.suggestion?`<p>${esc(result.llm.suggestion)}</p>`:''}`;toast('검증을 통과했습니다. 저장·적용으로 반영하세요.');}finally{s.busy=false;updateStatus();}}
  async function save(){if(s.validated!==fingerprint()){toast('먼저 변경 내용을 검증하세요.',true);return;}s.busy=true;updateStatus();try{const result=await api('/api/admin/graph',{method:'PUT',body:JSON.stringify({expected_version:s.version,graph:s.graph,note:q('ed-note').value.trim()||`GUI 편집 · 블록 ${s.graph.nodes.length}개, 관계 ${s.graph.edges.length}개`})});s.version=result.version;s.graph=result.graph;s.baseline=fingerprint();s.dirty=false;s.validated=null;q('ed-note').value='';renderHistory(result.history);q('ed-review').textContent=`v${s.version} 저장 완료. 다음 고객 추천부터 적용됩니다.${result.model_compatible?'':' 변경한 규칙으로 기본 추천이 동작합니다.'}`;toast('저장했습니다. 고객 페이지의 다음 추천부터 반영됩니다.');render();}finally{s.busy=false;updateStatus();}}
  q('ed-validate').onclick=safe(validate);q('ed-save').onclick=safe(save);q('ed-reload').onclick=safe(load);
  document.addEventListener('keydown',e=>{if(!root.closest('.tab-page')?.classList.contains('active')||s.busy)return;const input=e.target.closest('input,textarea,select,[contenteditable="true"]');if(e.key==='Escape'){cancelConnect();return;}if(input)return;if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='z'){e.preventDefault();e.shiftKey?redo():undo();}else if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='s'){e.preventDefault();safe(s.validated===fingerprint()?save:validate)();}else if(e.key==='Delete'||e.key==='Backspace'){e.preventDefault();deleteSelected();}else if(s.selected?.kind==='node'&&['ArrowUp','ArrowDown','ArrowLeft','ArrowRight'].includes(e.key)){e.preventDefault();mutate(()=>{const n=nodeBy(s.selected.id),step=e.shiftKey?40:10;n.x=Math.max(0,Math.min(10000,n.x+(e.key==='ArrowRight'?step:e.key==='ArrowLeft'?-step:0)));n.y=Math.max(0,Math.min(10000,n.y+(e.key==='ArrowDown'?step:e.key==='ArrowUp'?-step:0)));});}});
  window.addEventListener('beforeunload',e=>{if(s.dirty){e.preventDefault();e.returnValue='';}});
  let lastSize={width:0,height:0};
  new ResizeObserver(entries=>{const {width,height}=entries[0].contentRect;if(!width||!height)return;const resized=Math.abs(width-lastSize.width)>2||Math.abs(height-lastSize.height)>2;lastSize={width,height};if(resized&&s.loaded&&!s.gesture)requestAnimationFrame(fit);}).observe(svg);
  return {async open(){if(!s.loaded)await load();else requestAnimationFrame(renderScene);}};
}

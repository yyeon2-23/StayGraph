/* Standalone Notion adapter. Uses frozen synthetic events and content ranking;
   it never calls the local server, runs PyTorch, or writes the local database. */
function createNotionDemo(data) {
  const copy = value => structuredClone(value);
  const original = copy(data.graph);
  let state = copy(original), impressions = new Map(), feedback = [];
  const features = Object.keys(state.bindings.features);
  const sources = Object.keys(state.bindings.sources);
  const vector = () => Object.fromEntries(features.map(key => [key, 0]));
  const sum = values => values.reduce((a, b) => a + b, 0);
  const uid = () => crypto.randomUUID();
  function notify() { document.dispatchEvent(new CustomEvent('demo-state', {detail:{version:state.version, saved:feedback.length}})); }
  function relations(graph = state.graph) {
    const nodes = new Map(graph.nodes.map(node => [node.id, node]));
    return graph.edges.map(edge => ({...edge, source:nodes.get(edge.source).binding, feature:nodes.get(edge.target).binding}));
  }
  function checkGraph(change) {
    if (change.expected_version !== state.version) throw Error('최신 체험 버전을 불러온 뒤 다시 편집해주세요.');
    const graph = change.graph;
    if (!graph || !Array.isArray(graph.nodes) || !Array.isArray(graph.edges)) throw Error('블록과 관계 형식을 확인해주세요.');
    if (graph.nodes.length > 80 || graph.edges.length > 100) throw Error('블록 80개, 관계 100개까지 사용할 수 있습니다.');
    const nodes = new Map(), keys = new Set(), edgeIds = new Set();
    for (const node of graph.nodes) {
      if (!/^[\w-]{1,80}$/.test(node.id) || nodes.has(node.id)) throw Error('블록 식별자는 고유해야 합니다.');
      if (!['source','preference'].includes(node.kind)) throw Error('지원하지 않는 블록 유형입니다.');
      const allowed = node.kind === 'source' ? state.bindings.sources : state.bindings.features;
      if (!Object.hasOwn(allowed, node.binding) || !node.label.trim()) throw Error('블록의 이름과 연결 속성을 확인해주세요.');
      if (![node.x,node.y].every(n => Number.isFinite(n) && n >= 0 && n <= 10000)) throw Error('블록 위치를 확인해주세요.');
      nodes.set(node.id, node);
    }
    for (const edge of graph.edges) {
      const source = nodes.get(edge.source), target = nodes.get(edge.target);
      if (!source || !target || source.kind !== 'source' || target.kind !== 'preference') throw Error('출처에서 선호로 연결해주세요.');
      if (edgeIds.has(edge.id)) throw Error('관계 식별자가 중복되었습니다.');
      edgeIds.add(edge.id);
      if (!/^[\w-]{1,60}$/.test(edge.category) || !Number.isFinite(edge.strength) || edge.strength < 0 || edge.strength > 1 || typeof edge.enabled !== 'boolean') throw Error('관측 항목과 강도를 확인해주세요.');
      const key = [source.binding,target.binding,edge.category].join('|');
      if (keys.has(key)) throw Error('같은 출처·관측 항목·선호 관계가 중복되었습니다.');
      keys.add(key);
    }
    const signature = graph => JSON.stringify(relations(graph).map(r => [r.source,r.feature,r.category,r.strength,r.enabled].join('|')).sort());
    const connected = new Set(graph.edges.flatMap(edge => [edge.source,edge.target]));
    return {structure_changed:signature(graph) !== signature(state.graph), node_count:graph.nodes.length, edge_count:graph.edges.length,
      unconnected_blocks:graph.nodes.filter(node => !connected.has(node.id)).map(node => node.label),
      deterministic_notes:['노션 체험 화면에서만 저장됩니다. 페이지를 새로고침하면 초기 상태로 돌아갑니다.'], llm:{suggestion:null}};
  }
  function profile(request) {
    const context = request.context, explicit = vector(), active = [], evidence = [];
    const wants = {family:['family','leisure'],business:['business','transit'],anniversary:['dining','view'],relax:['wellness']}[context.purpose] || [];
    for (const feature of [...wants,...(context.preferences || [])]) if (feature in explicit) explicit[feature] = 1;
    if (context.children > 0) explicit.family = 1;
    if (context.pet_attending === true) explicit.pet = 1;
    if (context.budget_per_night <= 250000) explicit.value = .6;
    const links = relations().filter(r => r.enabled && r.strength > 0);
    for (const source of sources) {
      if (!request.enabled_sources.includes(source)) continue;
      const values = vector(); let mass = 0;
      for (const event of data.events.filter(e => e.guest_key === request.guest_key && e.source === source)) {
        const used = links.filter(r => r.source === source && r.category === event.category);
        if (!used.length) continue;
        const days = (Date.parse(data.now) - Date.parse(event.occurred_at)) / 86400000;
        const weight = event.strength * Math.exp(-Math.log(2) * days / 90);
        if (weight <= 0) continue;
        mass += weight;
        for (const relation of used) {
          values[relation.feature] += weight * relation.strength;
          evidence.push({source,feature:relation.feature,event_id:event.event_id});
        }
      }
      if (mass > 0) {
        for (const feature of features) values[feature] /= Math.max(mass, 1);
        if (context.pet_attending === false) values.pet = 0;
        if (sum(Object.values(values)) > 0) active.push(values);
      }
    }
    const relevant = evidence.filter(e => context.pet_attending !== false || e.feature !== 'pet');
    const affinity = vector();
    for (const feature of features) affinity[feature] = Math.max(explicit[feature], active.length ? .8 * sum(active.map(v => v[feature])) / active.length : 0);
    return {affinity,explicit,evidence:relevant};
  }
  function eligibility(product, context, nights) {
    const reasons = [], warnings = [], nightly = [];
    if (context.check_in < data.today) reasons.push('입실일 경과');
    if (product.region !== context.region) reasons.push('지역 불일치');
    if (product.capacity < context.adults + context.children) reasons.push('객실 정원 초과');
    if (nights < product.min_nights || nights > product.max_nights) reasons.push('숙박일 수 제한');
    if (data.today < product.booking_start || data.today > product.booking_end) reasons.push('판매 기간 외');
    if (context.check_in < product.stay_start || context.check_out > product.stay_end) reasons.push('투숙 기간 외');
    const policy = product.pet_policy;
    if (context.pet_attending === true) {
      if (!policy.allowed) reasons.push('반려동물 동반 불가');
      else if (!context.pet_weight_kg || !context.pet_count) reasons.push('반려동물 무게·마릿수 확인 필요');
      else {
        if (context.pet_weight_kg > policy.max_weight_kg) reasons.push('반려동물 무게 제한');
        if (context.pet_count > policy.max_count) reasons.push('반려동물 마릿수 제한');
      }
    }
    for (let n = 0; n < nights; n++) {
      const day = new Date(Date.parse(context.check_in) + n * 86400000).toISOString().slice(0,10);
      if ((product.inventory_by_date[day] ?? product.default_inventory) < 1) reasons.push('숙박일 재고 부족');
      nightly.push((product.daily_price_overrides[day] ?? product.price_per_night) + (context.pet_attending === true && policy.allowed ? policy.fee_per_night : 0));
    }
    if (Math.max(...nightly) > context.budget_per_night) reasons.push('1박 예산 초과');
    for (const benefit of product.benefits) if (benefit.quantity < context.adults + context.children) warnings.push(`${benefit.label} ${benefit.quantity}인 포함 / 추가 인원 요금 별도 확인`);
    return {eligible:!reasons.length, reasons:[...new Set(reasons)], warnings, nightly_prices:nightly, total_price:sum(nightly),inventory_status:'synthetic_only'};
  }
  function recommend(request) {
    const context = request.context, nights = (Date.parse(context.check_out) - Date.parse(context.check_in)) / 86400000;
    if (!Number.isInteger(nights) || nights < 1 || nights > 30) throw Error('투숙 기간은 1박에서 30박 사이로 선택해주세요.');
    if (!(context.adults >= 1 && context.adults <= 8 && context.children >= 0 && context.children <= 6 && context.budget_per_night > 0)) throw Error('인원과 예산을 확인해주세요.');
    const p = profile(request), denominator = Math.max(sum(Object.values(p.affinity)), 1), valid = [], excluded = [];
    for (const product of data.catalog) {
      const check = eligibility(product, context, nights);
      if (!check.eligible) { excluded.push({id:product.id,reasons:check.reasons}); continue; }
      const score = .9 * sum(features.map(f => product.features[f] * p.affinity[f])) / denominator + .1 * product.popularity;
      const matches = [...features].sort((a,b) => p.affinity[b] * product.features[b] - p.affinity[a] * product.features[a]);
      const reasons = [];
      for (const f of matches) {
        if (product.features[f] <= 0 || p.affinity[f] <= .05) continue;
        if (p.explicit[f] > 0) reasons.push(`이번 여행의 ${state.bindings.features[f]} 조건과 일치`);
        else {
          const names = [...new Set(p.evidence.filter(e => e.feature === f).map(e => state.bindings.sources[e.source]))];
          if (names.length) reasons.push(`${names.join('·')}의 ${state.bindings.features[f]} ${f === 'pet' ? '관심' : '이용'} 신호와 연결`);
        }
        if (reasons.length >= 3) break;
      }
      if (!reasons.length) reasons.push('선택한 지역·날짜·인원·예산에 맞는 상품');
      valid.push({...product,score,eligibility:check,reasons});
    }
    valid.sort((a,b) => b.score - a.score || a.eligibility.total_price - b.eligibility.total_price || a.id.localeCompare(b.id));
    const recommendations = valid.slice(0, request.top_k || 3), request_id = uid(), questions = [];
    if (p.evidence.some(e => e.feature === 'pet' && e.source !== 'hotel') && context.pet_attending == null) questions.push({id:'pet_attending',text:'반려동물 관련 관심 신호가 있습니다. 이번 여행에 반려동물과 동반하시나요?',reason:'구매 신호만으로 반려동물 소유·동반 여부를 확정하지 않습니다.'});
    if (context.pet_attending === true && (!context.pet_weight_kg || !context.pet_count)) questions.push({id:'pet_details',text:'동반 반려동물의 마릿수와 최대 무게를 알려주세요.',reason:'객실 동반 정책 검증에 필요합니다.'});
    impressions.set(request_id, new Set(recommendations.map(product => product.id)));
    return {request_id,ontology_version:state.version,recommendations,excluded,questions,model:{name:'content',trained_on:null},profile:{affinities:p.affinity,evidence:p.evidence},synthetic_only:true};
  }
  async function api(path, options = {}) {
    const body = options.body ? JSON.parse(options.body) : null;
    if (path === '/api/scenarios') return copy(data.scenarios);
    if (path === '/api/recommend') return recommend(body);
    if (path === '/api/feedback') {
      if (!impressions.get(body.request_id)?.has(body.product_id)) throw Error('표시된 추천 상품만 저장할 수 있습니다.');
      if (!feedback.some(f => f.request_id === body.request_id && f.product_id === body.product_id)) feedback.push(copy(body));
      notify(); return {saved:true,persisted:'session_only'};
    }
    if (path === '/api/admin/graph/validate') return checkGraph(body);
    if (path === '/api/admin/graph') {
      if (options.method === 'PUT') {
        checkGraph(body); state.version++; state.graph = copy(body.graph);
        state.history.unshift({version:state.version,note:body.note || '노션 체험 편집',created_at:new Date().toISOString()});
        notify();
      }
      return {...copy(state),model_compatible:false};
    }
    throw Error('이 기능은 설치형 전체 버전에서 제공됩니다.');
  }
  return {api, reset() { state = copy(original); feedback = []; impressions = new Map(); notify(); }, inspect() { return {state:copy(state),feedback:copy(feedback)}; }};
}

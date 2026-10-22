const $ = id => document.getElementById(id);
const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const won = n => new Intl.NumberFormat('ko-KR').format(n);
let scenarios = [], selected = null, sequence = 0, toastTimer;

function toast(message) {
  $('toast').textContent = message;
  $('toast').hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => $('toast').hidden = true, 4500);
}
async function api(path, body) {
  const response = await fetch(path, body ? {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)} : {});
  const data = await response.json();
  if (!response.ok) throw new Error(Array.isArray(data.detail) ? '여행 날짜·인원·예산을 다시 확인해주세요.' : data.detail || '잠시 후 다시 시도해주세요.');
  return data;
}
const guard = fn => async (...args) => { try { await fn(...args); } catch (error) { toast(error.message); } };
function syncPet() {
  const attending = $('pet').value === 'yes';
  $('pet-details').hidden = !attending;
  $('pet-weight').required = attending;
  $('pet-count').required = attending;
}
function syncDates() {
  const start = $('check-in').value, end = $('check-out').value;
  const nights = (Date.parse(end) - Date.parse(start)) / 86400000;
  $('night-count').textContent = nights > 0 ? `${nights}박` : '';
  $('check-out').setCustomValidity(start && end && nights <= 0 ? '체크아웃은 체크인 다음 날부터 선택해주세요.' : '');
}
function request() {
  return {
    guest_key: selected.request.guest_key,
    enabled_sources: selected.request.enabled_sources, ranking:'hybrid', top_k:3,
    context: {
      check_in:$('check-in').value, check_out:$('check-out').value, region:$('region').value,
      adults:Number($('adults').value), children:Number($('children').value),
      budget_per_night:Number($('budget').value), purpose:$('purpose').value,
      pet_attending:$('pet').value === 'unknown' ? null : $('pet').value === 'yes',
      pet_weight_kg:$('pet').value === 'yes' && $('pet-weight').value ? Number($('pet-weight').value) : null,
      pet_count:$('pet').value === 'yes' && $('pet-count').value ? Number($('pet-count').value) : null
    }
  };
}
async function recommend(scroll = false) {
  const seq = ++sequence;
  $('recommend-button').disabled = true;
  $('results-area').classList.add('loading');
  $('results-area').setAttribute('aria-busy', 'true');
  try {
    const response = await api('/api/recommend', request());
    if (seq !== sequence) return;
    render(response);
    if (scroll) $('results-area').scrollIntoView({behavior:matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth'});
  } catch (error) {
    if (seq === sequence) {
      $('result-summary').textContent = '추천을 불러오지 못했습니다. 잠시 후 객실 찾기를 다시 눌러주세요.';
      $('recommendations').replaceChildren();
      $('question-area').replaceChildren();
      $('result-count').textContent = '';
      toast(error.message);
    }
  } finally {
    if (seq === sequence) {
      $('recommend-button').disabled = false;
      $('results-area').classList.remove('loading');
      $('results-area').setAttribute('aria-busy', 'false');
    }
  }
}
function render(response) {
  $('result-count').textContent = response.recommendations.length + '개';
  $('result-summary').textContent = response.recommendations.length ? '여행 조건에 맞는 객실과 패키지입니다. 추천 이유를 함께 확인해보세요.' : '맞는 객실을 찾지 못했어요. 날짜·예산·인원 또는 반려동물 조건을 바꿔보세요.';
  $('question-area').innerHTML = response.questions.map(q => `<div class="question"><b>${esc(q.text)}</b><p>${esc(q.reason)}</p>${q.id === 'pet_attending' ? '<div class="question-actions"><button data-pet="yes">네, 함께 가요</button><button data-pet="no">아니요</button></div>' : ''}</div>`).join('');
  document.querySelectorAll('[data-pet]').forEach(button => button.onclick = guard(async () => {
    $('pet').value = button.dataset.pet;
    syncPet();
    if (button.dataset.pet === 'no') await recommend();
    else { $('pet-weight').focus(); toast('무게와 마릿수를 알려주세요.'); }
  }));
  const pictures = ['premier-room.webp','hero-room.webp','250818-1-1920-mai-GLOBAL.webp'];
  $('recommendations').innerHTML = response.recommendations.map((p, i) => `
    <article class="product-card">
      <div class="card-visual"><img class="card-photo" loading="lazy" src="/static/assets/lotte/${pictures[i % pictures.length]}" alt="호텔 공간 디자인 참고 이미지, 추천 상품의 실제 사진이 아닙니다"><span class="rank-badge">0${i + 1} · ${p.kind === 'room' ? 'ROOM' : 'PACKAGE'}</span><span class="visual-caption">디자인 참고 이미지</span></div>
      <div class="card-body"><div class="hotel-name">${esc(p.hotel_name)}</div><h3>${esc(p.name)}</h3><p class="product-meta">${esc(p.region)} · 최대 ${p.capacity}인 · ${p.eligibility.nightly_prices.length}박</p>
        <ul class="reasons">${p.reasons.map(reason => `<li>${esc(reason)}</li>`).join('')}</ul>
        <div class="product-price"><div><strong>₩${won(p.eligibility.total_price)}</strong><small>숙박 총액 · 체험용 요금</small></div><button class="save-button" data-save="${esc(p.id)}" aria-label="${esc(p.name)} 관심 저장">♡ 관심 저장</button></div>
        ${p.eligibility.warnings.length ? `<p class="product-warning">${p.eligibility.warnings.map(esc).join('<br>')}</p>` : ''}
      </div>
    </article>`).join('') || '<div class="empty-state">조건에 맞는 상품이 없습니다.</div>';
  window.StayGraphExplain?.mount(response);
  document.querySelectorAll('[data-save]').forEach(button => button.onclick = guard(async () => {
    button.disabled = true;
    try {
      await api('/api/feedback', {request_id:response.request_id, product_id:button.dataset.save, action:'save'});
      button.textContent = '♥ 저장됨';
      button.setAttribute('aria-label', '관심 상품으로 저장됨');
      toast('관심 상품으로 저장했습니다.');
    } catch (error) { button.disabled = false; throw error; }
  }));
}
async function select(id) {
  selected = scenarios.find(s => s.id === id);
  const context = selected.request.context;
  for (const [id, value] of Object.entries({'check-in':context.check_in, 'check-out':context.check_out, region:context.region, adults:context.adults, children:context.children, budget:context.budget_per_night, purpose:context.purpose, pet:'unknown'})) $(id).value = value;
  $('pet-weight').value = '';
  $('pet-count').value = '';
  $('customer-context').textContent = selected.description;
  syncPet(); syncDates();
  await recommend();
}
$('pet').onchange = syncPet;
$('check-in').onchange = syncDates;
$('check-out').onchange = syncDates;
$('booking-form').onsubmit = guard(async event => { event.preventDefault(); syncDates(); if ($('booking-form').reportValidity()) await recommend(true); });
$('booking-form').addEventListener('change', () => { $('result-summary').textContent = '여행 조건을 변경하셨네요. 객실 찾기를 눌러 추천을 다시 받아보세요.'; });
$('customer-scenario').onchange = guard(() => select($('customer-scenario').value));
document.querySelectorAll('[data-purpose]').forEach(link => link.addEventListener('click', () => {
  $('purpose').value = link.dataset.purpose;
  $('purpose').dispatchEvent(new Event('change', {bubbles:true}));
}));

// Start paused so the opening composition remains stable; motion is opt-in.
const slides = [
  {title:'나를 위한 특별한 머무름', eyebrow:'YOUR STAY, THOUGHTFULLY CONNECTED', description:'Every stay, your way.\n당신의 취향과 여행에 어울리는 휴식을 만나보세요.'},
  {title:'설렘은, 여행을 고르는 순간부터', eyebrow:'A JOURNEY THAT BEGINS WITH YOU', description:'A little anticipation, a beautiful journey.\n소중한 사람과 함께할 다음 여행을 준비해보세요.'},
  {title:'도심 속, 나만을 위한 쉼표', eyebrow:'MAKE ROOM FOR SOMETHING SPECIAL', description:'Time to slow down.\n일상에서 잠시 벗어나 온전한 여유를 즐겨보세요.'}
];
let slide = 0, playing = false, slideTimer;
function showSlide(index) {
  slide = (index + slides.length) % slides.length;
  document.querySelectorAll('.hero-image').forEach((image, i) => image.classList.toggle('active', i === slide));
  $('hero-title').textContent = slides[slide].title;
  $('hero-eyebrow').textContent = slides[slide].eyebrow;
  $('hero-description').textContent = slides[slide].description;
  $('hero-description').style.whiteSpace = 'pre-line';
  $('slide-count').textContent = `${slide + 1} / ${slides.length}`;
  $('slide-progress').style.width = `${(slide + 1) / slides.length * 100}%`;
}
function scheduleSlide() {
  clearInterval(slideTimer);
  if (playing && !document.hidden) slideTimer = setInterval(() => showSlide(slide + 1), 6500);
}
$('slide-prev').onclick = () => { showSlide(slide - 1); scheduleSlide(); };
$('slide-next').onclick = () => { showSlide(slide + 1); scheduleSlide(); };
$('slide-pause').onclick = () => {
  playing = !playing;
  $('slide-pause').textContent = playing ? 'Ⅱ' : '▷';
  $('slide-pause').setAttribute('aria-label', playing ? '자동 슬라이드 일시 정지' : '자동 슬라이드 재생');
  $('slide-pause').setAttribute('aria-pressed', String(!playing));
  scheduleSlide();
};
document.addEventListener('visibilitychange', scheduleSlide);
try {
  scenarios = await api('/api/scenarios');
  if (!scenarios.length) throw new Error('체험 고객 정보를 불러오지 못했습니다. 페이지를 새로고침해주세요.');
  $('customer-scenario').innerHTML = scenarios.map(s => `<option value="${esc(s.id)}">${esc(s.title)}</option>`).join('');
  $('customer-scenario').disabled = false;
  await select(scenarios[0].id);
} catch (error) {
  $('results-area').setAttribute('aria-busy','false');
  $('result-summary').textContent = '고객 정보를 불러오지 못했습니다. 페이지를 새로고침해주세요.';
  toast(error.message);
}

/* Shared, optional explanation UI. The standalone Notion demo has no local API. */
(() => {
  const escape = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  let dialog, result, current, controller, serial = 0;
  function ensureDialog() {
    if (dialog) return;
    dialog = document.createElement('dialog');
    dialog.className = 'evidence-dialog';
    dialog.setAttribute('aria-labelledby', 'evidence-title');
    dialog.innerHTML = `<div class="evidence-heading"><div><span>CONNECTED EVIDENCE</span><h2 id="evidence-title">추천 근거 살펴보기</h2><p id="evidence-product"></p></div><button type="button" class="evidence-close" aria-label="근거 창 닫기">×</button></div>
      <div class="evidence-content"><p class="evidence-intro">추천된 상품의 정보와 여행 조건을 연결해 설명합니다.</p>
      <form id="evidence-form"><label for="evidence-question">어떤 점이 궁금하신가요?</label><div class="evidence-input"><input id="evidence-question" maxlength="500" required value="이 상품을 추천한 이유와 이용 조건을 알려주세요."><button type="submit">근거 찾기 →</button></div><div class="evidence-presets"><button type="button" data-question="이 상품을 추천한 이유가 무엇인가요?">추천 이유</button><button type="button" data-question="이 상품의 혜택과 포함 구성을 알려주세요.">포함 혜택</button><button type="button" data-question="반려동물 동반 정책과 추가 요금은?">동반 정책</button><button type="button" data-question="무료 취소가 가능한가요?">취소 규정</button></div><label class="evidence-toggle"><input id="evidence-ai" type="checkbox" checked> 내 PC의 AI로 근거 선택</label></form>
      <p id="evidence-status" role="status"></p><div id="evidence-answer" aria-live="polite"></div><div id="evidence-sources"></div>
      <p class="evidence-footer">합성 데이터 체험 · 실제 호텔 정책·판매가와 다를 수 있습니다. 표시된 경로는 사용된 입력 근거입니다.</p></div>`;
    document.body.append(dialog);
    dialog.querySelector('.evidence-close').onclick = () => dialog.close();
    dialog.addEventListener('close', () => { serial++; controller?.abort(); });
    dialog.querySelector('#evidence-form').onsubmit = event => {event.preventDefault(); if(event.target.reportValidity()) search();};
    dialog.querySelectorAll('[data-question]').forEach(button => button.onclick = () => {dialog.querySelector('#evidence-question').value=button.dataset.question; search();});
  }
  async function search() {
    const seq = ++serial;
    controller?.abort(); controller = new AbortController();
    const status = dialog.querySelector('#evidence-status'), answer = dialog.querySelector('#evidence-answer'), sources = dialog.querySelector('#evidence-sources');
    const controls = [...dialog.querySelectorAll('#evidence-form button')];
    controls.forEach(el => el.disabled=true);
    answer.replaceChildren(); sources.replaceChildren();
    status.textContent='상품과 여행 조건에 연결된 근거를 확인하고 있습니다…';
    dialog.setAttribute('aria-busy','true');
    const timeout=setTimeout(()=>controller?.abort(),22000);
    try {
      const response=await fetch('/api/explain',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({request_id:result.request_id,product_id:current.id,question:dialog.querySelector('#evidence-question').value,generation:dialog.querySelector('#evidence-ai').checked?'auto':'evidence'}),signal:controller.signal});
      const data=await response.json();
      if(seq!==serial)return;
      if(!response.ok)throw new Error(typeof data.detail==='string'?data.detail:'질문을 다시 확인해주세요.');
      const mode=data.generation.mode==='local_llm_grounded_extract'?'내 PC의 AI가 선택한 원문 근거':data.insufficient_evidence?'확인된 근거 없음':'확인된 원문 근거';
      status.textContent=mode+(data.generation.fallback_reason?' · AI 연결 없이도 확인할 수 있습니다.':'');
      answer.textContent=data.answer;
      if(data.citations.length) {
        sources.innerHTML=`<h3>이 설명에 사용한 자료 <span>${data.citations.length}</span></h3>`+data.citations.map(d=>`<details class="evidence-source"><summary><b>[${escape(d.id)}]</b> ${escape(d.source)}</summary><div class="evidence-path">${d.path.map(p=>`<span>${escape(p)}</span>`).join('<i aria-hidden="true">→</i>')}</div><p>${escape(d.text)}</p><small>합성 자료 · 기준 v${data.ontology_version} · 자료 ${escape(d.version)}</small></details>`).join('');
      }
      if(document.body.classList.contains('admin-page')) {
        const info=document.createElement('p'); info.className='evidence-admin-note';
        info.textContent=`GraphRAG · 상품 기준 2단계 그래프 검색 · 검색 ${data.retrieval.candidate_count} / 인용 ${data.retrieval.selected_count} · 추천 순위 유지 · ${data.generation.model||'원문 기반 대체 응답'} · 입력 경로는 모델 점수의 인과적 기여도가 아닙니다.`;
        sources.append(info);
        const button=document.createElement('button'); button.className='evidence-export'; button.textContent='근거·그래프 JSON 저장 ↓';
        button.onclick=()=>{const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download='staygraph-evidence.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}; sources.append(button);
      }
    } catch(error) {
      if(seq===serial)status.textContent=error.name==='AbortError'?'설명이 지연되었습니다. AI 선택을 끄고 다시 확인할 수 있습니다.':error.message;
    } finally {
      clearTimeout(timeout);
      if(seq===serial){controls.forEach(el=>el.disabled=false);dialog.setAttribute('aria-busy','false');}
    }
  }
  window.StayGraphExplain = {mount(response) {
    if(dialog?.open)dialog.close();
    result=response;
    document.querySelectorAll('#recommendations .product-card').forEach((card,index)=>{
      const product=response.recommendations[index]; if(!product)return;
      const button=document.createElement('button'); button.className='explain-button'; button.type='button'; button.textContent='추천 근거 살펴보기 ↗'; button.dataset.explain=product.id;
      button.onclick=()=>{ensureDialog();current=product;dialog.querySelector('#evidence-product').textContent=product.hotel_name+' · '+product.name;dialog.querySelector('#evidence-question').value='이 상품을 추천한 이유와 이용 조건을 알려주세요.';dialog.showModal();search();};
      card.querySelector('.card-body').append(button);
    });
  }};
})();

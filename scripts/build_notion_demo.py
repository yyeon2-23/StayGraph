"""Create a self-contained Notion HTML embed from the real customer/editor UI."""
import base64
import io
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from lotte_ax.data import read_data
from lotte_ax.graph_editor import graph_payload
from lotte_ax.pipeline import normalize
from lotte_ax.schema import Ontology, SOURCES


def read(name):
    return (ROOT / 'web' / name).read_text(encoding='utf-8')


def js(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':')).replace('<', '\\u003c')


def main():
    now = datetime.now(timezone.utc)
    ontology = Ontology.model_validate(read_data('ontology.json'))
    events = []
    for source in SOURCES:
        accepted, _ = normalize(source, read_data('source_events.json')[source], read_data('identity_links.json'), read_data('consents.json'), ontology, now)
        events.extend(event.model_dump(mode='json') for event in accepted)
    payload = graph_payload(ontology, [{'version':ontology.version,'note':'노션 체험 기본 상태','created_at':now.isoformat()}])
    data = {'now':now.isoformat(), 'today':now.astimezone(timezone(timedelta(hours=9))).date().isoformat(),
            'catalog':read_data('catalog.json'), 'scenarios':read_data('scenarios.json'), 'graph':payload, 'events':events}
    customer = re.search(r'<body[^>]*>(.*?)</body>', read('index.html'), re.S).group(1)
    customer = re.sub(r'src="/static/assets/lotte/([^"]+)"', r'data-asset="\1"', customer)
    customer = customer.replace('합성 데이터 체험', '노션 체험')
    editor = read('graph-editor.js').replace('export function createGraphEditor', 'function createGraphEditor')
    editor = editor.replace('서버에 저장된 버전 불러오기', '이 체험 화면에 저장된 버전 불러오기')
    editor = editor.replace('추천 관계가 변경됩니다. 저장 후 기본 추천을 사용하며 GNN 재학습이 필요합니다.', '추천 관계가 변경됩니다. 체험 화면의 콘텐츠 기반 추천에 반영됩니다.')
    # Chromium suppresses native HTML5 dragover/drop in some opaque-origin
    # embeds. Pointer capture works without granting the iframe a shared origin.
    native_palette = "root.querySelectorAll('.palette-block').forEach(el=>{el.onclick=()=>addNode(el.dataset.kind);el.addEventListener('dragstart',e=>{e.dataTransfer.setData('application/x-staygraph-block',el.dataset.kind);e.dataTransfer.effectAllowed='copy';});});"
    pointer_palette = """root.querySelectorAll('.palette-block').forEach(el=>{
      el.draggable=false;el.style.touchAction='none';let gesture=null,suppressClick=false;
      el.onclick=()=>{if(suppressClick){suppressClick=false;return;}addNode(el.dataset.kind);};
      el.addEventListener('pointerdown',event=>{if(event.button!==0)return;gesture={x:event.clientX,y:event.clientY,moved:false};el.setPointerCapture(event.pointerId);});
      el.addEventListener('pointermove',event=>{if(!gesture)return;if(Math.abs(event.clientX-gesture.x)+Math.abs(event.clientY-gesture.y)>6){gesture.moved=true;q('ed-stage').classList.add('drop-target');}});
      el.addEventListener('pointerup',event=>{const g=gesture;gesture=null;q('ed-stage').classList.remove('drop-target');if(el.hasPointerCapture(event.pointerId))el.releasePointerCapture(event.pointerId);if(!g?.moved)return;suppressClick=true;setTimeout(()=>suppressClick=false,0);const rect=svg.getBoundingClientRect();if(event.clientX>=rect.left&&event.clientX<=rect.right&&event.clientY>=rect.top&&event.clientY<=rect.bottom)addNode(el.dataset.kind,worldPoint(event.clientX,event.clientY));});
      el.addEventListener('pointercancel',()=>{gesture=null;q('ed-stage').classList.remove('drop-target');});
    });"""
    assert native_palette in editor
    editor = editor.replace(native_palette, pointer_palette)
    customer_js = read('customer.js').replace('src="/static/assets/lotte/${pictures[i % pictures.length]}"', 'src="${NOTION_ASSETS[pictures[i % pictures.length]]}"')
    customer_js = customer_js.replace("try {\n  scenarios = await api", "window.refreshNotionCustomer = () => recommend();\ntry {\n  scenarios = await api")
    customer_js = customer_js.replace("toast('관심 상품으로 저장했습니다.');", "toast('이 체험 화면에 관심 상품을 저장했습니다.');")
    # A script-only HTML sandbox may block native form submission before the
    # submit handler runs. Use the same validation/search handler via a button.
    customer_js += "\n$('recommend-button').type='button'; $('recommend-button').onclick=$('booking-form').onsubmit;\n$('booking-form').addEventListener('keydown', event => {if(event.key==='Enter'){event.preventDefault(); $('recommend-button').click();}});\n"
    customer_css = read('customer.css')
    common_css = re.sub(r'@import[^;]+;', '', read('hotel-base.css'))
    admin_css = read('style.css') + common_css + read('editor.css') + read('admin-theme.css')
    admin_html = '''<main class="notion-admin-main"><section class="tab-page active"><div class="admin-heading"><div><div class="eyebrow">ONTOLOGY WORKSPACE</div><h1>관계를 그리는 작업실</h1><p>블록을 놓고 연결하세요. 검증 후 저장하면 고객 추천에 반영됩니다.</p></div><button id="back-to-customer" class="secondary">고객 화면으로 ↗</button></div><div class="notion-editor-note">노션 체험 화면에만 저장됩니다. 새로고침하면 초기화되며 PC의 원본 데이터는 변경되지 않습니다.</div><div id="ontology-editor"></div></section></main>'''
    toolbar = '''<nav class="notion-toolbar" aria-label="체험 화면 전환"><strong>STAYGRAPH <small>NOTION DEMO</small></strong><div class="notion-view-buttons"><button id="view-customer" aria-pressed="true">고객 페이지</button><button id="view-admin" aria-pressed="false">관리자 편집</button></div><span id="notion-state">규칙 v1 · 관심 0</span><button id="reset-demo">체험 초기화</button></nav><div class="notion-session-note">설치 없는 체험판 · 콘텐츠 기반 추천 · 합성 데이터 · 새로고침 시 편집 초기화</div>'''
    shell_css = '''.notion-toolbar{position:sticky;top:0;z-index:50;display:flex;align-items:center;gap:18px;background:#242322;color:white;padding:13px 22px;border-bottom:1px solid #48413a;min-height:66px}.notion-toolbar strong{font-size:16px;letter-spacing:1px}.notion-toolbar strong small{display:block;font-size:8px;color:#c3b09e;letter-spacing:2px;margin-top:4px}.notion-view-buttons{display:flex;gap:6px;margin-left:10px}.notion-toolbar button{border:1px solid #756656;background:transparent;color:#eee3da;border-radius:2px;padding:10px 14px;font-size:12px}.notion-toolbar button[aria-pressed=true]{background:#816c5b;color:#fff;border-color:#816c5b}#notion-state{font-size:11px;color:#d2c5ba;margin-left:auto}.notion-toolbar #reset-demo{font-size:11px}.notion-session-note{padding:10px 22px;background:#f3eee8;color:#78634f;font-size:11px;line-height:1.6;border-bottom:1px solid #ddd4ca}#customer-view{position:relative}.notion-editor-note{padding:14px 18px;margin-bottom:18px;background:#f0e9e1;color:#816c5b;font-size:12px;line-height:1.6}.admin-page main.notion-admin-main{margin:0;padding:0 24px 35px}.admin-page .editor-grid{grid-template-columns:145px minmax(0,1fr) 210px}.admin-page .editor-stage{height:620px}.admin-page .block-inspector{max-height:620px}.admin-page .editor-grid{min-height:620px}.notion-notification{position:fixed;bottom:20px;left:50%;transform:translateX(-50%);z-index:90;padding:14px 22px;background:#302922;color:#fff;max-width:85vw;font-size:12px;box-shadow:0 4px 20px #0002;line-height:1.7}.admin-page #customer-view,.customer-page #admin-view{display:none!important}@media(max-width:900px){.admin-page .editor-grid{grid-template-columns:120px minmax(0,1fr)}.admin-page .block-inspector{max-height:none}.notion-toolbar{gap:10px;padding:11px 14px}.notion-toolbar strong{font-size:12px}.notion-toolbar #notion-state{display:none}.notion-toolbar #reset-demo{margin-left:auto}.notion-view-buttons{margin-left:0}.notion-toolbar button{padding:9px 11px;font-size:11px}}@media(max-width:650px){.notion-toolbar{flex-wrap:wrap;gap:9px}.notion-toolbar strong{width:100%;font-size:12px;display:flex;align-items:center;gap:10px}.notion-toolbar strong small{margin:0;font-size:7px}.notion-session-note{padding:10px 14px;font-size:10px}.notion-toolbar button{padding:8px 10px}.admin-page main.notion-admin-main{padding:0 12px 25px}.admin-page .editor-grid{display:flex;min-height:0}.admin-page .editor-stage{height:510px}.admin-page .block-inspector{max-height:none}.notion-editor-note{font-size:11px}}'''
    assets = {}
    for name in ['hero-room.webp','premier-room.webp','1358-1920-mai-LTSE.webp','250818-1-1920-mai-GLOBAL.webp','250113-02-2000-mai-LTSE.webp','180711-10-2000-fac-seoul-hotel.jpg.thumb.768.768.webp']:
        assets[name] = 'data:image/webp;base64,' + base64.b64encode((ROOT / 'web/assets/lotte' / name).read_bytes()).decode()

    # Subset only font glyphs displayed by this artifact. Free-form text falls back
    # to the platform's Korean font, keeping the uploaded HTML below 5 MiB.
    from fontTools.ttLib import TTFont
    from fontTools import subset
    text = customer + customer_js + editor + read('notion-demo.js') + js(data) + admin_html + toolbar
    chars = {ord(c) for c in text}
    font_faces = []
    for path in sorted((ROOT / 'web/assets/lotte').glob('*.woff2')):
        font = TTFont(path)
        used = chars.intersection(font.getBestCmap())
        if not used: continue
        options = subset.Options()
        options.flavor = 'woff2'
        worker = subset.Subsetter(options=options)
        worker.populate(unicodes=used)
        worker.subset(font)
        stream = io.BytesIO(); font.save(stream)
        ranges = ','.join(f'U+{n:X}' for n in sorted(used))
        encoded = base64.b64encode(stream.getvalue()).decode()
        font_faces.append(f"@font-face{{font-family:'Pretendard Variable';font-style:normal;font-weight:45 920;font-display:swap;src:url(data:font/woff2;base64,{encoded}) format('woff2');unicode-range:{ranges}}}")
    bootstrap = '''
const demo = createNotionDemo(DEMO_DATA);
window.stayGraphNotion = demo;
document.getElementById('customer-view').innerHTML = CUSTOMER_HTML;
document.getElementById('admin-view').innerHTML = ADMIN_HTML;
document.querySelectorAll('[data-asset]').forEach(image => image.src = NOTION_ASSETS[image.dataset.asset]);
let adminEditor, currentView = 'customer', noticeTimer;
const customerStyles = document.getElementById('customer-styles'), adminStyles = document.getElementById('admin-styles');
adminStyles.disabled = true;
const safeText = value => String(value ?? '').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
function notify(message) {
  const node = document.getElementById('notion-toast'); node.textContent = message; node.hidden = false;
  clearTimeout(noticeTimer); noticeTimer = setTimeout(() => node.hidden = true, 4000);
}
async function showView(view) {
  currentView = view; document.body.className = view + '-page';
  customerStyles.disabled = view !== 'customer'; adminStyles.disabled = view !== 'admin';
  document.getElementById('view-customer').setAttribute('aria-pressed', String(view === 'customer'));
  document.getElementById('view-admin').setAttribute('aria-pressed', String(view === 'admin'));
  if (view === 'admin') {
    if (!adminEditor) adminEditor = createGraphEditor(document.getElementById('ontology-editor'), {api:demo.api, toast:notify, esc:safeText});
    await adminEditor.open();
  } else if (window.refreshNotionCustomer) await window.refreshNotionCustomer();
  window.scrollTo({top:0, behavior:'instant'});
}
document.getElementById('view-customer').onclick = () => showView('customer');
document.getElementById('view-admin').onclick = () => showView('admin');
document.getElementById('back-to-customer').onclick = () => showView('customer');
document.getElementById('reset-demo').onclick = async () => {
  demo.reset();
  if (adminEditor) document.getElementById('ed-reload').click();
  if (window.refreshNotionCustomer) await window.refreshNotionCustomer();
  notify('체험 편집과 관심 저장을 초기화했습니다.');
};
document.addEventListener('demo-state', event => {
  document.getElementById('notion-state').textContent = `규칙 v${event.detail.version} · 관심 ${event.detail.saved}`;
});
document.addEventListener('click', event => {
  const anchor = event.target.closest('a');
  if (anchor && ['/', '/admin'].includes(anchor.getAttribute('href'))) {
    event.preventDefault(); showView(anchor.getAttribute('href') === '/admin' ? 'admin' : 'customer');
  }
});
async function demoFetch(path, options) {
  try { const value = await demo.api(path, options); return {ok:true, json:async()=>value}; }
  catch(error) { return {ok:false, json:async()=>({detail:error.message})}; }
}
'''
    document = '<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>StayGraph · 노션 테스트</title>'
    document += '<style>' + '\n'.join(font_faces) + common_css + '</style>'
    document += '<style id="customer-styles">' + customer_css + '</style><style id="admin-styles">' + admin_css + '</style><style>' + shell_css + '</style></head><body class="customer-page">'
    document += toolbar + '<div id="customer-view"></div><div id="admin-view"></div><div id="notion-toast" class="notion-notification" role="status" hidden></div>'
    document += '<script>const DEMO_DATA=' + js(data) + ';const NOTION_ASSETS=' + js(assets) + ';const CUSTOMER_HTML=' + js(customer) + ';const ADMIN_HTML=' + js(admin_html) + ';\n'
    document += read('notion-demo.js') + '\n' + editor + '\n' + bootstrap + '\n(async function(){ const fetch = demoFetch;\n' + customer_js + '\n})();</script>'
    license_text = (ROOT / 'web/assets/lotte/OFL.txt').read_text(encoding='utf-8').replace('--','—')
    document += '<!-- Pretendard subsets derived for the displayed text.\n' + license_text + '\nPhotos: LOTTE HOTELS, supplied reference assets. -->\n</body></html>'
    output = ROOT / 'dist/StayGraph-Notion-Test.html'
    output.write_text(document, encoding='utf-8')
    (ROOT / 'artifacts/notion-demo-fixture.json').write_text(js(data), encoding='utf-8')
    print(f'Built {output.name}: {output.stat().st_size:,} bytes, {len(events)} authorized synthetic events, {len(font_faces)} embedded font subsets.')
    assert output.stat().st_size < 5 * 1024 * 1024


if __name__ == '__main__':
    main()

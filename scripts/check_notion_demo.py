"""Exercise the standalone artifact inside an opaque script-only iframe."""
import json
import sys
import tempfile
from datetime import datetime
from pathlib import Path

from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from lotte_ax.engine import Engine
from lotte_ax.schema import RecommendRequest
from lotte_ax.store import Store


def main():
    fixture = json.loads((ROOT / 'artifacts/notion-demo-fixture.json').read_text(encoding='utf-8'))
    errors, requests = [], []
    with tempfile.TemporaryDirectory() as directory, sync_playwright() as playwright:
        engine = Engine(Store(Path(directory) / 'notion-test.sqlite3'))
        browser = playwright.chromium.launch(channel='msedge')
        page = browser.new_page(viewport={'width':1440,'height':1100})
        page.goto('http://127.0.0.1:8765/api/health', wait_until='networkidle')
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.on('console', lambda message: print('Browser:', message.text, flush=True) if message.type == 'error' else None)
        page.on('request', lambda request: requests.append(request.url) if request.url.startswith('http') else None)
        page.set_content('<style>body{margin:0}iframe{border:0;width:100%;height:100vh}</style><iframe id="demo" sandbox="allow-scripts"></iframe>')
        page.locator('#demo').evaluate('(frame,html) => frame.srcdoc=html', (ROOT / 'dist/StayGraph-Notion-Test.html').read_text(encoding='utf-8'))
        frame = page.frame_locator('#demo')
        expect(frame.locator('.product-card')).to_have_count(3)
        inner = page.frames[1]
        inner.evaluate('() => document.fonts.ready')

        # The embedded implementation must match the established content engine.
        parity = []
        for scenario in fixture['scenarios']:
            req = scenario['request'] | {'ranking':'content'}
            expected = engine.recommend(RecommendRequest.model_validate(req), now=datetime.fromisoformat(fixture['now']))
            actual = inner.evaluate('(req) => stayGraphNotion.api("/api/recommend", {body:JSON.stringify(req)})', req)
            assert [p['id'] for p in actual['recommendations']] == [p['id'] for p in expected['recommendations']], scenario['id']
            for a,b in zip(actual['recommendations'],expected['recommendations']):
                assert a['eligibility']['total_price'] == b['eligibility']['total_price']
                assert abs(a['score'] - b['score']) < .0001
            assert [q['id'] for q in actual['questions']] == [q['id'] for q in expected['questions']]
            parity.append(scenario['id'])
        print('Content ranking parity:', parity, flush=True)
        page.screenshot(path=str(ROOT / 'artifacts/notion-customer-preview.png'))
        frame.locator('#customer-scenario').select_option('pet')
        expect(frame.locator('#question-area')).to_contain_text('동반하시나요')
        frame.locator('[data-pet="yes"]').click()
        frame.locator('#pet-weight').fill('5')
        frame.locator('#pet-count').fill('1')
        frame.locator('#recommend-button').click()
        expect(frame.locator('.product-card')).to_have_count(2)
        frame.locator('.save-button').first.click()
        expect(frame.locator('#notion-state')).to_contain_text('관심 1')
        frame.locator('#view-admin').click()
        expect(frame.locator('.editor-node')).to_have_count(14)
        original_edges = frame.locator('.editor-edge').count()
        page.screenshot(path=str(ROOT / 'artifacts/notion-admin-preview.png'))
        frame.locator('#add-source').drag_to(frame.locator('#ed-canvas'), target_position={'x':190,'y':170})
        if frame.locator('.editor-node').count() != 15:
            print('Drag errors:', errors, 'message:', frame.locator('#notion-toast').text_content(), flush=True)
            page.screenshot(path=str(ROOT / 'artifacts/design-reference/notion-drag-failure.png'))
        expect(frame.locator('.editor-node')).to_have_count(15)
        frame.locator('#ed-node-label').fill('노션 연결 테스트')
        frame.locator('#ed-node-label').press('Tab')
        frame.locator('#ed-node-binding').select_option('shopping')
        source_id = frame.locator('.editor-node').last.get_attribute('data-node')
        frame.locator('#add-preference').click()
        frame.locator('#ed-node-binding').select_option('value')
        target_id = frame.locator('.editor-node').last.get_attribute('data-node')
        frame.locator(f'[data-node="{source_id}"] [data-port="out"]').drag_to(frame.locator(f'[data-node="{target_id}"] [data-port="in"]'))
        expect(frame.locator('.editor-edge')).to_have_count(original_edges + 1)
        frame.locator('#ed-category-choice').select_option('pet_supplies')
        frame.locator('#ed-strength').fill('1')
        frame.locator('#ed-strength').dispatch_event('change')
        frame.locator('#ed-validate').click()
        expect(frame.locator('#ed-review')).to_contain_text('검증 통과')
        frame.locator('#ed-save').click()
        expect(frame.locator('#ed-version')).to_have_text('v2')
        frame.locator('#view-customer').click()
        expect(frame.locator('#notion-state')).to_contain_text('규칙 v2')
        req = next(s['request'] for s in fixture['scenarios'] if s['id'] == 'pet')
        result = inner.evaluate('(req) => stayGraphNotion.api("/api/recommend", {body:JSON.stringify(req)})', req)
        assert result['ontology_version'] == 2
        assert result['profile']['affinities']['value'] > 0
        frame.locator('#view-admin').click()
        expect(frame.locator('.editor-node')).to_have_count(16)
        frame.locator(f'[data-node="{target_id}"] .node-label').click()
        frame.locator('#ed-delete').click()
        expect(frame.locator('.editor-node')).to_have_count(15)
        expect(frame.locator('.editor-edge')).to_have_count(original_edges)
        frame.locator('#ed-undo').click()
        expect(frame.locator('.editor-node')).to_have_count(16)
        inner.evaluate('window.scrollTo({top:0,behavior:"instant"})')
        page.screenshot(path=str(ROOT / 'artifacts/notion-admin-preview.png'))
        frame.locator('#reset-demo').click()
        expect(frame.locator('.editor-node')).to_have_count(14)
        expect(frame.locator('#ed-version')).to_have_text('v1')
        expect(frame.locator('#notion-state')).to_contain_text('관심 0')
        page.set_viewport_size({'width':390,'height':844})
        assert inner.evaluate('document.documentElement.scrollWidth <= innerWidth')
        frame.locator('#view-customer').click()
        assert inner.evaluate('document.documentElement.scrollWidth <= innerWidth')
        # Explicitly confirm that refreshing the artifact starts a clean session.
        page.locator('#demo').evaluate('(frame) => frame.srcdoc=frame.srcdoc')
        expect(frame.locator('.product-card')).to_have_count(3)
        expect(frame.locator('#notion-state')).to_contain_text('규칙 v1 · 관심 0')
        browser.close()
    assert not errors, errors
    assert not requests, requests
    report = {'passed':True, 'sandbox':'allow-scripts (opaque origin)', 'external_requests':requests, 'javascript_errors':errors,
              'content_engine_parity':parity, 'checks':['customer recommendations','pet confirmation and policy filtering','interest save','palette drag and drop','port drag connection','relation properties','validation and session save','saved relation changes recommendation profile','switching views retains edits','node and relation deletion','undo','reset','mobile layout','reload initializes session']}
    (ROOT / 'artifacts/notion-browser-check.json').write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False))


if __name__ == '__main__':
    main()

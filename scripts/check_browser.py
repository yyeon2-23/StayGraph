"""Browser regression against a temporary database/server. Never edits the user's graph."""
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import urlopen

from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]


def capture(page, name, full=True):
    # Full-page captures must also load images below the viewport.
    page.evaluate("""async () => {
        await document.fonts.ready;
        await Promise.all([...document.images].map(image => {
            image.loading = 'eager';
            return image.decode();
        }));
        window.scrollTo({top: 0, behavior: 'instant'});
    }""")
    page.screenshot(path=str(ROOT / 'artifacts' / name), full_page=full)


def drag(page, locator, dx, dy):
    box = locator.bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + dx, y + dy, steps=12)
    page.mouse.up()


def check_explanations(page, admin=False):
    names = page.locator('.product-card h3').all_text_contents()
    with page.expect_response('**/api/explain') as response:
        page.locator('[data-explain]').first.click()
    data = response.value.json()
    assert data['ranking_unchanged'] and data['citations']
    expect(page.locator('#evidence-answer')).to_contain_text('[D')
    page.locator('.evidence-source summary').first.click()
    page.screenshot(path=str(ROOT/'artifacts'/('graphrag-admin.png' if admin else 'graphrag-customer.png')))
    if not admin:
        viewport=page.viewport_size
        page.set_viewport_size({'width':390,'height':844})
        assert page.locator('.evidence-dialog').bounding_box()['width'] <= 390
        assert page.locator('.evidence-dialog').evaluate('(el)=>el.scrollWidth <= el.clientWidth')
        page.screenshot(path=str(ROOT/'artifacts/graphrag-mobile.png'))
        page.set_viewport_size(viewport)
    if admin:
        with page.expect_download() as download:
            page.locator('.evidence-export').click()
        assert download.value.suggested_filename == 'staygraph-evidence.json'
    with page.expect_response('**/api/explain') as response:
        page.locator('[data-question="무료 취소가 가능한가요?"]').click()
    assert response.value.json()['insufficient_evidence']
    expect(page.locator('#evidence-answer')).to_contain_text('확인할 수 있는 근거가 없습니다')
    page.locator('#evidence-ai').uncheck()
    with page.expect_response('**/api/explain') as response:
        page.locator('[data-question="이 상품의 혜택과 포함 구성을 알려주세요."]').click()
    assert response.value.json()['generation']['mode'] == 'evidence_only'
    page.keyboard.press('Escape')
    expect(page.locator('.evidence-dialog')).not_to_be_visible()
    assert names == page.locator('.product-card h3').all_text_contents()


def check(base):
    errors, failed = [], []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge")
        page = browser.new_page(viewport={"width": 1600, "height": 1100}, device_scale_factor=1)
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("response", lambda response: failed.append(f"{response.status} {response.url}") if response.status >= 400 and response.url.startswith(base) else None)
        page.goto(base, wait_until="networkidle")
        expect(page.locator(".product-card")).to_have_count(3)
        assert page.locator('#ontology-editor, #ranking, #metrics').count() == 0
        capture(page, 'customer-preview.png')
        capture(page, 'customer-hero-preview.png', full=False)
        check_explanations(page)
        page.locator('#slide-next').click()
        expect(page.locator('#slide-count')).to_have_text('2 / 3')
        expect(page.locator('#hero-title')).to_contain_text('설렘')
        page.locator('#slide-prev').click()
        expect(page.locator('#slide-count')).to_have_text('1 / 3')
        page.locator('#slide-pause').click()
        expect(page.locator('#slide-pause')).to_have_attribute('aria-pressed', 'false')
        page.locator('#slide-pause').click()
        expect(page.locator('#slide-pause')).to_have_attribute('aria-pressed', 'true')
        page.locator('[data-purpose="relax"]').click()
        expect(page.locator('#purpose')).to_have_value('relax')
        page.locator('#check-out').fill(page.locator('#check-in').input_value())
        page.locator('#check-out').dispatch_event('change')
        assert not page.locator('#check-out').evaluate('(input) => input.checkValidity()')
        for scenario in ["business", "anniversary", "new", "pet"]:
            with page.expect_response("**/api/recommend"):
                page.locator("#customer-scenario").select_option(scenario)
            expect(page.locator(".product-card")).to_have_count(3)
        expect(page.locator("#question-area")).to_contain_text("동반하시나요")
        page.locator('[data-pet="yes"]').click()
        page.locator("#pet-weight").fill("5")
        page.locator("#pet-count").fill("1")
        with page.expect_response("**/api/recommend"):
            page.locator("#recommend-button").click()
        expect(page.locator(".product-card")).to_have_count(2)
        page.locator(".save-button").first.click()
        expect(page.locator(".save-button").first).to_have_text("♥ 저장됨")
        page.set_viewport_size({"width": 390, "height": 844})
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        page.evaluate("document.getElementById('toast').hidden = true")
        capture(page, 'customer-mobile-preview.png')
        page.set_viewport_size({"width": 820, "height": 1180})
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        capture(page, 'customer-tablet-preview.png', full=False)
        page.set_viewport_size({"width": 1600, "height": 1100})
        page.goto(base + "/admin", wait_until="networkidle")
        expect(page.locator(".editor-node")).to_have_count(14)
        expect(page.locator('#ontology-json')).to_have_count(0)
        capture(page, 'admin-editor-preview.png')
        original_edges = page.locator('.editor-edge').count()
        print('Customer scenarios and page separation passed.', flush=True)

        # Native HTML drag-and-drop from palette, followed by binding in the GUI.
        page.locator('#add-source').drag_to(page.locator('#ed-canvas'), target_position={"x": 190, "y": 170})
        expect(page.locator('.editor-node')).to_have_count(15)
        source_id = page.locator('.editor-node').last.get_attribute('data-node')
        page.locator('#ed-node-label').fill('GUI 테스트 출처')
        page.locator('#ed-node-label').press('Tab')
        page.locator('#ed-node-binding').select_option('shopping')
        page.locator('#add-preference').click()
        expect(page.locator('.editor-node')).to_have_count(16)
        preference_id = page.locator('.editor-node').last.get_attribute('data-node')
        page.locator('#ed-node-label').fill('산책과 휴식')
        page.locator('#ed-node-label').press('Tab')
        page.locator('#ed-node-binding').select_option('wellness')
        source = page.locator(f'.editor-node[data-node="{source_id}"]')
        preference = page.locator(f'.editor-node[data-node="{preference_id}"]')
        old_transform = preference.get_attribute('transform')
        drag(page, preference.locator('.node-label'), 65, 45)
        assert preference.get_attribute('transform') != old_transform
        source.locator('[data-port="out"]').drag_to(preference.locator('[data-port="in"]'))
        expect(page.locator('.editor-edge')).to_have_count(original_edges + 1)
        expect(page.locator('#ed-strength')).to_be_visible()
        page.locator('#ed-category-choice').select_option('pet_supplies')
        expect(page.locator('#ed-custom-wrap')).to_be_hidden()
        page.locator('#ed-strength').fill('0.55')
        page.locator('#ed-strength').dispatch_event('change')
        expect(page.locator('#ed-strength-value')).to_have_text('0.55')
        page.locator('#ed-note').fill('브라우저 GUI 연결·드래그 검증')
        page.locator('#ed-validate').click()
        expect(page.locator('#ed-review')).to_contain_text('검증 통과')
        expect(page.locator('#ed-save')).to_be_enabled()
        with page.expect_response('**/api/admin/graph') as saved:
            page.locator('#ed-save').click()
        payload = saved.value.json()
        assert payload['version'] == 2
        page.reload(wait_until='networkidle')
        expect(page.locator('.editor-node')).to_have_count(16)
        expect(page.locator('#ed-version')).to_have_text('v2')
        persisted = page.request.get(base + '/api/admin/graph').json()
        assert any(n['label'] == '산책과 휴식' for n in persisted['graph']['nodes'])
        assert any(e['source'] == source_id and e['target'] == preference_id and e['strength'] == .55 for e in persisted['graph']['edges'])
        print('Palette drop, node move, port connection, property edits and persistence passed.', flush=True)

        # Cascade delete, undo/redo and single edge deletion, all through visible controls.
        page.locator(f'.editor-node[data-node="{preference_id}"] .node-label').click()
        page.locator('#ed-delete').click()
        expect(page.locator('.editor-node')).to_have_count(15)
        expect(page.locator('.editor-edge')).to_have_count(original_edges)
        page.locator('#ed-undo').click()
        expect(page.locator('.editor-node')).to_have_count(16)
        expect(page.locator('.editor-edge')).to_have_count(original_edges + 1)
        page.locator('#ed-redo').click()
        expect(page.locator('.editor-node')).to_have_count(15)
        page.locator('#ed-undo').click()
        page.locator('[data-inspect-edge]').first.click()
        page.locator('#ed-delete').click()
        expect(page.locator('.editor-edge')).to_have_count(original_edges)
        page.locator('#ed-undo').click()
        expect(page.locator('.editor-edge')).to_have_count(original_edges + 1)
        expect(page.locator('#ed-status')).to_have_text('저장된 버전')

        # Accessible click-based connection workflow, then undo its draft change.
        page.locator('#ed-add-edge').click()
        page.locator('#ed-connect-source').select_option('hotel')
        page.locator('#ed-connect-target').select_option('pet')
        page.locator('#ed-connect-submit').click()
        expect(page.locator('.editor-edge')).to_have_count(original_edges + 2)
        page.locator('#ed-undo').click()
        expect(page.locator('#ed-status')).to_have_text('저장된 버전')
        old_zoom = page.locator('#ed-zoom').inner_text()
        page.locator('#ed-zoom-out').click()
        assert page.locator('#ed-zoom').inner_text() != old_zoom
        page.locator('#ed-fit').click()
        # Invalid direction fails locally, without adding a relation.
        page.locator('.editor-node[data-node="hotel"] [data-port="out"]').drag_to(page.locator('.editor-node[data-node="members"] [data-port="out"]'))
        expect(page.locator('.editor-edge')).to_have_count(original_edges + 1)

        page.locator('[data-tab="data"]').click()
        expect(page.locator('#raw-data')).not_to_have_value('')
        page.locator('#ingest-preview').click()
        expect(page.locator('#ingest-summary')).to_contain_text('정상')
        page.locator('[data-tab="evaluation"]').click()
        expect(page.locator('#evaluation-table tbody tr')).to_have_count(12)
        expect(page.locator('#evaluation-summary')).to_contain_text('현재 온톨로지가 평가 당시와 다릅니다')
        page.locator('[data-tab="recommend"]').click()
        check_explanations(page, admin=True)
        with page.expect_response('**/api/recommend') as recommendation:
            page.locator('.scenario[data-id="pet"]').click()
        assert recommendation.value.json()['ontology_version'] == 2
        with page.expect_download() as download:
            page.locator('#download').click()
        assert download.value.suggested_filename == 'staygraph-pet.json'
        page.locator('[data-tab="ontology"]').click()
        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_function("parseInt(document.getElementById('ed-zoom').textContent) < 60")
        assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
        page.evaluate("document.getElementById('toast').hidden = true")
        page.screenshot(path=str(ROOT / 'artifacts' / 'admin-mobile-preview.png'), full_page=True)
        browser.close()
    assert not errors, errors
    assert not failed, failed
    report = {"passed": True, "isolated_database": True, "javascript_errors": errors, "http_errors": failed, "checks": ["separate customer/admin pages", "5 customer scenarios", "pet confirmation", "feedback", "palette drag and drop", "node drag", "port drag connection", "node and edge properties", "GUI validation and save", "reload persistence", "cascade node deletion", "edge deletion", "undo and redo", "click connection alternative", "invalid direction rejection", "zoom and fit", "data preview", "evaluation version warning", "recommendation uses saved ontology", "JSON download", "mobile layouts", "hero slide navigation and playback controls", "experience links update purpose", "checkout date validation", "tablet layout", "local photos and fonts load", "GraphRAG customer and admin dialogs", "cited evidence and unchanged ranking", "unsupported policy abstention", "local model fallback and evidence mode", "GraphRAG mobile layout and evidence export"]}
    (ROOT / 'artifacts' / 'browser-check.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps(report))


def main():
    with tempfile.TemporaryDirectory() as directory:
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        env = os.environ | {"AX_DATABASE_PATH": str(Path(directory) / 'browser.sqlite3'), "AX_GRAPHRAG_MODEL":"off"}
        process = subprocess.Popen([sys.executable, 'run.py', '--port', str(port)], cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
        base = f'http://127.0.0.1:{port}'
        try:
            for _ in range(100):
                if process.poll() is not None:
                    raise RuntimeError('Test server failed to start')
                try:
                    with urlopen(base + '/api/health', timeout=.5) as response:
                        if response.status == 200: break
                except OSError:
                    time.sleep(.1)
            else: raise RuntimeError('Test server startup timed out')
            check(base)
        finally:
            process.terminate()
            process.wait(timeout=10)


if __name__ == '__main__':
    main()

"""Desktop entry point. Packaged resources are read-only; user data stays beside exe."""
import argparse
import ctypes
import hashlib
import json
import logging
import multiprocessing
import os
import socket
import sys
import tempfile
import threading
import time
import traceback
import uuid
from pathlib import Path
from urllib.request import Request, urlopen


def app_directory():
    return Path(sys.executable).resolve().parent if getattr(sys, 'frozen', False) else Path(__file__).resolve().parent


def request_json(url, body=None, method=None):
    payload = None if body is None else json.dumps(body).encode('utf-8')
    request = Request(url, data=payload, method=method, headers={'Content-Type':'application/json'})
    with urlopen(request, timeout=20) as response:
        return json.load(response)


def open_target(target):
    # Do not pass PyInstaller's DLL search directory to the external browser.
    frozen = getattr(sys, 'frozen', False)
    if frozen: ctypes.windll.kernel32.SetDllDirectoryW(None)
    try:
        os.startfile(str(target))
    finally:
        if frozen: ctypes.windll.kernel32.SetDllDirectoryW(sys._MEIPASS)


class InstanceLock:
    def __init__(self, directory):
        from ctypes import wintypes
        self.api = ctypes.WinDLL('kernel32', use_last_error=True)
        self.api.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
        self.api.CreateMutexW.restype = wintypes.HANDLE
        self.api.CloseHandle.argtypes = [wintypes.HANDLE]
        name = hashlib.sha256(os.path.normcase(str(directory)).encode()).hexdigest()[:24]
        self.handle = self.api.CreateMutexW(None, False, 'Local\\StayGraphDesktop-' + name)
        if not self.handle: raise ctypes.WinError(ctypes.get_last_error())
        self.already_running = ctypes.get_last_error() == 183

    def close(self):
        if self.handle:
            self.api.CloseHandle(self.handle); self.handle = None


class Backend:
    def __init__(self, data_dir, port=8765):
        self.data_dir, self.preferred_port = Path(data_dir), port
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.data_dir / 'staygraph.sqlite3'
        self.instance_id = uuid.uuid4().hex
        self.port, self.app, self.server, self.error, self.sock = None, None, None, None, None
        self.stopping = threading.Event()
        self.thread = threading.Thread(target=self.run, name='StayGraphServer', daemon=True)

    @property
    def url(self):
        return f'http://127.0.0.1:{self.port}'

    @property
    def ready(self):
        return self.server is not None and self.server.started and self.thread.is_alive() and not self.error

    def reserve_socket(self):
        ports = [0] if self.preferred_port == 0 else [self.preferred_port, *range(self.preferred_port+1, self.preferred_port+10), 0]
        for port in ports:
            candidate = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            try:
                if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'): candidate.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                candidate.bind(('127.0.0.1',port)); candidate.listen(128)
                self.port = candidate.getsockname()[1]
                return candidate
            except OSError:
                candidate.close()
        raise RuntimeError('사용할 수 있는 로컬 주소를 찾지 못했습니다.')

    def run(self):
        try:
            os.environ['AX_DATABASE_PATH'] = str(self.db_path)
            os.environ['AX_MODEL_RUNTIME'] = 'numpy'
            from lotte_ax.api import app
            import uvicorn
            self.app = app
            @app.get('/api/desktop')
            def desktop_info():
                return {'application':'StayGraph Desktop','instance':self.instance_id}
            if self.stopping.is_set(): return
            self.sock = self.reserve_socket()
            config = uvicorn.Config(app, host='127.0.0.1', port=self.port, loop='asyncio', http='h11',
                                    ws='none', log_config=None, access_log=False, timeout_graceful_shutdown=5)
            self.server = uvicorn.Server(config)
            if self.stopping.is_set(): return
            self.server.run(sockets=[self.sock])
        except BaseException as error:
            self.error = str(error) or type(error).__name__
            logging.exception('Desktop server failed')
        finally:
            if self.sock:
                try: self.sock.close()
                except OSError: pass

    def start(self):
        self.thread.start()

    def stop(self):
        self.stopping.set()
        if self.server: self.server.should_exit = True

    def wait_ready(self, timeout=60):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.ready: return
            if self.error: raise RuntimeError(self.error)
            if not self.thread.is_alive(): raise RuntimeError('서버가 시작되지 않았습니다.')
            time.sleep(.05)
        raise TimeoutError('실행 준비 시간이 초과되었습니다.')


class Launcher:
    def __init__(self, backend, auto_open=True):
        import tkinter as tk
        from tkinter import ttk
        self.tk, self.backend, self.auto_open = tk, backend, auto_open
        self.root = tk.Tk(); self.root.title('StayGraph · 실행 관리자')
        self.root.geometry('620x470'); self.root.resizable(False,False)
        self.root.configure(bg='#f7f5f2')
        self.root.protocol('WM_DELETE_WINDOW', self.close)
        self.is_ready, self.closing, self.stop_deadline = False, False, None
        header = tk.Frame(self.root,bg='#262321',height=108); header.pack(fill='x'); header.pack_propagate(False)
        tk.Label(header,text='STAYGRAPH',font=('Malgun Gothic',24,'bold'),fg='#ffffff',bg='#262321').pack(anchor='w',padx=30,pady=(19,0))
        tk.Label(header,text='PERSONAL STAYS & EXPERIENCES',font=('Segoe UI',9),fg='#baa18b',bg='#262321').pack(anchor='w',padx=32,pady=(3,0))
        body = tk.Frame(self.root,bg='#f7f5f2'); body.pack(fill='both',expand=True,padx=30,pady=22)
        self.status = tk.StringVar(value='실행을 준비하고 있습니다…')
        self.detail = tk.StringVar(value='고객 화면과 관리자 편집기를 불러오는 중입니다.')
        tk.Label(body,textvariable=self.status,font=('Malgun Gothic',14,'bold'),fg='#292321',bg='#f7f5f2').pack(anchor='w')
        tk.Label(body,textvariable=self.detail,font=('Malgun Gothic',10),fg='#7b6d61',bg='#f7f5f2',wraplength=550,justify='left').pack(anchor='w',pady=(7,14))
        self.progress = ttk.Progressbar(body,mode='indeterminate',length=555); self.progress.pack(fill='x',pady=(0,20)); self.progress.start(15)
        buttons = tk.Frame(body,bg='#f7f5f2'); buttons.pack(fill='x')
        self.customer_button = tk.Button(buttons,text='고객 페이지 열기  ↗',font=('Malgun Gothic',11,'bold'),bg='#816c5b',fg='white',activebackground='#6f5b4b',activeforeground='white',relief='flat',bd=0,pady=12,state='disabled',command=lambda:self.open_page('/'))
        self.customer_button.pack(side='left',expand=True,fill='x',padx=(0,7))
        self.admin_button = tk.Button(buttons,text='관리자 페이지 열기  ↗',font=('Malgun Gothic',11,'bold'),bg='#e5ddd5',fg='#4b3c30',activebackground='#d8cabe',relief='flat',bd=0,pady=12,state='disabled',command=lambda:self.open_page('/admin'))
        self.admin_button.pack(side='left',expand=True,fill='x',padx=(7,0))
        tk.Label(body,text='편집 내용은 프로그램을 종료해도 유지됩니다.',font=('Malgun Gothic',10),fg='#625950',bg='#f7f5f2').pack(anchor='w',pady=(19,5))
        tk.Label(body,text=str(backend.data_dir),font=('Malgun Gothic',8),fg='#9a8b7e',bg='#f7f5f2',wraplength=550,justify='left').pack(anchor='w')
        bottom = tk.Frame(body,bg='#f7f5f2'); bottom.pack(side='bottom',fill='x',pady=(17,0))
        tk.Button(bottom,text='데이터 폴더',font=('Malgun Gothic',9),bg='#f7f5f2',fg='#816c5b',relief='flat',command=lambda:open_target(backend.data_dir)).pack(side='left')
        tk.Label(bottom,text='로컬 체험 · 실제 예약·결제 없음',font=('Malgun Gothic',8),fg='#9b8b7d',bg='#f7f5f2').pack(side='left',padx=10)
        self.exit_button = tk.Button(bottom,text='프로그램 종료',font=('Malgun Gothic',9),bg='#ede7e1',fg='#665244',relief='flat',padx=12,pady=7,command=self.close); self.exit_button.pack(side='right')
        self.root.after(100,self.poll)

    def poll(self):
        if self.closing: return
        if self.backend.error:
            self.progress.stop(); self.progress.pack_forget()
            self.status.set('실행 중 문제가 발생했습니다.')
            self.detail.set(self.backend.error + '\n데이터 폴더의 실행 로그를 확인해주세요.')
            return
        if self.backend.ready and not self.is_ready:
            self.is_ready = True; self.progress.stop(); self.progress.pack_forget()
            model = self.backend.app.state.engine
            self.status.set('StayGraph가 실행 중입니다.')
            self.detail.set(self.backend.url + ('\n학습된 추천 모델이 준비되었습니다.' if model.model is not None else '\n콘텐츠 기반 추천으로 실행 중입니다.'))
            self.customer_button.configure(state='normal'); self.admin_button.configure(state='normal')
            record = {'port':self.backend.port,'instance':self.backend.instance_id,'pid':os.getpid()}
            (self.backend.data_dir/'instance.json').write_text(json.dumps(record),encoding='utf-8')
            if self.auto_open: self.open_page('/')
        elif self.is_ready and not self.backend.thread.is_alive():
            self.status.set('서버가 종료되었습니다. 프로그램을 다시 실행해주세요.')
            self.customer_button.configure(state='disabled'); self.admin_button.configure(state='disabled')
            return
        self.root.after(200,self.poll)

    def open_page(self, route):
        try: open_target(self.backend.url + route)
        except OSError as error: self.detail.set('브라우저에서 이 주소를 열어주세요: ' + self.backend.url + route)

    def close(self):
        if self.closing: return
        self.closing = True; self.progress.stop(); self.status.set('안전하게 종료하고 있습니다…')
        for button in [self.customer_button,self.admin_button,self.exit_button]: button.configure(state='disabled')
        self.backend.stop(); self.stop_deadline = time.monotonic()+15
        self.finish_close()

    def finish_close(self):
        if self.backend.thread.is_alive() and time.monotonic() < self.stop_deadline:
            self.root.after(100,self.finish_close); return
        record_path = self.backend.data_dir/'instance.json'
        try:
            if json.loads(record_path.read_text(encoding='utf-8')).get('instance') == self.backend.instance_id: record_path.unlink()
        except (OSError,ValueError): pass
        self.root.destroy()

    def run(self):
        self.backend.start(); self.root.mainloop()


def self_test(report_path):
    report = {'passed':False,'frozen':bool(getattr(sys,'frozen',False)),'checks':[]}
    backend = None
    try:
        import tkinter as tk
        root = tk.Tk(); root.withdraw(); root.update(); root.destroy()
        report['checks'].append('bundled desktop window runtime')
        with tempfile.TemporaryDirectory(prefix='StayGraph-exe-check-') as directory:
            backend = Backend(directory,port=0); backend.start(); backend.wait_ready()
            health = request_json(backend.url+'/api/health')
            assert health['model_loaded'], backend.app.state.engine.model_error
            assert backend.app.state.engine.portable
            assert 'torch' not in sys.modules
            report['checks'].append('trained model without external Python or PyTorch')
            for route in ['/', '/admin', '/static/customer.js', '/static/graphrag.js', '/static/graphrag.css', '/static/assets/lotte/hero-room.webp', '/static/assets/lotte/PretendardVariable.subset.91.woff2']:
                with urlopen(backend.url+route,timeout=10) as response: assert response.status == 200 and response.read()
            report['checks'].append('customer, admin, photograph and font resources')
            scenarios = request_json(backend.url+'/api/scenarios')
            for scenario in scenarios:
                result = request_json(backend.url+'/api/recommend',scenario['request'])
                assert result['recommendations'], scenario['id']
                assert result['model']['name'] == ('content' if scenario['id']=='new' else 'hybrid')
            report['checks'].append('five customer scenarios and trained ranking')
            explanation = request_json(backend.url+'/api/explain', {'request_id':result['request_id'],'product_id':result['recommendations'][0]['id'],'generation':'evidence'})
            assert explanation['ranking_unchanged'] and explanation['citations']
            report['checks'].append('GraphRAG retrieval, cited answer and unchanged ranking')
            pet = next(s['request'] for s in scenarios if s['id']=='pet')
            pet['context'].update(pet_attending=True,pet_weight_kg=5,pet_count=1)
            result = request_json(backend.url+'/api/recommend',pet)
            assert len(result['recommendations']) == 2
            feedback = request_json(backend.url+'/api/feedback',{'request_id':result['request_id'],'product_id':result['recommendations'][0]['id'],'action':'save'})
            assert feedback['saved']
            report['checks'].append('pet policy and interest save')
            graph = request_json(backend.url+'/api/admin/graph')
            graph['graph']['nodes'][0]['x'] += 17
            change = {'expected_version':graph['version'],'graph':graph['graph'],'note':'EXE self-test'}
            assert request_json(backend.url+'/api/admin/graph/validate',change)['valid']
            saved = request_json(backend.url+'/api/admin/graph',change,method='PUT')
            assert saved['version']==2 and saved['model_compatible']
            backend.stop(); backend.thread.join(15)
            assert not backend.thread.is_alive()
            from lotte_ax.store import Store
            reopened = Store(backend.db_path).ontology()
            assert reopened.version==2 and reopened.editor_graph.nodes[0].x == graph['graph']['nodes'][0]['x']
            report['checks'].append('graph validation, save and on-disk persistence')
            report['checks'].append('clean server shutdown')
            report['passed'] = True
    except BaseException:
        report['error'] = traceback.format_exc()
    finally:
        if backend:
            backend.stop(); backend.thread.join(15)
        report_path.parent.mkdir(parents=True,exist_ok=True)
        report_path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    return 0 if report['passed'] else 1


def main():
    parser = argparse.ArgumentParser(description='StayGraph desktop launcher')
    parser.add_argument('--self-test',type=Path,metavar='REPORT')
    parser.add_argument('--no-browser',action='store_true')
    args = parser.parse_args()
    if args.self_test: return self_test(args.self_test.resolve())
    home = app_directory(); data_dir = home/'사용자데이터'
    data_dir.mkdir(parents=True,exist_ok=True)
    log = (data_dir/'실행로그.txt').open('a',encoding='utf-8',buffering=1)
    if sys.stdout is None: sys.stdout = log
    if sys.stderr is None: sys.stderr = log
    logging.basicConfig(stream=log,level=logging.INFO,format='%(asctime)s %(levelname)s %(message)s')
    lock = InstanceLock(home)
    try:
        if lock.already_running:
            try:
                state = json.loads((data_dir/'instance.json').read_text(encoding='utf-8'))
                port = int(state['port']); assert 1 <= port <= 65535
                base = f'http://127.0.0.1:{port}'
                live = request_json(base+'/api/desktop')
                assert live['instance'] == state['instance'] and live['application'] == 'StayGraph Desktop'
                open_target(base)
            except (OSError,ValueError,KeyError,AssertionError):
                ctypes.windll.user32.MessageBoxW(None,'StayGraph가 이미 실행 중이거나 실행을 준비하고 있습니다.\n실행 관리자 창을 확인해주세요.','StayGraph',0x40)
            return 0
        backend = Backend(data_dir)
        Launcher(backend,auto_open=not args.no_browser).run()
        return 0
    finally:
        lock.close()


if __name__ == '__main__':
    multiprocessing.freeze_support()
    try:
        raise SystemExit(main())
    except Exception:
        detail = traceback.format_exc()
        try: (app_directory()/'StayGraph-오류.txt').write_text(detail,encoding='utf-8')
        except OSError: pass
        ctypes.windll.user32.MessageBoxW(None,'StayGraph를 시작하지 못했습니다.\n같은 폴더의 StayGraph-오류.txt를 확인해주세요.','StayGraph 실행 오류',0x10)
        raise SystemExit(1)

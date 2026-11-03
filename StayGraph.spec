# Build with: python -m PyInstaller --noconfirm StayGraph.spec
from pathlib import Path

root = Path(SPECPATH)
data_files = [(str(root/'web'),'web'), (str(root/'data'),'data'),
              (str(root/'artifacts/ranker.npz'),'artifacts'), (str(root/'artifacts/evaluation.json'),'artifacts')]
analysis = Analysis(
    [str(root/'launcher.py')], pathex=[str(root)], binaries=[], datas=data_files,
    hiddenimports=['uvicorn.logging','uvicorn.loops.asyncio','uvicorn.protocols.http.h11_impl','uvicorn.lifespan.on',
                   'pydantic._internal._std_types','tkinter','tkinter.ttk'],
    excludes=['torch','scipy','matplotlib','pandas','IPython','pytest','notebook','PyQt5','PyQt6','PySide6',
              'sklearn','tensorflow','numba','sympy','PIL','cv2','playwright','setuptools','email_validator'],
    noarchive=False,
)
archive = PYZ(analysis.pure)
exe = EXE(archive, analysis.scripts, analysis.binaries, analysis.datas, [], name='StayGraph',
          debug=False, bootloader_ignore_signals=False, strip=False, upx=False, console=False,
          disable_windowed_traceback=False, icon='NONE', uac_admin=False)

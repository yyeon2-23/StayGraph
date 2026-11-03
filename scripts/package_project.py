"""Bundle source, synthetic fixtures and model artifacts; exclude runtime logs/DB."""
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

root = Path(__file__).resolve().parents[1]
output = root / "dist" / "StayGraph-LOTTE-AX.zip"
output.parent.mkdir(exist_ok=True)
folders = ["lotte_ax", "web", "data", "tests", "scripts", "artifacts"]
files = [root / name for name in ["README.md", "requirements.txt", "requirements-ml.txt", "run.py", "start.ps1", ".gitignore"]]
notion_demo = root / "dist" / "StayGraph-Notion-Test.html"
if notion_demo.exists():
    files.append(notion_demo)
for folder in folders:
    files.extend(path for path in (root / folder).rglob("*") if path.is_file() and "__pycache__" not in path.parts and "design-reference" not in path.parts and path.suffix != ".pyc")
with ZipFile(output, "w", compression=ZIP_DEFLATED) as archive:
    for path in sorted(files):
        archive.write(path, arcname="StayGraph/" + path.relative_to(root).as_posix())
with ZipFile(output) as archive:
    assert archive.testzip() is None
    assert "StayGraph/artifacts/ranker.pt" in archive.namelist()
    print(f"Created {output.name}: {len(archive.namelist())} files, {output.stat().st_size:,} bytes")

import hashlib
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from .data import DATA, ROOT, read_data
from .schema import Ontology


def ontology_hash(ontology):
    content = ontology.model_dump(exclude={"version", "labels", "editor_graph"})
    content["relations"] = sorted(content["relations"], key=lambda r: r["id"])
    return hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()


class Store:
    def __init__(self, path=None):
        self.path = Path(path or ROOT / "runtime" / "demo.sqlite3")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connection() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS ontology (version INTEGER PRIMARY KEY, payload TEXT NOT NULL, note TEXT NOT NULL, created_at TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS recommendations (request_id TEXT PRIMARY KEY, product_ids TEXT NOT NULL, ontology_version INTEGER NOT NULL, model_name TEXT NOT NULL, created_at TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS feedback (id INTEGER PRIMARY KEY, request_id TEXT NOT NULL REFERENCES recommendations(request_id), product_id TEXT NOT NULL, action TEXT NOT NULL, created_at TEXT NOT NULL, UNIQUE(request_id, product_id, action));
            """)
            if not db.execute("SELECT 1 FROM ontology LIMIT 1").fetchone():
                db.execute("INSERT INTO ontology VALUES (?,?,?,?)", (1, json.dumps(read_data("ontology.json")), "initial", self.now()))

    @staticmethod
    def now():
        return datetime.now(timezone.utc).isoformat()

    @contextmanager
    def connection(self):
        db = sqlite3.connect(self.path, timeout=15)
        db.execute("PRAGMA foreign_keys=ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    def ontology(self):
        with self.connection() as db:
            row = db.execute("SELECT payload FROM ontology ORDER BY version DESC LIMIT 1").fetchone()
        return Ontology.model_validate_json(row[0])

    def history(self):
        with self.connection() as db:
            rows = db.execute("SELECT version,note,created_at FROM ontology ORDER BY version DESC LIMIT 20").fetchall()
        return [dict(zip(["version", "note", "created_at"], row)) for row in rows]

    def update_ontology(self, change):
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            current = db.execute("SELECT MAX(version) FROM ontology").fetchone()[0]
            if current != change.expected_version:
                raise ValueError("다른 변경이 먼저 저장되었습니다. 최신 버전을 다시 불러오세요.")
            updated = change.ontology.model_copy(update={"version": current + 1})
            db.execute("INSERT INTO ontology VALUES (?,?,?,?)", (updated.version, updated.model_dump_json(), change.note, self.now()))
        return updated

    def log_recommendation(self, result):
        with self.connection() as db:
            db.execute("INSERT INTO recommendations VALUES (?,?,?,?,?)", (result["request_id"], json.dumps([p["id"] for p in result["recommendations"]]), result["ontology_version"], result["model"]["name"], self.now()))

    def feedback(self, feedback):
        with self.connection() as db:
            row = db.execute("SELECT product_ids FROM recommendations WHERE request_id=?", (feedback.request_id,)).fetchone()
            if not row or feedback.product_id not in json.loads(row[0]):
                raise ValueError("해당 추천 요청에 표시된 상품만 피드백할 수 있습니다.")
            cursor = db.execute("INSERT OR IGNORE INTO feedback(request_id,product_id,action,created_at) VALUES (?,?,?,?)", (feedback.request_id, feedback.product_id, feedback.action, self.now()))
            return {"saved": bool(cursor.rowcount), "duplicate": not bool(cursor.rowcount)}

import json
import os
from datetime import datetime, timezone

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .data import ROOT, ensure_data, read_data
from .engine import Engine
from .graph_editor import compile_graph, graph_payload
from .graphrag import GraphRAG, StaleExplanation
from .local_review import review_ontology
from .pipeline import normalize
from .schema import ExplainRequest, Feedback, GraphChange, IngestPreview, Ontology, OntologyChange, RecommendRequest
from .store import Store, ontology_hash


def create_app(database_path=None):
    ensure_data()
    store = Store(database_path or os.getenv("AX_DATABASE_PATH"))
    engine = Engine(store)
    explanations = GraphRAG(engine)
    app = FastAPI(title="LOTTE AX · StayGraph", version="0.1.0", description="합성 데이터로 실행하는 로컬 호텔 추천 프로토타입. 실제 예약·결제 서비스 아님.")
    app.state.store, app.state.engine = store, engine

    @app.middleware("http")
    async def local_access(request: Request, call_next):
        host = request.url.hostname
        if host not in {"127.0.0.1", "localhost", "::1", "testserver"}:
            return JSONResponse({"detail": "로컬 데모 주소로 접속하세요."}, status_code=403)
        origin = request.headers.get("origin")
        if origin and origin != str(request.base_url).rstrip("/"):
            return JSONResponse({"detail": "같은 데모 화면에서 요청하세요."}, status_code=403)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/")
    def index():
        return FileResponse(ROOT / "web" / "index.html")

    @app.get("/admin")
    @app.get("/admin/")
    def admin():
        return FileResponse(ROOT / "web" / "admin.html")

    @app.get("/api/admin/graph")
    def get_graph():
        return graph_payload(store.ontology(), store.history())

    def checked_graph(change):
        current = store.ontology()
        if current.version != change.expected_version:
            raise HTTPException(409, "다른 변경이 먼저 저장되었습니다. 최신 버전을 불러온 뒤 다시 편집하세요.")
        return current, compile_graph(change.graph, current)

    @app.post("/api/admin/graph/validate")
    def validate_graph(change: GraphChange):
        current, proposed = checked_graph(change)
        result = review_ontology(proposed)
        result["structure_changed"] = ontology_hash(current) != ontology_hash(proposed)
        connected = {e.source for e in change.graph.edges} | {e.target for e in change.graph.edges}
        result["unconnected_blocks"] = [n.label for n in change.graph.nodes if n.id not in connected]
        result["node_count"], result["edge_count"] = len(change.graph.nodes), len(change.graph.edges)
        return result

    @app.put("/api/admin/graph")
    def save_graph(change: GraphChange):
        _, proposed = checked_graph(change)
        try:
            updated = store.update_ontology(OntologyChange(expected_version=change.expected_version, ontology=proposed, note=change.note))
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        return graph_payload(updated, store.history()) | {"model_compatible": engine.checkpoint is not None and engine.checkpoint["ontology_hash"] == ontology_hash(updated)}

    @app.get("/api/health")
    def health():
        return {"status": "ok", "synthetic_only": True, "model_loaded": engine.model is not None, "ontology_version": store.ontology().version}

    @app.get("/api/scenarios")
    def scenarios():
        return read_data("scenarios.json")

    @app.get("/api/catalog")
    def catalog():
        return {"synthetic_only": True, "products": read_data("catalog.json")}

    @app.post("/api/recommend")
    def recommend(request: RecommendRequest):
        result = engine.recommend(request)
        explanations.remember(request, result)
        return result

    @app.post("/api/explain")
    def explain(request: ExplainRequest):
        try:
            return explanations.explain(request)
        except StaleExplanation as exc:
            raise HTTPException(409, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.post("/api/feedback")
    def feedback(request: Feedback):
        try:
            return store.feedback(request)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.get("/api/ontology")
    def ontology():
        return {"ontology": store.ontology().model_dump(), "history": store.history(), "llm_configured": bool(os.getenv("AX_OLLAMA_MODEL"))}

    @app.post("/api/ontology/validate")
    def validate(request: Ontology):
        result = review_ontology(request)
        result["structure_changed"] = ontology_hash(request) != ontology_hash(store.ontology())
        return result

    @app.put("/api/ontology")
    def save(request: OntologyChange):
        try:
            updated = store.update_ontology(request)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        return {"ontology": updated.model_dump(), "history": store.history(), "model_compatible": engine.checkpoint is not None and engine.checkpoint["ontology_hash"] == ontology_hash(updated)}

    @app.post("/api/ingest/preview")
    def preview(request: IngestPreview):
        events, report = normalize(request.source, request.records, read_data("identity_links.json"), read_data("consents.json"), store.ontology(), datetime.now(timezone.utc))
        return {"persisted": False, "events": [e.model_dump(mode="json") for e in events], "report": report}

    @app.get("/api/data-samples")
    def samples():
        return {"source_events": read_data("source_events.json"), "field_maps": read_data("field_maps.json"), "synthetic_only": True}

    @app.get("/api/evaluation")
    def evaluation():
        path = ROOT / "artifacts" / "evaluation.json"
        if not path.exists():
            return {"available": False, "message": "python -m lotte_ax.training 실행 후 확인할 수 있습니다."}
        report = json.loads(path.read_text(encoding="utf-8"))
        report["matches_current_ontology"] = report.get("ontology_hash") == ontology_hash(store.ontology())
        return report

    app.mount("/static", StaticFiles(directory=ROOT / "web"), name="static")
    return app


app = create_app()

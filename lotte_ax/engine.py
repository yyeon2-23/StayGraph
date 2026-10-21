import time
import os
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import numpy as np

from .constraints import check_product
from .data import ROOT, read_data
from .pipeline import build_profile
from .schema import FEATURES, LABELS, SOURCES, SOURCE_LABELS
from .store import ontology_hash

KST = timezone(timedelta(hours=9))


class Engine:
    def __init__(self, store):
        self.store = store
        self.model = None
        self.checkpoint = None
        self.portable = False
        self.model_error = "학습 파일 없음 · 콘텐츠 기반 추천 사용"
        self.reload_model()

    def reload_model(self):
        portable_path = ROOT / "artifacts" / "ranker.npz"
        if os.getenv("AX_MODEL_RUNTIME") == "numpy":
            try:
                from .portable_model import PortableRanker
                self.model = PortableRanker(portable_path)
                self.checkpoint = self.model.metadata
                self.portable, self.model_error = True, None
            except (ValueError, KeyError, OSError) as exc:
                self.model, self.checkpoint = None, None
                self.model_error = f"실행형 모델 로드 불가 · 콘텐츠 기반 추천 사용: {type(exc).__name__}"
            return
        path = ROOT / "artifacts" / "ranker.pt"
        if not path.exists():
            return
        try:
            import torch
            from .model import RelationalRanker
            torch.set_num_threads(1)
            checkpoint = torch.load(path, map_location="cpu", weights_only=True)
            if checkpoint["features"] != FEATURES or checkpoint["sources"] != SOURCES:
                raise ValueError("모델 특성 순서 불일치")
            model = RelationalRanker(checkpoint["hidden"])
            model.load_state_dict(checkpoint["state_dict"])
            model.eval()
            self.model, self.checkpoint, self.model_error = model, checkpoint, None
        except (ImportError, RuntimeError, ValueError, KeyError, OSError) as exc:
            self.model, self.checkpoint = None, None
            self.model_error = f"모델 로드 불가 · 콘텐츠 기반 추천 사용: {type(exc).__name__}"

    def recommend(self, request, now=None, *, record=True):
        start = time.perf_counter()
        now = now or datetime.now(timezone.utc)
        ontology = self.store.ontology()
        profile = build_profile(request, read_data("source_events.json"), read_data("identity_links.json"), read_data("consents.json"), ontology, now)
        valid, excluded = [], []
        for product in read_data("catalog.json"):
            check = check_product(product, request.context, now.astimezone(KST).date())
            if check["eligible"]:
                valid.append((product, check))
            else:
                excluded.append({"id": product["id"], "hotel_name": product["hotel_name"], "reasons": check["reasons"]})
        scores = np.array([], dtype=np.float32)
        source_weights = {}
        mode = request.ranking
        model_reason = None
        compatible = self.model is not None and self.checkpoint["ontology_hash"] == ontology_hash(ontology)
        if mode == "hybrid" and (not compatible or not profile["mask"].any()):
            mode = "content"
            model_reason = "이력 없음 · 현재 예약조건으로 추천" if not profile["mask"].any() else (self.model_error or "온톨로지 변경 · 재학습 전 콘텐츠 기반 추천")
        if valid:
            matrix = np.array([[p["features"][f] for f in FEATURES] for p, _ in valid], dtype=np.float32)
            popularity = np.array([p["popularity"] for p, _ in valid])
            affinity = profile["affinity"]
            content = .9 * (matrix @ affinity / max(float(affinity.sum()), 1)) + .1 * popularity
            scores = popularity if mode == "popularity" else content
            if mode == "hybrid":
                if self.portable:
                    raw, weights = self.model.predict(profile["signals"][None], profile["mask"][None], profile["context"][None], matrix)
                    probabilities = 1 / (1 + np.exp(-np.clip(raw, -80, 80)))
                    scores = .65 * probabilities[0] + .35 * content
                else:
                    import torch
                    with torch.no_grad():
                        raw, weights = self.model(torch.from_numpy(profile["signals"][None]), torch.from_numpy(profile["mask"][None]), torch.from_numpy(profile["context"][None]), torch.from_numpy(matrix))
                    scores = .65 * torch.sigmoid(raw)[0].numpy() + .35 * content
                source_weights = {s: round(float(weights[0, i]), 4) for i, s in enumerate(SOURCES) if profile["mask"][i]}
        results = []
        for i in sorted(range(len(valid)), key=lambda i: (-float(scores[i]), valid[i][1]["total_price"], valid[i][0]["id"]))[:request.top_k]:
            product, check = valid[i]
            matches = sorted(FEATURES, key=lambda f: -(profile["affinity"][FEATURES.index(f)] * product["features"][f]))
            reasons, paths = [], []
            if mode == "popularity":
                reasons.append("예약조건을 충족한 후보 중 합성 인기 지표 순위")
            else:
                for f in matches:
                    fi = FEATURES.index(f)
                    if product["features"][f] <= 0 or profile["affinity"][fi] <= .05:
                        continue
                    observations = [e for e in profile["evidence"] if e["feature"] == f]
                    source_names = list(dict.fromkeys(SOURCE_LABELS[e["source"]] for e in observations))
                    if profile["context"][fi] > 0:
                        reasons.append(f"이번 여행의 {ontology.labels[f]} 조건과 일치")
                        paths.append({"from": "context", "feature": f, "product": product["id"], "kind": "explicit"})
                    elif observations:
                        suffix = " 관심 신호와 연결" if f == "pet" else " 이용 신호와 연결"
                        reasons.append("·".join(source_names) + "의 " + ontology.labels[f] + suffix)
                        paths.extend({"from": e["source"], "event_id": e["event_id"], "feature": f, "product": product["id"], "kind": "observed"} for e in observations)
                    elif profile["aggregate"]:
                        reasons.append(f"익명 집계의 {ontology.labels[f]} 선호 참고")
                        paths.append({"from": "aggregate", "feature": f, "product": product["id"], "kind": "aggregate"})
                    if len(reasons) >= 3:
                        break
            if not reasons:
                reasons.append("선택한 지역·날짜·인원·예산에 맞는 상품")
            results.append(product | {"score": round(float(scores[i]), 4), "score_label": "상대 순위 점수 · 확률 아님", "eligibility": check, "reasons": reasons, "evidence_paths": paths})
        pet_index = FEATURES.index("pet")
        pet_interest = any(e["feature"] == "pet" and e["source"] != "hotel" for e in profile["evidence"])
        questions = []
        if pet_interest and request.context.pet_attending is None:
            questions.append({"id": "pet_attending", "text": "반려동물 관련 관심 신호가 있습니다. 이번 여행에 반려동물과 동반하시나요?", "reason": "구매 신호만으로 반려동물 소유·동반 여부를 확정하지 않습니다."})
        if request.context.pet_attending is True and (request.context.pet_count is None or request.context.pet_weight_kg is None):
            questions.append({"id": "pet_details", "text": "동반 반려동물의 마릿수와 최대 무게를 알려주세요.", "reason": "객실 동반 정책 검증에 필요합니다."})
        output = {
            "request_id": str(uuid4()), "synthetic_only": True, "ontology_version": ontology.version,
            "model": {"name": mode, "requested": request.ranking, "fallback_reason": model_reason, "trained_on": "synthetic_only" if mode == "hybrid" else None, "attention": source_weights},
            "profile": {"sources": profile["sources"], "affinities": {f: round(float(profile["affinity"][i]), 4) for i, f in enumerate(FEATURES)}, "evidence": profile["evidence"], "aggregate_prior": profile["aggregate"], "pet_interest_inferred": pet_interest, "pet_attending": request.context.pet_attending},
            "recommendations": results, "excluded": excluded, "questions": questions,
            "pipeline": {"normalized_events": len({(e["source"], e["event_id"]) for e in profile["evidence"]}), "active_sources": int(profile["mask"].sum()), "catalog_count": len(valid) + len(excluded), "eligible_count": len(valid), "returned_count": len(results), "reports": profile["reports"]},
            "explanation_note": "경로는 사용된 입력 근거입니다. GNN 점수의 인과적 기여도나 어텐션 설명은 아닙니다.",
            "empty_message": None if results else "조건을 충족하는 상품이 없습니다. 제외 사유를 확인해 날짜·예산·인원·동반 조건을 변경하세요.",
        }
        output["graph"] = self.graph(ontology, profile, results)
        output["latency_ms"] = round((time.perf_counter() - start) * 1000, 2)
        if record:
            self.store.log_recommendation(output)
        return output

    @staticmethod
    def graph(ontology, profile, results):
        nodes = [{"id": "customer", "label": "통합 고객", "type": "customer", "active": True}, {"id": "context", "label": "현재 예약 조건", "type": "context", "active": True}]
        edges = [{"source": "customer", "target": "context", "active": True, "label": "요청"}]
        nodes.extend({"id": s["id"], "label": SOURCE_LABELS[s["id"]], "type": "source", "active": s["active"], "detail": s["reason"]} for s in profile["sources"])
        nodes.extend({"id": f, "label": ontology.labels[f], "type": "preference", "active": bool(profile["affinity"][i] > .05)} for i, f in enumerate(FEATURES))
        if profile["aggregate"]:
            nodes.append({"id": "aggregate", "label": "익명 집계 prior", "type": "source", "active": True})
        for source in profile["sources"]:
            edges.append({"source": "customer", "target": source["id"], "active": source["active"], "label": source["reason"]})
        pairs = sorted({(r.source, r.feature) for r in ontology.relations})
        for s, f in pairs:
            used = [e for e in profile["evidence"] if e["source"] == s and e["feature"] == f]
            edges.append({"source": s, "target": f, "active": bool(used), "label": "관측 근거" if used else "미사용", "event_ids": list(dict.fromkeys(e["event_id"] for e in used))})
        for i, f in enumerate(FEATURES):
            if profile["context"][i] > 0:
                edges.append({"source": "context", "target": f, "active": True, "label": "명시 조건"})
        for product in results:
            nodes.append({"id": product["id"], "label": product["hotel_name"] + " · " + product["name"], "type": "product", "active": True})
            edges.append({"source": "context", "target": product["id"], "active": True, "label": "필수조건 통과"})
            for path in product["evidence_paths"]:
                if path["kind"] == "aggregate":
                    edges.append({"source": "aggregate", "target": path["feature"], "active": True, "label": "익명 집계"})
                edge = {"source": path["feature"], "target": product["id"], "active": True, "label": "적합 특성"}
                if edge not in edges:
                    edges.append(edge)
        return {"nodes": nodes, "edges": edges, "note": "전체 출처·선호 스키마와 이번 추천 상품을 표시합니다. 점선 관계는 추론 입력에서 제외됩니다."}

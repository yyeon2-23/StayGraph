import copy
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from lotte_ax.api import create_app
from lotte_ax.data import scenarios
from lotte_ax.schema import RecommendRequest
from lotte_ax.store import ontology_hash
from test_system import NOW


class GraphEditorTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.app = create_app(Path(self.directory.name) / "graph.sqlite3")
        self.client = TestClient(self.app)
        self.initial = self.client.get("/api/admin/graph").json()

    def tearDown(self):
        self.client.close()
        self.directory.cleanup()

    def change(self, graph=None):
        return {"expected_version": self.initial["version"], "graph": graph or copy.deepcopy(self.initial["graph"]), "note": "GUI test"}

    def test_customer_and_admin_are_separate_documents(self):
        customer = self.client.get("/").text
        admin = self.client.get("/admin").text
        self.assertIn("customer.js", customer)
        self.assertNotIn('id="ontology-editor"', customer)
        self.assertNotIn('id="ranking"', customer)
        self.assertIn('id="ontology-editor"', admin)
        self.assertNotIn('id="ontology-json"', admin)
        self.assertEqual(self.client.get("/admin/").status_code, 200)

    def test_legacy_ontology_round_trip_keeps_model_hash(self):
        original = ontology_hash(self.app.state.store.ontology())
        result = self.client.put("/api/admin/graph", json=self.change())
        self.assertEqual(result.status_code, 200)
        self.assertEqual(ontology_hash(self.app.state.store.ontology()), original)
        self.assertEqual(len(result.json()["graph"]["nodes"]), 14)

    def test_drag_position_and_rename_persist_without_model_invalidation(self):
        original = ontology_hash(self.app.state.store.ontology())
        change = self.change()
        change["graph"]["nodes"][0].update(x=345, y=612, label="호텔 이용 정보")
        self.assertEqual(self.client.put("/api/admin/graph", json=change).status_code, 200)
        loaded = self.client.get("/api/admin/graph").json()
        self.assertEqual(loaded["graph"]["nodes"][0]["x"], 345)
        self.assertEqual(loaded["graph"]["nodes"][0]["label"], "호텔 이용 정보")
        self.assertEqual(ontology_hash(self.app.state.store.ontology()), original)

    def test_new_block_and_edge_compile_into_executable_relation(self):
        change = self.change()
        change["graph"]["nodes"].append({"id":"new_pref", "kind":"preference", "binding":"wellness", "label":"산책과 휴식", "x":900, "y":500})
        change["graph"]["edges"].append({"id":"custom_edge", "source":"shopping", "target":"new_pref", "category":"pet_supplies", "strength":.8, "enabled":True})
        result = self.client.put("/api/admin/graph", json=change)
        self.assertEqual(result.status_code, 200, result.text)
        relation = next(r for r in self.app.state.store.ontology().relations if r.id == "custom_edge")
        self.assertEqual((relation.source, relation.category, relation.feature), ("shopping", "pet_supplies", "wellness"))
        request = RecommendRequest.model_validate(next(s["request"] for s in scenarios() if s["id"] == "pet"))
        result = self.app.state.engine.recommend(request, NOW)
        self.assertTrue(any(e["relation_id"] == "custom_edge" for e in result["profile"]["evidence"]))

    def test_removing_node_and_edges_removes_recommendation_evidence(self):
        change = self.change()
        change["graph"]["nodes"] = [n for n in change["graph"]["nodes"] if n["id"] != "pet"]
        change["graph"]["edges"] = [e for e in change["graph"]["edges"] if e["target"] != "pet"]
        self.assertEqual(self.client.put("/api/admin/graph", json=change).status_code, 200)
        request = RecommendRequest.model_validate(next(s["request"] for s in scenarios() if s["id"] == "pet"))
        result = self.app.state.engine.recommend(request, NOW)
        self.assertFalse(result["profile"]["pet_interest_inferred"])
        self.assertFalse(result["questions"])

    def test_empty_graph_preserves_context_only_recommendation(self):
        change = self.change({"nodes": [], "edges": []})
        self.assertEqual(self.client.put("/api/admin/graph", json=change).status_code, 200)
        result = self.app.state.engine.recommend(RecommendRequest.model_validate(scenarios()[0]["request"]), NOW)
        self.assertTrue(result["recommendations"])
        self.assertFalse(result["profile"]["evidence"])

    def test_dangling_edges_invalid_directions_and_duplicate_rules_rejected(self):
        for kind in ["dangling", "direction", "duplicate", "invalid_binding", "invalid_position"]:
            change = self.change()
            if kind == "dangling": change["graph"]["edges"][0]["target"] = "absent"
            elif kind == "direction": change["graph"]["edges"][0]["target"] = "shopping"
            elif kind == "duplicate": change["graph"]["edges"].append(change["graph"]["edges"][0] | {"id": "duplicate"})
            elif kind == "invalid_binding": change["graph"]["nodes"][0]["binding"] = "unknown_source"
            elif kind == "invalid_position": change["graph"]["nodes"][0]["x"] = -50
            with self.subTest(kind=kind):
                self.assertEqual(self.client.post("/api/admin/graph/validate", json=change).status_code, 422)
                self.assertEqual(self.client.put("/api/admin/graph", json=change).status_code, 422)
        self.assertEqual(self.app.state.store.ontology().version, 1)

    def test_validation_is_read_only_and_stale_saves_conflict(self):
        change = self.change()
        self.assertEqual(self.client.post("/api/admin/graph/validate", json=change).status_code, 200)
        self.assertEqual(self.app.state.store.ontology().version, 1)
        self.assertEqual(self.client.put("/api/admin/graph", json=change).status_code, 200)
        self.assertEqual(self.client.put("/api/admin/graph", json=change).status_code, 409)
        self.assertEqual(self.client.post("/api/admin/graph/validate", json=change).status_code, 409)


if __name__ == "__main__":
    unittest.main()

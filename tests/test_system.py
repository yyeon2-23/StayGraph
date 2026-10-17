import copy
import itertools
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient
from pydantic import ValidationError

from lotte_ax.api import create_app
from lotte_ax.constraints import check_product
from lotte_ax.data import catalog, default_ontology, ensure_data, fixtures, scenarios
from lotte_ax.engine import Engine
from lotte_ax.pipeline import build_profile, normalize
from lotte_ax.schema import BookingContext, FEATURES, Ontology, OntologyChange, RecommendRequest, SOURCES
from lotte_ax.store import Store

NOW = datetime(2026, 11, 2, 4, tzinfo=timezone.utc)


class SystemTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        ensure_data()
        cls.directory = tempfile.TemporaryDirectory()
        cls.store = Store(Path(cls.directory.name) / "test.sqlite3")
        cls.engine = Engine(cls.store)

    @classmethod
    def tearDownClass(cls):
        cls.directory.cleanup()

    def request(self, name="family", **overrides):
        payload = copy.deepcopy(next(s["request"] for s in scenarios() if s["id"] == name))
        payload.update(overrides)
        return RecommendRequest.model_validate(payload)

    def profile(self, request, consents=None, identity=None, ontology=None):
        links, grants, raw = fixtures()
        return build_profile(request, raw, identity if identity is not None else links, consents if consents is not None else grants, ontology or default_ontology(), NOW)

    def test_five_scenarios_produce_eligible_recommendations(self):
        for scenario in scenarios():
            request = RecommendRequest.model_validate(scenario["request"])
            with self.subTest(scenario=scenario["id"]):
                result = self.engine.recommend(request, NOW)
                self.assertTrue(result["recommendations"])
                self.assertTrue(all(check_product(p, request.context, NOW.date())["eligible"] for p in result["recommendations"]))

    def test_all_sixteen_source_masks_keep_hard_constraints(self):
        for bits in itertools.product([False, True], repeat=4):
            active = [source for source, enabled in zip(SOURCES, bits) if enabled]
            request = self.request(enabled_sources=active)
            result = self.engine.recommend(request, NOW)
            self.assertTrue(result["recommendations"])
            self.assertTrue(all(p["capacity"] >= 4 and max(p["eligibility"]["nightly_prices"]) <= 400000 for p in result["recommendations"]))
            self.assertTrue(set(e["source"] for e in result["profile"]["evidence"]) <= set(active))

    def test_missing_source_is_not_a_negative_signal(self):
        a = self.profile(self.request(enabled_sources=["hotel"]))
        b = self.profile(self.request(enabled_sources=["hotel", "shopping"]))
        np.testing.assert_array_equal(a["affinity"], b["affinity"])
        self.assertEqual(a["evidence"], b["evidence"])

    def test_cold_start_no_invented_history(self):
        result = self.engine.recommend(self.request("new"), NOW)
        self.assertEqual(result["profile"]["evidence"], [])
        self.assertEqual(result["pipeline"]["active_sources"], 0)
        self.assertEqual(result["model"]["name"], "content")
        self.assertTrue(result["recommendations"])

    def test_expired_or_revoked_consent_excludes_evidence(self):
        _, grants, _ = fixtures()
        for mode in ["expiry", "revoked", "denied"]:
            changed = copy.deepcopy(grants)
            for c in changed:
                if c["guest_key"] == "demo_family":
                    if mode == "expiry": c["expires_at"] = "2026-10-01T00:00:00Z"
                    elif mode == "revoked": c["revoked_at"] = "2026-10-01T00:00:00Z"
                    else: c["allowed"] = False
            self.assertFalse(self.profile(self.request(), consents=changed)["mask"].any())

    def test_identity_ambiguity_fails_closed(self):
        identity, _, _ = fixtures()
        link = next(l for l in identity if l["guest_key"] == "demo_family" and l["source"] == "hotel")
        identity.append(link | {"guest_key": "another_guest"})
        result = self.profile(self.request(enabled_sources=["hotel"]), identity=identity)
        self.assertFalse(result["mask"].any())

    def test_dedup_future_unknown_and_timezone_validation(self):
        links, grants, raw = fixtures()
        row = raw["hotel"][0]
        records = [row, row.copy(), row | {"stay_id": "future", "checkout_at": "2026-12-01T00:00:00Z"}, row | {"stay_id": "unknown", "service_code": "unknown"}, row | {"stay_id": "naive", "checkout_at": "2026-10-01T00:00:00"}]
        events, report = normalize("hotel", records, links, grants, default_ontology(), NOW)
        self.assertEqual(len(events), 1)
        self.assertEqual(report["rejected_count"], 4)

    def test_zero_strength_does_not_activate_source(self):
        ontology = default_ontology()
        for relation in ontology.relations:
            if relation.source == "hotel": relation.strength = 0
        result = self.profile(self.request(enabled_sources=["hotel"]), ontology=ontology)
        self.assertFalse(result["mask"].any())
        self.assertFalse(result["evidence"])

    def test_older_single_event_has_lower_influence(self):
        links, grants, raw = fixtures()
        request = self.request(enabled_sources=["hotel"])
        fresh = build_profile(request, raw, links, grants, default_ontology(), NOW)
        older_raw = copy.deepcopy(raw)
        for row in older_raw["hotel"]:
            row["checkout_at"] = "2026-02-01T00:00:00Z"
        old = build_profile(request, older_raw, links, grants, default_ontology(), NOW)
        self.assertLess(float(old["signals"].sum()), float(fresh["signals"].sum()))

    def test_pet_inference_asks_instead_of_confirming(self):
        result = self.engine.recommend(self.request("pet"), NOW)
        self.assertTrue(result["profile"]["pet_interest_inferred"])
        self.assertIsNone(result["profile"]["pet_attending"])
        self.assertEqual(result["questions"][0]["id"], "pet_attending")

    def test_pet_denial_masks_interest_for_this_trip(self):
        request = self.request("pet")
        request.context.pet_attending = False
        result = self.engine.recommend(request, NOW)
        self.assertEqual(result["profile"]["affinities"]["pet"], 0)
        self.assertFalse(result["questions"])
        self.assertFalse([e for e in result["profile"]["evidence"] if e["feature"] == "pet"])

    def test_pet_attendance_requires_details_then_filters_policy(self):
        request = self.request("pet")
        request.context.pet_attending = True
        self.assertFalse(self.engine.recommend(request, NOW)["recommendations"])
        request.context.pet_weight_kg, request.context.pet_count = 5, 1
        result = self.engine.recommend(request, NOW)
        self.assertTrue(result["recommendations"])
        self.assertTrue(all(p["pet_policy"]["allowed"] for p in result["recommendations"]))
        request.context.pet_weight_kg = 11
        self.assertFalse(self.engine.recommend(request, NOW)["recommendations"])

    def test_pet_fee_in_budget(self):
        product = next(p for p in catalog() if p["pet_policy"]["allowed"] and p["region"] == "서울")
        request = self.request("pet")
        request.context.pet_attending, request.context.pet_weight_kg, request.context.pet_count = True, 5, 1
        request.context.budget_per_night = product["price_per_night"]
        result = check_product(product, request.context, NOW.date())
        self.assertIn("1박 예산 초과", result["reasons"])

    def test_every_night_inventory_and_dynamic_price_checked(self):
        product = catalog()[0]
        request = self.request()
        product["inventory_by_date"]["2026-11-16"] = 0
        self.assertIn("숙박일 재고 부족", check_product(product, request.context, NOW.date())["reasons"])
        product["inventory_by_date"]["2026-11-16"] = 3
        product["daily_price_overrides"]["2026-11-16"] = 900000
        self.assertIn("1박 예산 초과", check_product(product, request.context, NOW.date())["reasons"])

    def test_checkout_day_does_not_consume_night_inventory(self):
        product = catalog()[0]
        product["inventory_by_date"]["2026-11-17"] = 0
        self.assertTrue(check_product(product, self.request().context, NOW.date())["eligible"])

    def test_closed_booking_and_stay_window_rejected(self):
        product = catalog()[0]
        product["booking_end"] = "2026-10-31"
        product["stay_end"] = "2026-11-16"
        result = check_product(product, self.request().context, NOW.date())
        self.assertIn("판매 기간 외", result["reasons"])
        self.assertIn("투숙 기간 외", result["reasons"])

    def test_benefit_quantity_not_claimed_for_all_guests(self):
        product = next(p for p in catalog() if p["kind"] == "package")
        result = check_product(product, self.request().context, NOW.date())
        self.assertTrue(result["eligible"])
        self.assertTrue(result["warnings"])

    def test_impossible_budget_returns_empty_without_relaxation(self):
        request = self.request()
        request.context.budget_per_night = 10000
        result = self.engine.recommend(request, NOW)
        self.assertFalse(result["recommendations"])
        self.assertTrue(result["empty_message"])

    def test_aggregate_is_not_personal_history(self):
        result = self.engine.recommend(self.request("new", use_aggregate_prior=True), NOW)
        self.assertFalse(result["profile"]["evidence"])
        self.assertFalse(result["profile"]["aggregate_prior"]["joined_to_guest"])

    def test_graph_edges_have_endpoints_and_observed_provenance(self):
        result = self.engine.recommend(self.request(), NOW)
        ids = {n["id"] for n in result["graph"]["nodes"]}
        for e in result["graph"]["edges"]:
            self.assertIn(e["source"], ids)
            self.assertIn(e["target"], ids)
            if e["source"] in SOURCES and e["active"]:
                self.assertTrue(e["event_ids"])

    def test_invalid_dates_and_extra_fields(self):
        raw = self.request().model_dump(mode="json")
        raw["context"]["check_out"] = raw["context"]["check_in"]
        with self.assertRaises(ValidationError): RecommendRequest.model_validate(raw)
        raw = self.request().model_dump(mode="json")
        raw["force_ignore_constraints"] = True
        with self.assertRaises(ValidationError): RecommendRequest.model_validate(raw)


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.app = create_app(Path(self.directory.name) / "api.sqlite3")
        self.client = TestClient(self.app)

    def tearDown(self):
        self.client.close()
        self.directory.cleanup()

    def test_health_static_and_openapi(self):
        for path in ["/", "/static/app.js", "/static/style.css", "/api/health", "/openapi.json"]:
            self.assertEqual(self.client.get(path).status_code, 200)

    def test_cross_origin_mutation_rejected(self):
        response = self.client.post("/api/recommend", json=scenarios()[0]["request"], headers={"origin": "https://unrelated.example"})
        self.assertEqual(response.status_code, 403)

    def test_api_validation(self):
        raw = copy.deepcopy(scenarios()[0]["request"])
        raw["context"]["adults"] = 0
        self.assertEqual(self.client.post("/api/recommend", json=raw).status_code, 422)

    def test_ontology_duplicate_rejected(self):
        ontology = self.client.get("/api/ontology").json()["ontology"]
        ontology["relations"].append(ontology["relations"][0])
        self.assertEqual(self.client.post("/api/ontology/validate", json=ontology).status_code, 422)

    def test_ontology_version_conflict_and_model_fallback(self):
        ontology = self.client.get("/api/ontology").json()["ontology"]
        ontology["relations"][0]["strength"] = .13
        change = {"expected_version": 1, "ontology": ontology, "note": "test change"}
        response = self.client.put("/api/ontology", json=change)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["ontology"]["version"], 2)
        self.assertEqual(self.client.put("/api/ontology", json=change).status_code, 409)
        result = self.app.state.engine.recommend(RecommendRequest.model_validate(scenarios()[0]["request"]), NOW)
        self.assertEqual(result["model"]["name"], "content")

    def test_feedback_only_accepts_shown_items_and_deduplicates(self):
        r = self.app.state.engine.recommend(RecommendRequest.model_validate(scenarios()[0]["request"]), NOW)
        body = {"request_id": r["request_id"], "product_id": "not_shown", "action": "save"}
        self.assertEqual(self.client.post("/api/feedback", json=body).status_code, 400)
        body["product_id"] = r["recommendations"][0]["id"]
        self.assertTrue(self.client.post("/api/feedback", json=body).json()["saved"])
        self.assertTrue(self.client.post("/api/feedback", json=body).json()["duplicate"])


class ModelTests(unittest.TestCase):
    def test_masked_messages_are_invariant_and_all_missing_is_finite(self):
        try:
            import torch
            from lotte_ax.model import RelationalRanker
        except ImportError:
            self.skipTest("optional torch dependency not installed")
        torch.manual_seed(1)
        model = RelationalRanker().eval()
        x = torch.rand(2, 4, 10)
        mask = torch.tensor([[True, False, False, False], [False, False, False, False]])
        ctx, products = torch.rand(2, 10), torch.rand(5, 10)
        a, weights = model(x, mask, ctx, products)
        changed = x.clone()
        changed[:, 1:] = 500
        b, _ = model(changed, mask, ctx, products)
        torch.testing.assert_close(a, b)
        self.assertTrue(torch.isfinite(a).all())
        self.assertEqual(float(weights[0].sum()), 1)
        self.assertEqual(float(weights[1].sum()), 0)


if __name__ == "__main__":
    unittest.main()

"""Reproducible synthetic train/test benchmark. Never evidence of business lift."""
import argparse
import json
from datetime import datetime, timezone

import numpy as np
import torch
from torch import nn

from .data import ROOT, default_ontology, ensure_data, read_data
from .model import RelationalRanker
from .schema import FEATURES, SOURCES
from .store import Store, ontology_hash


def make_dataset(count, seed, items, ontology=None):
    rng = np.random.default_rng(seed)
    latent = rng.dirichlet(np.full(len(FEATURES), .5), count).astype(np.float32)
    context = np.zeros_like(latent)
    for i in range(count):
        key = rng.choice(len(FEATURES), p=latent[i])
        context[i, key] = rng.uniform(.5, 1)
    signals = np.clip(latent[:, None, :] * 3 + rng.normal(0, .10, (count, len(SOURCES), len(FEATURES))), 0, 1).astype(np.float32)
    # Source-specific coverage; shopping can imply pet interest but never attendance.
    coverage = np.zeros((len(SOURCES), len(FEATURES)), dtype=np.float32)
    for relation in (ontology or default_ontology()).relations:
        if relation.enabled:
            si, fi = SOURCES.index(relation.source), FEATURES.index(relation.feature)
            coverage[si, fi] = max(coverage[si, fi], relation.strength)
    signals *= coverage
    mask = rng.random((count, len(SOURCES))) > .4
    mask[:count // 8] = False
    signals *= mask[:, :, None]
    prices = np.array([p["price_per_night"] for p in items])
    capacities = np.array([p["capacity"] for p in items])
    budgets = rng.choice([250000, 400000, 800000], count)
    party = rng.choice([1, 2, 3, 4], count)
    eligible = (prices[None, :] <= budgets[:, None]) & (capacities[None, :] >= party[:, None])
    # If random constraints give no candidate, make a deterministic valid constraint set.
    for i in np.where(~eligible.any(axis=1))[0]:
        budgets[i], party[i] = 800000, 2
        eligible[i] = (prices <= budgets[i]) & (capacities >= party[i])
    matrix = np.array([[p["features"][f] for f in FEATURES] for p in items], dtype=np.float32)
    utility = (latent * 1.8 + context * .6) @ matrix.T
    utility -= .08 * prices[None, :] / budgets[:, None]
    utility += rng.normal(0, .04, utility.shape)
    utility[~eligible] = -1e9
    labels = utility.argmax(axis=1)
    return tuple(torch.from_numpy(x) for x in (signals, mask, context, eligible, labels)), matrix


def metrics(scores, labels, k=3):
    ranked = np.argsort(-scores, axis=1)[:, :k]
    hits = ranked == labels[:, None]
    return {"ndcg_at_3": round(float((hits / np.log2(np.arange(k) + 2)).sum(axis=1).mean()), 4), "recall_at_3": round(float(hits.any(axis=1).mean()), 4)}


def train(epochs=60, samples=1800, seed=42):
    ensure_data()
    torch.manual_seed(seed)
    torch.set_num_threads(1)
    items = read_data("catalog.json")
    ontology = Store().ontology()
    train_set, matrix = make_dataset(samples, seed, items, ontology)
    test_set, _ = make_dataset(500, seed + 1, items, ontology)
    model = RelationalRanker()
    optimizer = torch.optim.AdamW(model.parameters(), lr=.009, weight_decay=.001)
    products = torch.from_numpy(matrix)
    x, mask, context, eligible, labels = train_set
    losses = []
    for epoch in range(epochs):
        model.train()
        # Randomly drop whole sources. Unobserved relations never become negative labels.
        dropped = mask & (torch.rand(mask.shape) > .15)
        scores, _ = model(x, dropped, context, products)
        loss = nn.functional.cross_entropy(scores.masked_fill(~eligible, -1e9), labels)
        optimizer.zero_grad()
        loss.backward()
        optimizer.step()
        losses.append(float(loss.detach()))
    model.eval()
    x, mask, context, eligible, labels = test_set
    popularity = np.tile([p["popularity"] for p in items], (len(x), 1))
    rows = []
    for mode in ["all", "hotel_only", "members_only", "cold_start"]:
        current_mask = mask.clone()
        if mode != "all":
            current_mask[:] = False
            if mode != "cold_start":
                col = 0 if mode == "hotel_only" else 1
                current_mask[:, col] = mask[:, col]
        denom = current_mask.sum(dim=1, keepdim=True).clamp_min(1)
        history = (x * current_mask.unsqueeze(-1)).sum(dim=1) / denom
        affinity = torch.maximum(context, history * .8).numpy()
        content = affinity @ matrix.T / np.maximum(affinity.sum(axis=1, keepdims=True), 1)
        content = .9 * content + .1 * popularity
        with torch.no_grad():
            learned, _ = model(x, current_mask, context, products)
        gnn = torch.sigmoid(learned).numpy()
        hybrid = .65 * gnn + .35 * content
        hybrid[~current_mask.any(dim=1).numpy()] = content[~current_mask.any(dim=1).numpy()]
        for name, scores in [("popularity", popularity.copy()), ("content", content), ("hybrid", hybrid)]:
            scores = scores.copy()
            scores[~eligible.numpy()] = -1e9
            rows.append({"mode": mode, "ranker": name, "samples": len(x), **metrics(scores, labels.numpy())})
    directory = ROOT / "artifacts"
    directory.mkdir(exist_ok=True)
    checkpoint = {"state_dict": model.state_dict(), "hidden": model.hidden, "features": FEATURES, "sources": SOURCES, "ontology_hash": ontology_hash(ontology), "training": "synthetic_only", "seed": seed}
    torch.save(checkpoint, directory / "ranker.pt")
    report = {"synthetic_only": True, "evaluated_at": datetime.now(timezone.utc).isoformat(), "ontology_version": ontology.version, "ontology_hash": ontology_hash(ontology), "seed": seed, "epochs": epochs, "train_samples": samples, "test_samples": 500, "split_method": "Independent synthetic guests with disjoint random seeds; not a longitudinal log split.", "label_definition": "Single best eligible product from an independent synthetic utility function; no real bookings.", "limitations": ["합성 선호 생성 규칙에 대한 적합도만 측정", "실제 예약 전환·고객 성능을 입증하지 않음", "실제 이벤트의 시간 기반 홀드아웃 평가는 운영 로그 확보 후 필요"], "initial_loss": round(losses[0], 4), "final_loss": round(losses[-1], 4), "results": rows}
    (directory / "evaluation.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"checkpoint": str(directory / "ranker.pt"), "loss": [report["initial_loss"], report["final_loss"]], "results": rows}, ensure_ascii=False, indent=2))
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--epochs", type=int, default=60)
    parser.add_argument("--samples", type=int, default=1800)
    args = parser.parse_args()
    if args.epochs < 1 or args.samples < 100:
        parser.error("epochs >= 1, samples >= 100 required")
    train(args.epochs, args.samples)

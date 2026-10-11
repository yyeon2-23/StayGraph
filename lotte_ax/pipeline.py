"""Deterministic mappings, verified identity joins, current consent and event-time gates."""
from datetime import datetime, timezone
import math

import numpy as np

from .data import FIELD_MAPS
from .schema import Event, FEATURES, SOURCES


def utc(value):
    result = datetime.fromisoformat(value.replace("Z", "+00:00")) if isinstance(value, str) else value
    if result.tzinfo is None:
        raise ValueError("시간대가 포함된 ISO 8601 시각이 필요합니다.")
    return result.astimezone(timezone.utc)


def consent_valid(guest, source, consents, now):
    grants = [c for c in consents if c["guest_key"] == guest and c["source"] == source and c["purpose"] == "personalization"]
    # A revocation/denial overrides a stale allow record (fail closed).
    if any(not c["allowed"] or (c.get("revoked_at") and utc(c["revoked_at"]) <= now) for c in grants):
        return False
    return any(utc(c["starts_at"]) <= now < utc(c["expires_at"]) for c in grants)


def normalize(source, records, identity_links, consents, ontology, now):
    fields, normalized, rejected, seen = FIELD_MAPS[source], [], [], set()
    known = {r.category for r in ontology.relations if r.source == source and r.enabled}
    index = {}
    for link in identity_links:
        if link["source"] == source and link.get("verified") is True:
            index.setdefault(link["local_id"], set()).add(link["guest_key"])
    for i, record in enumerate(records):
        try:
            values = {k: record[v] for k, v in fields.items()}
            matches = index.get(values["customer"], set())
            if len(matches) != 1:
                raise ValueError("고객 식별 연결 미확인 또는 충돌")
            guest = next(iter(matches))
            if not consent_valid(guest, source, consents, now):
                raise ValueError("개인화 이용 권한 없음·만료·철회")
            observed = utc(values["at"])
            if observed > now:
                raise ValueError("미래 이벤트 제외")
            if (now - observed).days > 365:
                raise ValueError("365일 활용 기간 초과")
            if values["category"] not in known:
                raise ValueError("미등록·비활성 카테고리")
            event = Event(event_id=str(values["id"]), guest_key=guest, source=source, category=values["category"], occurred_at=observed, strength=values["strength"])
            key = (source, event.event_id)
            if key in seen:
                raise ValueError("중복 이벤트")
            seen.add(key)
            normalized.append(event)
        except (ValueError, KeyError, TypeError) as exc:
            rejected.append({"row": i + 1, "reason": str(exc)[:200]})
    return normalized, {"source": source, "input_count": len(records), "accepted_count": len(normalized), "rejected_count": len(rejected), "rejected": rejected}


def context_vector(context):
    x = np.zeros(len(FEATURES), dtype=np.float32)
    wants = {"family": ["family", "leisure"], "business": ["business", "transit"], "anniversary": ["dining", "view"], "relax": ["wellness"]}.get(context.purpose, [])
    for f in wants + context.preferences:
        x[FEATURES.index(f)] = 1
    if context.children:
        x[FEATURES.index("family")] = 1
    if context.pet_attending is True:
        x[FEATURES.index("pet")] = 1
    if context.budget_per_night <= 250000:
        x[FEATURES.index("value")] = .6
    return x


def build_profile(request, raw, identity_links, consents, ontology, now):
    signals = np.zeros((len(SOURCES), len(FEATURES)), dtype=np.float32)
    mask = np.zeros(len(SOURCES), dtype=bool)
    states, evidence, reports = [], [], []
    for si, source in enumerate(SOURCES):
        # Do not inspect another customer's payload in the response's audit.
        local_ids = {l["local_id"] for l in identity_links if l["guest_key"] == request.guest_key and l["source"] == source}
        records = [r for r in raw.get(source, []) if r.get(FIELD_MAPS[source]["customer"]) in local_ids]
        state = {"id": source, "observed": len(records), "active": False, "reason": "미관측"}
        if source not in request.enabled_sources:
            state["reason"] = "사용자가 제외"
        elif not consent_valid(request.guest_key, source, consents, now):
            state["reason"] = "이용 권한 없음" if records else "미관측"
        else:
            events, report = normalize(source, records, identity_links, consents, ontology, now)
            reports.append(report)
            mass = 0.0
            for event in events:
                freshness = math.exp(-math.log(2) * (now - event.occurred_at).total_seconds() / 86400 / 90)
                weight = event.strength * freshness
                if weight <= 0:
                    continue
                links = [r for r in ontology.relations if r.enabled and r.source == source and r.category == event.category and r.strength > 0]
                if not links:
                    continue
                mass += weight
                for relation in links:
                    fi = FEATURES.index(relation.feature)
                    contribution = weight * relation.strength
                    signals[si, fi] += contribution
                    evidence.append({"event_id": event.event_id, "source": source, "category": event.category, "feature": relation.feature, "strength": round(contribution, 4), "relation_id": relation.id, "occurred_at": event.occurred_at.isoformat(), "kind": "inferred_interest"})
            if mass > 0:
                # Preserve freshness/confidence when a source has only weak evidence;
                # normalize dense histories without treating absent sources as zero votes.
                signals[si] /= max(mass, 1.0)
                mask[si] = True
                state.update(active=True, reason="관측·권한 확인")
            elif records:
                state["reason"] = "유효 신호 없음"
        states.append(state)
    context = context_vector(request.context)
    # Explicit denial refers to this trip, not pet ownership. Mask related inference for ranking.
    if request.context.pet_attending is False:
        signals[:, FEATURES.index("pet")] = 0
        context[FEATURES.index("pet")] = 0
        evidence = [e for e in evidence if e["feature"] != "pet"]
        mask = mask & (signals.sum(axis=1) > 0)
        for i, state in enumerate(states):
            if state["active"] and not mask[i]:
                state.update(active=False, reason="이번 여행 조건으로 관련 신호 제외")
    history = signals[mask].mean(axis=0) if mask.any() else np.zeros(len(FEATURES), dtype=np.float32)
    affinity = np.maximum(context, history * .8)
    aggregate = None
    if request.use_aggregate_prior:
        # A shared anonymous prior; never represented as an individual's behavior.
        prior = np.array([.2, .25, .15, .3, .45, .2, .3, .2, 0, .4], dtype=np.float32)
        affinity = np.maximum(affinity, prior * .25)
        aggregate = {"scope": "anonymous_global_prior", "synthetic": True, "cohort_size": 1500, "joined_to_guest": False}
    return {"signals": signals, "mask": mask, "context": context, "affinity": affinity, "evidence": evidence, "sources": states, "reports": reports, "aggregate": aggregate}

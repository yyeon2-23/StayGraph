"""Reproducible fictional catalog and heterogeneous source fixtures. No customer data."""
import json
from pathlib import Path

from .schema import FEATURES, LABELS, Ontology, Relation

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"


def default_ontology():
    mappings = {
        "hotel": {"family_stay": {"family": 1, "breakfast": .7}, "business_stay": {"business": 1, "transit": .9, "breakfast": .5}, "dining_visit": {"dining": 1, "view": .6}, "spa_stay": {"wellness": 1}},
        "members": {"family_interest": {"family": .8, "leisure": .6}, "gourmet_interest": {"dining": .8}, "pet_interest": {"pet": .65}},
        "shopping": {"pet_supplies": {"pet": .85}, "gourmet_purchase": {"dining": .7}, "outdoor_goods": {"leisure": .5, "wellness": .4}},
        "world": {"park_visit": {"leisure": 1, "family": .7}},
    }
    relations = [Relation(id=f"{s}_{c}_{f}", source=s, category=c, feature=f, strength=w) for s, cats in mappings.items() for c, fs in cats.items() for f, w in fs.items()]
    return Ontology(version=1, labels=LABELS.copy(), relations=relations)


def catalog():
    # All prices, inventory, pet rules, benefit counts and room names are fictional.
    hotels = [
        ("world", "롯데호텔 월드", "서울", 270000, 4, ["family", "leisure", "breakfast"], False),
        ("mapo", "롯데시티호텔 마포", "서울", 145000, 2, ["business", "transit", "value"], False),
        ("signiel", "시그니엘 서울", "서울", 580000, 2, ["dining", "view", "wellness"], False),
        ("hongdae", "L7 홍대", "서울", 190000, 3, ["transit", "leisure", "value"], True),
        ("busan", "롯데호텔 부산", "부산", 220000, 3, ["dining", "business", "transit"], False),
        ("jeju", "롯데호텔 제주", "제주", 320000, 4, ["family", "wellness", "view"], True),
        ("sokcho", "롯데리조트 속초", "속초", 280000, 4, ["family", "wellness", "leisure"], True),
    ]
    items = []
    for h, name, region, price, capacity, fs, pet in hotels:
        for n in range(2):
            room_id = f"{h}_room_{n+1}"
            for package in (False, True):
                features = {f: (1.0 if f in fs else 0.0) for f in FEATURES}
                features["view"] = max(features["view"], .7 if n else .2)
                features["breakfast"] = max(features["breakfast"], 1 if package else 0)
                features["pet"] = 1.0 if pet and n == 1 else 0.0
                features["value"] = max(features["value"], max(0, 1 - price / 650000))
                item_price = price + n * 55000 + (45000 if package else 0)
                items.append({
                    "id": room_id + ("_package" if package else ""), "hotel_id": h, "hotel_name": name,
                    "room_id": room_id, "kind": "package" if package else "room", "region": region,
                    "name": ("컴포트" if n == 0 else "프리미어") + (" 조식 패키지" if package else " 객실"),
                    "capacity": capacity, "price_per_night": item_price, "features": features,
                    "benefits": [{"type": "breakfast", "label": "조식", "quantity": 2}] if package else [],
                    "pet_policy": {"allowed": bool(features["pet"]), "max_weight_kg": 10, "max_count": 1, "fee_per_night": 30000},
                    "min_nights": 1, "max_nights": 14,
                    "booking_start": "2026-01-01", "booking_end": "2027-12-30",
                    "stay_start": "2026-01-01", "stay_end": "2027-12-31",
                    "default_inventory": 3, "inventory_by_date": {"2026-12-24": 0, "2026-12-25": 0},
                    "daily_price_overrides": {"2026-12-31": item_price + 150000},
                    "popularity": round(.95 - .07 * n - .02 * hotels.index((h, name, region, price, capacity, fs, pet)) + (.02 if package else 0), 2),
                    "synthetic": True, "source_status": "illustrative_only_not_live_inventory",
                })
    return items


def fixtures():
    identity, consents, raw = [], [], {s: [] for s in ("hotel", "members", "shopping", "world")}
    guest_events = {
        "demo_family": {"hotel": ["family_stay"], "members": ["family_interest"], "world": ["park_visit", "park_visit"]},
        "demo_business": {"hotel": ["business_stay", "business_stay"]},
        "demo_anniversary": {"hotel": ["dining_visit"], "members": ["gourmet_interest"], "shopping": ["gourmet_purchase"]},
        "demo_pet": {"hotel": ["spa_stay"], "members": ["pet_interest"], "shopping": ["pet_supplies", "pet_supplies"]},
        "demo_new": {},
    }
    for guest, sources in guest_events.items():
        for source, categories in sources.items():
            local_id = f"{source}_{guest}"
            identity.append({"source": source, "local_id": local_id, "guest_key": guest, "verified": True})
            consents.append({"guest_key": guest, "source": source, "purpose": "personalization", "allowed": True, "starts_at": "2026-01-01T00:00:00Z", "expires_at": "2028-01-01T00:00:00Z", "revoked_at": None})
            for i, category in enumerate(categories):
                row = {"id": f"{guest}_{source}_{i}", "customer": local_id, "category": category, "at": f"2026-10-{20+i:02}T10:00:00+09:00", "strength": .9}
                fields = FIELD_MAPS[source]
                raw[source].append({fields[k]: v for k, v in row.items()})
    return identity, consents, raw


FIELD_MAPS = {
    "hotel": {"id": "stay_id", "customer": "guest_no", "category": "service_code", "at": "checkout_at", "strength": "signal_strength"},
    "members": {"id": "signal_id", "customer": "member_no", "category": "interest_code", "at": "observed_at", "strength": "affinity"},
    "shopping": {"id": "order_no", "customer": "buyer_id", "category": "category_code", "at": "paid_at", "strength": "confidence"},
    "world": {"id": "ticket_id", "customer": "visitor_id", "category": "ticket_category", "at": "visited_at", "strength": "weight"},
}


def scenarios():
    base = {"check_in": "2026-11-15", "check_out": "2026-11-17", "region": "서울", "adults": 2, "children": 0, "budget_per_night": 400000, "purpose": "unspecified", "preferences": [], "pet_attending": None}
    specs = [
        ("family", "가족 여행", "호텔·멤버스·테마파크의 연결", {"children": 2, "purpose": "family"}),
        ("business", "출장", "투숙 이력과 업무·교통 편의", {"adults": 1, "budget_per_night": 250000, "purpose": "business"}),
        ("anniversary", "기념일", "명시한 여행 목적과 미식 관심", {"purpose": "anniversary", "budget_per_night": 800000}),
        ("new", "신규 고객", "이력이 없어도 현재 조건으로", {"adults": 3, "budget_per_night": 350000}),
        ("pet", "반려동물 관심", "쇼핑 신호로 관심을 추정", {"budget_per_night": 400000}),
    ]
    return [{"id": key, "title": title, "description": desc, "request": {"guest_key": f"demo_{key}", "context": base | changes, "enabled_sources": list(FIELD_MAPS), "ranking": "hybrid", "top_k": 3}} for key, title, desc, changes in specs]


def ensure_data():
    DATA.mkdir(exist_ok=True)
    identity, consents, raw = fixtures()
    files = {"catalog.json": catalog(), "identity_links.json": identity, "consents.json": consents, "source_events.json": raw, "scenarios.json": scenarios(), "ontology.json": default_ontology().model_dump(), "field_maps.json": FIELD_MAPS}
    for name, value in files.items():
        path = DATA / name
        if not path.exists():
            path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def read_data(name):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


if __name__ == "__main__":
    ensure_data()
    print(f"Synthetic fixtures ready: {DATA}")

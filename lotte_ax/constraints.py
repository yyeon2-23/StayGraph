"""Independent eligibility gates. Ranking never overrides these decisions."""
from datetime import date, timedelta


def check_product(product, context, today):
    reasons, warnings = [], []
    if context.check_in < today:
        reasons.append("입실일 경과")
    if product["region"] != context.region:
        reasons.append("지역 불일치")
    if product["capacity"] < context.guests:
        reasons.append("객실 정원 초과")
    if not product["min_nights"] <= context.nights <= product["max_nights"]:
        reasons.append("숙박일 수 제한")
    if not date.fromisoformat(product["booking_start"]) <= today <= date.fromisoformat(product["booking_end"]):
        reasons.append("판매 기간 외")
    if context.check_in < date.fromisoformat(product["stay_start"]) or context.check_out > date.fromisoformat(product["stay_end"]):
        reasons.append("투숙 기간 외")
    policy = product["pet_policy"]
    if context.pet_attending is True:
        if not policy["allowed"]:
            reasons.append("반려동물 동반 불가")
        else:
            if context.pet_weight_kg is None or context.pet_count is None:
                reasons.append("반려동물 무게·마릿수 확인 필요")
            else:
                if context.pet_weight_kg > policy["max_weight_kg"]:
                    reasons.append("반려동물 무게 제한")
                if context.pet_count > policy["max_count"]:
                    reasons.append("반려동물 마릿수 제한")
    nightly = []
    for n in range(context.nights):
        key = (context.check_in + timedelta(days=n)).isoformat()
        if product["inventory_by_date"].get(key, product["default_inventory"]) < 1:
            reasons.append("숙박일 재고 부족")
        cost = product["daily_price_overrides"].get(key, product["price_per_night"])
        if context.pet_attending is True and policy["allowed"]:
            cost += policy["fee_per_night"]
        nightly.append(cost)
    if max(nightly) > context.budget_per_night:
        reasons.append("1박 예산 초과")
    for benefit in product["benefits"]:
        if benefit["quantity"] < context.guests:
            warnings.append(f"{benefit['label']} {benefit['quantity']}인 포함 / 추가 인원 요금 별도 확인")
    return {"eligible": not reasons, "reasons": sorted(set(reasons)), "warnings": warnings, "total_price": sum(nightly), "nightly_prices": nightly, "inventory_status": "synthetic_only"}

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

FEATURES = ["family", "leisure", "business", "transit", "breakfast", "dining", "view", "wellness", "pet", "value"]
LABELS = dict(zip(FEATURES, ["가족·키즈", "액티비티", "업무 편의", "교통 접근성", "조식", "미식·다이닝", "전망", "휴식·웰니스", "반려동물 관심", "합리적 가격"]))
SOURCES = ["hotel", "members", "shopping", "world"]
SOURCE_LABELS = dict(zip(SOURCES, ["롯데호텔", "롯데멤버스", "롯데ON", "롯데월드"]))
Source = Literal["hotel", "members", "shopping", "world"]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BookingContext(StrictModel):
    check_in: date
    check_out: date
    region: Literal["서울", "부산", "제주", "속초"] = "서울"
    adults: int = Field(default=2, ge=1, le=8)
    children: int = Field(default=0, ge=0, le=6)
    budget_per_night: int = Field(default=400000, ge=10000, le=5000000)
    purpose: Literal["unspecified", "family", "business", "anniversary", "relax"] = "unspecified"
    preferences: list[Literal["family", "leisure", "business", "transit", "breakfast", "dining", "view", "wellness", "pet", "value"]] = Field(default_factory=list, max_length=10)
    pet_attending: bool | None = None
    pet_weight_kg: float | None = Field(default=None, gt=0, le=100)
    pet_count: int | None = Field(default=None, ge=1, le=5)

    @model_validator(mode="after")
    def valid_dates(self):
        if not 1 <= (self.check_out - self.check_in).days <= 30:
            raise ValueError("숙박 기간은 1~30박이어야 합니다.")
        return self

    @property
    def nights(self):
        return (self.check_out - self.check_in).days

    @property
    def guests(self):
        return self.adults + self.children


class RecommendRequest(StrictModel):
    guest_key: str = Field(default="demo_family", min_length=1, max_length=80, pattern=r"^[a-zA-Z0-9_-]+$")
    context: BookingContext
    enabled_sources: list[Source] = Field(default_factory=lambda: SOURCES.copy(), max_length=4)
    ranking: Literal["hybrid", "content", "popularity"] = "hybrid"
    top_k: int = Field(default=3, ge=1, le=10)
    use_aggregate_prior: bool = False


class Event(StrictModel):
    event_id: str
    guest_key: str
    source: Source
    category: str
    occurred_at: datetime
    strength: float = Field(ge=0, le=1)
    schema_version: str = "1.0"
    provenance: str = "synthetic_demo"


class Feedback(StrictModel):
    request_id: str = Field(min_length=1, max_length=80)
    product_id: str = Field(min_length=1, max_length=80)
    action: Literal["save", "dismiss", "view"]


class ExplainRequest(StrictModel):
    request_id: str = Field(min_length=1, max_length=80)
    product_id: str = Field(min_length=1, max_length=80)
    question: str = Field(default="이 상품을 추천한 이유와 이용 조건을 알려주세요.", min_length=1, max_length=500)
    generation: Literal["auto", "evidence"] = "auto"


class Relation(StrictModel):
    id: str = Field(pattern=r"^[a-zA-Z0-9_-]+$", max_length=80)
    source: Source
    category: str = Field(min_length=1, max_length=60)
    feature: Literal["family", "leisure", "business", "transit", "breakfast", "dining", "view", "wellness", "pet", "value"]
    strength: float = Field(ge=0, le=1)
    enabled: bool = True


class EditorNode(StrictModel):
    id: str = Field(pattern=r"^[a-zA-Z0-9_-]+$", max_length=80)
    kind: Literal["source", "preference"]
    label: str = Field(min_length=1, max_length=30)
    binding: str = Field(min_length=1, max_length=60)
    x: float = Field(ge=0, le=10000, allow_inf_nan=False)
    y: float = Field(ge=0, le=10000, allow_inf_nan=False)

    @model_validator(mode="after")
    def valid_binding(self):
        if not self.label.strip():
            raise ValueError("블록 이름을 입력하세요.")
        if self.binding not in (SOURCES if self.kind == "source" else FEATURES):
            raise ValueError("블록 종류에 맞는 데이터 출처 또는 추천 속성을 선택하세요.")
        return self


class EditorEdge(StrictModel):
    id: str = Field(pattern=r"^[a-zA-Z0-9_-]+$", max_length=80)
    source: str = Field(min_length=1, max_length=80)
    target: str = Field(min_length=1, max_length=80)
    category: str = Field(min_length=1, max_length=60, pattern=r"^[a-zA-Z0-9_-]+$")
    strength: float = Field(ge=0, le=1, allow_inf_nan=False)
    enabled: bool = True


class EditorGraph(StrictModel):
    nodes: list[EditorNode] = Field(default_factory=list, max_length=80)
    edges: list[EditorEdge] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def consistent(self):
        nodes = {node.id: node for node in self.nodes}
        if len(nodes) != len(self.nodes):
            raise ValueError("블록 ID가 중복되었습니다.")
        if len({edge.id for edge in self.edges}) != len(self.edges):
            raise ValueError("관계 ID가 중복되었습니다.")
        triples = set()
        for edge in self.edges:
            source, target = nodes.get(edge.source), nodes.get(edge.target)
            if source is None or target is None:
                raise ValueError("존재하지 않는 블록을 연결한 관계가 있습니다.")
            if source.kind != "source" or target.kind != "preference":
                raise ValueError("관계는 데이터 출처 블록에서 추천 선호 블록으로 연결하세요.")
            triple = (source.binding, edge.category, target.binding)
            if triple in triples:
                raise ValueError("같은 출처·관측 항목·추천 속성의 관계가 중복되었습니다.")
            triples.add(triple)
        return self

    def compile_relations(self):
        nodes = {node.id: node for node in self.nodes}
        return [Relation(id=e.id, source=nodes[e.source].binding, category=e.category, feature=nodes[e.target].binding, strength=e.strength, enabled=e.enabled) for e in self.edges]


class GraphChange(StrictModel):
    expected_version: int = Field(ge=1)
    graph: EditorGraph
    note: str = Field(default="GUI 편집기에서 변경", min_length=1, max_length=300)


class Ontology(StrictModel):
    version: int = Field(ge=1)
    labels: dict[str, str]
    relations: list[Relation] = Field(default_factory=list, max_length=100)
    editor_graph: EditorGraph | None = None

    @model_validator(mode="after")
    def consistent(self):
        if set(self.labels) != set(FEATURES):
            raise ValueError("특성 노드 10개의 ID를 유지해야 합니다. 새 타입은 모델 코드 변경이 필요합니다.")
        if any(not v.strip() or len(v) > 30 for v in self.labels.values()):
            raise ValueError("노드 이름은 1~30자로 입력하세요.")
        ids = [r.id for r in self.relations]
        triples = [(r.source, r.category, r.feature) for r in self.relations]
        if len(ids) != len(set(ids)) or len(triples) != len(set(triples)):
            raise ValueError("관계 ID와 출처·카테고리·특성 조합은 중복될 수 없습니다.")
        if self.editor_graph is not None:
            actual = sorted([r.model_dump() for r in self.relations], key=lambda r: r["id"])
            expected = sorted([r.model_dump() for r in self.editor_graph.compile_relations()], key=lambda r: r["id"])
            if actual != expected:
                raise ValueError("편집 그래프와 추천 규칙이 일치하지 않습니다.")
        return self


class OntologyChange(StrictModel):
    expected_version: int = Field(ge=1)
    ontology: Ontology
    note: str = Field(min_length=1, max_length=300)


class IngestPreview(StrictModel):
    source: Source
    records: list[dict] = Field(max_length=1000)

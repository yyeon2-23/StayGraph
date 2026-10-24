"""Round-trip GUI graph <-> executable ontology. Layout never affects the model."""
from .schema import EditorGraph, EditorNode, EditorEdge, Ontology, SOURCES, SOURCE_LABELS, FEATURES, LABELS

CATEGORY_LABELS = {
    "family_stay": "가족 투숙", "business_stay": "출장 투숙", "dining_visit": "레스토랑 이용", "spa_stay": "스파 이용",
    "family_interest": "가족·키즈 관심", "gourmet_interest": "미식 관심", "pet_interest": "반려동물 관심",
    "pet_supplies": "반려동물 용품 구매", "gourmet_purchase": "식품·미식 구매", "outdoor_goods": "아웃도어 구매", "park_visit": "테마파크 방문",
}


def editor_graph(ontology):
    if ontology.editor_graph is not None:
        return ontology.editor_graph
    nodes = [EditorNode(id=s, kind="source", label=SOURCE_LABELS[s], binding=s, x=40, y=100 + i * 170) for i, s in enumerate(SOURCES)]
    nodes += [EditorNode(id=f, kind="preference", label=ontology.labels[f], binding=f, x=380 + (i // 5) * 270, y=45 + (i % 5) * 145) for i, f in enumerate(FEATURES)]
    edges = [EditorEdge(id=r.id, source=r.source, target=r.feature, category=r.category, strength=r.strength, enabled=r.enabled) for r in ontology.relations]
    return EditorGraph(nodes=nodes, edges=edges)


def compile_graph(graph, current):
    labels = current.labels.copy()
    # Canonical blocks can rename a feature; aliases keep their own display label.
    for node in graph.nodes:
        if node.kind == "preference" and node.id == node.binding:
            labels[node.binding] = node.label
    return Ontology(version=current.version, labels=labels, relations=graph.compile_relations(), editor_graph=graph)


def graph_payload(ontology, history):
    from .data import read_data
    categories = {s: {} for s in SOURCES}
    for relation in ontology.relations:
        categories[relation.source][relation.category] = CATEGORY_LABELS.get(relation.category, relation.category)
    maps = read_data("field_maps.json")
    for source, records in read_data("source_events.json").items():
        for row in records:
            category = row.get(maps[source]["category"])
            if category:
                categories[source][category] = CATEGORY_LABELS.get(category, category)
    return {"version": ontology.version, "graph": editor_graph(ontology).model_dump(), "history": history,
            "bindings": {"sources": SOURCE_LABELS, "features": LABELS, "categories": categories}}

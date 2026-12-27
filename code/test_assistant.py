import assistant as a

def test_chunks_have_ids():
    c = a.chunks()
    assert any(x["id"].startswith("price-list#") for x in c) and all(x["text"] for x in c)

def test_search_ranks_closest_first():
    idx = a.Index([{"id": "a"}, {"id": "b"}], [[1, 0], [0, 1]])
    assert [h["id"] for h in idx.search([0.1, 0.9], k=2)] == ["b", "a"]

def test_route_rules():
    s = lambda kind, c=0.95: {"kind": kind, "confidence": c}
    assert a.route(s("other"), 0.9)[0] == "skip"
    assert a.route(s("other", 0.5), 0.9)[0] == "person"  # email 75: unsure "other" was a complaint
    assert a.route(s("question", 0.5), 0.9)[0] == "person"
    assert a.route(s("complaint"), 0.9)[0] == "person"
    assert a.route(s("order"), 0.9)[0] == "order"
    assert a.route(s("question"), 0.2)[0] == "person"
    assert a.route(s("question"), 0.9)[0] == "draft"
    assert a.route({"kind": "question", "confidence": 0.95, "wants_person": 0.9}, 0.9)[0] == "person"

def test_language():
    assert a.language("Hej, kan vi betala mot faktura?") == "sv"
    assert a.language("Buntband Vad kostar buntband 300 mm, svarta?") == "sv"  # email 20
    assert a.language("Our finance team only accepts Peppol invoices.") == "en"

def test_frame():
    assert a.frame("Hello Ben, our gloves cost 89 kr.", "Ben Ross, Ross AB", "en") == "Hello Ben,\n\nOur gloves cost 89 kr.\n\nBest regards,\nÄlvkant order desk"
    assert a.frame("Hej Lars,\n\nEn dosa kostar 64 kr.\n\nMed vänliga", "Lars Ek", "sv") == "Hej Lars,\n\nEn dosa kostar 64 kr.\n\nMed vänliga hälsningar,\nÄlvkant order desk"

if __name__ == "__main__":
    for n, f in list(globals().items()):
        if n.startswith("test_"): f()
    print("ok")

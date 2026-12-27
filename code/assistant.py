"""Email answer assistant: sort -> find -> write, all on local models.
Talks the OpenAI-style API, so it runs on Ollama (default) or LM Studio (set LLM_BASE_URL)."""
import json, math, os, re, time, urllib.request
from pathlib import Path

BASE = os.environ.get("LLM_BASE_URL", "http://localhost:11434/v1")
DECIDER = os.environ.get("DECIDER_MODEL", "strands-decider:2b")
OLLAMA = BASE.rsplit("/v1", 1)[0]
WRITER = os.environ.get("WRITER_MODEL", "gemma4-e4b-local")
EMBEDDER = os.environ.get("EMBED_MODEL", "qwen3-embedding-1k")  # qwen3-embedding:0.6b at 1024 context (Modelfile.embedder): the default 32K context took 4.8 GB
SURE = float(os.environ.get("SURE", 0.7))  # below this a person decides; 100-email test: no wrong routes at 0.6-0.8
MIN_MATCH = 0.4  # weakest document match we still trust; the writer is the second check
HERE = Path(__file__).parent


def _post(path, body):
    req = urllib.request.Request(BASE + path, json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as r:
        return json.loads(r.read())


def chat_json(model, system, user):
    body = {"model": model, "temperature": 0, "response_format": {"type": "json_object"}, "reasoning_effort": "none",
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    text = _post("/chat/completions", body)["choices"][0]["message"]["content"]
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ValueError(f"model gave no JSON: {text[:200]}")
    return json.loads(m.group(0))


def embed(texts):
    return [d["embedding"] for d in _post("/embeddings", {"model": EMBEDDER, "input": texts})["data"]]


def chunks(doc_dir=HERE / "docs"):
    """One chunk per '## ' section; the id says where it came from."""
    out = []
    for f in sorted(Path(doc_dir).glob("*.md")):
        title, parts = f.stem, re.split(r"\n(?=## )", f.read_text())
        for p in parts:
            head = p.strip().splitlines()[0].lstrip("# ").strip()
            if len(p.strip().splitlines()) > 1:  # skip heading-only parts
                out.append({"id": f"{title}#{head}", "doc": title, "text": p.strip()})
    return out


def cosine(a, b):
    dot = sum(x * y for x, y in zip(a, b))
    return dot / (math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b)) + 1e-12)


class Index:
    def __init__(self, items, vectors):
        self.items, self.vectors = items, vectors

    @classmethod
    def build(cls, doc_dir=HERE / "docs", embed_fn=embed):
        items = chunks(doc_dir)
        return cls(items, embed_fn([i["text"] for i in items]))

    def search(self, query_vec, k=3):
        scored = sorted(((cosine(query_vec, v), i) for v, i in zip(self.vectors, self.items)), key=lambda s: -s[0])
        return [dict(i, score=round(s, 3)) for s, i in scored[:k]]


KINDS = {"question": "asks for information (price, discount, delivery time, pickup, returns, damaged goods, payment, opening hours, technical advice), even if it names items or amounts",
         "order": "clearly tells us to send or deliver specific items now",
         "complaint": "angry, repeated mistakes, or demands to talk to a person",
         "other": "ads, spam, newsletters, not a customer"}


def decide(state, questions):
    """Ask a local decision model (Ollama /v1/systemone): typed answers with probabilities, no free text."""
    req = urllib.request.Request(OLLAMA + "/v1/systemone", json.dumps({"model": DECIDER, "state": state, "questions": questions}).encode(),
                                 {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read())["answers"]


def sort_email(text):
    a = decide(text, {"kind": {"type": "choice", "instructions": "What kind of email is this for a parts supplier's order desk?", "criteria": KINDS},
                      "person": {"type": "noul", "instructions": "Does the sender ask to talk to a person?"}})
    k = a["kind"]["choice"]
    return {"kind": k, "confidence": round(a["kind"]["probabilities"][k], 3), "wants_person": round(a["person"]["noul"], 3)}


def grounded(draft, sources):
    """Second check on the writer: does the reply only use facts from the sources?"""
    a = decide(f"SOURCES:\n{sources}\n\nREPLY:\n{draft}",
               {"ok": {"type": "noul", "instructions": "Does every price, time, rule and number in REPLY appear in SOURCES?"}})
    return round(a["ok"]["noul"], 3)


WRITE_PROMPT = """You draft replies for the order desk of Älvkant Industridelar AB.
Use ONLY the facts in SOURCES. Never guess prices, times or rules.
Write in the language of the email ({lang}). Short and friendly, sign as "Älvkant order desk".
Reply with JSON only: {{"found": true|false, "draft": "the reply", "used": ["source ids you used"]}}
found = false if SOURCES do not answer the question; then the draft only says a colleague will reply soon."""


def write(email_text, sources, lang):
    """Ask the writer for a draft. An answer without a usable draft counts as "not found", so a person takes the email."""
    try:
        d = chat_json(WRITER, WRITE_PROMPT.format(lang=lang), f"EMAIL:\n{email_text}\n\nSOURCES:\n{sources}")
    except ValueError:
        return {"found": False, "error": "writer gave no JSON"}
    if d.get("found") is not True:  # only a real true counts, not the text "false"
        return d | {"found": False}
    if not (isinstance(d.get("draft"), str) and d["draft"].strip()):
        return {"found": False, "error": "writer gave no draft"}
    return d


SV = re.compile(r"[åäöÅÄÖ]|\b(hej|och|vi|ni|har|kan|är|på|för|med|vad|tack|kostar|hur|finns|vill|behöver)\b", re.I)


def language(text):
    """Swedish or English, by plain word hits: a 2B model guessed this wrong in tests."""
    return "sv" if len(SV.findall(text)) >= 2 else "en"


GREET = re.compile(r"^\s*(hej|hello|hi|dear|good (morning|afternoon)|thank you|thanks|tack)\b[^\n]*?[,!]\s*\n+", re.I)
SIGN = re.compile(r"\n+\s*(med vänliga( hälsningar)?|vänliga hälsningar|mvh|best regards|kind regards|regards|best)\b[\s\S]*$", re.I)


def frame(draft, frm, lang):
    """Same opening and sign-off on every reply; the writer only gives the body."""
    body = SIGN.sub("", GREET.sub("", draft.strip())).strip()
    body = re.sub(r"^(hej|hello|hi|dear)\s+[\w .-]+?,\s*", "", body, flags=re.I)  # one-line drafts: "Hello Ben, our gloves..."
    body = body[:1].upper() + body[1:]
    name = frm.split(",")[0].split()[0] if frm.strip() else ""
    hi, bye = ("Hej", "Med vänliga hälsningar") if lang == "sv" else ("Hello", "Best regards")
    return f"{hi} {name},\n\n{body}\n\n{bye},\nÄlvkant order desk".replace(f"{hi} ,", f"{hi},")


def route(sort, best_match):
    """Who handles this email. Pure function so it is easy to test."""
    if sort["confidence"] < SURE:  # first: an unsure "other" may be a customer, so a person looks
        return "person", f"sorter unsure ({sort['confidence']:.2f})"
    if sort["kind"] == "other":
        return "skip", "not a customer email"
    if sort.get("wants_person", 0) >= 0.5:
        return "person", "asks for a person"
    if sort["kind"] == "complaint":
        return "person", "complaint: a person replies"
    if sort["kind"] == "order":
        return "order", "goes to the order flow (email -> sheet)"
    if best_match < MIN_MATCH:
        return "person", f"no document matches well ({best_match:.2f})"
    return "draft", "draft ready for a person to send"


def answer(email, index, log_path=None):
    t0 = time.time(); steps = {}
    text = f"From: {email['frm']}\nSubject: {email['subj']}\n\n{email['body']}"
    sort = sort_email(text); steps["sort_s"] = round(time.time() - t0, 2)
    sort["lang"] = language(email["subj"] + " " + email["body"])
    t1 = time.time()
    q = embed(["Instruct: Given a customer email, find the policy text that answers it\nQuery: " + text])[0]
    hits = index.search(q); steps["find_s"] = round(time.time() - t1, 2)
    action, why = route(sort, hits[0]["score"] if hits else 0)
    draft = None
    if action == "draft":
        t2 = time.time()
        src = "\n\n".join(f"[{h['id']}]\n{h['text']}" for h in hits)
        draft = write(text, src, sort["lang"])
        steps["write_s"] = round(time.time() - t2, 2)
        if not draft.get("found", False):
            action, why = "person", "documents do not answer it"
        else:
            draft["draft"] = frame(draft.get("draft", ""), email.get("frm", ""), sort.get("lang", "en"))
            t3 = time.time(); draft["grounded"] = grounded(draft.get("draft", ""), src); steps["check_s"] = round(time.time() - t3, 2)
            if draft["grounded"] < 0.5:
                action, why = "person", f"draft check failed ({draft['grounded']:.2f})"
    res = {"email_id": email.get("id"), "sort": sort, "hits": hits, "action": action, "why": why, "draft": draft,
           "seconds": steps, "models": {"decider": DECIDER, "writer": WRITER, "embedder": EMBEDDER}}
    if log_path:  # one JSON line per email: the monitoring trail
        with open(log_path, "a") as f:
            f.write(json.dumps({k: res[k] for k in ("email_id", "action", "why", "seconds")} | {"kind": sort["kind"], "conf": sort["confidence"], "top": hits[0]["score"] if hits else 0}, ensure_ascii=False) + "\n")
    return res

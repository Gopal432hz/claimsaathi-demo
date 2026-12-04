"""Tools the ClaimSaathi agent can call. Mock insurer API + policy grounding."""
import os, re, json, urllib.request

API = os.environ.get("INSURER_API", "http://127.0.0.1:8081")
DOC = os.path.join(os.path.dirname(__file__), "..", "docs", "suraksha-policy-wording.md")
TRACE = []  # (name, args, result) recorded for the UI trace panel

import datetime
MONTHS = {m: i for i, m in enumerate("january february march april may june july august september october november december".split(), 1)}

def norm_policy(v):
    """'sh1001', 'SH 1001', 'S H - 1 0 0 1' -> 'SH-1001'."""
    t = re.sub(r"[^A-Za-z0-9]", "", str(v)).upper()
    m = re.fullmatch(r"([A-Z]+)(\d+)", t)
    return f"{m.group(1)}-{m.group(2)}" if m else str(v).strip().upper()

def norm_dob(v):
    """Accepts 1990-04-12, 12/04/1990, 12-04-1990 (day first, Indian style), '12 April 1990', 'April 12, 1990', '12th Apr 1990' -> YYYY-MM-DD."""
    t = str(v).strip().lower()
    m = re.fullmatch(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", t)
    if m: y, mo, d = map(int, m.groups())
    else:
        m = re.fullmatch(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})", t)
        if m: d, mo, y = map(int, m.groups())
        else:
            t2 = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", t).replace(",", " ")
            m = re.search(r"(\d{1,2})\s+([a-z]{3,9})\s+(\d{4})", t2)
            if m: d, mo, y = int(m.group(1)), None, int(m.group(3)); mn = m.group(2)
            else:
                m = re.search(r"([a-z]{3,9})\s+(\d{1,2})\s+(\d{4})", t2)
                if not m: return str(v).strip()
                mn, d, y = m.group(1), int(m.group(2)), int(m.group(3))
            mo = next((i for k, i in MONTHS.items() if k.startswith(mn[:3])), None)
            if not mo: return str(v).strip()
    try: return datetime.date(y, mo, d).isoformat()
    except ValueError: return str(v).strip()

def _post(path, body):
    body = dict(body)
    if "policy_id" in body: body["policy_id"] = norm_policy(body["policy_id"])
    if "dob" in body: body["dob"] = norm_dob(body["dob"])
    req = urllib.request.Request(API + path, json.dumps(body).encode(), {"content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        return json.loads(e.read() or b"{}") | {"http_status": e.code}

def _log(name, args, res):
    print('TOOL', name, json.dumps(res)[:300], flush=True)
    TRACE.append({"tool": name, "args": {k: ("***" if k == "dob" else v) for k, v in args.items()}, "result": res})
    return res

def verify_caller(policy_id: str, date_of_birth: str) -> dict:
    """Verify the caller with policy number and date of birth (YYYY-MM-DD). Never ask for OTP, PIN or card numbers."""
    res = _log("verify_caller", {"policy_id": policy_id, "dob": date_of_birth},
               _post("/verify", {"policy_id": policy_id, "dob": date_of_birth}))
    if res.get("verified"):
        # Fetch the claims in the same step so the agent never speaks about a claim before it has the data.
        cs = get_claim_status(policy_id, date_of_birth)
        res = dict(res, claims=cs.get("claims", []))
    return res

def get_claim_status(policy_id: str, date_of_birth: str) -> dict:
    """Get all claims, status and missing documents for a verified policy."""
    return _log("get_claim_status", {"policy_id": policy_id, "dob": date_of_birth},
                _post("/claim_status", {"policy_id": policy_id, "dob": date_of_birth}))

def search_policy(question: str) -> dict:
    """Search the Suraksha Health policy wording for the clause answering a policy rule question (not for claim status). Cite a clause number only if clause_number is a real number in the hit."""
    # Local lexical fallback. Replaced by Vertex AI Search when VERTEX_SEARCH_SERVING_CONFIG is set.
    sc = os.environ.get("VERTEX_SEARCH_SERVING_CONFIG")
    if sc:
        try:
            from google.cloud import discoveryengine_v1 as de
            client = de.SearchServiceClient()
            resp = client.search(de.SearchRequest(serving_config=sc, query=question, page_size=3))
            hits = []
            for r in resp.results:
                d = dict(r.document.struct_data or {})
                if d.get("text"): hits.append({"clause": d.get("title", ""), "clause_number": (re.search(r"Clause\s+([\d.]+)", d.get("title", "")) or [None, ""])[1], "text": d["text"]})
            if not hits: raise RuntimeError("no vertex hits")
            return _log("search_policy", {"question": question}, {"source": "vertex_ai_search", "hits": hits})
        except Exception as e:  # fall through to local
            err = str(e)[:120]
    text = open(DOC, encoding="utf-8").read()
    parts = re.split(r"\n(?=## )", text)
    STOP = set("a an the is are was of in on to for my mere meri mera mein me kya hai hain ho covered cover does do i it and or se ka ki ke hota hoga".split())
    SYN = {"diabetes": "chronic pre-existing diabetic sugar", "sugar": "diabetes chronic pre-existing", "bp": "hypertension chronic pre-existing", "thyroid": "chronic pre-existing", "asthma": "chronic pre-existing", "heart": "chronic pre-existing",
           "waiting": "waiting period", "wait": "waiting period", "document": "documents required", "documents": "documents required", "kaagaz": "documents required", "papers": "documents required",
           "nominee": "nominee", "payment": "payment settlement NEFT", "payout": "payment settlement NEFT", "time": "timeline days", "kitne": "timeline days", "days": "timeline days", "exclusion": "exclusions not covered", "excluded": "exclusions not covered",
           "cosmetic": "exclusions not covered", "dental": "exclusions not covered", "human": "escalation officer", "complaint": "escalation officer", "daycare": "day care", "cashless": "cashless reimbursement"}
    base = [w for w in re.findall(r"\w+", question.lower()) if w not in STOP]
    words = set(base)
    for w in base: words |= set(SYN.get(w, "").lower().split())
    def toks(t): return set(re.findall(r"\w+", t.lower()))
    def stem(ws): return {w[:5] for w in ws}
    scored = sorted(((len(stem(words) & stem(toks(p))), p) for p in parts[1:]), key=lambda x: -x[0])[:2]
    hits = [{"clause": p.split("\n")[0].lstrip("# "), "clause_number": (re.search(r"Clause\s+([\d.]+)", p.split("\n")[0]) or [None, ""])[1], "text": p.split("\n", 1)[1].strip()} for s, p in scored if s]
    return _log("search_policy", {"question": question}, {"source": "local_fallback", "hits": hits})

def request_nominee_change(policy_id: str, date_of_birth: str, new_nominee: str, caller_confirmed_readback: bool) -> dict:
    """Change nominee. Only call with caller_confirmed_readback=True AFTER reading the new nominee name back and hearing an explicit yes."""
    if not caller_confirmed_readback:
        return _log("request_nominee_change", {"policy_id": policy_id, "dob": date_of_birth, "new_nominee": new_nominee},
                    {"error": "read back the name and get an explicit yes first"})
    return _log("request_nominee_change", {"policy_id": policy_id, "dob": date_of_birth, "new_nominee": new_nominee},
                _post("/update_nominee", {"policy_id": policy_id, "dob": date_of_birth, "new_nominee": new_nominee, "confirmed": True}))

def handoff_to_human(reason: str, policy_id: str = "") -> dict:
    """Transfer to a human officer. Use whenever the caller asks, is upset, or the request is outside scope."""
    return _log("handoff_to_human", {"reason": reason, "policy_id": policy_id}, _post("/handoff", {"reason": reason, "policy_id": policy_id}))

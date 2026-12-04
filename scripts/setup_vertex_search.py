"""One-time setup: Vertex AI Search data store with one document per policy clause. Run in Cloud Shell (uses gcloud credentials)."""
import json, re, subprocess, urllib.request, urllib.error, sys, time
P = subprocess.check_output(["gcloud", "config", "get-value", "project"], text=True).strip()
DS = "claimsaathi-policy"
BASE = f"https://discoveryengine.googleapis.com/v1/projects/{P}/locations/global/collections/default_collection"
def tok(): return subprocess.check_output(["gcloud", "auth", "print-access-token"], text=True).strip()
def call(method, url, body=None):
    req = urllib.request.Request(url, json.dumps(body).encode() if body is not None else None, method=method,
        headers={"Authorization": "Bearer " + tok(), "Content-Type": "application/json", "X-Goog-User-Project": P})
    try:
        with urllib.request.urlopen(req, timeout=60) as r: return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        print("HTTP", e.code, e.read()[:400].decode()); return {"error": e.code}
print(call("POST", f"{BASE}/dataStores?dataStoreId={DS}", {"displayName": "Suraksha policy wording", "industryVertical": "GENERIC", "solutionTypes": ["SOLUTION_TYPE_SEARCH"], "contentConfig": "NO_CONTENT"}))
time.sleep(10)
text = open("docs/suraksha-policy-wording.md", encoding="utf-8").read()
docs = []
for part in re.split(r"\n(?=## )", text)[1:]:
    title, body = part.split("\n", 1)
    title = title.lstrip("# ").strip()
    cid = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    docs.append({"id": cid, "jsonData": json.dumps({"title": title, "text": body.strip()})})
print(call("POST", f"{BASE}/dataStores/{DS}/branches/0/documents:import", {"inlineSource": {"documents": docs}, "reconciliationMode": "INCREMENTAL"}))
print("docs", len(docs))
time.sleep(20)
r = call("POST", f"{BASE}/dataStores/{DS}/servingConfigs/default_search:search", {"query": "diabetes covered?", "pageSize": 2})
print([x["document"]["structData"]["title"] for x in r.get("results", [])] or r)

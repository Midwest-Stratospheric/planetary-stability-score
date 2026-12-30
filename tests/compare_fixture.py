"""Compare the Python port with the live PHP service output on identical upstream inputs."""
import json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from planetary_stability.scoring import compute_score

fx, ref_path = sys.argv[1], sys.argv[2]
ref = json.load(open(ref_path))
resp = {}
for key in ["swpc_kp", "swpc_scales", "goes_xray", "nasa_eonet"]:
    resp[key] = {"ok": True, "body": open(os.path.join(fx, key + ".json")).read()}
resp["usgs_25"] = {"ok": True, "body": open(os.path.join(fx, "usgs_25.geojson")).read()}
for s in ref["stations"]:
    resp["met_" + s["id"]] = {"ok": True, "body": open(os.path.join(fx, "met", s["id"] + ".json")).read()}
out = compute_score(resp, int(ref["updated_unix"]))
diffs = []
def cmp(a, b, path=""):
    if isinstance(a, dict) and isinstance(b, dict):
        for k in set(a) | set(b):
            cmp(a.get(k), b.get(k), path + "." + k)
    elif isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            diffs.append((path, len(a), len(b)))
        for i, (x, y) in enumerate(zip(a, b)):
            cmp(x, y, f"{path}[{i}]")
    else:
        if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
            if abs(float(a) - float(b)) > 1e-12:
                diffs.append((path, a, b))
        elif a != b:
            diffs.append((path, a, b))
for k in ref:
    if k in ("history", "cache_hit", "cache_ttl_sec"):
        continue
    cmp(out.get(k), ref.get(k), k)
print("score py", out["score"], "php", ref["score"], "| diffs:", len(diffs))
for d in diffs[:30]:
    print("  ", d)


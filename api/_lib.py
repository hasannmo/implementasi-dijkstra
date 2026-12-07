import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import _core as core  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIRS = [os.path.join(HERE, "_data"), os.path.join(HERE, "..", "public", "data")]
WALK_MPS = 1.4

_cache = {}


def _find(name):
    for d in DATA_DIRS:
        p = os.path.join(d, name)
        if os.path.exists(p):
            return p
    raise FileNotFoundError(
        f"{name} tidak ditemukan. Jalankan: python scripts/fetch_osm.py (hasilnya masuk ke api/_data/)")


def state():
    """Muat data sekali per proses (di Vercel: per cold start)."""
    if not _cache:
        with open(_find("osm-its.json"), encoding="utf-8") as f:
            osm = json.load(f)
        with open(_find("landmarks.json"), encoding="utf-8") as f:
            base = json.load(f)
        _cache["g"] = core.Graph(osm)
        _cache["base"] = core.match_landmarks(base, osm)
    return _cache["g"], _cache["base"]


def _landmarks(overrides, safe_over):
    g, base = state()
    out = []
    for lm in base:
        lm = dict(lm)
        k = str(lm["id"])
        if k in overrides:
            lm["lat"], lm["lon"] = overrides[k]
            lm["source"] = "manual"
        if k in safe_over:
            lm["safe"] = bool(safe_over[k])
        node, conn = g.nearest(lm["lat"], lm["lon"])
        lm["node"], lm["conn"] = node, conn
        out.append(lm)
    return out


def data_payload():
    g, _ = state()
    lms = _landmarks({}, {})
    return {
        "meta": {"nodes": g.main_size, "edges": g.edge_count},
        "landmarks": [{k: v for k, v in lm.items() if k not in ("node", "match")} for lm in lms],
    }


def route_payload(body):
    g, _ = state()
    lms = _landmarks(body.get("positions") or {}, body.get("safe") or {})
    st = body["start"]
    s_node, s_conn = g.nearest(float(st["lat"]), float(st["lon"]))
    if s_node is None:
        return {"found": False}
    start_lm = st.get("lmId")

    targets = {}
    for lm in lms:
        if lm["safe"] and lm["node"] is not None:
            targets.setdefault(lm["node"], []).append(lm)
    res = core.dijkstra(g, s_node, lambda u: min(l["conn"] for l in targets[u]) if u in targets else -1)

    # simpul yang dikirim ke browser: semua yang di-pop atau masuk antrean
    local, nodes = {}, []

    def loc(i):
        j = local.get(i)
        if j is None:
            j = local[i] = len(nodes)
            nodes.append([round(g.lat[i], 6), round(g.lon[i], 6), g.osm_id[i]])
        return j

    events = []
    for e in res["events"]:
        u = e["u"]
        way = g.ways[g.adj[u][0][2]]["label"] if g.adj[u] else "jalan"
        push = []
        for v, nd in e["pushes"]:
            push += [loc(v), round(nd, 1)]
        events.append([loc(u), round(e["d"], 1), loc(e["par"]) if e["par"] >= 0 else -1,
                       e["stale"], 1 if e["target"] else 0, len(g.adj[u]), way, push])
    if not events:
        events.append([loc(s_node), 0, -1, 0, 0, 0, "jalan", []])

    out = {
        "found": res["target"] >= 0, "nodes": nodes, "events": events,
        "start": {"lat": st["lat"], "lon": st["lon"], "conn": round(s_conn, 1),
                  "local": loc(s_node), "osmId": g.osm_id[s_node]},
        "lmLocal": {str(lm["id"]): local.get(lm["node"]) for lm in lms},
        "walkMps": WALK_MPS,
    }
    if not out["found"]:
        return out

    dest = sorted(targets[res["target"]], key=lambda l: l["conn"])[0]
    same = start_lm == dest["id"]
    path = res["path"]
    steps = [] if same else core.instructions(g, path)
    instr = []
    if not same:
        if s_conn > 8:
            instr.append({"text": "Menuju jalan terdekat", "dist": round(s_conn, 1), "icon": "start",
                          "lat": g.lat[path[0]], "lon": g.lon[path[0]], "steps": False})
            if steps:
                steps[0]["text"] = steps[0]["text"].replace("Mulai berjalan", "Lanjut berjalan", 1)
        instr += [{**s, "dist": round(s["dist"], 1)} for s in steps]
        instr.append({"text": f"Tiba di {dest['name']}", "dist": round(dest["conn"], 1) if dest["conn"] > 8 else 0,
                      "icon": "arrive", "lat": dest["lat"], "lon": dest["lon"], "steps": False})
    out.update({
        "same": same,
        "total": 0 if same else round(s_conn + res["total"], 1),
        "dest": {"id": dest["id"], "name": dest["name"], "lat": dest["lat"], "lon": dest["lon"],
                 "conn": round(dest["conn"], 1)},
        "route": [[round(g.lat[i], 6), round(g.lon[i], 6)] for i in path],
        "pathNodes": len(path),
        "instr": instr,
        "maxD": max(1.0, res["dist"][res["target"]]),
    })
    return out


def to_bytes(body):
    return json.dumps(body, separators=(",", ":")).encode("utf-8")

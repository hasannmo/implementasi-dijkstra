import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import _core as core  # noqa: E402
import _overlay as ov_store  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIRS = [os.path.join(HERE, "_data"), os.path.join(HERE, "..", "public", "data")]
WALK_MPS = 1.4

_base_cache = {}
_ov_cache = {}


def _find(name):
    for d in DATA_DIRS:
        p = os.path.join(d, name)
        if os.path.exists(p):
            return p
    raise FileNotFoundError(
        f"{name} tidak ditemukan. Jalankan: python scripts/fetch_osm.py (hasilnya masuk ke api/_data/)"
    )


def _base_state():
    """Muat data OSM dasar sekali per proses (di Vercel: per cold start)."""
    if not _base_cache:
        with open(_find("osm-its.json"), encoding="utf-8") as f:
            osm = json.load(f)
        with open(_find("landmarks.json"), encoding="utf-8") as f:
            base = json.load(f)
        _base_cache["g"] = core.Graph(osm)
        _base_cache["base"] = core.match_landmarks(base, osm)
    return _base_cache["g"], _base_cache["base"]


def invalidate_overlay_cache():
    _ov_cache.clear()


def state():
    """Gabungkan graf OSM dasar dengan overlay admin terbaru (sinkron via versi)."""
    base_g, base_lms = _base_state()
    ver = ov_store.get_version()
    if _ov_cache.get("ver") != ver:
        ov = ov_store.load_overlay()
        if ov["customWays"]:
            g = base_g.clone()
            way_meta = g.apply_custom_ways(ov["customWays"])
        else:
            g = base_g
            way_meta = {}
        _ov_cache["ver"] = ver
        _ov_cache["g"] = g
        _ov_cache["ov"] = ov
        _ov_cache["way_meta"] = way_meta
    return _ov_cache["g"], base_lms, _ov_cache["ov"], _ov_cache["way_meta"]


def _merge_landmarks(base_lms, overlay, g, positions=None, safe_over=None):
    positions = positions or {}
    safe_over = safe_over or {}
    overrides = overlay.get("landmarkOverrides") or {}
    out = []

    for lm in base_lms:
        lm = dict(lm)
        lm["custom"] = False
        k = str(lm["id"])
        if k in overrides:
            ov = overrides[k]
            if "lat" in ov and "lon" in ov:
                lm["lat"], lm["lon"] = ov["lat"], ov["lon"]
                lm["source"] = "admin"
            if "safe" in ov:
                lm["safe"] = bool(ov["safe"])
            if "name" in ov:
                lm["name"] = ov["name"]
        if k in positions:
            lm["lat"], lm["lon"] = positions[k]
            lm["source"] = "manual"
        if k in safe_over:
            lm["safe"] = bool(safe_over[k])
        node, conn = g.nearest(lm["lat"], lm["lon"])
        lm["node"], lm["conn"] = node, conn
        out.append(lm)

    for clm in overlay.get("customLandmarks") or []:
        lm = dict(clm)
        lm["custom"] = True
        lm["source"] = "admin"
        k = str(lm["id"])
        if k in positions:
            lm["lat"], lm["lon"] = positions[k]
        if k in safe_over:
            lm["safe"] = bool(safe_over[k])
        node, conn = g.nearest(lm["lat"], lm["lon"])
        lm["node"], lm["conn"] = node, conn
        out.append(lm)

    return out


def data_payload():
    g, base_lms, ov, way_meta = state()
    lms = _merge_landmarks(base_lms, ov, g)
    ways_out = []
    for cw in ov["customWays"]:
        meta = way_meta.get(cw["id"], {"lengthM": round(core.polyline_length(cw["points"]), 1), "connected": False})
        ways_out.append({**cw, **meta})
    return {
        "meta": {
            "nodes": g.main_size,
            "edges": g.edge_count,
            "customWays": len(ways_out),
            "customLandmarks": len(ov["customLandmarks"]),
            "overlayVersion": ov["version"],
            "storage": ov_store.storage_mode(),
        },
        "landmarks": [{k: v for k, v in lm.items() if k not in ("node", "match")} for lm in lms],
        "customWays": ways_out,
        "overlay": ov,
    }


def route_payload(body):
    base_g, base_lms = _base_state()
    has_draft = any(
        body.get(k) is not None
        for k in ("draftCustomWays", "draftCustomLandmarks", "draftLandmarkOverrides")
    )
    if has_draft:
        _, _, pub_ov, _ = state()
        draft_ov = ov_store.validate_overlay({
            "version": pub_ov["version"],
            "updatedAt": pub_ov["updatedAt"],
            "customWays": body.get("draftCustomWays") if body.get("draftCustomWays") is not None else pub_ov["customWays"],
            "customLandmarks": body.get("draftCustomLandmarks") if body.get("draftCustomLandmarks") is not None else pub_ov["customLandmarks"],
            "landmarkOverrides": body.get("draftLandmarkOverrides") if body.get("draftLandmarkOverrides") is not None else pub_ov["landmarkOverrides"],
        })
        if draft_ov["customWays"]:
            g = base_g.clone()
            way_meta = g.apply_custom_ways(draft_ov["customWays"])
        else:
            g = base_g
            way_meta = {}
        ov = draft_ov
    else:
        g, _, ov, way_meta = state()

    lms = _merge_landmarks(base_lms, ov, g, body.get("positions"), body.get("safe"))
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
    if has_draft:
        out["draftWayMeta"] = way_meta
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

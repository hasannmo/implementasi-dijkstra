"""Inti algoritma (Python murni, tanpa dependensi):
graf jalan kaki dari OpenStreetMap, Dijkstra multi-target, petunjuk belok-demi-belok."""
import heapq
import math
import re

R = 6371008.8
WALK_HIGHWAYS = {
    "footway", "path", "pedestrian", "steps", "living_street", "residential", "service",
    "unclassified", "tertiary", "tertiary_link", "secondary", "secondary_link", "primary",
    "primary_link", "track", "cycleway", "road",
}
HW_LABEL = {
    "footway": "jalur pejalan kaki", "path": "jalan setapak", "pedestrian": "area pejalan kaki",
    "steps": "tangga", "service": "jalan servis", "track": "jalan tanah", "cycleway": "jalur sepeda",
    "residential": "jalan lingkungan", "living_street": "jalan lingkungan", "unclassified": "jalan",
}


# ---------- Geometri ----------
def haversine(la1, lo1, la2, lo2):
    p1, p2 = math.radians(la1), math.radians(la2)
    dp, dl = p2 - p1, math.radians(lo2 - lo1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R * math.asin(min(1.0, math.sqrt(a)))


def bearing(la1, lo1, la2, lo2):
    p1, p2, dl = math.radians(la1), math.radians(la2), math.radians(lo2 - lo1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360) % 360


def polyline_length(points):
    total = 0.0
    for k in range(len(points) - 1):
        total += haversine(points[k][0], points[k][1], points[k + 1][0], points[k + 1][1])
    return total


def project_to_segment(la, lo, la1, lo1, la2, lo2):
    """Project (la, lo) onto segment (la1, lo1)-(la2, lo2); returns (proj_lat, proj_lon, dist_m, t)."""
    m_lat = 111320.0
    m_lon = 111320.0 * math.cos(math.radians(la))
    x1, y1 = (lo1 - lo) * m_lon, (la1 - la) * m_lat
    x2, y2 = (lo2 - lo) * m_lon, (la2 - la) * m_lat
    dx, dy = x2 - x1, y2 - y1
    denom = dx * dx + dy * dy
    if denom <= 1e-12:
        t = 0.0
        pla, plo = la1, lo1
    else:
        t = max(0.0, min(1.0, -(x1 * dx + y1 * dy) / denom))
        pla = la1 + t * (la2 - la1)
        plo = lo1 + t * (lo2 - lo1)
    return pla, plo, haversine(la, lo, pla, plo), t


# ---------- Graf ----------
def is_walkable(tags):
    if not tags or tags.get("highway") not in WALK_HIGHWAYS:
        return False
    if tags.get("area") == "yes" or tags.get("foot") == "no":
        return False
    ok = tags.get("foot") in ("yes", "permissive", "designated")
    if tags.get("access") in ("no", "private") and not ok:
        return False
    return True


class Graph:
    def __init__(self, osm):
        els = osm.get("elements", [])
        xy = {e["id"]: (e["lat"], e["lon"]) for e in els if e["type"] == "node" and "lat" in e}
        self.idx_of, self.osm_id, self.lat, self.lon, self.adj, self.ways = {}, [], [], [], [], []

        def idx(nid):
            i = self.idx_of.get(nid)
            if i is None:
                p = xy.get(nid)
                if p is None:
                    return -1
                i = len(self.lat)
                self.idx_of[nid] = i
                self.osm_id.append(nid)
                self.lat.append(p[0])
                self.lon.append(p[1])
                self.adj.append([])
            return i

        for e in els:
            if e["type"] != "way" or "nodes" not in e or not is_walkable(e.get("tags")):
                continue
            t = e["tags"]
            wi = len(self.ways)
            self.ways.append({"id": e["id"], "name": t.get("name"), "hw": t["highway"],
                              "label": t.get("name") or HW_LABEL.get(t["highway"], "jalan")})
            ns = e["nodes"]
            for k in range(len(ns) - 1):
                a, b = idx(ns[k]), idx(ns[k + 1])
                if a < 0 or b < 0 or a == b:
                    continue
                w = haversine(self.lat[a], self.lon[a], self.lat[b], self.lon[b])
                self.adj[a].append((b, w, wi))
                self.adj[b].append((a, w, wi))   # pejalan kaki boleh dua arah

        self._recompute_components()

    def _recompute_components(self):
        n = len(self.lat)
        self.comp = [-1] * n
        best, best_size, c = -1, 0, 0
        for s in range(n):
            if self.comp[s] >= 0:
                continue
            self.comp[s] = c
            q, size = [s], 0
            while q:
                u = q.pop()
                size += 1
                for v, _, _ in self.adj[u]:
                    if self.comp[v] < 0:
                        self.comp[v] = c
                        q.append(v)
            if size > best_size:
                best, best_size = c, size
            c += 1
        self.main, self.main_size, self.node_count = best, best_size, n
        self.edge_count = sum(len(a) for a in self.adj) // 2

    def clone(self):
        g = Graph.__new__(Graph)
        g.idx_of = dict(self.idx_of)
        g.osm_id = list(self.osm_id)
        g.lat = list(self.lat)
        g.lon = list(self.lon)
        g.adj = [list(a) for a in self.adj]
        g.ways = list(self.ways)
        g.comp = list(self.comp)
        g.main = self.main
        g.main_size = self.main_size
        g.node_count = self.node_count
        g.edge_count = self.edge_count
        return g

    def _add_node(self, la, lo):
        i = len(self.lat)
        self.osm_id.append(-(100000 + i))
        self.lat.append(la)
        self.lon.append(lo)
        self.adj.append([])
        return i

    def _find_nearest_segment(self, la, lo, exclude_nodes, radius_m):
        pad_lat = (radius_m / 111320.0) * 1.5
        pad_lon = pad_lat / max(0.2, math.cos(math.radians(la)))
        best = None
        for u in range(len(self.lat)):
            if u in exclude_nodes:
                continue
            ula, ulo = self.lat[u], self.lon[u]
            for v, _, wi in self.adj[u]:
                if v <= u or v in exclude_nodes:
                    continue
                vla, vlo = self.lat[v], self.lon[v]
                if max(ula, vla) + pad_lat < la or min(ula, vla) - pad_lat > la:
                    continue
                if max(ulo, vlo) + pad_lon < lo or min(ulo, vlo) - pad_lon > lo:
                    continue
                pla, plo, dm, t = project_to_segment(la, lo, ula, ulo, vla, vlo)
                if dm <= radius_m and (best is None or dm < best[0]):
                    best = (dm, u, v, wi, pla, plo, t)
        return best

    def _remove_one_edge(self, u, v, wi):
        adj_u = self.adj[u]
        for idx_e, (to, _, ewi) in enumerate(adj_u):
            if to == v and ewi == wi:
                adj_u.pop(idx_e)
                break

    def _connect_vertex_to_graph(self, v_idx, exclude_nodes, radius_m, link_wi):
        la, lo = self.lat[v_idx], self.lon[v_idx]
        hit = self._find_nearest_segment(la, lo, exclude_nodes, radius_m)
        if not hit:
            return False
        dm, u, v, orig_wi, pla, plo, t = hit
        if t <= 0.08 or haversine(pla, plo, self.lat[u], self.lon[u]) <= 3.0:
            w = max(0.1, haversine(la, lo, self.lat[u], self.lon[u]))
            self.adj[v_idx].append((u, w, link_wi))
            self.adj[u].append((v_idx, w, link_wi))
            return True
        if t >= 0.92 or haversine(pla, plo, self.lat[v], self.lon[v]) <= 3.0:
            w = max(0.1, haversine(la, lo, self.lat[v], self.lon[v]))
            self.adj[v_idx].append((v, w, link_wi))
            self.adj[v].append((v_idx, w, link_wi))
            return True

        # Split edge (u, v) at projected junction point
        j = self._add_node(pla, plo)
        self._remove_one_edge(u, v, orig_wi)
        self._remove_one_edge(v, u, orig_wi)
        wu = max(0.1, haversine(self.lat[u], self.lon[u], pla, plo))
        wv = max(0.1, haversine(pla, plo, self.lat[v], self.lon[v]))
        self.adj[u].append((j, wu, orig_wi))
        self.adj[j].append((u, wu, orig_wi))
        self.adj[j].append((v, wv, orig_wi))
        self.adj[v].append((j, wv, orig_wi))
        wj = max(0.1, dm)
        self.adj[v_idx].append((j, wj, link_wi))
        self.adj[j].append((v_idx, wj, link_wi))
        return True

    def apply_custom_ways(self, custom_ways, endpoint_snap_m=22.0, mid_snap_m=12.0):
        """Merge custom drawn polylines with Haversine weights and auto-snap/edge-splitting."""
        way_nodes_map = {}
        way_meta = {}
        for cw in custom_ways or []:
            wid = cw["id"]
            raw_pts = cw.get("points") or []
            pts = []
            for p in raw_pts:
                la, lo = float(p[0]), float(p[1])
                if not pts or haversine(pts[-1][0], pts[-1][1], la, lo) >= 0.5:
                    pts.append((la, lo))
            if len(pts) < 2:
                way_meta[wid] = {"lengthM": 0.0, "connected": False}
                continue

            name = (cw.get("name") or "").strip()
            hw = cw.get("hw") or "footway"
            wi = len(self.ways)
            self.ways.append({
                "id": wid,
                "name": name or None,
                "hw": hw,
                "label": name or HW_LABEL.get(hw, "jalur pejalan kaki"),
                "custom": True,
            })

            nodes = [self._add_node(la, lo) for la, lo in pts]
            for k in range(len(nodes) - 1):
                a, b = nodes[k], nodes[k + 1]
                w = max(0.1, haversine(self.lat[a], self.lon[a], self.lat[b], self.lon[b]))
                self.adj[a].append((b, w, wi))
                self.adj[b].append((a, w, wi))

            own_nodes = set(nodes)
            last_k = len(nodes) - 1
            for k, ni in enumerate(nodes):
                rad = endpoint_snap_m if (k == 0 or k == last_k) else mid_snap_m
                self._connect_vertex_to_graph(ni, own_nodes, rad, wi)

            way_nodes_map[wid] = nodes
            way_meta[wid] = {"lengthM": round(polyline_length(pts), 1), "connected": False}

        self._recompute_components()
        for wid, nodes in way_nodes_map.items():
            way_meta[wid]["connected"] = any(self.comp[ni] == self.main for ni in nodes)
        return way_meta

    def nearest(self, la, lo):
        k = math.cos(math.radians(la))
        bi, bd = -1, float("inf")
        for i in range(len(self.lat)):
            if self.comp[i] != self.main:
                continue
            d = (self.lat[i] - la) ** 2 + ((self.lon[i] - lo) * k) ** 2
            if d < bd:
                bd, bi = d, i
        if bi < 0:
            return None, 0.0
        return bi, haversine(la, lo, self.lat[bi], self.lon[bi])

    def edge_way(self, a, b):
        bw, bl = None, float("inf")
        for v, w, wi in self.adj[a]:
            if v == b and w < bl:
                bw, bl = wi, w
        return bw


# ---------- Landmark dari nama OSM ----------
def match_landmarks(landmarks, osm):
    named = []
    for e in osm.get("elements", []):
        t = e.get("tags")
        if not t or "name" not in t or "highway" in t:
            continue
        if "lat" in e:
            p = (e["lat"], e["lon"])
        elif "center" in e:
            p = (e["center"]["lat"], e["center"]["lon"])
        else:
            continue
        named.append((t, p))
    out = []
    for lm in landmarks:
        lm = dict(lm)
        hit, score = None, -1e9
        if lm.get("match"):
            rx = re.compile(lm["match"], re.I)
            for t, p in named:
                if not rx.search(t["name"]):
                    continue
                s = 0.0
                if re.search(r"\bITS\b", t["name"], re.I):
                    s += 2
                if any(k in t for k in ("building", "leisure", "amenity", "tourism")):
                    s += 1
                s -= len(t["name"]) / 200
                if s > score:
                    score, hit = s, (p, t["name"])
        if hit:
            lm.update(lat=hit[0][0], lon=hit[0][1], source="osm", osmName=hit[1])
        else:
            lm["source"] = "perkiraan"
        out.append(lm)
    return out


# ---------- Dijkstra multi-target ----------
def dijkstra(g, start, target_cost):
    """target_cost(u) -> biaya tambahan (m) bila u simpul tujuan, atau -1.
    Berhenti saat jarak yang di-pop >= total terbaik, jadi hasilnya benar-benar terdekat.
    Setiap pop direkam sebagai event untuk simulasi langkah demi langkah."""
    n = len(g.lat)
    dist = [math.inf] * n
    prev = [-1] * n
    done = [False] * n
    dist[start] = 0.0
    pq = [(0.0, start)]
    events, stale = [], 0
    best, best_node = math.inf, -1

    while pq:
        d, u = heapq.heappop(pq)
        if done[u] or d > dist[u]:
            stale += 1
            continue
        if d >= best:
            break
        done[u] = True
        ev = {"u": u, "d": d, "par": prev[u], "stale": stale, "target": False, "pushes": []}
        stale = 0
        events.append(ev)
        tc = target_cost(u)
        if tc >= 0 and d + tc < best:
            best, best_node, ev["target"] = d + tc, u, True
        for v, w, _ in g.adj[u]:
            if done[v]:
                continue
            nd = d + w
            if nd < dist[v]:
                dist[v] = nd
                prev[v] = u
                heapq.heappush(pq, (nd, v))
                ev["pushes"].append((v, nd))
    path = []
    x = best_node
    while x != -1:
        path.append(x)
        x = prev[x]
    path.reverse()
    return {"events": events, "dist": dist, "prev": prev, "target": best_node,
            "total": best, "path": path}


# ---------- Petunjuk arah ----------
def _ahead(g, path, i, step, min_len):
    acc, j = 0.0, i
    while 0 <= j + step < len(path) and acc < min_len:
        a, b = path[j], path[j + step]
        acc += haversine(g.lat[a], g.lon[a], g.lat[b], g.lon[b])
        j += step
    a, b = path[i], path[j]
    if a == b:
        return None
    return bearing(g.lat[a], g.lon[a], g.lat[b], g.lon[b])


def _turn_delta(g, path, k):
    b1, b2 = _ahead(g, path, k, -1, 10), _ahead(g, path, k, 1, 10)
    if b1 is None or b2 is None:
        return None
    return ((b2 - (b1 + 180) % 360 + 540) % 360) - 180


def _turn_word(d):
    a, side = abs(d), ("kanan" if d > 0 else "kiri")
    if a < 25:
        return "lurus", "straight"
    if a < 60:
        return f"serong ke {side}", "slight-right" if d > 0 else "slight-left"
    if a < 135:
        return f"belok {side}", "right" if d > 0 else "left"
    return f"belok tajam ke {side}", "sharp-right" if d > 0 else "sharp-left"


def instructions(g, path):
    if len(path) < 2:
        return []
    segs, cur = [], None
    for k in range(len(path) - 1):
        a, b = path[k], path[k + 1]
        wi = g.edge_way(a, b)
        way = g.ways[wi] if wi is not None else None
        label = way["label"] if way else "jalan"
        ln = haversine(g.lat[a], g.lon[a], g.lat[b], g.lon[b])
        split = cur is None or cur["label"] != label
        if not split and k > 0:
            d = _turn_delta(g, path, k)
            if d is not None and abs(d) >= 40:
                split = True
        if split:
            cur = {"label": label, "named": bool(way and way["name"]), "from": k, "dist": 0.0, "steps": False}
            segs.append(cur)
        cur["dist"] += ln
        if way and way["hw"] == "steps":
            cur["steps"] = True
    out = []
    for i, s in enumerate(segs):
        icon, word = "start", None
        if i > 0:
            d = _turn_delta(g, path, s["from"])
            if d is not None:
                word, icon = _turn_word(d)
        where = s["label"] if s["named"] or s["label"].split(" ")[0] in ("jalan", "jalur", "area", "tangga") else "jalan"
        if i == 0:
            text = f"Mulai berjalan melalui {where}"
        elif icon == "straight":
            text = f"Lanjut lurus di {where}"
        else:
            text = f"{word[0].upper()}{word[1:]} ke {where}" if word else f"Lanjut ke {where}"
        node = path[s["from"]]
        out.append({"text": text, "dist": s["dist"], "icon": icon, "steps": s["steps"],
                    "lat": g.lat[node], "lon": g.lon[node]})
    return out

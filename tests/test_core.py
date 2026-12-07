"""python tests/test_core.py <osm.json>  — bandingkan Dijkstra buatan sendiri dengan networkx."""
import json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "api"))
import _core as core
import networkx as nx

osm = json.load(open(sys.argv[1]))
g = core.Graph(osm)
lms = core.match_landmarks(json.load(open(os.path.join(os.path.dirname(__file__), "..", "api", "_data", "landmarks.json"))), osm)
tg = {}
for l in lms:
    if l["safe"]:
        n, c = g.nearest(l["lat"], l["lon"]); tg.setdefault(n, []).append(c)
tg = {n: min(c) for n, c in tg.items()}
G = nx.Graph()
for u, a in enumerate(g.adj):
    for v, w, _ in a: G.add_edge(u, v, weight=w)
mains = [i for i in range(len(g.lat)) if g.comp[i] == g.main]
bad = 0
for s in mains[::max(1, len(mains)//12)]:
    r = core.dijkstra(g, s, lambda u: tg.get(u, -1))
    d = nx.single_source_dijkstra_path_length(G, s)
    ref = min(d[n] + c for n, c in tg.items() if n in d)
    ok = abs(ref - r["total"]) < 1e-6; bad += not ok
    print(s, round(r["total"], 2), round(ref, 2), "OK" if ok else "BEDA")
print(f"graf: {g.main_size}/{g.node_count} simpul, {g.edge_count} ruas;", "SEMUA SAMA" if not bad else "ADA BEDA")
sys.exit(bad)

"""Membuat data SINTETIS berformat Overpass (hanya untuk menguji kode, BUKAN data ITS asli)."""
import json, math, random, sys
random.seed(7)
LAT0, LON0 = -7.2822, 112.7950
def p(dx, dy):  # meter -> lat/lon
    return LAT0 + dy / 111320, LON0 + dx / (111320 * math.cos(math.radians(7.28)))
els, nid, wid = [], [1000], [5000]
def node(dx, dy):
    nid[0] += 1; la, lo = p(dx, dy)
    els.append({"type": "node", "id": nid[0], "lat": la, "lon": lo}); return nid[0]
grid = {}
N = 18; S = 90
for i in range(N):
    for j in range(N):
        grid[i, j] = node((i - N/2) * S + random.uniform(-8, 8), (j - N/2) * S + random.uniform(-8, 8))
names = ["Jalan Teknik Kimia", "Jalan Teknik Elektro", "Jalan Teknik Mesin", "Jalan Teknik Sipil"]
def way(nodes, hw, name=None, extra=None):
    wid[0] += 1; t = {"highway": hw}
    if name: t["name"] = name
    if extra: t.update(extra)
    els.append({"type": "way", "id": wid[0], "nodes": nodes, "tags": t})
for i in range(N):
    way([grid[i, j] for j in range(N)], "residential" if i % 3 else "footway", names[i % 4] if i % 3 == 0 else None)
for j in range(N):
    way([grid[i, j] for i in range(N)], "service" if j % 2 else "footway", "Jalan Main Spine" if j == 8 else None)
# jalan lengkung (banyak titik) + jalan terlarang + pulau terpisah
cur = [node(-300 + 25*k, -200 + 60*math.sin(k/2)) for k in range(25)]
way(cur, "path", "Jalan Setapak Lengkung")
way([grid[3,3], grid[4,3]], "footway", None, {"foot": "no"})
isl = [node(900 + 20*k, 900) for k in range(6)]; way(isl, "footway")
way([grid[0,0], grid[0,1]], "motorway")
def named(name, dx, dy, extra):
    la, lo = p(dx, dy); wid[0] += 1
    els.append({"type": "way", "id": wid[0], "center": {"lat": la, "lon": lo}, "tags": {"name": name, **extra}})
named("Stadion ITS", -420, 100, {"leisure": "stadium"})
named("Sirkuit ITS", 380, 380, {"leisure": "track"})
named("Perpustakaan ITS", 0, 40, {"building": "yes"})
named("Departemen Teknik Informatika", 200, -150, {"building": "yes"})
named("Jalan Teknik Kimia", 0, 0, {"highway": "residential"})  # jalan -> tidak boleh dipakai sebagai landmark
json.dump({"elements": els}, open(sys.argv[1], "w"))
print(len(els), "elemen")

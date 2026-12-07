#!/usr/bin/env python3
"""Unduh data jalan kaki + nama bangunan kampus ITS dari OpenStreetMap (Overpass API).

Hasil: api/_data/osm-its.json

Pemakaian:
    python scripts/fetch_osm.py                 # unduh otomatis (retry + beberapa mirror)
    python scripts/fetch_osm.py --print-url     # cetak URL untuk diunduh manual lewat browser
    python scripts/fetch_osm.py --file hasil.json   # impor berkas yang diunduh manual
"""
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "api", "_data", "osm-its.json")
LANDMARKS = os.path.join(HERE, "..", "api", "_data", "landmarks.json")

S, W, N, E = -7.2960, 112.7830, -7.2700, 112.8070
BOX = f"{S},{W},{N},{E}"
HIGHWAYS = ("footway|path|pedestrian|steps|living_street|residential|service|unclassified|"
            "tertiary|tertiary_link|secondary|secondary_link|primary|primary_link|track|cycleway|road")

MIRRORS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.osm.jp/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
]

# Query 1: jaringan jalan (inti, wajib)
Q_WAYS = f"""[out:json][timeout:60];
way["highway"~"^({HIGHWAYS})$"]({BOX});
out body;
>;
out skel qt;"""


def q_names():
    """Query 2 (ringan): hanya fitur bernama yang cocok dengan pola landmark."""
    pats = []
    try:
        for lm in json.load(open(LANDMARKS, encoding="utf-8")):
            if lm.get("match"):
                pats.append(lm["match"].replace("\\b", ""))
    except Exception:  # noqa: BLE001
        pass
    if not pats:
        return None
    rx = "|".join(pats).replace('"', "")
    return f"""[out:json][timeout:60];
nwr["name"~"{rx}",i][!"highway"]({BOX});
out center tags;"""


def post(query, label):
    body = urllib.parse.urlencode({"data": query}).encode()
    last = None
    for rnd in range(3):
        for url in MIRRORS:
            try:
                print(f"[{label}] {url.split('/')[2]} (percobaan {rnd + 1}) ...", flush=True)
                req = urllib.request.Request(url, data=body, headers={"User-Agent": "dijkstra-evakuasi-its/1.0"})
                with urllib.request.urlopen(req, timeout=90) as r:
                    data = json.load(r)
                if data.get("elements") is not None:
                    return data
            except Exception as e:  # noqa: BLE001
                last = e
                print("    gagal:", e, flush=True)
        wait = 10 * (rnd + 1)
        print(f"  semua mirror sibuk, tunggu {wait} dtk lalu coba lagi…", flush=True)
        time.sleep(wait)
    raise RuntimeError(f"{label}: {last}")


def save(elements):
    ways = sum(1 for e in elements if e["type"] == "way" and "nodes" in e)
    nodes = sum(1 for e in elements if e["type"] == "node" and "lat" in e)
    if not ways:
        sys.exit("Data tidak berisi jalan (way). Tidak disimpan.")
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump({"elements": elements}, f, separators=(",", ":"))
    print(f"OK: {ways} jalan, {nodes} titik. Tersimpan: {os.path.normpath(OUT)}")


def main():
    args = sys.argv[1:]
    if "--print-url" in args:
        q = Q_WAYS
        print("1) Buka URL ini di browser, tunggu selesai, lalu simpan halaman sebagai ways.json:\n")
        print("https://overpass-api.de/api/interpreter?data=" + urllib.parse.quote(q))
        qn = q_names()
        if qn:
            print("\n2) (opsional) nama bangunan, simpan sebagai names.json:\n")
            print("https://overpass-api.de/api/interpreter?data=" + urllib.parse.quote(qn))
        print("\n3) python scripts/fetch_osm.py --file ways.json [names.json]")
        return
    if "--file" in args:
        files = args[args.index("--file") + 1:]
        els = []
        for p in files:
            els += json.load(open(p, encoding="utf-8")).get("elements", [])
        return save(els)

    ways = post(Q_WAYS, "jalan")["elements"]
    print(f"  jalan OK ({len(ways)} elemen)")
    names = []
    qn = q_names()
    if qn:
        try:
            names = post(qn, "nama bangunan")["elements"]
            print(f"  nama bangunan OK ({len(names)} fitur)")
        except Exception as e:  # noqa: BLE001
            print("  PERINGATAN: nama bangunan gagal diunduh, posisi lokasi akan 'perkiraan'.", e)
    save(ways + names)


if __name__ == "__main__":
    main()

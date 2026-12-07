# Simulasi Dijkstra: Rute Evakuasi ITS

Implementasi algoritma **Dijkstra** di Python untuk mencari rute evakuasi terpendek menuju lokasi aman terdekat di kampus ITS (Institut Teknologi Sepuluh Nopember). Aplikasi ini menyediakan **dua versi** yang berjalan berdampingan dan siap dideploy ke **Vercel**:

1. **Versi Peta Nyata — OpenStreetMap (`/`)**: Menggunakan jaringan jalan kaki nyata dari OpenStreetMap (`api/_data/osm-its.json`) pada peta interaktif Leaflet, lengkap dengan Dijkstra multi-target, petunjuk arah belok demi belok, pemilihan titik bebas di peta / GPS, dan mode kalibrasi penanda.
2. **Versi Graf Sederhana — Data Statis (`/simple/`)**: Menggunakan graf abstrak 18 simpul dari file statis (`api/_data/lokasi.txt` dan `api/_data/weighted_graph_matrix.txt`) dengan visualisasi SVG langkah demi langkah, antrean prioritas, dan tabel jarak.

Keduanya terhubung langsung lewat tombol navigasi di header aplikasi (**Peta Nyata (OSM)** / **Graf Sederhana**).

## Struktur Proyek

```text
implementasi-dijkstra/
├── api/
│   ├── _data/
│   │   ├── lokasi.txt                  # Daftar simpul & status aman (versi graf sederhana)
│   │   ├── weighted_graph_matrix.txt   # Matriks berbobot 18x18 (versi graf sederhana)
│   │   ├── landmarks.json              # Daftar lokasi & koordinat/regex OSM
│   │   └── osm-its.json                # Data jaringan jalan & bangunan ITS dari OSM
│   ├── _core.py                        # Graf OSM, Dijkstra multi-target, petunjuk arah
│   ├── _lib.py                         # Helper & payload JSON untuk versi OSM
│   ├── _dijkstra.py                    # Algoritma Dijkstra graf sederhana & mode CLI
│   ├── _simple_lib.py                  # Helper & payload JSON untuk versi graf sederhana
│   ├── data.py                         # GET /api/data (OSM)
│   ├── route.py                        # POST /api/route (OSM)
│   ├── simple_data.py                  # GET /api/simple_data (graf sederhana)
│   └── steps.py                        # GET /api/steps?start=<kode> (graf sederhana)
├── public/
│   ├── index.html                      # Halaman utama: versi Peta Nyata (OSM)
│   ├── app.js                          # Logika peta Leaflet & simulasi OSM
│   ├── style.css                       # Styling versi OSM
│   ├── vendor/leaflet/                 # Pustaka Leaflet lokal
│   └── simple/
│       ├── index.html                  # Halaman versi Graf Sederhana
│       ├── app.js                      # Logika visualisasi graf SVG & kontrol langkah
│       └── style.css                   # Styling versi Graf Sederhana
├── scripts/
│   └── fetch_osm.py                    # Pengunduh data OpenStreetMap ke api/_data/osm-its.json
├── tests/
│   ├── make_fixture.py                 # Pembuat data OSM sintetis untuk pengujian
│   └── test_core.py                    # Pengujian kesesuaian dengan NetworkX
├── serve.py                            # Server lokal Python (melayani / dan /simple/)
├── vercel.json                         # Konfigurasi Vercel Python Functions
└── README.md
```

## Menjalankan Secara Lokal

### 1. Server Web Lokal (Python, tanpa Vercel CLI)

```bash
python3 serve.py
```

Lalu buka:
- Versi Peta Nyata (OSM): `http://localhost:8000/`
- Versi Graf Sederhana: `http://localhost:8000/simple/`

Atau jika menggunakan Vercel CLI:

```bash
vercel dev
```

> **Catatan:** Jangan membuka `public/index.html` langsung lewat `file://`, karena browser memblokir pemanggilan API dan tile peta OpenStreetMap.

### 2. Mode CLI (Graf Sederhana)

```bash
python3 api/_dijkstra.py "Teknik Informatika"
# atau menggunakan kode lokasi
python3 api/_dijkstra.py 1
```

## Endpoint API

### Versi Peta Nyata (OSM)
- `GET /api/data` — Mengembalikan metadata graf OSM (`nodes`, `edges`) dan daftar landmark.
- `POST /api/route` — Menghitung rute jalan kaki terpendek dengan Dijkstra multi-target dari koordinat awal ke lokasi aman terdekat beserta langkah simulasi dan petunjuk arah.

### Versi Graf Sederhana
- `GET /api/simple_data` — Mengembalikan daftar 18 lokasi (`locations`) dan matriks graf (`graph`).
- `GET /api/steps?start=<kode>` — Mengembalikan seluruh tahapan eksekusi algoritma Dijkstra dari simpul `start`.

## Deploy ke Vercel

`vercel.json` sudah meng-include seluruh file di `api/_data/**` ke dalam semua Python Serverless Functions (`api/*.py`). Pastikan `api/_data/osm-its.json` dan `api/_data/landmarks.json` ikut di-commit saat push ke repositori yang terhubung ke Vercel.

## Memperbarui Data OSM & Pengujian

```bash
python3 scripts/fetch_osm.py                   # unduh ulang data jalan OSM ITS
python3 tests/make_fixture.py /tmp/osm-test.json
python3 tests/test_core.py /tmp/osm-test.json  # butuh networkx
```

# Simulasi Dijkstra: Rute Evakuasi Kampus ITS

Implementasi algoritma **Dijkstra** untuk mencari rute evakuasi terpendek menuju lokasi aman terdekat di lingkungan kampus ITS (Institut Teknologi Sepuluh Nopember).

🌐 **Live Web:** https://implementasi-dijkstra.vercel.app/

## Dua Mode Simulasi

1. **Peta Nyata (OSM)** (`/`)
   - Menggunakan jaringan jalan kaki asli kampus ITS dari **OpenStreetMap** (`api/_data/osm-its.json`) dengan bobot jarak *haversine* (meter).
   - Menampilkan peta interaktif **Leaflet**, animasi area yang dijelajahi Dijkstra, rute akhir berlawanan warna yang kontras, petunjuk arah belok (*turn-by-turn*), serta dukungan **Pilih di Peta** dan **GPS**.
2. **Graf Sederhana** (`/simple/`)
   - Visualisasi graf abstrak **18 simpul** kampus ITS dengan SVG agar proses inisialisasi, relaksasi sisi, *Priority Queue*, dan tabel jarak mudah dipelajari langkah demi langkah.

## Cara Menggunakan Web

1. **Pilih Titik Asal**: Pilih gedung dari dropdown, klik **Pilih di Peta** lalu klik lokasi mana saja di peta, atau klik **GPS** untuk memakai posisi perangkat.
2. **Jalankan Simulasi**: Gunakan kontrol transport (**Reset**, **Mundur**, **Putar/Jeda**, **Berikutnya**, **Hasil Akhir**) dan atur kecepatan animasi.
3. **Baca Hasil & Panel Inspeksi**:
   - **Kartu Ringkasan** menampilkan tujuan aman terdekat, total jarak, dan estimasi waktu jalan kaki.
   - **Tab Rute** berisi petunjuk arah jalan kaki (klik langkah untuk memfokuskan peta).
   - **Tab Antrean & Tabel** menampilkan *Priority Queue* dan tabel jarak (Anda juga dapat mencentang/mengubah status **Aman** tiap lokasi).
   - **Tab Editor** memungkinkan Anda masuk **Mode Admin** (menggambar jalan baru & menambah/mengubah node lokasi secara global) atau mengkalibrasi pin secara lokal.
4. **Mode Admin (Peta Nyata OSM)**:
   - Klik **Mode Admin** di navbar lalu masukkan password admin.
   - Gunakan **Gambar Klik** (klik tiap belokan) atau **Gambar Bebas** (tahan kursor dan gambar langsung di peta) — jarak dihitung otomatis dari koordinat peta (*haversine*) dan jalan otomatis tersambung ke jaringan OSM terdekat untuk Dijkstra.
   - Gunakan **Tambah Lokasi** untuk menambah node lokasi baru dan menandai status **Aman**.
   - Klik **Simpan & Publikasikan** agar perubahan langsung aktif untuk semua pengguna.
5. **Tema & Panduan**: Gunakan tombol **Panduan** atau ikon **Tema (Terang/Gelap)** di navbar (atau melalui menu **Hamburger** di layar kecil).

## Struktur Proyek

```text
implementasi-dijkstra/
├── api/
│   ├── _data/
│   │   ├── lokasi.txt                  # Daftar 18 lokasi graf sederhana & status isSafe
│   │   ├── weighted_graph_matrix.txt   # Matriks ketetanggaan berbobot graf sederhana
│   │   ├── landmarks.json              # Koordinat & konfigurasi landmark kampus
│   │   └── osm-its.json                # Data jaringan jalan kaki ITS dari OpenStreetMap
│   ├── _core.py                        # Graf OSM, Dijkstra, & generator petunjuk belok
│   ├── _dijkstra.py                    # Algoritma Dijkstra graf sederhana & mode CLI
│   ├── _http.py                        # Helper respons HTTP & serialisasi JSON
│   ├── _lib.py                         # State & payload API untuk mode OSM
│   ├── _overlay.py                     # Penyimpanan overlay global (Upstash Redis / JSON) & auth admin
│   ├── _simple_lib.py                  # State & payload API untuk mode graf sederhana
│   ├── admin.py                        # GET / POST /api/admin (login & simpan overlay global)
│   ├── data.py                         # GET /api/data
│   ├── route.py                        # POST /api/route
│   ├── simple_data.py                  # GET /api/simple_data
│   └── steps.py                        # GET /api/steps?start=<kode>
├── public/
│   ├── index.html                      # Halaman utama (Peta Nyata OSM)
│   ├── app.js                          # Logika peta Leaflet, kanvas eksplorasi, & UI OSM
│   ├── admin.js                        # Editor Mode Admin (gambar jalan klik/freehand & node lokasi)
│   ├── style.css                       # Styling khusus mode OSM
│   ├── design-system.css               # Design system terpadu (tipografi, palet, komponen)
│   ├── ui.js                           # Logika UI bersama (tema, drawer, modal, tab)
│   ├── simple/
│   │   ├── index.html                  # Halaman mode Graf Sederhana
│   │   ├── app.js                      # Logika graf SVG & langkah Dijkstra
│   │   └── style.css                   # Styling khusus graf SVG
│   └── vendor/leaflet/                 # Aset Leaflet (CSS, JS, ikon)
├── scripts/
│   └── fetch_osm.py                    # Skrip pengunduh data jalan ITS dari Overpass API
├── tests/
│   ├── make_fixture.py
│   └── test_core.py
├── serve.py                            # Server lokal tanpa Vercel CLI
├── vercel.json                         # Konfigurasi Vercel Functions
└── README.md
```

## Cara Menjalankan Secara Lokal

### Prasyarat
- **Python 3.x** (server lokal dan backend hanya menggunakan Python Standard Library).

### 1. Server Lokal (`serve.py`) — Direkomendasikan

```bash
python3 serve.py
```

Lalu buka di browser:
- **Peta Nyata (OSM):** `http://localhost:8000/`
- **Graf Sederhana:** `http://localhost:8000/simple/`

*(Opsional: tambahkan nomor port, misalnya `python3 serve.py 8080`.)*

### 2. Dengan Vercel CLI

```bash
vercel dev
```

### 3. Mode CLI (Graf Sederhana)

```bash
python3 api/_dijkstra.py "Teknik Informatika"
# atau menggunakan nomor kode lokasi
python3 api/_dijkstra.py 1
```

## Endpoint API

- `GET /api/data` — Daftar landmark, jalan kustom, dan metadata graf OSM.
- `POST /api/route` — Menghitung rute terpendek Dijkstra pada graf OSM beserta langkah eksplorasi dan petunjuk belok.
- `GET /api/admin` & `POST /api/admin` — Status sesi, login/logout admin, serta penyimpanan perubahan jalan/lokasi secara global.
- `GET /api/simple_data` — Daftar lokasi dan graf berbobot 18 simpul.
- `GET /api/steps?start=<kode>` — Seluruh tahapan eksekusi Dijkstra pada graf sederhana dari simpul `start`.

## Konfigurasi Mode Admin di Vercel

1. Hubungkan **Upstash Redis** dari **Vercel Marketplace / Storage** ke proyek Anda (otomatis mengisi `UPSTASH_REDIS_REST_URL` & `UPSTASH_REDIS_REST_TOKEN` atau `KV_REST_API_*`).
2. Tambahkan Environment Variable **`ADMIN_PASSWORD`** (dan opsional `ADMIN_SECRET`) di pengaturan proyek Vercel, lalu redeploy.
3. Saat menjalankan secara lokal dengan `python3 serve.py` tanpa Redis, perubahan admin otomatis disimpan di `api/_data/custom-overlay.json` dengan password default `admin123`.

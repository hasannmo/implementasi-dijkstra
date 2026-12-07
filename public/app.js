/*
 * Frontend: hanya menampilkan. Seluruh perhitungan (graf OSM, Dijkstra, petunjuk belok)
 * dilakukan oleh Python di api/ (_core.py) dan dikirim lewat POST /api/route.
 */
(() => {
  "use strict";

  const SPEEDS = [0, 15, 50, 150, 500, 2000]; // langkah (pop) per detik
  const ITS_CENTER = [-7.2822, 112.7950];
  const RAMP = ["#5ec8e5", "#4aa3e8", "#4a7ee0", "#6a63d6", "#8f4fc4", "#b13fa6"];
  const ARROW = {
    start: "●", straight: "↑", "slight-right": "↗", right: "→", "sharp-right": "↘",
    "slight-left": "↖", left: "←", "sharp-left": "↙", arrive: "⚑"
  };

  const $ = id => document.getElementById(id);
  const fmtM = m => m >= 1000 ? (m / 1000).toFixed(2) + " km" : Math.round(m) + " m";
  const fmtT = s => s < 60 ? Math.round(s) + " dtk" : Math.floor(s / 60) + " mnt " + Math.round(s % 60) + " dtk";
  const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const lsGet = (k, d) => { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch { return d; } };
  const lsSet = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* abaikan */ } };

  let map, LM = [], META = {}, START = null, run = null, idx = 0, raf = null, cache = null, picking = false, seq = 0;
  const layers = { lm: [], route: [], startMk: null };

  // ---------- API ----------
  async function api(path, body) {
    const r = await fetch(path, body
      ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }
      : undefined);
    if (!r.ok) throw new Error((await r.text()).split("\n").slice(-3).join(" ").slice(0, 300) || "HTTP " + r.status);
    return r.json();
  }

  async function loadData() {
    const d = await api("/api/data");
    META = d.meta;
    const pos = lsGet("dijkstra-its:pos", {}), safe = lsGet("dijkstra-its:safe", {});
    LM = d.landmarks.map(l => {
      if (pos[l.id]) { l.lat = pos[l.id][0]; l.lon = pos[l.id][1]; l.source = "manual"; }
      if (safe[l.id] !== undefined) l.safe = !!safe[l.id];
      return l;
    });
  }

  // ---------- Peta ----------
  function initMap() {
    map = L.map("map", { zoomControl: true, preferCanvas: true, maxZoom: 19 }).setView(ITS_CENTER, 16);
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
    }).addTo(map);
    map.on("move zoom viewreset resize", drawExplore);
    map.on("click", e => {
      if (!picking) return;
      picking = false; $("pick").classList.remove("on");
      const toast = $("pick-toast"); if (toast) toast.classList.remove("show");
      map.getContainer().style.cursor = "";
      setStartPoint(e.latlng.lat, e.latlng.lng, "Titik di peta");
    });
  }

  function pinIcon(cls, text) {
    return L.divIcon({ className: "", html: `<div class="pin ${cls}">${text}</div>`, iconSize: [26, 26], iconAnchor: [13, 13] });
  }

  function renderMarkers() {
    layers.lm.forEach(m => m.remove()); layers.lm = [];
    const calib = $("calib").checked;
    for (const l of LM) {
      const dest = run && run.found && idx === run.events.length && run.dest.id === l.id;
      const m = L.marker([l.lat, l.lon], {
        icon: pinIcon((l.safe ? "safe " : "") + (dest ? "dest" : ""), l.id),
        draggable: calib, zIndexOffset: dest ? 500 : 0, keyboard: false
      }).addTo(map);
      m.bindTooltip(`${l.id} · ${esc(l.name)}${l.safe ? " (aman)" : ""}`, { direction: "top", offset: [0, -12] });
      m.on("dragend", () => {
        const p = m.getLatLng(); l.lat = p.lat; l.lon = p.lng; l.source = "manual";
        const pos = lsGet("dijkstra-its:pos", {}); pos[l.id] = [l.lat, l.lon]; lsSet("dijkstra-its:pos", pos);
        if (START.lmId === l.id) { START.lat = l.lat; START.lon = l.lon; }
        restart(false);
      });
      layers.lm.push(m);
    }
  }

  function renderStartMarker() {
    if (layers.startMk) layers.startMk.remove();
    if (!START) return;
    layers.startMk = L.marker([START.lat, START.lon], { icon: pinIcon("start", "A"), zIndexOffset: 900, keyboard: false })
      .addTo(map).bindTooltip("Titik asal: " + esc(START.label), { direction: "top", offset: [0, -14] });
  }

  // ---------- Titik asal ----------
  function fillSelect() {
    $("start").innerHTML =
      LM.map(l => `<option value="${l.id}">${l.id} - ${esc(l.name)}${l.safe ? " (aman)" : ""}</option>`).join("") +
      `<option value="custom">Titik di peta / lokasi saya</option>`;
  }

  function setStartLandmark(id) {
    const l = LM.find(x => x.id === id);
    START = { lat: l.lat, lon: l.lon, label: l.name, lmId: l.id };
    $("start").value = String(id);
  }

  function setStartPoint(lat, lon, label) {
    START = { lat, lon, label, lmId: null };
    $("start").value = "custom";
    restart(true);
  }

  // ---------- Perhitungan (di server, Python) ----------
  async function compute() {
    const my = ++seq;
    $("res").innerHTML = `<span class="mut">Menghitung rute…</span>`;
    const positions = {}, safe = {};
    LM.forEach(l => { safe[l.id] = l.safe; if (l.source === "manual") positions[l.id] = [l.lat, l.lon]; });
    let r;
    try {
      r = await api("/api/route", { start: { lat: START.lat, lon: START.lon, lmId: START.lmId }, positions, safe });
    } catch (e) {
      if (my === seq) $("res").innerHTML = `<span class="bad">Gagal menghitung rute.</span><div class="msg">${esc(e.message)}</div>`;
      return false;
    }
    if (my !== seq) return false;
    run = r; cache = null;
    run.events = r.events;
    idx = run.events.length;
    renderMarkers();
    renderAll();
    return true;
  }

  // ---------- State per langkah ----------
  // event = [u, d, par, stale, target, nTetangga, namaJalan, pushes[v, nd, ...]] (indeks lokal)
  function stateAt(i) {
    const n = run.nodes.length;
    if (!cache || cache.i > i) {
      cache = { i: 0, dist: new Float64Array(n).fill(Infinity), done: new Uint8Array(n) };
      cache.dist[run.start.local] = 0;
    }
    while (cache.i < i) {
      const ev = run.events[cache.i], p = ev[7];
      cache.done[ev[0]] = 1;
      for (let k = 0; k < p.length; k += 2) cache.dist[p[k]] = p[k + 1];
      cache.i++;
    }
    return cache;
  }

  // ---------- Gambar penjelajahan ----------
  function drawExplore() {
    const cv = $("explore"), sz = map.getSize(), dpr = window.devicePixelRatio || 1;
    if (cv.width !== sz.x * dpr || cv.height !== sz.y * dpr) {
      cv.width = sz.x * dpr; cv.height = sz.y * dpr;
      cv.style.width = sz.x + "px"; cv.style.height = sz.y + "px";
    }
    const ctx = cv.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, sz.x, sz.y);
    if (!run || !run.nodes) return;

    const ev = run.events, N = run.nodes, P = i => map.latLngToContainerPoint([N[i][0], N[i][1]]);
    const maxD = run.maxD || ev.reduce((m, e) => Math.max(m, e[1]), 1);
    const buckets = RAMP.map(() => []);
    for (let k = 0; k < idx; k++) {
      const e = ev[k];
      if (e[2] < 0) continue;
      buckets[Math.min(RAMP.length - 1, Math.floor(e[1] / maxD * RAMP.length))].push(e);
    }
    ctx.lineCap = "round"; ctx.lineWidth = 2.5; ctx.globalAlpha = 0.8;
    buckets.forEach((arr, b) => {
      if (!arr.length) return;
      ctx.strokeStyle = RAMP[b]; ctx.beginPath();
      for (const e of arr) {
        const a = P(e[2]), c = P(e[0]);
        ctx.moveTo(a.x, a.y); ctx.lineTo(c.x, c.y);
      }
      ctx.stroke();
    });

    if (idx < ev.length) {
      const st = stateAt(idx);
      ctx.globalAlpha = 1; ctx.fillStyle = "#e8890c"; ctx.strokeStyle = "#fff"; ctx.lineWidth = 1;
      for (let i = 0; i < st.dist.length; i++) {
        if (st.dist[i] === Infinity || st.done[i]) continue;
        const p = P(i);
        ctx.beginPath(); ctx.arc(p.x, p.y, 3.2, 0, 6.2832); ctx.fill(); ctx.stroke();
      }
      if (idx > 0) {
        const c = P(ev[idx - 1][0]);
        ctx.strokeStyle = "#e8890c"; ctx.lineWidth = 3;
        ctx.beginPath(); ctx.arc(c.x, c.y, 9, 0, 6.2832); ctx.stroke();
      }
    }
    ctx.globalAlpha = 1;
  }

  // ---------- Rute akhir ----------
  function renderRoute() {
    layers.route.forEach(l => l.remove()); layers.route = [];
    if (!run || !run.found || idx < run.events.length || run.same) return;
    const ll = run.route, dest = run.dest;
    layers.route.push(L.polyline(ll, { color: "#fff", weight: 10, opacity: 0.95, lineJoin: "round" }).addTo(map));
    layers.route.push(L.polyline(ll, { color: "#d32f2f", weight: 5, opacity: 1, lineJoin: "round" }).addTo(map));
    const dash = { color: "#d32f2f", weight: 3, dashArray: "2 7", opacity: 0.9 };
    if (run.start.conn > 3) layers.route.push(L.polyline([[START.lat, START.lon], ll[0]], dash).addTo(map));
    if (dest.conn > 3) layers.route.push(L.polyline([ll[ll.length - 1], [dest.lat, dest.lon]], dash).addTo(map));
  }

  // ---------- Panel ----------
  function renderResult() {
    const r = run, total = r.events.length;
    if (!r.found) {
      $("res").innerHTML = `<span class="bad">Tidak ada jalur jalan kaki menuju lokasi aman dari titik ini.</span>`;
      return;
    }
    if (idx < total) {
      $("res").innerHTML = `Simulasi berjalan…<br>Simpul dijelajahi: <b>${idx}</b> dari ${total}`;
      return;
    }
    if (r.same) {
      $("res").innerHTML = `<span class="ok">Anda sudah berada di lokasi aman:</span> <b>${esc(r.dest.name)}</b>`;
      return;
    }
    const conn = r.start.conn > 3 || r.dest.conn > 3;
    $("res").innerHTML =
      `<div>Tujuan aman terdekat</div>` +
      `<div class="ok" style="font-size:1.05rem">${r.dest.id} · ${esc(r.dest.name)}</div>` +
      `<div class="big">${fmtM(r.total)} <span style="font-size:.9rem;font-weight:400;color:var(--mut)">· ±${fmtT(r.total / r.walkMps)}</span></div>` +
      `<div class="msg" style="margin-top:2px">Jarak = panjang jalur sebenarnya di jaringan jalan OSM ` +
      `(${r.pathNodes} simpul)${conn ? ", termasuk konektor putus-putus ke titik awal/bangunan" : ""}. Dihitung oleh Dijkstra di Python.</div>`;
  }

  function renderDirs() {
    const ol = $("dirs");
    if (!run.found || run.same) { ol.innerHTML = `<li class="empty"><span></span><span>—</span><span></span></li>`; return; }
    ol.innerHTML = run.instr.map((s, k) =>
      `<li data-k="${k}"><span class="ic">${ARROW[s.icon] || "•"}</span><span>${esc(s.text)}${s.steps ? " (tangga)" : ""}</span><span class="dm">${s.dist ? fmtM(s.dist) : ""}</span></li>`
    ).join("");
    ol.querySelectorAll("li").forEach(li => li.addEventListener("click", () => {
      const s = run.instr[+li.dataset.k];
      map.setView([s.lat, s.lon], Math.max(map.getZoom(), 18));
    }));
  }

  function renderStepText() {
    const ev = run.events, N = run.nodes;
    if (idx === 0) {
      $("msg").innerHTML = `<b>Inisialisasi:</b> jarak semua simpul = ∞, kecuali simpul asal ` +
        `<b>#${run.start.osmId}</b> (titik jalan terdekat dari ${esc(START.label)}, ${Math.round(run.start.conn)} m) = 0.`;
      return;
    }
    const e = ev[idx - 1];
    let t = `Ambil <b>(${Math.round(e[1])}, #${N[e[0]][2]})</b> dari antrean` +
      (e[3] ? ` <i>(${e[3]} entri basi dilewati)</i>` : "") + `.<br>Simpul ini ada di ${esc(e[6])}. `;
    if (e[4]) t += `Terhubung ke lokasi aman → <b>kandidat terbaik</b>. `;
    t += `Memeriksa ${e[5]} tetangga: <b>${e[7].length / 2}</b> jarak diperbarui.`;
    if (idx === ev.length && run.found)
      t += `<br><br><b>Selesai:</b> jarak yang di-pop ≥ total terbaik, sehingga tidak mungkin ada tujuan aman yang lebih dekat.`;
    $("msg").innerHTML = t;
  }

  function renderPQ() {
    const st = stateAt(idx), arr = [];
    for (let i = 0; i < st.dist.length; i++) if (st.dist[i] < Infinity && !st.done[i]) arr.push([st.dist[i], i]);
    arr.sort((a, b) => a[0] - b[0]);
    if (!arr.length) { $("pq").innerHTML = `<span class="empty">${idx === 0 ? "—" : "Kosong"}</span>`; return; }
    const top = arr.slice(0, 8).map((x, k) =>
      `<span class="chip ${k ? "" : "top"}">(${Math.round(x[0])}, #${run.nodes[x[1]][2]})</span>`).join("");
    $("pq").innerHTML = top + (arr.length > 8 ? `<span class="chip more">+${arr.length - 8} lainnya</span>` : "");
  }

  function renderTable() {
    const st = stateAt(idx), fin = idx === run.events.length;
    const rows = LM.map(l => {
      const loc = run.lmLocal[l.id];
      const d = loc == null ? Infinity : st.dist[loc];
      const isDest = fin && run.found && run.dest.id === l.id;
      const src = l.source === "osm" ? `<span class="badge osm" title="${esc(l.osmName || "")}">OSM</span>`
        : l.source === "manual" ? `<span class="badge">manual</span>`
        : `<span class="badge est" title="Posisi perkiraan — belum cocok dengan nama di OSM. Aktifkan mode kalibrasi dan seret penanda.">perkiraan</span>`;
      return `<tr class="${START.lmId === l.id ? "start" : ""} ${isDest ? "dest" : ""}">
        <td>${l.id}</td><td>${esc(l.name)}</td>
        <td>${d === Infinity ? "∞" : Math.round(d) + " m"}</td>
        <td><input type="checkbox" data-safe="${l.id}" ${l.safe ? "checked" : ""} title="Tandai sebagai lokasi aman"></td>
        <td>${src}</td></tr>`;
    }).join("");
    $("tb").innerHTML = `<tr><th>No</th><th>Lokasi</th><th>Jarak</th><th>Aman</th><th>Posisi</th></tr>${rows}`;
  }

  function renderCount() {
    $("cnt").textContent = `Langkah ${idx} / ${run.events.length}`;
    $("prev").disabled = idx === 0;
    $("next").disabled = idx >= run.events.length;
    $("end").disabled = idx >= run.events.length;
  }

  function renderAll() {
    renderStartMarker(); renderRoute(); renderResult(); renderDirs();
    renderStepText(); renderPQ(); renderTable(); renderCount(); drawExplore();
  }

  function renderStep() {
    renderRoute(); renderResult(); renderStepText(); renderPQ(); renderTable(); renderCount(); drawExplore();
  }

  // ---------- Kontrol ----------
  function goto(i) {
    if (!run) return;
    const wasFinal = idx === run.events.length;
    idx = Math.max(0, Math.min(run.events.length, i));
    renderStep();
    if (wasFinal !== (idx === run.events.length)) renderMarkers();
  }

  function stopPlay() {
    if (raf) cancelAnimationFrame(raf);
    raf = null; $("play").textContent = "Putar";
  }

  function play() {
    if (!run) return;
    if (raf) return stopPlay();
    if (idx >= run.events.length) goto(0);
    $("play").textContent = "Jeda";
    let last = performance.now(), acc = 0;
    const tick = now => {
      acc += (now - last) / 1000 * SPEEDS[+$("spd").value]; last = now;
      const k = Math.floor(acc);
      if (k > 0) { acc -= k; goto(idx + k); }
      if (idx >= run.events.length) return stopPlay();
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
  }

  async function restart(fit) {
    stopPlay();
    if (!(await compute())) return;
    if (fit) {
      const pts = [[START.lat, START.lon]];
      if (run.found) pts.push(...run.route, [run.dest.lat, run.dest.lon]);
      map.fitBounds(L.latLngBounds(pts), { padding: [60, 60], maxZoom: 18 });
    }
  }

  function bind() {
    $("start").addEventListener("change", e => {
      if (e.target.value === "custom") return;
      setStartLandmark(+e.target.value); restart(true);
    });
    $("reset").addEventListener("click", () => { stopPlay(); goto(0); });
    $("prev").addEventListener("click", () => { stopPlay(); goto(idx - 1); });
    $("next").addEventListener("click", () => { stopPlay(); goto(idx + 1); });
    $("end").addEventListener("click", () => { stopPlay(); goto(run.events.length); });
    $("play").addEventListener("click", play);
    $("pick").addEventListener("click", () => {
      picking = !picking;
      $("pick").classList.toggle("on", picking);
      const toast = $("pick-toast"); if (toast) toast.classList.toggle("show", picking);
      map.getContainer().style.cursor = picking ? "crosshair" : "";
    });
    window.addEventListener("resize", () => { if (map) map.invalidateSize(); });
    $("gps").addEventListener("click", () => {
      if (!navigator.geolocation) return alert("Perangkat tidak mendukung geolokasi.");
      navigator.geolocation.getCurrentPosition(
        p => setStartPoint(p.coords.latitude, p.coords.longitude, "Lokasi saya"),
        () => alert("Tidak bisa mengambil lokasi. Izinkan akses lokasi, atau gunakan 'Pilih di peta'."),
        { enableHighAccuracy: true, timeout: 10000 });
    });
    $("calib").addEventListener("change", renderMarkers);
    $("tb").addEventListener("change", e => {
      const id = e.target.dataset && e.target.dataset.safe;
      if (!id) return;
      const l = LM.find(x => x.id === +id); l.safe = e.target.checked;
      const s = lsGet("dijkstra-its:safe", {}); s[l.id] = l.safe; lsSet("dijkstra-its:safe", s);
      restart(false);
    });
    $("export").addEventListener("click", () => {
      const data = LM.map(l => ({ id: l.id, name: l.name, safe: l.safe, match: l.match,
        lat: +l.lat.toFixed(6), lon: +l.lon.toFixed(6) }));
      const blob = new Blob([JSON.stringify(data, null, 1)], { type: "application/json" });
      const a = document.createElement("a"); a.href = URL.createObjectURL(blob);
      a.download = "landmarks.json"; a.click();
    });
    $("resetpos").addEventListener("click", () => {
      try { localStorage.removeItem("dijkstra-its:pos"); localStorage.removeItem("dijkstra-its:safe"); } catch { /* */ }
      location.reload();
    });
  }

  // ---------- Boot ----------
  function fail(html) {
    $("loading").classList.add("err");
    $("loadmsg").innerHTML = html;
  }

  async function boot() {
    initMap();
    bind();
    if (location.protocol === "file:") {
      return fail(`<b>Halaman dibuka dari berkas (file://).</b><br>Peta dan API tidak bisa jalan dari sini.<br><br>` +
        `Jalankan <code>python serve.py</code> lalu buka <code>http://localhost:8000</code>, atau pakai versi yang sudah dideploy di Vercel.`);
    }
    try {
      $("loadmsg").textContent = "Memuat data jalan di server…";
      await loadData();
      const nOsm = LM.filter(l => l.source === "osm").length;
      $("srcinfo").innerHTML =
        `Graf (Python): <b>${META.nodes.toLocaleString("id")}</b> simpul, <b>${META.edges.toLocaleString("id")}</b> ruas jalan kaki ` +
        `dari OpenStreetMap, bobot = jarak haversine antar titik OSM. Posisi lokasi: ${nOsm}/${LM.length} cocok dengan nama di OSM` +
        (nOsm < LM.length ? `; sisanya <b>perkiraan</b> — aktifkan mode kalibrasi, seret penanda ke tempat yang benar, lalu <i>Ekspor posisi</i>.` : ".");
      fillSelect();
      setStartLandmark(1);
      $("loading").classList.add("hide");
      await restart(true);
    } catch (e) {
      fail(`<b>Gagal memuat data.</b><br>${esc(e.message)}<br><br>` +
        `Pastikan <code>api/_data/osm-its.json</code> ada (jalankan <code>python scripts/fetch_osm.py</code>) lalu deploy ulang / jalankan ulang <code>python serve.py</code>.`);
    }
  }

  boot();
})();

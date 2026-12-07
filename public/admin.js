/* Admin Mode: gambar jalan (klik titik / freehand) & kelola node lokasi secara global */
(() => {
  "use strict";

  const TOKEN_KEY = "dijkstra-its:admin-tok";
  const HW_LABELS = {
    footway: "Jalur pejalan kaki",
    path: "Jalan setapak",
    pedestrian: "Area pejalan kaki",
    steps: "Tangga",
    service: "Jalan servis",
    residential: "Jalan lingkungan",
    track: "Jalan tanah",
    cycleway: "Jalur sepeda",
    unclassified: "Jalan",
  };

  const $ = id => document.getElementById(id);
  const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

  let App = null;
  let adminInfo = { authenticated: false, storage: "local", authConfigured: true, defaultLocalPassword: true };
  let active = false;
  let tool = "select";
  let draft = null;
  let dirty = false;
  let selectedWayId = null;

  // Drawing state
  let drawPts = [];
  let drawingFree = false;
  let activePointerId = null;
  let previewLine = null;
  let rubberLine = null;
  let previewDots = [];
  let tempPin = null;
  let modalSubmitHandler = null;
  let modalCancelHandler = null;

  function getToken() {
    try { return sessionStorage.getItem(TOKEN_KEY); } catch { return null; }
  }
  function setToken(tok) {
    try {
      if (tok) sessionStorage.setItem(TOKEN_KEY, tok);
      else sessionStorage.removeItem(TOKEN_KEY);
    } catch { /* ignore */ }
  }

  async function adminApi(method, body) {
    const headers = {};
    const tok = getToken();
    if (tok) headers["Authorization"] = "Bearer " + tok;
    if (body !== undefined) headers["Content-Type"] = "application/json";
    const r = await fetch("/api/admin", {
      method,
      headers,
      credentials: "same-origin",
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
    const text = await r.text();
    let data = {};
    try { data = JSON.parse(text); } catch { data = { error: text.slice(0, 240) }; }
    if (!r.ok) {
      const err = new Error(data.error || "HTTP " + r.status);
      err.status = r.status;
      throw err;
    }
    return data;
  }

  // ---------- Geometry (Simplify & Distance) ----------
  function perpDistM(p, a, b) {
    const mLat = 111320;
    const mLon = 111320 * Math.cos(a[0] * Math.PI / 180);
    const px = (p[1] - a[1]) * mLon, py = (p[0] - a[0]) * mLat;
    const bx = (b[1] - a[1]) * mLon, by = (b[0] - a[0]) * mLat;
    const d2 = bx * bx + by * by;
    if (d2 <= 1e-9) return Math.hypot(px, py);
    const t = Math.max(0, Math.min(1, (px * bx + py * by) / d2));
    return Math.hypot(px - t * bx, py - t * by);
  }

  function douglasPeucker(pts, epsM) {
    if (pts.length <= 2) return pts.slice();
    let maxD = -1, idx = -1;
    const end = pts.length - 1;
    for (let i = 1; i < end; i++) {
      const d = perpDistM(pts[i], pts[0], pts[end]);
      if (d > maxD) { maxD = d; idx = i; }
    }
    if (maxD > epsM) {
      const left = douglasPeucker(pts.slice(0, idx + 1), epsM);
      const right = douglasPeucker(pts.slice(idx), epsM);
      return left.slice(0, -1).concat(right);
    }
    return [pts[0], pts[end]];
  }

  function simplifyPolyline(pts, minStepM = 4.0, epsM = 2.5) {
    if (pts.length <= 2) return pts.map(p => [+p[0].toFixed(6), +p[1].toFixed(6)]);
    const filtered = [pts[0]];
    for (let i = 1; i < pts.length - 1; i++) {
      const prev = filtered[filtered.length - 1];
      if (App.haversine(prev[0], prev[1], pts[i][0], pts[i][1]) >= minStepM) {
        filtered.push(pts[i]);
      }
    }
    filtered.push(pts[pts.length - 1]);
    const dp = douglasPeucker(filtered, epsM);
    return dp.map(p => [+p[0].toFixed(6), +p[1].toFixed(6)]);
  }

  // ---------- Draft & UI Sync ----------
  function cloneOverlay(ov) {
    const src = ov || { version: 0, updatedAt: null, customWays: [], customLandmarks: [], landmarkOverrides: {} };
    return {
      version: src.version || 0,
      updatedAt: src.updatedAt || null,
      customWays: (src.customWays || []).map(w => ({
        id: w.id,
        name: w.name || "",
        hw: w.hw || "footway",
        points: (w.points || []).map(p => [p[0], p[1]]),
        lengthM: w.lengthM,
        connected: w.connected,
      })),
      customLandmarks: (src.customLandmarks || []).map(l => ({ ...l })),
      landmarkOverrides: JSON.parse(JSON.stringify(src.landmarkOverrides || {})),
    };
  }

  function syncAppLandmarksFromDraft() {
    if (!draft) return;
    const base = App.getLandmarks().filter(l => !l.custom);
    const merged = base.map(l => {
      const copy = { ...l };
      const ov = draft.landmarkOverrides[String(l.id)];
      if (ov) {
        if (ov.lat != null && ov.lon != null) {
          copy.lat = ov.lat;
          copy.lon = ov.lon;
          copy.source = "admin";
        }
        if (ov.safe !== undefined) copy.safe = !!ov.safe;
        if (ov.name) copy.name = ov.name;
      }
      return copy;
    });
    for (const clm of draft.customLandmarks) {
      merged.push({ ...clm, custom: true, source: "admin" });
    }
    App.setLandmarks(merged);
    App.fillSelect();
    const st = App.getStart();
    if (st && st.lmId != null) {
      const cur = merged.find(x => x.id === st.lmId);
      if (cur) App.setStartLandmark(cur.id);
      else if (merged[0]) App.setStartLandmark(merged[0].id);
    } else if (st) {
      $("start").value = "custom";
    }
    App.updateSrcInfo();
    App.renderMarkers();
  }

  function markDirty(recompute = true) {
    dirty = true;
    App.setAdminState({ draft: dirty ? draft : null, selectedWayId });
    updateAdminUI();
    App.renderCustomWays();
    if (recompute) App.restart(false);
  }

  function updateAdminUI() {
    document.body.classList.toggle("admin-on", active);
    $("admin-bar").hidden = !active;
    $("admin-auth-cta").hidden = active;
    $("admin-panel").hidden = !active;
    $("admin-dirty").hidden = !dirty;
    $("admin-discard").hidden = !dirty;

    document.querySelectorAll("[data-admin-btn-label]").forEach(el => {
      el.textContent = active ? "Admin Aktif" : "Mode Admin";
    });
    const adminBtn = $("admin-btn");
    if (adminBtn) adminBtn.classList.toggle("on", active);

    const badge = $("admin-storage-badge");
    if (badge) {
      const isRedis = adminInfo.storage === "redis";
      badge.textContent = isRedis ? "Sinkron Global (Redis)" : "Mode Lokal (JSON)";
      badge.classList.toggle("ok", isRedis);
    }
    const verEl = $("admin-version-info");
    if (verEl && App) {
      const ov = App.getOverlay();
      verEl.textContent = ov && ov.version ? `Revisi #${ov.version}` : "Belum ada revisi";
    }

    document.querySelectorAll("#admin-bar [data-tool]").forEach(btn => {
      btn.classList.toggle("active", btn.dataset.tool === tool);
    });

    if (active) renderSidebarLists();
  }

  function renderSidebarLists() {
    const ways = draft ? draft.customWays : App.getCustomWays();
    const lms = draft ? draft.customLandmarks : App.getLandmarks().filter(l => l.custom);
    $("cw-count").textContent = String(ways.length);
    $("clm-count").textContent = String(lms.length);

    const cwList = $("cw-list");
    if (!ways.length) {
      cwList.innerHTML = `<li class="admin-empty">Belum ada jalan kustom. Pilih <b>Gambar Klik</b> atau <b>Gambar Bebas</b> di toolbar peta.</li>`;
    } else {
      cwList.innerHTML = ways.map(w => {
        const len = w.lengthM != null ? w.lengthM : Math.round(App.polylineLength(w.points || []));
        const connBadge = w.connected === false
          ? `<span class="status-badge warn">Terpisah</span>`
          : `<span class="status-badge ok">Tersambung</span>`;
        const hwLabel = HW_LABELS[w.hw] || w.hw || "Jalan";
        return `<li class="admin-item ${selectedWayId === w.id ? "sel" : ""}" data-wid="${esc(w.id)}">
          <div class="admin-item-main">
            <div class="admin-item-title">${esc(w.name || "Jalan Kustom")}</div>
            <div class="admin-item-sub">${esc(hwLabel)} · ${App.fmtM(len)} · ${connBadge}</div>
          </div>
          <div class="admin-item-act">
            <button type="button" data-wact="focus" title="Lihat di peta">Lihat</button>
            <button type="button" data-wact="edit" title="Ubah nama/jenis">Ubah</button>
            <button type="button" data-wact="del" title="Hapus jalan">Hapus</button>
          </div>
        </li>`;
      }).join("");
    }

    const clmList = $("clm-list");
    if (!lms.length) {
      clmList.innerHTML = `<li class="admin-empty">Belum ada lokasi kustom. Pilih <b>Tambah Lokasi</b> lalu klik peta.</li>`;
    } else {
      clmList.innerHTML = lms.map(l => {
        const safeBadge = l.safe ? `<span class="status-badge ok">Aman</span>` : `<span class="status-badge">Biasa</span>`;
        return `<li class="admin-item" data-lid="${l.id}">
          <div class="admin-item-main">
            <div class="admin-item-title">${l.id} · ${esc(l.name)}</div>
            <div class="admin-item-sub">${safeBadge}</div>
          </div>
          <div class="admin-item-act">
            <button type="button" data-lact="focus" title="Lihat di peta">Lihat</button>
            <button type="button" data-lact="edit" title="Ubah nama/status">Ubah</button>
            <button type="button" data-lact="del" title="Hapus lokasi">Hapus</button>
          </div>
        </li>`;
      }).join("");
    }
  }

  // ---------- Preview & Drawing Cleanup ----------
  function clearPreview() {
    const map = App.getMap();
    if (previewLine) { previewLine.remove(); previewLine = null; }
    if (rubberLine) { rubberLine.remove(); rubberLine = null; }
    previewDots.forEach(d => d.remove());
    previewDots = [];
    if (tempPin) { tempPin.remove(); tempPin = null; }
    drawPts = [];
    drawingFree = false;
    activePointerId = null;
    $("draw-actions").hidden = true;
    $("draw-len").textContent = "0 m";
    if (map) {
      const container = map.getContainer();
      container.classList.remove("freehand-active");
    }
  }

  function updateClickPreview(hoverLatLng) {
    const map = App.getMap();
    if (!drawPts.length) {
      $("draw-actions").hidden = true;
      return;
    }
    $("draw-actions").hidden = false;
    $("draw-undo").hidden = tool !== "draw-click";
    $("draw-done").disabled = drawPts.length < 2;

    if (!previewLine) {
      previewLine = L.polyline(drawPts, { color: "#f5b82e", weight: 5, opacity: 0.95 }).addTo(map);
    } else {
      previewLine.setLatLngs(drawPts);
    }

    while (previewDots.length > drawPts.length) previewDots.pop().remove();
    while (previewDots.length < drawPts.length) {
      const p = drawPts[previewDots.length];
      previewDots.push(L.circleMarker(p, {
        radius: 5, color: "#0f2d40", weight: 2, fillColor: "#f5b82e", fillOpacity: 1
      }).addTo(map));
    }

    let len = App.polylineLength(drawPts);
    if (hoverLatLng && tool === "draw-click") {
      const last = drawPts[drawPts.length - 1];
      const seg = [last, [hoverLatLng.lat, hoverLatLng.lng]];
      if (!rubberLine) {
        rubberLine = L.polyline(seg, { color: "#f5b82e", weight: 3, dashArray: "5 6", opacity: 0.85 }).addTo(map);
      } else {
        rubberLine.setLatLngs(seg);
      }
      len += App.haversine(last[0], last[1], hoverLatLng.lat, hoverLatLng.lng);
    } else if (rubberLine) {
      rubberLine.remove();
      rubberLine = null;
    }
    $("draw-len").textContent = App.fmtM(len);
  }

  function setTool(nextTool) {
    clearPreview();
    if (nextTool !== "select") App.cancelPicking();
    tool = nextTool;
    const map = App.getMap();
    const mapEl = $("map");
    if (map) {
      if (tool === "draw-free") {
        map.dragging.disable();
        map.doubleClickZoom.disable();
        mapEl.classList.add("freehand-active");
        map.getContainer().style.cursor = "crosshair";
      } else if (tool === "draw-click" || tool === "add-lm") {
        map.dragging.enable();
        map.doubleClickZoom.disable();
        mapEl.classList.remove("freehand-active");
        map.getContainer().style.cursor = "crosshair";
      } else {
        map.dragging.enable();
        map.doubleClickZoom.enable();
        mapEl.classList.remove("freehand-active");
        map.getContainer().style.cursor = "";
      }
    }
    updateAdminUI();
  }

  // ---------- Modals ----------
  function openModal(id, open) {
    const m = $(id);
    if (!m) return;
    m.classList.toggle("open", open);
    m.setAttribute("aria-hidden", String(!open));
  }

  function openItemModal(opts) {
    $("admin-item-title").textContent = opts.title;
    $("item-name-label").textContent = opts.nameLabel;
    $("item-name").placeholder = opts.placeholder || "";
    $("item-name").value = opts.name || "";

    const isWay = opts.mode === "way";
    $("item-dist-box").hidden = !isWay || opts.distM == null;
    if (opts.distM != null) $("item-dist-val").textContent = App.fmtM(opts.distM);
    $("item-hw-wrap").hidden = !isWay;
    if (isWay) $("item-hw").value = opts.hw || "footway";

    $("item-safe-wrap").hidden = isWay;
    if (!isWay) $("item-safe").checked = !!opts.safe;

    modalSubmitHandler = opts.onSubmit;
    modalCancelHandler = opts.onCancel || null;
    openModal("admin-item-modal", true);
    setTimeout(() => $("item-name").focus(), 40);
  }

  function closeItemModal(cancelled) {
    openModal("admin-item-modal", false);
    const cb = cancelled ? modalCancelHandler : null;
    modalSubmitHandler = null;
    modalCancelHandler = null;
    if (cb) cb();
  }

  // ---------- Finish Drawing / Node Actions ----------
  function finishRoadDrawing(pts) {
    if (!pts || pts.length < 2) {
      clearPreview();
      return;
    }
    const cleanPts = simplifyPolyline(pts, tool === "draw-free" ? 4.0 : 0.5, tool === "draw-free" ? 2.5 : 0.5);
    const lenM = App.polylineLength(cleanPts);
    if (cleanPts.length < 2 || lenM < 3) {
      clearPreview();
      return;
    }
    if (previewLine) previewLine.setLatLngs(cleanPts);
    if (rubberLine) { rubberLine.remove(); rubberLine = null; }
    const defaultName = `Jalan Baru ${draft.customWays.length + 1}`;
    openItemModal({
      mode: "way",
      title: "Simpan Jalan Baru",
      nameLabel: "Nama Jalan",
      placeholder: "Contoh: Jalan Pintas Perpustakaan",
      name: defaultName,
      hw: "footway",
      distM: lenM,
      onSubmit: ({ name, hw }) => {
        const id = "cw-" + Date.now().toString(36) + "-" + Math.random().toString(36).slice(2, 5);
        draft.customWays.push({
          id,
          name,
          hw,
          points: cleanPts,
          lengthM: Math.round(lenM * 10) / 10,
          connected: true,
        });
        selectedWayId = id;
        clearPreview();
        setTool("select");
        markDirty(true);
      },
      onCancel: () => {
        clearPreview();
      },
    });
  }

  function openAddLocationModal(lat, lon) {
    const map = App.getMap();
    if (tempPin) tempPin.remove();
    tempPin = L.circleMarker([lat, lon], {
      radius: 8, color: "#0f2d40", weight: 2, fillColor: "#4fc3c9", fillOpacity: 0.9
    }).addTo(map);

    openItemModal({
      mode: "landmark",
      title: "Tambah Node Lokasi",
      nameLabel: "Nama Lokasi",
      placeholder: "Contoh: Pos Keamanan Timur",
      name: "",
      safe: false,
      onSubmit: ({ name, safe }) => {
        const maxId = Math.max(100, ...App.getLandmarks().map(l => l.id), ...draft.customLandmarks.map(l => l.id));
        const newLm = {
          id: maxId + 1,
          name,
          lat: +lat.toFixed(6),
          lon: +lon.toFixed(6),
          safe: !!safe,
        };
        draft.customLandmarks.push(newLm);
        clearPreview();
        syncAppLandmarksFromDraft();
        setTool("select");
        markDirty(true);
      },
      onCancel: () => {
        clearPreview();
      },
    });
  }

  function editCustomWay(wid) {
    const w = draft.customWays.find(x => x.id === wid);
    if (!w) return;
    const lenM = w.lengthM != null ? w.lengthM : App.polylineLength(w.points || []);
    openItemModal({
      mode: "way",
      title: "Ubah Detail Jalan",
      nameLabel: "Nama Jalan",
      name: w.name,
      hw: w.hw,
      distM: lenM,
      onSubmit: ({ name, hw }) => {
        w.name = name;
        w.hw = hw;
        markDirty(true);
      },
    });
  }

  function deleteCustomWay(wid) {
    const idx = draft.customWays.findIndex(x => x.id === wid);
    if (idx < 0) return;
    draft.customWays.splice(idx, 1);
    if (selectedWayId === wid) selectedWayId = null;
    App.getMap().closePopup();
    markDirty(true);
  }

  function editCustomLandmark(lid) {
    const l = draft.customLandmarks.find(x => x.id === lid);
    if (!l) return;
    openItemModal({
      mode: "landmark",
      title: `Ubah Lokasi #${l.id}`,
      nameLabel: "Nama Lokasi",
      name: l.name,
      safe: l.safe,
      onSubmit: ({ name, safe }) => {
        l.name = name;
        l.safe = !!safe;
        syncAppLandmarksFromDraft();
        markDirty(true);
      },
    });
  }

  function deleteCustomLandmark(lid) {
    const idx = draft.customLandmarks.findIndex(x => x.id === lid);
    if (idx < 0) return;
    draft.customLandmarks.splice(idx, 1);
    syncAppLandmarksFromDraft();
    markDirty(true);
  }

  // ---------- Enter / Exit Admin Mode ----------
  function enterAdminMode() {
    active = true;
    draft = cloneOverlay(App.getOverlay());
    dirty = false;
    selectedWayId = null;
    App.setAdminState({
      active: true,
      draft: null,
      selectedWayId: null,
      onPinDrag: (lm, lat, lon) => {
        if (lm.custom) {
          const target = draft.customLandmarks.find(x => x.id === lm.id);
          if (target) { target.lat = +lat.toFixed(6); target.lon = +lon.toFixed(6); }
        } else {
          const k = String(lm.id);
          draft.landmarkOverrides[k] = {
            ...(draft.landmarkOverrides[k] || {}),
            lat: +lat.toFixed(6),
            lon: +lon.toFixed(6),
          };
        }
        syncAppLandmarksFromDraft();
        markDirty(true);
      },
      onSafeToggle: (lm, safe) => {
        if (lm.custom) {
          const target = draft.customLandmarks.find(x => x.id === lm.id);
          if (target) target.safe = !!safe;
        } else {
          const k = String(lm.id);
          draft.landmarkOverrides[k] = {
            ...(draft.landmarkOverrides[k] || {}),
            safe: !!safe,
          };
        }
        markDirty(true);
      },
      onWayClick: wid => {
        if (tool !== "select") return;
        selectedWayId = wid;
        App.setAdminState({ selectedWayId });
        App.renderCustomWays();
        renderSidebarLists();
        const w = draft.customWays.find(x => x.id === wid);
        if (!w || !w.points.length) return;
        const mid = w.points[Math.floor(w.points.length / 2)];
        const len = w.lengthM != null ? w.lengthM : App.polylineLength(w.points);
        const popHtml = `
          <div class="way-pop">
            <strong>${esc(w.name || "Jalan Kustom")}</strong><br>
            <span>${esc(HW_LABELS[w.hw] || w.hw)} · ${App.fmtM(len)}</span>
            <div class="way-pop-act">
              <button type="button" data-pop-edit="${esc(w.id)}">Ubah</button>
              <button type="button" data-pop-del="${esc(w.id)}">Hapus</button>
            </div>
          </div>`;
        L.popup().setLatLng(mid).setContent(popHtml).openOn(App.getMap());
      },
      onDraftMeta: () => {
        if (active) renderSidebarLists();
      },
    });
    setTool("select");
    App.renderCustomWays();
    App.renderMarkers();
    updateAdminUI();
    const calibTab = document.querySelector('[data-tab-target="calib"]');
    if (calibTab) calibTab.click();
  }

  function exitAdminMode() {
    clearPreview();
    setTool("select");
    active = false;
    draft = null;
    dirty = false;
    selectedWayId = null;
    App.setAdminState({
      active: false,
      draft: null,
      selectedWayId: null,
      onPinDrag: null,
      onSafeToggle: null,
      onWayClick: null,
      onDraftMeta: null,
    });
    const ov = App.getOverlay();
    if (ov) {
      App.applyServerData({
        meta: App.getMeta(),
        landmarks: App.getLandmarks().filter(l => !l.custom).concat(ov.customLandmarks || []),
        customWays: App.getCustomWays(),
        overlay: ov,
      }, true);
    }
    App.renderCustomWays();
    App.renderMarkers();
    updateAdminUI();
  }

  async function saveAndPublish() {
    if (!draft) return;
    const btn = $("admin-save");
    btn.disabled = true;
    btn.textContent = "Menyimpan…";
    try {
      const payload = {
        customWays: draft.customWays.map(w => ({ id: w.id, name: w.name, hw: w.hw, points: w.points })),
        customLandmarks: draft.customLandmarks,
        landmarkOverrides: draft.landmarkOverrides,
      };
      const res = await adminApi("POST", { action: "save", overlay: payload });
      dirty = false;
      selectedWayId = null;
      App.setAdminState({ draft: null, selectedWayId: null });
      App.applyServerData(res.data, true);
      draft = cloneOverlay(res.data.overlay);
      updateAdminUI();
      await App.restart(false);
      $("admin-version-info").textContent = `Tersimpan (Revisi #${res.data.meta.overlayVersion})`;
    } catch (e) {
      if (e.status === 401) {
        setToken(null);
        adminInfo.authenticated = false;
        openModal("admin-login-modal", true);
      }
      alert(e.message || "Gagal menyimpan perubahan.");
    } finally {
      btn.disabled = false;
      btn.textContent = "Simpan & Publikasikan";
    }
  }

  // ---------- Map & Pointer Listeners ----------
  function bindMapEvents() {
    const map = App.getMap();
    const container = map.getContainer();

    map.on("click", e => {
      if (!active) return;
      if (tool === "draw-click") {
        drawPts.push([+e.latlng.lat.toFixed(6), +e.latlng.lng.toFixed(6)]);
        updateClickPreview(e.latlng);
      } else if (tool === "add-lm") {
        openAddLocationModal(e.latlng.lat, e.latlng.lng);
      } else if (tool === "select" && selectedWayId) {
        selectedWayId = null;
        App.setAdminState({ selectedWayId: null });
        App.renderCustomWays();
        renderSidebarLists();
      }
    });

    map.on("mousemove", e => {
      if (!active || tool !== "draw-click" || !drawPts.length) return;
      updateClickPreview(e.latlng);
    });

    map.on("dblclick", e => {
      if (!active || tool !== "draw-click") return;
      L.DomEvent.stop(e);
      if (drawPts.length >= 2) finishRoadDrawing(drawPts);
    });

    // Freehand pointer events
    container.addEventListener("pointerdown", e => {
      if (!active || tool !== "draw-free" || e.button !== 0) return;
      if (e.target.closest(".leaflet-control")) return;
      e.preventDefault();
      drawingFree = true;
      activePointerId = e.pointerId;
      try { container.setPointerCapture(e.pointerId); } catch { /* ignore */ }
      const ll = map.mouseEventToLatLng(e);
      drawPts = [[ll.lat, ll.lng]];
      updateClickPreview(null);
    });

    container.addEventListener("pointermove", e => {
      if (!drawingFree || e.pointerId !== activePointerId) return;
      e.preventDefault();
      const ll = map.mouseEventToLatLng(e);
      const last = drawPts[drawPts.length - 1];
      if (!last || App.haversine(last[0], last[1], ll.lat, ll.lng) >= 2.0) {
        drawPts.push([ll.lat, ll.lng]);
        updateClickPreview(null);
      }
    });

    const endFreehand = e => {
      if (!drawingFree || e.pointerId !== activePointerId) return;
      drawingFree = false;
      activePointerId = null;
      try { container.releasePointerCapture(e.pointerId); } catch { /* ignore */ }
      if (drawPts.length >= 2) {
        finishRoadDrawing(drawPts);
      } else {
        clearPreview();
      }
    };
    container.addEventListener("pointerup", endFreehand);
    container.addEventListener("pointercancel", endFreehand);

    container.addEventListener("click", e => {
      const editBtn = e.target.closest("[data-pop-edit]");
      if (editBtn) {
        map.closePopup();
        editCustomWay(editBtn.dataset.popEdit);
        return;
      }
      const delBtn = e.target.closest("[data-pop-del]");
      if (delBtn) {
        deleteCustomWay(delBtn.dataset.popDel);
      }
    });
  }

  function bindUI() {
    document.querySelectorAll("[data-open-admin]").forEach(btn => {
      btn.addEventListener("click", async () => {
        const drawerClose = $("drawer-close");
        if (drawerClose) drawerClose.click();
        if (active) {
          const calibTab = document.querySelector('[data-tab-target="calib"]');
          if (calibTab) calibTab.click();
          return;
        }
        try {
          adminInfo = await adminApi("GET");
        } catch { /* keep last */ }
        if (adminInfo.authenticated) {
          enterAdminMode();
        } else {
          $("admin-local-hint").hidden = !adminInfo.defaultLocalPassword;
          $("admin-login-err").hidden = true;
          $("admin-pw").value = "";
          openModal("admin-login-modal", true);
          setTimeout(() => $("admin-pw").focus(), 40);
        }
      });
    });

    $("admin-login-close").addEventListener("click", () => openModal("admin-login-modal", false));
    $("admin-login-cancel").addEventListener("click", () => openModal("admin-login-modal", false));
    $("admin-login-modal").addEventListener("click", e => {
      if (e.target === $("admin-login-modal")) openModal("admin-login-modal", false);
    });

    $("admin-login-form").addEventListener("submit", async e => {
      e.preventDefault();
      const errEl = $("admin-login-err");
      const sub = $("admin-login-submit");
      errEl.hidden = true;
      sub.disabled = true;
      try {
        const res = await adminApi("POST", { action: "login", password: $("admin-pw").value });
        if (res.token) setToken(res.token);
        adminInfo.authenticated = true;
        openModal("admin-login-modal", false);
        enterAdminMode();
      } catch (err) {
        errEl.textContent = err.message;
        errEl.hidden = false;
      } finally {
        sub.disabled = false;
      }
    });

    $("admin-item-close").addEventListener("click", () => closeItemModal(true));
    $("admin-item-cancel").addEventListener("click", () => closeItemModal(true));
    $("admin-item-modal").addEventListener("click", e => {
      if (e.target === $("admin-item-modal")) closeItemModal(true);
    });
    $("admin-item-form").addEventListener("submit", e => {
      e.preventDefault();
      const name = $("item-name").value.trim();
      if (!name) return;
      const handler = modalSubmitHandler;
      closeItemModal(false);
      if (handler) {
        handler({
          name,
          hw: $("item-hw").value,
          safe: $("item-safe").checked,
        });
      }
    });

    document.querySelectorAll("#admin-bar [data-tool]").forEach(btn => {
      btn.addEventListener("click", () => setTool(btn.dataset.tool));
    });

    $("draw-undo").addEventListener("click", () => {
      if (drawPts.length > 0) {
        drawPts.pop();
        updateClickPreview(null);
      }
    });
    $("draw-done").addEventListener("click", () => {
      if (drawPts.length >= 2) finishRoadDrawing(drawPts);
    });
    $("draw-cancel").addEventListener("click", () => clearPreview());

    $("admin-save").addEventListener("click", saveAndPublish);
    $("admin-discard").addEventListener("click", async () => {
      if (!confirm("Batalkan semua perubahan yang belum disimpan?")) return;
      clearPreview();
      try {
        const fresh = await (await fetch("/api/data")).json();
        App.applyServerData(fresh, true);
      } catch { /* ignore */ }
      draft = cloneOverlay(App.getOverlay());
      dirty = false;
      selectedWayId = null;
      App.setAdminState({ draft: null, selectedWayId: null });
      App.renderCustomWays();
      App.renderMarkers();
      updateAdminUI();
      await App.restart(false);
    });

    $("admin-logout").addEventListener("click", async () => {
      if (dirty && !confirm("Ada perubahan yang belum disimpan. Tetap keluar dari Mode Admin?")) return;
      try { await adminApi("POST", { action: "logout" }); } catch { /* ignore */ }
      setToken(null);
      adminInfo.authenticated = false;
      exitAdminMode();
      await App.restart(false);
    });

    $("cw-list").addEventListener("click", e => {
      const btn = e.target.closest("[data-wact]");
      if (!btn) return;
      const wid = btn.closest("[data-wid]").dataset.wid;
      const act = btn.dataset.wact;
      const w = draft.customWays.find(x => x.id === wid);
      if (act === "focus" && w && w.points.length) {
        selectedWayId = wid;
        App.setAdminState({ selectedWayId });
        App.renderCustomWays();
        renderSidebarLists();
        App.getMap().fitBounds(L.latLngBounds(w.points), { padding: [80, 80], maxZoom: 18 });
      } else if (act === "edit") {
        editCustomWay(wid);
      } else if (act === "del") {
        deleteCustomWay(wid);
      }
    });

    $("clm-list").addEventListener("click", e => {
      const btn = e.target.closest("[data-lact]");
      if (!btn) return;
      const lid = +btn.closest("[data-lid]").dataset.lid;
      const act = btn.dataset.lact;
      const l = draft.customLandmarks.find(x => x.id === lid);
      if (act === "focus" && l) {
        App.getMap().setView([l.lat, l.lon], 18);
      } else if (act === "edit") {
        editCustomLandmark(lid);
      } else if (act === "del") {
        deleteCustomLandmark(lid);
      }
    });

    document.addEventListener("keydown", e => {
      if (!active) return;
      if (e.target.tagName === "INPUT" || e.target.tagName === "SELECT" || e.target.tagName === "TEXTAREA") return;
      if (e.key === "Escape") {
        if ($("admin-item-modal").classList.contains("open")) closeItemModal(true);
        else if ($("admin-login-modal").classList.contains("open")) openModal("admin-login-modal", false);
        else if (drawPts.length) clearPreview();
      } else if (e.key === "Backspace" && tool === "draw-click" && drawPts.length) {
        e.preventDefault();
        drawPts.pop();
        updateClickPreview(null);
      } else if (e.key === "Enter" && tool === "draw-click" && drawPts.length >= 2) {
        e.preventDefault();
        finishRoadDrawing(drawPts);
      }
    });
  }

  async function initAdmin() {
    App = window.EvakuasiApp;
    if (!App) return;
    const waitMap = () => new Promise(resolve => {
      const tick = () => App.getMap() ? resolve() : setTimeout(tick, 50);
      tick();
    });
    await waitMap();
    bindMapEvents();
    bindUI();
    try {
      adminInfo = await adminApi("GET");
      if (adminInfo.authenticated) {
        const waitData = () => new Promise(resolve => {
          const tick = () => App.getOverlay() !== null || App.getLandmarks().length ? resolve() : setTimeout(tick, 50);
          tick();
        });
        await waitData();
        enterAdminMode();
      } else {
        updateAdminUI();
      }
    } catch { /* ignore */ }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initAdmin);
  } else {
    initAdmin();
  }
})();

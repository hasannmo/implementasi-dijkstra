/* Shared UI components: theme toggle, hamburger drawer, onboarding banner, help modal, inspector tabs */
(() => {
  "use strict";

  const THEME_KEY = "dijkstra-its:theme";
  const GUIDE_KEY = "dijkstra-its:guide-dismissed";

  const $ = id => document.getElementById(id);

  function getPreferredTheme() {
    try {
      const saved = localStorage.getItem(THEME_KEY);
      if (saved === "light" || saved === "dark") return saved;
    } catch { /* ignore */ }
    return window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  }

  function applyTheme(theme) {
    document.documentElement.setAttribute("data-theme", theme);
    const label = theme === "dark" ? "Tema Gelap" : "Tema Terang";
    document.querySelectorAll("[data-theme-toggle]").forEach(btn => {
      btn.setAttribute("aria-label", "Ganti tema (" + label + ")");
      const txt = btn.querySelector("[data-theme-label]");
      if (txt) txt.textContent = theme === "dark" ? "Mode Terang" : "Mode Gelap";
      const sun = btn.querySelector("[data-icon-sun]");
      const moon = btn.querySelector("[data-icon-moon]");
      if (sun && moon) {
        sun.style.display = theme === "dark" ? "block" : "none";
        moon.style.display = theme === "dark" ? "none" : "block";
      }
    });
  }

  function toggleTheme() {
    const cur = document.documentElement.getAttribute("data-theme") || getPreferredTheme();
    const next = cur === "dark" ? "light" : "dark";
    try { localStorage.setItem(THEME_KEY, next); } catch { /* ignore */ }
    applyTheme(next);
  }

  function setDrawer(open) {
    const drawer = $("nav-drawer");
    const backdrop = $("drawer-backdrop");
    const toggle = $("menu-toggle");
    if (!drawer || !backdrop) return;
    drawer.classList.toggle("open", open);
    backdrop.classList.toggle("open", open);
    drawer.setAttribute("aria-hidden", String(!open));
    if (toggle) toggle.setAttribute("aria-expanded", String(open));
  }

  function setModal(open) {
    const modal = $("help-modal");
    if (!modal) return;
    modal.classList.toggle("open", open);
    modal.setAttribute("aria-hidden", String(!open));
  }

  function initTabs() {
    const tabBtns = document.querySelectorAll("[data-tab-target]");
    if (!tabBtns.length) return;
    tabBtns.forEach(btn => {
      btn.addEventListener("click", () => {
        const target = btn.dataset.tabTarget;
        tabBtns.forEach(b => {
          const active = b === btn;
          b.classList.toggle("active", active);
          b.setAttribute("aria-selected", String(active));
        });
        document.querySelectorAll("[data-tab-panel]").forEach(panel => {
          panel.classList.toggle("active", panel.dataset.tabPanel === target);
        });
      });
    });
  }

  function initBanner() {
    const banner = $("guide-banner");
    const closeBtn = $("guide-close");
    if (!banner) return;
    try {
      if (localStorage.getItem(GUIDE_KEY) === "1") banner.classList.add("hidden");
    } catch { /* ignore */ }
    if (closeBtn) {
      closeBtn.addEventListener("click", () => {
        banner.classList.add("hidden");
        try { localStorage.setItem(GUIDE_KEY, "1"); } catch { /* ignore */ }
        window.dispatchEvent(new Event("resize"));
      });
    }
  }

  function init() {
    applyTheme(getPreferredTheme());
    initTabs();
    initBanner();

    document.querySelectorAll("[data-theme-toggle]").forEach(btn => {
      btn.addEventListener("click", toggleTheme);
    });

    const menuToggle = $("menu-toggle");
    const drawerClose = $("drawer-close");
    const drawerBackdrop = $("drawer-backdrop");
    if (menuToggle) menuToggle.addEventListener("click", () => setDrawer(true));
    if (drawerClose) drawerClose.addEventListener("click", () => setDrawer(false));
    if (drawerBackdrop) drawerBackdrop.addEventListener("click", () => setDrawer(false));

    document.querySelectorAll("[data-open-help]").forEach(btn => {
      btn.addEventListener("click", () => {
        setDrawer(false);
        setModal(true);
      });
    });

    const helpClose = $("help-close");
    const helpModal = $("help-modal");
    if (helpClose) helpClose.addEventListener("click", () => setModal(false));
    if (helpModal) {
      helpModal.addEventListener("click", e => {
        if (e.target === helpModal) setModal(false);
      });
    }

    document.addEventListener("keydown", e => {
      if (e.key === "Escape") {
        setDrawer(false);
        setModal(false);
      }
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();

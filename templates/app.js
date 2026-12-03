(() => {
  const LIGHTS = ["green", "yellow", "red"];
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
  const state = { meta: null, page: { red: 0, yellow: 0, green: 0 } };

  const ago = (iso) => {
    const d = (Date.now() - new Date(iso).getTime()) / 1000;
    if (d < 3600) return `${Math.max(1, Math.round(d / 60))}분 전`;
    if (d < 86400) return `${Math.round(d / 3600)}시간 전`;
    if (d < 86400 * 7) return `${Math.round(d / 86400)}일 전`;
    return new Date(iso).toLocaleDateString("ko-KR", { month: "numeric", day: "numeric" });
  };
  const dur = (s) => (s ? `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}` : "");
  const pageUrl = (it) => it.url || (it.slug ? `/news/${it.slug}-${it.id}` : `/v/${it.id}`);

  function card(it) {
    const el = document.createElement("button");
    el.type = "button";
    el.className = `card ${it.light}`;
    const meta = [esc(it.channel), ago(it.published || it.addedAt), dur(it.duration)].filter(Boolean).join(" · ");
    const old = (it.points || []).length > 0;
    const title = old ? it.title : (it.headline || it.title);
    const reason = it.reason || it.lead || "";
    const points = old ? it.points : [];
    const lead = (!old && it.lead && it.lead !== reason) ? `<p class="lead-card">${esc(it.lead)}</p>` : "";
    el.innerHTML = `<div class="cb"><h3>${esc(title)}</h3><div class="meta">${meta}</div>
      ${reason ? `<p class="reason">${esc(reason)}</p>` : ""}${lead}
      <ul>${points.map((p) => `<li>${esc(p)}</li>`).join("")}</ul></div>`;
    el.addEventListener("click", () => openPlayer(it));
    return el;
  }

  function openPlayer(it) {
    const dlg = $("#player");
    if (!dlg) return;
    $("#pl-title").textContent = (it.points || []).length ? it.title : (it.headline || it.title);
    $("#pl-iframe").src = `https://www.youtube-nocookie.com/embed/${it.id}?autoplay=1&rel=0`;
    const label = { red: "건너뛰어도 됨", yellow: "요약으로 충분", green: "볼 만함" }[it.light];
    const points = (it.points || []).length ? it.points : [];
    $("#pl-body").innerHTML = `<p><i class="dot ${it.light}"></i> <b>${label}</b> · ${esc(it.reason || it.lead || "")}</p>
      <ul>${points.map((p) => `<li>${esc(p)}</li>`).join("")}</ul>
      <div class="links"><a href="https://www.youtube.com/watch?v=${it.id}" target="_blank" rel="noopener">YouTube에서 보기 ↗</a><a href="${esc(pageUrl(it))}">요약 페이지</a></div>`;
    if (dlg.showModal) dlg.showModal(); else dlg.setAttribute("open", "");
  }
  function closePlayer() {
    if (!$("#pl-iframe")) return;
    $("#pl-iframe").src = "about:blank";
    $("#player").close?.();
  }
  if ($("#player")) {
    $("#pl-close").addEventListener("click", closePlayer);
    $("#player").addEventListener("click", (e) => { if (e.target.id === "player") closePlayer(); });
    $("#player").addEventListener("close", () => { $("#pl-iframe").src = "about:blank"; });
  }


  function fillRedAds() {
    const list = $("#col-red .list");
    if (!list) return;
    const empty = list.querySelector(".empty");
    if (empty) empty.remove();
    const target = Math.max(
      $$("#col-green .list .card:not(.ad-card)").length,
      $$("#col-yellow .list .card:not(.ad-card)").length
    );
    const real = $$("#col-red .list .card:not(.ad-card)").length;
    const need = Math.max(0, target - real);
    const haveAds = $$("#col-red .list .ad-card");
    if (haveAds.length > need) {
      haveAds.slice(need).forEach((el) => el.remove());
      return;
    }
    const day = new Date(new Date().toLocaleString("en-US", { timeZone: "Asia/Seoul" })).getDay();
    const pool = (window.__HOME_ADS || []).filter((a) => a && a.url && (!a.days || a.days.map(String).includes(String(day))));
    if (!pool.length) return;
    for (let i = haveAds.length; i < need; i++) {
      const a = pool[i % pool.length];
      const el = document.createElement("a");
      el.className = "card ad-card";
      el.href = a.url;
      el.target = "_blank";
      el.rel = "sponsored noopener noreferrer nofollow";
      el.setAttribute("aria-label", "광고: " + (a.title || ""));
      el.innerHTML = `<div class="cb"><span class="ad-badge">광고</span><h3>${esc(a.title)}</h3>
        <div class="meta">${esc(a.source || "광고")}</div>
        <p class="reason">${esc(a.copy || "")}</p>
        <p class="ad-cta">${esc(a.cta || "자세히 보기")} →</p>
        ${a.disclosure ? `<p class="ad-disc">${esc(a.disclosure)}</p>` : ""}</div>`;
      list.appendChild(el);
    }
  }

  async function loadChunk(light) {
    const n = state.page[light];
    const col = $(`#col-${light}`);
    const more = $(".more", col);
    if (n >= (state.meta.chunks[light] || 0)) { more.hidden = true; return; }
    more.disabled = true;
    try {
      const arr = await fetch(`/data/${light}-${n}.json`, { cache: "no-cache" }).then((r) => r.json());
      const list = $(".list", col);
      if (!arr.length && n === 0 && light !== "red") list.innerHTML = '<p class="empty">아직 이 색으로 판정된 영상이 없어요.</p>';
      arr.forEach((it) => list.appendChild(card(it)));
      state.page[light] = n + 1;
      more.hidden = state.page[light] >= state.meta.chunks[light];
    } finally { more.disabled = false; fillRedAds(); }
  }

  const board = $("#board");
  if (board) {
    function goTo(light) {
      const col = $(`#col-${light}`);
      if (getComputedStyle($(".tabs")).display !== "none") board.scrollTo({ left: col.offsetLeft - board.offsetLeft - 14, behavior: "smooth" });
      else col.scrollIntoView({ behavior: "smooth", block: "start" });
    }
    document.querySelectorAll("[data-tab],[data-go]").forEach((b) => b.addEventListener("click", (e) => { e.preventDefault(); goTo(b.dataset.tab || b.dataset.go); }));
    function markTab() {
      const i = Math.round(board.scrollLeft / Math.max(1, board.clientWidth - 18));
      document.querySelectorAll(".tabs button").forEach((b, j) => b.classList.toggle("on", j === Math.min(2, i)));
    }
    board.addEventListener("scroll", () => requestAnimationFrame(markTab), { passive: true });
    document.querySelectorAll(".more").forEach((b) => b.addEventListener("click", () => loadChunk(b.closest(".col").dataset.light)));
    fetch("/data/meta.json", { cache: "no-cache" }).then((r) => r.json()).then(async (meta) => {
      state.meta = meta;
      LIGHTS.forEach((L) => { const t = $(`#t-${L}`); if (t) t.textContent = meta.counts[L]; });
      await Promise.all(LIGHTS.map((L) => loadChunk(L)));
      fillRedAds();
      markTab();
    });
  }

  // 장기렌트 광고: 모집 요일이 맞는 것 하나만 보임(KST) — 기사 페이지용
  const kstDay = new Date(new Date().toLocaleString("en-US", { timeZone: "Asia/Seoul" })).getDay();
  $$(".ad-slot").forEach((slot) => {
    const ok = $$(".ad", slot).filter((a) => !a.dataset.days || a.dataset.days.split(",").includes(String(kstDay)));
    slot.classList.add("js");
    if (!ok.length) return;
    const key = slot.dataset.pick || "";
    ok[[...key].reduce((n, c) => n + c.charCodeAt(0), 0) % ok.length].classList.add("show");
  });

  (() => {
    const el = $("#visits");
    if (!el || !window.__HOST) return;
    const host = new URL(window.__HOST).hostname;
    const test = navigator.webdriver || /headless|bot|crawler|spider|lighthouse/i.test(navigator.userAgent) || location.hostname !== host;
    const KEY = `${window.__NS}-visit-day`;
    const today = new Date().toLocaleDateString("en-CA");
    const last = localStorage.getItem(KEY);
    const path = last === today || test ? "get" : "hit";
    fetch(`https://abacus.jasoncameron.dev/${path}/${window.__NS}/visits`).then((r) => (r.ok ? r.json() : null)).then((d) => {
      if (d && typeof d.value === "number") el.textContent = `👁 ${d.value.toLocaleString("ko-KR")}`;
      if (last !== today && !test) localStorage.setItem(KEY, today);
    }).catch(() => {});
  })();
})();

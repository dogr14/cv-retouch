// Icons from @lobehub/icons-static-svg, served locally.
(() => {
  const dock = document.createElement("div");
  dock.id = "agentDock";
  dock.innerHTML = `<button class="orb" aria-label="本机 Agent 连接测试" aria-controls="agentLinkPanel" aria-expanded="false" title="本机 Agent · 点击检测，拖动移位">AI</button>
    <section hidden id="agentLinkPanel"><div><strong>检测中…</strong><button>刷新</button></div>
    <div class="results" aria-live="polite"></div>
    <small>按本机活跃会话计数。部分 Agent 只支持运行检测，状态会显示为未知。每 2 秒更新。</small></section>`;
  document.body.append(dock);
  const orb = dock.firstElementChild, panel = dock.lastElementChild;
  const retry = panel.querySelector("button"), list = panel.querySelector(".results");
  function place(x = dock.offsetLeft, y = dock.offsetTop) {
    const left = Math.max(10, Math.min(innerWidth - 64, x));
    const top = Math.max(10, Math.min(innerHeight - 64, y));
    dock.style.left = left + "px";
    dock.style.top = top + "px";
    panel.style.right = Math.min(0, left + 44 - panel.offsetWidth) + "px";
    const above = top > (innerHeight - 54) / 2;
    panel.style.bottom = above ? "64px" : "auto";
    panel.style.top = above ? "auto" : "64px";
    panel.style.maxHeight = Math.max(70, (above ? top : innerHeight - top - 54) - 20) + "px";
  }
  function show(open) {
    panel.hidden = !open;
    orb.setAttribute("aria-expanded", String(open));
    place();
  }
  let drag, moved, pinned = false, timer;
  dock.onpointerenter = e => {
    clearTimeout(timer);
    if (e.pointerType === "mouse" && !drag) show(true);
  };
  dock.onpointerleave = () => {
    timer = setTimeout(() => { if (!pinned && !drag) show(false); }, 300);
  };
  orb.onpointerdown = e => {
    if (e.button !== 0) return;
    moved = false;
    drag = [e.clientX,e.clientY,dock.offsetLeft,dock.offsetTop];
    orb.setPointerCapture(e.pointerId);
  };
  orb.onpointermove = e => {
    if (!drag) return;
    const dx = e.clientX - drag[0], dy = e.clientY - drag[1];
    if (Math.hypot(dx,dy) > 4) moved = true;
    if (moved) place(drag[2]+dx,drag[3]+dy);
  };
  orb.onlostpointercapture = () => { drag = null; };
  orb.onclick = e => {
    if (moved && e.detail) return;
    pinned = !pinned;
    show(pinned);
    if (!panel.hidden) refresh();
  };
  document.addEventListener("pointerdown", e => {
    if (!panel.hidden && !dock.contains(e.target)) { pinned = false; show(false); }
  });
  document.addEventListener("keydown", e => {
    if (e.key === "Escape" && !panel.hidden) { pinned = false; show(false); orb.focus(); }
  });
  window.addEventListener("resize", () => place());
  let rendered;
  function icon(app) {
    if (app.icon) {
      const img = document.createElement("img");
      img.src = "/" + app.icon;
      img.alt = app.name;
      return img;
    }
    const mark = document.createElement("span");
    mark.className = "mono";
    mark.textContent = app.mark || (app.name || "AI").slice(0, 2);
    mark.setAttribute("aria-hidden", "true");
    return mark;
  }
  async function refresh() {
    if (retry.disabled || document.hidden) return;
    retry.disabled = true;
    try {
      const res = await fetch("/api/agent-links",{headers:{"X-Desk":"1"},signal:AbortSignal.timeout(5000)});
      if (!res.ok) throw Error();
      const {apps} = await res.json();
      if (!apps.every(a=>Number.isInteger(a.count))) throw Error();
      const signature = JSON.stringify(apps);
      if (signature === rendered) return;
      rendered = signature;
      list.replaceChildren();
      orb.replaceChildren();
      const total = apps.reduce((n,a) => n+a.count,0);
      const unknown = apps.some(a=>a.unknown);
      const summary = total
        ? (unknown ? "已确认 " : "") + total + " 个会话工作中" + (unknown ? "（另有未知）" : "")
        : apps.length
          ? (unknown ? "检测到 " + apps.length + " 个运行中 Agent，状态未知" : "没有 Agent 正在工作")
          : "未检测到支持的 Agent";
      panel.querySelector("strong").textContent = summary;
      orb.setAttribute("aria-label", summary);
      orb.classList.toggle("working", total > 0);
      orb.dataset.count = total;
      const shown = (total ? apps.filter(a=>a.count>0) : apps).slice(0,2);
      for (const app of shown) orb.append(icon(app));
      for (const app of apps) {
        const {count} = app;
        const detail = count
          ? count+" 个会话工作中" + (app.unknown ? " · 部分状态未知" : "")
          : app.unknown ? "运行中 · 状态未知" : "未检测到活跃任务";
        const row = document.createElement("div");
        row.innerHTML = "<div><b></b><small></small></div>";
        row.querySelector("b").textContent = app.name;
        row.querySelector("small").textContent = detail;
        row.classList.toggle("busy",count > 0);
        row.prepend(icon(app));
        list.append(row);
      }
      if (!apps.length) {
        orb.textContent = "AI";
        list.textContent = "未检测到支持的 Agent";
      }
    } catch {
      rendered = null;
      panel.querySelector("strong").textContent = "状态未知";
      orb.classList.remove("working");
      orb.setAttribute("aria-label","状态未知");
      orb.textContent = "?";
      list.textContent = "检测失败，请检查工作台服务是否为最新版本。";
    } finally {
      retry.disabled = false;
      retry.textContent = "刷新";
      place();
    }
  }
  retry.onclick = refresh;
  document.addEventListener("visibilitychange", refresh);
  setInterval(refresh,2000);
  refresh();
})();

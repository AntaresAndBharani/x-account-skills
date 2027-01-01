(() => {
  "use strict";

  const $ = (sel) => document.querySelector(sel);
  const $$ = (sel) => Array.from(document.querySelectorAll(sel));

  let toastTimer = null;
  let lintTimer = null;
  let lastHumanizedText = "";
  let cachedDashboard = null;
  let agyState = {
    health: { available: false },
    capabilities: {
      models: [],
      agents: [],
      efforts: ["low", "medium", "high", "xhigh", "max"],
      modes: ["default", "accept-edits", "auto", "plan"],
      timeouts: ["1m", "2m", "5m", "10m", "20m"],
    },
    defaults: {},
    surface_overrides: {},
    coach_conversation_id: "",
  };
  const agyDrawerOpen = { coach_chat: false, studio: false, sprint_actions: false, cleaner: false };
  const checklistExpanded = { today: new Set(), gates: new Set() };
  let cachedTodayTasks = [];
  let cachedPhaseGates = [];

  function formatMetaParts(meta) {
    if (!meta || typeof meta !== "object") return [];
    const parts = [];
    if (meta.model) parts.push(meta.model);
    if (meta.effort) parts.push(`effort: ${meta.effort}`);
    if (meta.agent) parts.push(`agent: ${meta.agent}`);
    if (meta.mode && meta.mode !== "default") parts.push(`mode: ${meta.mode}`);
    if (typeof meta.duration_seconds === "number") parts.push(`${meta.duration_seconds.toFixed(1)}s`);
    if (meta.usage && typeof meta.usage.total_tokens === "number") {
      parts.push(`${meta.usage.total_tokens.toLocaleString()} tok`);
    }
    return parts;
  }

  function renderMetaChips(meta) {
    const parts = formatMetaParts(meta);
    if (!parts.length) return null;
    return el("div", { class: "chat-meta-chips" }, parts.map((p) => el("span", { class: "meta-chip", text: p })));
  }

  function updateLastMetaPill(selector, meta) {
    const pill = $(selector);
    if (!pill) return;
    const parts = formatMetaParts(meta);
    if (!parts.length) {
      pill.classList.add("hidden");
      pill.textContent = "";
      return;
    }
    pill.textContent = `Last run: ${parts.join(" · ")}`;
    pill.classList.remove("hidden");
  }

  function updateCoachConvLabel() {
    const lbl = $("#coach-conv-label");
    if (!lbl) return;
    const cid = agyState.coach_conversation_id;
    lbl.textContent = cid ? `conv: ${cid.slice(0, 12)}…` : "Uses voice.md & sprint.md";
  }

  async function loadAgyOptions(refresh = false) {
    try {
      const res = await api(`/api/agy/options${refresh ? "?refresh=1" : ""}`);
      agyState = res;
      renderAllAgyBars();
      syncSettingsAgyControls();
      updateCoachConvLabel();
    } catch (e) {
      // Keep UI usable offline if endpoint fails temporarily
    }
  }

  function surfaceHasOverrides(surf) {
    const s = (agyState.surface_overrides && agyState.surface_overrides[surf]) || {};
    return Boolean(s.model || s.effort || s.agent || s.mode || s.timeout || s.sandbox || s.disable_slash_commands);
  }

  function activeAdvancedCount(surf) {
    const s = (agyState.surface_overrides && agyState.surface_overrides[surf]) || {};
    return [s.agent, s.mode, s.timeout, s.sandbox, s.disable_slash_commands].filter(Boolean).length;
  }

  async function saveSurfaceOptions(surf, options, extra = {}) {
    try {
      const res = await api("/api/agy/surface-options", {
        method: "PUT",
        body: JSON.stringify({ surface: surf, options, ...extra }),
      });
      agyState.defaults = res.defaults;
      agyState.surface_overrides = res.surface_overrides;
      renderAllAgyBars();
      syncSettingsAgyControls();
      if (extra.reset) showToast(`Reset ${surf} to global defaults`);
      else if (extra.save_as_default) showToast("Saved options as global defaults");
    } catch (e) {
      showToast(e.message, true);
    }
  }

  function renderAgyBar(surfaceKey, mountSelector, { showSessionControls = false } = {}) {
    const mount = $(mountSelector);
    if (!mount) return;
    mount.textContent = "";

    const d = agyState.defaults || {};
    const s = (agyState.surface_overrides && agyState.surface_overrides[surfaceKey]) || {};
    const caps = agyState.capabilities || {};
    const models = caps.models || [];
    const agents = caps.agents || [];
    const efforts = caps.efforts || ["low", "medium", "high", "xhigh", "max"];
    const modes = caps.modes || ["default", "accept-edits", "auto", "plan"];
    const timeouts = caps.timeouts || ["1m", "2m", "5m", "10m", "20m"];

    const effModel = s.model || d.agy_model || "";
    const modelObj = models.find((m) => m.slug === effModel);
    const fixedEffort = Boolean(modelObj && modelObj.fixed_effort);
    const fallbackEffort = surfaceKey === "cleaner" ? (d.agy_triage_effort || "low") : (d.agy_effort || "CLI");

    const modelCtrl = models.length
      ? el(
          "select",
          {
            "aria-label": "agy model",
            onchange: (ev) => saveSurfaceOptions(surfaceKey, { model: ev.target.value }),
          },
          [
            el("option", { value: "", text: `Inherit (${d.agy_model || "CLI"})`, ...(s.model ? {} : { selected: "selected" }) }),
            ...models.map((m) =>
              el("option", { value: m.slug, text: m.label, ...(s.model === m.slug ? { selected: "selected" } : {}) })
            ),
            ...(s.model && !models.some((m) => m.slug === s.model)
              ? [el("option", { value: s.model, text: s.model, selected: "selected" })]
              : []),
          ]
        )
      : el("input", {
          type: "text",
          value: s.model || "",
          placeholder: `Model (inherit: ${d.agy_model || "CLI"})`,
          "aria-label": "agy model slug",
          onchange: (ev) => saveSurfaceOptions(surfaceKey, { model: ev.target.value.trim() }),
        });

    const effortSel = el(
      "select",
      {
        "aria-label": "agy effort",
        ...(fixedEffort ? { disabled: "disabled", title: "Selected model uses a fixed reasoning budget" } : {}),
        onchange: (ev) => saveSurfaceOptions(surfaceKey, { effort: ev.target.value }),
      },
      [
        el("option", { value: "", text: `Effort: inherit (${fallbackEffort})`, ...(s.effort ? {} : { selected: "selected" }) }),
        ...efforts.map((e) =>
          el("option", { value: e, text: e, ...(s.effort === e ? { selected: "selected" } : {}) })
        ),
      ]
    );

    const rowChildren = [el("span", { class: "agy-bar-label", text: "agy" }), modelCtrl, effortSel];

    if (showSessionControls) {
      const cont = s.continue_session !== false;
      rowChildren.push(
        el("div", { class: "agy-session-group" }, [
          el("button", {
            type: "button",
            class: `btn small ${cont ? "secondary" : "ghost"}`,
            text: cont ? "● Continue" : "○ Stateless",
            onclick: () => saveSurfaceOptions(surfaceKey, { continue_session: !cont }),
          }),
          el("button", {
            type: "button",
            class: "btn small secondary",
            text: "New chat",
            onclick: async () => {
              try {
                await api("/api/coach/chat/reset", { method: "POST", body: JSON.stringify({ clear_history: false }) });
                agyState.coach_conversation_id = "";
                updateCoachConvLabel();
                showToast("Started a new Coach Chat session");
              } catch (e) {
                showToast(e.message, true);
              }
            },
          }),
        ])
      );
    }

    const advCount = activeAdvancedCount(surfaceKey);
    const isOpen = Boolean(agyDrawerOpen[surfaceKey]);
    const moreBtn = el(
      "button",
      {
        type: "button",
        class: "btn small secondary agy-bar-spacer",
        "aria-expanded": isOpen ? "true" : "false",
        onclick: () => {
          agyDrawerOpen[surfaceKey] = !isOpen;
          renderAgyBar(surfaceKey, mountSelector, { showSessionControls });
        },
      },
      [
        "More options",
        advCount ? el("span", { class: "agy-count-badge", text: String(advCount) }) : null,
        isOpen ? " ▴" : " ▾",
      ]
    );

    const custom = surfaceHasOverrides(surfaceKey);
    rowChildren.push(
      moreBtn,
      el("span", { class: `badge ${custom ? "accent" : ""}`, text: custom ? "Sticky override" : "Using defaults" })
    );

    const barChildren = [el("div", { class: "agy-bar-row" }, rowChildren)];

    if (isOpen) {
      const agentField = agents.length
        ? el(
            "select",
            { onchange: (ev) => saveSurfaceOptions(surfaceKey, { agent: ev.target.value }) },
            [
              el("option", { value: "", text: `Inherit (${d.agy_agent || "default"})`, ...(s.agent ? {} : { selected: "selected" }) }),
              ...agents.map((a) =>
                el("option", { value: a.name, text: a.name, ...(s.agent === a.name ? { selected: "selected" } : {}) })
              ),
            ]
          )
        : el("input", {
            type: "text",
            value: s.agent || "",
            placeholder: d.agy_agent || "Default agent",
            onchange: (ev) => saveSurfaceOptions(surfaceKey, { agent: ev.target.value.trim() }),
          });

      const modeSel = el(
        "select",
        { onchange: (ev) => saveSurfaceOptions(surfaceKey, { mode: ev.target.value }) },
        [
          el("option", { value: "", text: `Inherit (${d.agy_mode || "default"})`, ...(s.mode ? {} : { selected: "selected" }) }),
          ...modes.map((m) =>
            el("option", { value: m, text: m, ...(s.mode === m ? { selected: "selected" } : {}) })
          ),
        ]
      );

      const timeoutSel = el(
        "select",
        { onchange: (ev) => saveSurfaceOptions(surfaceKey, { timeout: ev.target.value }) },
        [
          el("option", { value: "", text: `Inherit (${d.agy_timeout || "none"})`, ...(s.timeout ? {} : { selected: "selected" }) }),
          ...timeouts.map((t) =>
            el("option", { value: t, text: t, ...(s.timeout === t ? { selected: "selected" } : {}) })
          ),
        ]
      );

      barChildren.push(
        el("div", { class: "agy-drawer" }, [
          el("label", { class: "agy-field" }, [el("span", { text: "Agent (--agent)" }), agentField]),
          el("label", { class: "agy-field" }, [el("span", { text: "Mode (--mode)" }), modeSel]),
          el("label", { class: "agy-field" }, [el("span", { text: "Timeout (--print-timeout)" }), timeoutSel]),
          el("label", { class: "toggle-label" }, [
            el("input", {
              type: "checkbox",
              ...(s.sandbox ? { checked: "checked" } : {}),
              onchange: (ev) => saveSurfaceOptions(surfaceKey, { sandbox: ev.target.checked }),
            }),
            "OS Sandbox (--sandbox)",
          ]),
          el("label", { class: "toggle-label" }, [
            el("input", {
              type: "checkbox",
              ...(s.disable_slash_commands ? { checked: "checked" } : {}),
              onchange: (ev) => saveSurfaceOptions(surfaceKey, { disable_slash_commands: ev.target.checked }),
            }),
            "Disable slash commands",
          ]),
          el("div", { class: "agy-drawer-actions" }, [
            el("button", {
              type: "button",
              class: "btn small ghost",
              text: "Reset to default",
              onclick: () => saveSurfaceOptions(surfaceKey, {}, { reset: true }),
            }),
            el("button", {
              type: "button",
              class: "btn small primary",
              text: "Save as default",
              onclick: () => saveSurfaceOptions(surfaceKey, {}, { save_as_default: true }),
            }),
          ]),
        ])
      );
    }

    mount.appendChild(el("div", { class: "agy-bar" }, barChildren));
  }

  function renderAllAgyBars() {
    renderAgyBar("coach_chat", "#agy-bar-coach", { showSessionControls: true });
    renderAgyBar("sprint_actions", "#agy-bar-sprint");
    renderAgyBar("studio", "#agy-bar-studio");
    renderAgyBar("cleaner", "#agy-bar-cleaner");
  }

  function syncSettingsAgyControls() {
    const sel = $("#set-agy-model-select");
    const customInput = $("#set-agy-model");
    if (!sel || !customInput) return;
    const d = agyState.defaults || {};
    const models = (agyState.capabilities && agyState.capabilities.models) || [];
    const curModel = d.agy_model || "";

    sel.textContent = "";
    sel.appendChild(el("option", { value: "", text: "Default (CLI)" }));
    for (const m of models) {
      sel.appendChild(el("option", { value: m.slug, text: m.label }));
    }
    sel.appendChild(el("option", { value: "__custom__", text: "Custom slug..." }));

    if (!curModel) {
      sel.value = "";
      customInput.classList.add("hidden");
      customInput.value = "";
    } else if (models.some((m) => m.slug === curModel)) {
      sel.value = curModel;
      customInput.classList.add("hidden");
      customInput.value = curModel;
    } else {
      sel.value = "__custom__";
      customInput.classList.remove("hidden");
      customInput.value = curModel;
    }

    const agentSel = $("#set-agy-agent");
    if (agentSel) {
      const agents = (agyState.capabilities && agyState.capabilities.agents) || [];
      agentSel.textContent = "";
      agentSel.appendChild(el("option", { value: "", text: "Default agent" }));
      for (const a of agents) {
        agentSel.appendChild(el("option", { value: a.name, text: a.name }));
      }
      const curAgent = d.agy_agent || "";
      if (curAgent && !agents.some((a) => a.name === curAgent)) {
        agentSel.appendChild(el("option", { value: curAgent, text: curAgent }));
      }
      agentSel.value = curAgent;
    }

    if ($("#set-agy-effort")) $("#set-agy-effort").value = d.agy_effort || "";
    if ($("#set-triage-effort")) $("#set-triage-effort").value = d.agy_triage_effort || "low";
    if ($("#set-agy-mode")) $("#set-agy-mode").value = d.agy_mode || "";
    if ($("#set-agy-timeout")) $("#set-agy-timeout").value = d.agy_timeout || "";
    if ($("#set-agy-sandbox")) $("#set-agy-sandbox").checked = Boolean(d.agy_sandbox);
    if ($("#set-agy-disable-slash")) $("#set-agy-disable-slash").checked = Boolean(d.agy_disable_slash_commands);
  }

  function showToast(msg, isError = false) {
    const el = $("#toast");
    el.textContent = msg;
    el.style.borderColor = isError ? "var(--red)" : "var(--accent)";
    el.classList.remove("hidden");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.add("hidden"), 3200);
  }

  // Only link to https:// X/Twitter URLs (rejects javascript:, data:, third-party hosts).
  const SAFE_X_HOSTS = ["x.com", "www.x.com", "twitter.com", "www.twitter.com", "mobile.twitter.com"];
  function safeXUrl(raw) {
    if (!raw) return "";
    try {
      const u = new URL(String(raw));
      if (u.protocol !== "https:" || !SAFE_X_HOSTS.includes(u.hostname) || u.username || u.password || u.port) {
        return "";
      }
      return u.href;
    } catch (_e) {
      return "";
    }
  }

  function el(tag, attrs = {}, children = []) {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (k === "class") node.className = v;
      else if (k === "text") node.textContent = String(v);
      else if (k.startsWith("on") && typeof v === "function") node.addEventListener(k.slice(2), v);
      else if (v !== undefined && v !== null) node.setAttribute(k, String(v));
    }
    for (const child of children) {
      if (typeof child === "string") node.appendChild(document.createTextNode(child));
      else if (child) node.appendChild(child);
    }
    return node;
  }

  async function api(url, opts = {}) {
    const headers = Object.assign({ "Content-Type": "application/json" }, opts.headers || {});
    const res = await fetch(url, { credentials: "same-origin", ...opts, headers });
    if (res.status === 401 && url !== "/api/auth/login") {
      $("#auth-modal").classList.remove("hidden");
      throw new Error("Authentication required");
    }
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
    return data;
  }

  async function streamSSE(url, body, handlers) {
    const res = await fetch(url, {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (res.status === 401) {
      $("#auth-modal").classList.remove("hidden");
      throw new Error("Authentication required");
    }
    if (!res.ok) {
      const errData = await res.json().catch(() => ({}));
      throw new Error(errData.error || `HTTP ${res.status}`);
    }
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const parts = buffer.split("\n\n");
      buffer = parts.pop() || "";
      for (const chunk of parts) {
        let ev = "message";
        let dataLine = "";
        for (const ln of chunk.split("\n")) {
          if (ln.startsWith("event:")) ev = ln.slice(6).trim();
          else if (ln.startsWith("data:")) dataLine += ln.slice(5).trim();
        }
        if (!dataLine) continue;
        const parsed = JSON.parse(dataLine);
        if (handlers[ev]) handlers[ev](parsed);
      }
    }
  }

  function switchTab(tabName) {
    $$(".nav-btn").forEach((b) => b.classList.toggle("active", b.dataset.tab === tabName));
    $$(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === `tab-${tabName}`));
    if (tabName === "sprint") loadSprintTab();
    if (tabName === "studio") loadDrafts();
    if (tabName === "cleaner") loadCleaner();
    if (tabName === "settings") loadSettingsTab();
  }

  function renderSCurve(sprints, snapshots) {
    const box = $("#scurve-chart");
    box.textContent = "";
    if (!sprints || !sprints.length) return;
    const w = 520, h = 190, padL = 44, padR = 14, padT = 14, padB = 26;
    const maxY = Math.max(
      ...sprints.map((s) => s.target_followers),
      ...(snapshots || []).map((s) => s.followers),
      100
    );
    const xAt = (i) => padL + (i / Math.max(1, sprints.length - 1)) * (w - padL - padR);
    const yAt = (val) => h - padB - (val / maxY) * (h - padT - padB);

    const svgNS = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(svgNS, "svg");
    svg.setAttribute("viewBox", `0 0 ${w} ${h}`);

    // Grid lines
    [0, 0.25, 0.5, 0.75, 1].forEach((f) => {
      const y = yAt(maxY * f);
      const line = document.createElementNS(svgNS, "line");
      line.setAttribute("x1", padL);
      line.setAttribute("x2", w - padR);
      line.setAttribute("y1", y);
      line.setAttribute("y2", y);
      line.setAttribute("stroke", "#253142");
      line.setAttribute("stroke-dasharray", f === 0 ? "" : "3 3");
      svg.appendChild(line);

      const lbl = document.createElementNS(svgNS, "text");
      lbl.setAttribute("x", padL - 6);
      lbl.setAttribute("y", y + 4);
      lbl.setAttribute("text-anchor", "end");
      lbl.setAttribute("fill", "#8b9bb0");
      lbl.setAttribute("font-size", "10");
      lbl.textContent = Math.round(maxY * f).toLocaleString();
      svg.appendChild(lbl);
    });

    // Target S-curve
    const targetPath = sprints
      .map((s, i) => `${i === 0 ? "M" : "L"}${xAt(i).toFixed(1)},${yAt(s.target_followers).toFixed(1)}`)
      .join(" ");
    const tLine = document.createElementNS(svgNS, "path");
    tLine.setAttribute("d", targetPath);
    tLine.setAttribute("fill", "none");
    tLine.setAttribute("stroke", "#38bdf8");
    tLine.setAttribute("stroke-width", "2.5");
    svg.appendChild(tLine);

    // Actual snapshots
    if (snapshots && snapshots.length) {
      const startDate = new Date(sprints[0].start_date).getTime();
      const endDate = new Date(sprints[sprints.length - 1].end_date).getTime();
      const span = Math.max(1, endDate - startDate);
      snapshots.forEach((snap) => {
        const dt = new Date(snap.date).getTime();
        const frac = Math.max(0, Math.min(1, (dt - startDate) / span));
        const cx = padL + frac * (w - padL - padR);
        const cy = yAt(snap.followers);
        const dot = document.createElementNS(svgNS, "circle");
        dot.setAttribute("cx", cx.toFixed(1));
        dot.setAttribute("cy", cy.toFixed(1));
        dot.setAttribute("r", "4.5");
        dot.setAttribute("fill", "#22c55e");
        svg.appendChild(dot);
      });
    }
    box.appendChild(svg);
  }

  async function loadDashboard() {
    const data = await api("/api/dashboard");
    cachedDashboard = data;
    const sp = data.active_sprint;
    const pace = data.pace;

    $("#today-title").textContent = sp.title;
    $("#today-subtitle").textContent = `Phase ${data.phase.phase}: ${data.phase.name} · ${data.positioning_spine || "Set your positioning in Voice & Audit"}`;
    $("#streak-badge").textContent = `${data.streak}d streak`;
    const paceBadge = $("#pace-badge");
    paceBadge.textContent = pace.status;
    paceBadge.className = `badge ${pace.status === "AHEAD" ? "green" : pace.status === "BEHIND" ? "red" : "accent"}`;

    $("#stat-followers").textContent = pace.current_followers.toLocaleString();
    $("#stat-goal").textContent = `/ ${pace.target_followers.toLocaleString()} goal`;
    $("#stat-expected").textContent = pace.expected_followers.toLocaleString();
    $("#stat-delta").textContent = `${pace.delta >= 0 ? "+" : ""}${pace.delta} vs sprint target`;
    $("#stat-req-wk").textContent = pace.required_per_week.toLocaleString();
    $("#stat-weeks-left").textContent = `${pace.weeks_left} weeks left`;
    $("#stat-clean-rem").textContent = data.cleaner.remaining_today;
    $("#stat-clean-sub").textContent = `${data.cleaner.unfollowed_today} / ${data.cleaner.daily_cap} done today`;
    $("#progress-pct").textContent = `${pace.progress_pct}%`;

    renderTodayTasks(data.today_tasks);
    renderSCurve(data.sprints, data.snapshots);
  }

  function focusAndScroll(selector) {
    const node = $(selector);
    if (!node) return;
    if (typeof node.scrollIntoView === "function") {
      node.scrollIntoView({ behavior: "smooth", block: "center" });
    }
    if (typeof node.focus === "function") {
      node.focus();
    }
  }

  function runTaskAction(action, coachPrompt = "") {
    const target = action || (coachPrompt ? { tab: "sprint", focus: "chat", prompt: coachPrompt } : null);
    if (!target || !target.tab) return;

    if (target.tab === "studio") {
      const modeSel = $("#studio-mode");
      if (modeSel && target.mode) modeSel.value = target.mode;
      switchTab("studio");
      const editor = $("#studio-editor");
      if (editor && editor.value.trim()) runLint();
      focusAndScroll("#studio-brief");
      return;
    }

    if (target.tab === "cleaner") {
      const bucketSel = $("#cleaner-bucket-filter");
      if (bucketSel) bucketSel.value = target.bucket || "ALL";
      switchTab("cleaner");
      focusAndScroll(target.focus === "import" ? "#archive-file-input" : "#cleaner-batch");
      return;
    }

    if (target.tab === "settings") {
      const fileSel = $("#state-file-select");
      if (fileSel && target.file) fileSel.value = target.file;
      switchTab("settings");
      focusAndScroll(target.focus === "audit" ? "#audit-file-input" : "#state-file-editor");
      return;
    }

    if (target.tab === "today") {
      switchTab("today");
      if (target.focus === "followers") {
        focusAndScroll("#input-followers");
      }
      return;
    }

    if (target.tab === "sprint") {
      switchTab("sprint");
      const prompt = target.prompt || coachPrompt || "";
      if (prompt) {
        const input = $("#chat-input");
        if (input) input.value = prompt;
        focusAndScroll("#chat-input");
        showToast("Pre-filled Coach Chat — review and press Send");
      }
    }
  }

  function renderChecklist(cfg) {
    const ul = $(cfg.listSelector);
    if (!ul) return;
    ul.textContent = "";

    const items = Array.isArray(cfg.items) ? cfg.items : [];
    const expSet = checklistExpanded[cfg.stateKey];
    const doneCnt = items.filter((it) => it.done).length;
    const progressEl = $(cfg.progressSelector);
    if (progressEl) progressEl.textContent = `${doneCnt}/${items.length} done`;

    const toggleAllBtn = $(cfg.toggleAllSelector);
    const guideKeys = items.filter((it) => it.guide).map((it) => cfg.getKey(it));
    if (toggleAllBtn) {
      if (!guideKeys.length) {
        toggleAllBtn.classList.add("hidden");
        toggleAllBtn.onclick = null;
      } else {
        const allOpen = guideKeys.every((k) => expSet.has(k));
        toggleAllBtn.classList.remove("hidden");
        toggleAllBtn.textContent = allOpen ? "Collapse all" : "Expand all";
        toggleAllBtn.onclick = () => {
          if (allOpen) expSet.clear();
          else guideKeys.forEach((k) => expSet.add(k));
          renderChecklist(cfg);
        };
      }
    }

    if (!items.length) {
      ul.appendChild(el("li", { class: "checklist-empty", text: cfg.emptyText }));
      return;
    }

    for (const item of items) {
      const key = cfg.getKey(item);
      const guide = item.guide || null;
      const isOpen = Boolean(guide && expSet.has(key));
      const guideId = `guide-${cfg.stateKey}-${key}`;
      const metaText = cfg.getMeta ? cfg.getMeta(item) : "";

      const cb = el("input", {
        type: "checkbox",
        "aria-label": `Mark "${item.label}" done`,
        ...(item.done ? { checked: "checked" } : {}),
        onchange: async () => {
          const nextDone = cb.checked;
          if (nextDone) expSet.delete(key);
          try {
            await cfg.onToggle(item, nextDone, cb);
          } catch (e) {
            cb.checked = !nextDone;
            showToast(e.message, true);
          }
        },
      });

      const rightChildren = [];
      if (metaText) rightChildren.push(el("span", { class: "task-meta", text: metaText }));
      if (guide) {
        rightChildren.push(
          el("span", { class: "task-guide-chip", text: isOpen ? "Hide ▴" : "Guide ▾" })
        );
      }

      const rowBody = guide
        ? el(
            "button",
            {
              type: "button",
              class: "task-toggle",
              "aria-expanded": isOpen ? "true" : "false",
              "aria-controls": guideId,
              onclick: () => {
                if (expSet.has(key)) expSet.delete(key);
                else expSet.add(key);
                renderChecklist(cfg);
              },
            },
            [
              el("span", { class: "task-text", text: item.label }),
              el("span", { class: "task-row-right" }, rightChildren),
            ]
          )
        : el("div", { class: "task-toggle" }, [
            el("span", { class: "task-text", text: item.label }),
            rightChildren.length ? el("span", { class: "task-row-right" }, rightChildren) : null,
          ]);

      const liChildren = [el("div", { class: "task-row" }, [cb, rowBody])];

      if (isOpen && guide) {
        const panelChildren = [];
        if (guide.goal) {
          panelChildren.push(
            el("div", { class: "task-guide-goal" }, [el("strong", { text: "Goal:" }), guide.goal])
          );
        }
        if (Array.isArray(guide.steps) && guide.steps.length) {
          panelChildren.push(
            el("div", {}, [
              el("div", { class: "task-guide-heading", text: "How to do it" }),
              el(
                "ol",
                { class: "task-guide-steps" },
                guide.steps.map((step) => el("li", { text: step }))
              ),
            ])
          );
        }
        if (guide.ready_when) {
          panelChildren.push(
            el("div", { class: "task-ready-box" }, [
              el("span", { class: "task-ready-check", text: "✓" }),
              el("span", {}, [el("strong", { text: "Ready to check when:" }), guide.ready_when]),
            ])
          );
        }

        const actionButtons = [];
        const primaryAction = guide.action || null;
        if (primaryAction && primaryAction.label) {
          actionButtons.push(
            el("button", {
              type: "button",
              class: "btn small primary",
              text: primaryAction.label,
              onclick: () => runTaskAction(primaryAction, guide.coach_prompt || ""),
            })
          );
        }
        const primaryIsChat = Boolean(
          primaryAction && primaryAction.tab === "sprint" && primaryAction.focus === "chat"
        );
        if (guide.coach_prompt && !primaryIsChat) {
          actionButtons.push(
            el("button", {
              type: "button",
              class: "btn small secondary",
              text: "Ask Coach",
              onclick: () => runTaskAction(null, guide.coach_prompt),
            })
          );
        }
        if (actionButtons.length) {
          panelChildren.push(el("div", { class: "task-actions" }, actionButtons));
        }

        liChildren.push(el("div", { id: guideId, class: "task-guide" }, panelChildren));
      }

      const liClasses = [];
      if (item.done) liClasses.push("done");
      if (isOpen) liClasses.push("expanded");
      ul.appendChild(el("li", { class: liClasses.join(" ") }, liChildren));
    }
  }

  function renderTodayTasks(tasks) {
    cachedTodayTasks = Array.isArray(tasks) ? tasks : [];
    renderChecklist({
      listSelector: "#today-tasks",
      progressSelector: "#today-progress",
      toggleAllSelector: "#btn-today-toggle-all",
      stateKey: "today",
      items: cachedTodayTasks,
      getKey: (t) => t.task_key,
      getMeta: (t) => `${t.minutes}m`,
      emptyText: "No daily tasks scheduled for today.",
      onToggle: async (t, nextDone) => {
        const res = await api("/api/today/toggle", {
          method: "POST",
          body: JSON.stringify({ task_key: t.task_key, done: nextDone }),
        });
        renderTodayTasks(res.tasks);
        $("#streak-badge").textContent = `${res.streak}d streak`;
      },
    });
  }

  function renderPhaseGates(gates) {
    cachedPhaseGates = Array.isArray(gates) ? gates : [];
    renderChecklist({
      listSelector: "#phase-gates",
      progressSelector: "#gates-progress",
      toggleAllSelector: "#btn-gates-toggle-all",
      stateKey: "gates",
      items: cachedPhaseGates,
      getKey: (g) => g.gate_key,
      getMeta: () => "",
      emptyText: "No phase gates configured for this phase.",
      onToggle: async (g, nextDone) => {
        const res = await api("/api/sprints/gate", {
          method: "POST",
          body: JSON.stringify({ gate_key: g.gate_key, done: nextDone }),
        });
        const updated = res && res.gate ? res.gate : { ...g, done: nextDone };
        cachedPhaseGates = cachedPhaseGates.map((item) =>
          item.gate_key === g.gate_key ? { ...item, ...updated, done: Boolean(updated.done) } : item
        );
        renderPhaseGates(cachedPhaseGates);
        showToast("Phase gate updated");
      },
    });
  }

  async function loadSprintTab() {
    const [dash, road, chat] = await Promise.all([
      api("/api/dashboard"),
      api("/api/sprints"),
      api("/api/coach/chat"),
    ]);
    cachedDashboard = dash;
    const sp = dash.active_sprint;
    $("#sprint-active-title").textContent = sp.title;
    $("#sprint-dates").textContent = `${sp.start_date} → ${sp.end_date}`;
    $("#sprint-phase-summary").textContent = dash.phase.summary;
    $("#sprint-plan-md").textContent = sp.plan_md || "No sprint plan generated yet.";
    $("#sprint-retro-md").textContent = sp.retro_md || "No sprint retro logged yet.";

    renderPhaseGates(dash.phase_gates);

    const rGrid = $("#roadmap-grid");
    rGrid.textContent = "";
    for (const s of road.sprints) {
      rGrid.appendChild(
        el("div", { class: `sprint-tile ${s.status}` }, [
          el("div", { class: "stat-label", text: `Phase ${s.phase} · ${s.status}` }),
          el("strong", { text: `Sprint ${s.number}` }),
          el("div", { class: "muted", text: `${s.start_date}` }),
          el("div", { text: `Target: ${s.target_followers.toLocaleString()}` }),
        ])
      );
    }

    const cLog = $("#chat-log");
    cLog.textContent = "";
    if (typeof chat.coach_conversation_id === "string") {
      agyState.coach_conversation_id = chat.coach_conversation_id;
      updateCoachConvLabel();
    }
    for (const m of chat.messages) {
      const bubble = el("div", { class: `chat-msg ${m.role}` }, [
        el("div", { text: m.content }),
        m.role === "assistant" ? renderMetaChips(m.meta) : null,
      ]);
      cLog.appendChild(bubble);
    }
    cLog.scrollTop = cLog.scrollHeight;
  }

  async function runLint() {
    const text = $("#studio-editor").value;
    const mode = $("#studio-mode").value;
    const premium = $("#studio-premium").checked;
    try {
      const res = await api("/api/studio/lint", {
        method: "POST",
        body: JSON.stringify({ text, mode, premium }),
      });
      const cnt = premium ? res.count_premium : res.count_standard;
      const limit = premium ? 25000 : 280;
      const weighted = cnt.weighted || 0;
      $("#lint-count-label").textContent = `${weighted} / ${limit} weighted chars`;
      const pct = Math.min(100, (weighted / (premium ? Math.max(280, Math.min(limit, 2800)) : 280)) * 100);
      const bar = $("#lint-count-bar");
      bar.style.width = `${pct}%`;
      bar.className = `meter-fill ${!cnt.fits ? "over" : weighted > 260 && !premium ? "warn" : ""}`;
      const badge = $("#lint-fits-badge");
      badge.textContent = cnt.fits ? "FITS" : "OVER";
      badge.className = `badge ${cnt.fits ? "green" : "red"}`;
      $("#lint-fold-note").textContent =
        premium && cnt.fold ? `X Premium "Show more" fold around weighted char ${cnt.fold}.` : "";

      $("#lint-hook-score").textContent = res.hook && res.hook.score !== undefined ? `${res.hook.score}` : "—";
      $("#lint-hook-formula").textContent = res.hook ? res.hook.formula || res.hook.verdict : "";
      $("#lint-human-score").textContent =
        res.detect && res.detect.human_score !== null ? `${res.detect.human_score}` : "—";
      $("#lint-human-verdict").textContent = res.detect ? res.detect.verdict || "" : "";

      lastHumanizedText = (res.humanized && res.humanized.text) || text;
      const flags = [];
      if (res.hook && res.hook.flags) flags.push(...res.hook.flags.map((f) => `Hook: ${f}`));
      if (res.humanized && res.humanized.flags) flags.push(...res.humanized.flags.map((f) => `Style: ${f}`));
      $("#lint-flags").textContent = flags.length ? flags.join("\n") : "No flags.";

      const tPrev = $("#lint-thread-preview");
      if (mode === "thread" && res.thread && res.thread.posts && res.thread.posts.length) {
        tPrev.classList.remove("hidden");
        tPrev.textContent = "";
        for (const p of res.thread.posts) {
          tPrev.appendChild(el("div", { class: "thread-post", text: `[${p.weighted}w] ${p.text}` }));
        }
      } else {
        tPrev.classList.add("hidden");
      }
    } catch (e) {
      showToast(e.message, true);
    }
  }

  async function loadDrafts() {
    const res = await api("/api/drafts");
    const box = $("#drafts-list");
    box.textContent = "";
    if (!res.drafts.length) {
      box.appendChild(el("div", { class: "muted", text: "No saved drafts yet." }));
      return;
    }
    for (const d of res.drafts) {
      const actions = [];
      if (d.status !== "posted") {
        actions.push(
          el("button", {
            class: "btn small primary",
            text: "Mark Posted",
            onclick: async () => {
              await api(`/api/drafts/${d.id}/posted`, { method: "POST" });
              showToast("Logged to log.md & checked daily post!");
              loadDrafts();
              loadDashboard();
            },
          })
        );
      }
      actions.push(
        el("button", {
          class: "btn small danger",
          text: "Delete",
          onclick: async () => {
            await api(`/api/drafts/${d.id}`, { method: "DELETE" });
            loadDrafts();
          },
        })
      );
      box.appendChild(
        el("div", { class: "item-card" }, [
          el("div", { class: "item-head" }, [
            el("div", {}, [
              el("span", { class: `badge ${d.status === "posted" ? "green" : "accent"}`, text: d.status.toUpperCase() }),
              " ",
              el("strong", { text: `${d.mode} · ${d.topic || "untitled"}` }),
            ]),
            el("div", { class: "btn-row" }, actions),
          ]),
          el("div", { class: "item-body", text: d.content }),
        ])
      );
    }
  }

  function renderAccountCard(acc) {
    const bucketCls =
      acc.bucket === "VIP_ENGAGE"
        ? "green"
        : acc.bucket === "UNFOLLOW"
        ? "red"
        : acc.bucket === "MUTE"
        ? "amber"
        : "accent";
    const label = acc.handle ? `@${acc.handle}` : `id:${acc.account_id}`;
    const btnAct = (txt, payload, cls = "btn small secondary") =>
      el("button", {
        class: cls,
        text: txt,
        onclick: async () => {
          await api("/api/cleaner/action", { method: "POST", body: JSON.stringify({ id: acc.id, ...payload }) });
          showToast(`Updated ${label}`);
          loadCleaner();
        },
      });
    const btns = [];
    const profileHref = safeXUrl(acc.profile_url);
    if (profileHref) {
      btns.push(
        el("a", {
          href: profileHref,
          target: "_blank",
          rel: "noopener noreferrer",
          class: "btn small secondary",
          text: "Open on X",
        })
      );
    }
    if (acc.status === "active") {
      btns.push(btnAct("Mark Unfollowed", { status: "unfollowed" }, "btn small danger"));
      btns.push(btnAct("Mute", { status: "muted", bucket: "MUTE" }));
    }
    btns.push(btnAct(acc.protected ? "Unprotect" : "Protect", { protected: !acc.protected }));
    if (acc.bucket !== "VIP_ENGAGE") {
      btns.push(btnAct("VIP", { bucket: "VIP_ENGAGE" }));
    }
    return el("div", { class: "item-card" }, [
      el("div", { class: "item-head" }, [
        el("div", { class: "pill-row" }, [
          el("strong", { text: label }),
          el("span", { class: `badge ${bucketCls}`, text: acc.bucket }),
          acc.score !== null ? el("span", { class: "muted small-text", text: `${acc.score}/100` }) : null,
          acc.protected ? el("span", { class: "badge green", text: "PROTECTED" }) : null,
          acc.status !== "active" ? el("span", { class: "badge", text: acc.status }) : null,
        ]),
        el("div", { class: "btn-row" }, btns),
      ]),
      acc.bio || acc.rationale
        ? el("div", { class: "item-body", text: `${acc.bio ? acc.bio + "\n" : ""}${acc.rationale || ""}` })
        : null,
    ]);
  }

  async function loadCleaner() {
    const bucket = $("#cleaner-bucket-filter").value;
    const search = $("#cleaner-search").value.trim();
    const qs = new URLSearchParams({ bucket, search, limit: "100" });
    const res = await api(`/api/cleaner/accounts?${qs.toString()}`);
    const s = res.summary;
    const b = res.daily_batch;
    $("#cleaner-cap-label").textContent = `${b.unfollowed_today} / ${b.daily_cap} done today (${b.remaining_today} left)`;

    const batchBox = $("#cleaner-batch");
    batchBox.textContent = "";
    if (!b.batch.length) {
      batchBox.appendChild(
        el("div", {
          class: "muted",
          text: b.remaining_today === 0 ? "Daily safe cap reached. Resume tomorrow." : "No UNFOLLOW accounts queued yet.",
        })
      );
    } else {
      b.batch.forEach((acc) => batchBox.appendChild(renderAccountCard(acc)));
    }

    const counts = $("#cleaner-counts");
    counts.textContent = "";
    ["VIP_ENGAGE", "KEEP", "MUTE", "UNFOLLOW", "UNCLASSIFIED"].forEach((k) => {
      counts.appendChild(el("span", { class: "badge", text: `${k}: ${s.buckets[k]}` }));
    });

    const listBox = $("#cleaner-list");
    listBox.textContent = "";
    if (!res.accounts.length) {
      listBox.appendChild(el("div", { class: "muted", text: "No accounts match this filter." }));
    } else {
      res.accounts.forEach((acc) => listBox.appendChild(renderAccountCard(acc)));
    }
  }

  async function loadStateFile() {
    const name = $("#state-file-select").value;
    const res = await api(`/api/state/file?name=${encodeURIComponent(name)}`);
    $("#state-file-editor").value = res.content || "";
  }

  async function loadSettingsTab() {
    await loadStateFile();
    const [setRes, audRes] = await Promise.all([api("/api/settings"), api("/api/audit/latest")]);
    $("#set-target-followers").value = setRes.target_followers;
    $("#set-daily-cap").value = setRes.daily_unfollow_cap;
    agyState.defaults = setRes;
    syncSettingsAgyControls();
    if (audRes.audit) {
      $("#audit-report-box").textContent = JSON.stringify(audRes.audit.report, null, 2);
    }
  }

  function wireEvents() {
    $$(".nav-btn").forEach((btn) => btn.addEventListener("click", () => switchTab(btn.dataset.tab)));

    $("#auth-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        await api("/api/auth/login", {
          method: "POST",
          body: JSON.stringify({ pin: $("#auth-pin-input").value }),
        });
        $("#auth-modal").classList.add("hidden");
        $("#auth-error").classList.add("hidden");
        await boot();
      } catch (err) {
        $("#auth-error").textContent = err.message;
        $("#auth-error").classList.remove("hidden");
      }
    });

    $("#logout-btn").addEventListener("click", async () => {
      await api("/api/auth/logout", { method: "POST" });
      $("#auth-modal").classList.remove("hidden");
    });

    $("#follower-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        await api("/api/followers", {
          method: "POST",
          body: JSON.stringify({
            followers: Number($("#input-followers").value),
            following: $("#input-following").value ? Number($("#input-following").value) : null,
          }),
        });
        showToast("Follower snapshot logged");
        loadDashboard();
      } catch (err) {
        showToast(err.message, true);
      }
    });

    $("#btn-gen-plan").addEventListener("click", async () => {
      showToast("Generating sprint plan via agy...");
      try {
        const res = await api("/api/sprints/generate", { method: "POST" });
        updateLastMetaPill("#sprint-last-meta", res.agy_meta);
        showToast("Sprint plan saved to sprint.md");
        loadSprintTab();
      } catch (err) {
        showToast(err.message, true);
      }
    });

    $("#btn-gen-retro").addEventListener("click", async () => {
      showToast("Running sprint retro via agy...");
      try {
        const res = await api("/api/sprints/retro", { method: "POST" });
        updateLastMetaPill("#sprint-last-meta", res.agy_meta);
        showToast("Sprint retro saved");
        loadSprintTab();
      } catch (err) {
        showToast(err.message, true);
      }
    });

    $("#btn-advance-sprint").addEventListener("click", async () => {
      try {
        const res = await api("/api/sprints/advance", { method: "POST", body: JSON.stringify({ force: false }) });
        if (!res.advanced) {
          showToast(res.reason || "Complete phase gates first", true);
        } else {
          showToast(`Advanced to Sprint ${res.active_sprint}`);
          loadSprintTab();
          loadDashboard();
        }
      } catch (err) {
        showToast(err.message, true);
      }
    });

    $("#chat-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const input = $("#chat-input");
      const msg = input.value.trim();
      if (!msg) return;
      input.value = "";
      const cLog = $("#chat-log");
      cLog.appendChild(el("div", { class: "chat-msg user", text: msg }));
      const textNode = el("div", { text: "" });
      const replyNode = el("div", { class: "chat-msg assistant" }, [textNode]);
      cLog.appendChild(replyNode);
      cLog.scrollTop = cLog.scrollHeight;
      try {
        await streamSSE("/api/coach/chat", { message: msg }, {
          delta: (d) => {
            textNode.textContent += d.text;
            cLog.scrollTop = cLog.scrollHeight;
          },
          done: (d) => {
            const chips = renderMetaChips(d.meta);
            if (chips) replyNode.appendChild(chips);
            if (d.meta && d.meta.conversation_id) {
              agyState.coach_conversation_id = d.meta.conversation_id;
              updateCoachConvLabel();
            }
            cLog.scrollTop = cLog.scrollHeight;
          },
          error: (d) => {
            textNode.textContent = `Error: ${d.error}`;
          },
        });
      } catch (err) {
        textNode.textContent = `Error: ${err.message}`;
      }
    });

    ["#studio-editor", "#studio-mode", "#studio-premium"].forEach((s) => {
      $(s).addEventListener("input", () => {
        clearTimeout(lintTimer);
        lintTimer = setTimeout(runLint, 200);
      });
    });

    $("#btn-studio-generate").addEventListener("click", async () => {
      const brief = $("#studio-brief").value.trim();
      const mode = $("#studio-mode").value;
      if (!brief) return showToast("Enter a brief first", true);
      $("#studio-editor").value = "";
      try {
        await streamSSE("/api/studio/draft", { mode, brief }, {
          delta: (d) => {
            $("#studio-editor").value += d.text;
          },
          done: (d) => {
            updateLastMetaPill("#studio-last-meta", d.meta);
            runLint();
          },
          error: (d) => showToast(d.error, true),
        });
      } catch (err) {
        showToast(err.message, true);
      }
    });

    $("#btn-studio-humanize").addEventListener("click", () => {
      if (lastHumanizedText) {
        $("#studio-editor").value = lastHumanizedText;
        runLint();
        showToast("Humanizer applied");
      }
    });

    $("#btn-studio-copy").addEventListener("click", async () => {
      await navigator.clipboard.writeText($("#studio-editor").value);
      showToast("Copied to clipboard");
    });

    $("#btn-studio-open-x").addEventListener("click", () => {
      const txt = $("#studio-editor").value.trim();
      const url = `https://x.com/intent/post?text=${encodeURIComponent(txt)}`;
      window.open(url, "_blank", "noopener,noreferrer");
    });

    $("#btn-studio-save").addEventListener("click", async () => {
      try {
        await api("/api/drafts", {
          method: "POST",
          body: JSON.stringify({
            content: $("#studio-editor").value,
            mode: $("#studio-mode").value,
            topic: $("#studio-topic").value,
            premium: $("#studio-premium").checked,
          }),
        });
        showToast("Draft saved");
        loadDrafts();
      } catch (err) {
        showToast(err.message, true);
      }
    });

    $("#btn-import-archive").addEventListener("click", async () => {
      const file = $("#archive-file-input").files[0];
      if (!file) return showToast("Choose following.js first", true);
      try {
        const text = await file.text();
        const res = await api("/api/cleaner/import-archive", {
          method: "POST",
          body: JSON.stringify({ content: text }),
        });
        showToast(`Imported ${res.inserted} new, updated ${res.updated}`);
        loadCleaner();
      } catch (err) {
        showToast(err.message, true);
      }
    });

    $("#btn-import-paste").addEventListener("click", async () => {
      const text = $("#paste-import-text").value;
      if (!text.trim()) return showToast("Paste following page blocks first", true);
      try {
        const res = await api("/api/cleaner/import-paste", {
          method: "POST",
          body: JSON.stringify({ content: text }),
        });
        $("#paste-import-text").value = "";
        showToast(`Parsed ${res.parsed} (${res.inserted} new, ${res.updated} updated)`);
        loadCleaner();
      } catch (err) {
        showToast(err.message, true);
      }
    });

    $("#btn-clean-offline").addEventListener("click", async () => {
      try {
        const res = await api("/api/cleaner/classify", {
          method: "POST",
          body: JSON.stringify({ mode: "offline" }),
        });
        showToast(`Offline scored ${res.scored} account(s)`);
        loadCleaner();
      } catch (err) {
        showToast(err.message, true);
      }
    });

    $("#btn-clean-ai").addEventListener("click", async () => {
      showToast("Classifying batch via agy...");
      try {
        const res = await api("/api/cleaner/classify", {
          method: "POST",
          body: JSON.stringify({ mode: "ai", limit: 25 }),
        });
        updateLastMetaPill("#cleaner-last-meta", res.agy_meta);
        showToast(`AI classified ${res.applied} account(s)`);
        loadCleaner();
      } catch (err) {
        showToast(err.message, true);
      }
    });

    $("#btn-clean-promote").addEventListener("click", async () => {
      try {
        const res = await api("/api/cleaner/promote-vip", { method: "POST", body: JSON.stringify({ limit: 20 }) });
        showToast(`Promoted ${res.promoted} VIP_ENGAGE accounts into plan.md`);
      } catch (err) {
        showToast(err.message, true);
      }
    });

    $("#cleaner-bucket-filter").addEventListener("change", loadCleaner);
    $("#cleaner-search").addEventListener("input", () => {
      clearTimeout(lintTimer);
      lintTimer = setTimeout(loadCleaner, 250);
    });

    $("#state-file-select").addEventListener("change", loadStateFile);
    $("#btn-save-state-file").addEventListener("click", async () => {
      try {
        await api("/api/state/file", {
          method: "PUT",
          body: JSON.stringify({
            filename: $("#state-file-select").value,
            content: $("#state-file-editor").value,
          }),
        });
        showToast("Saved state file");
      } catch (err) {
        showToast(err.message, true);
      }
    });

    $("#btn-apply-preset").addEventListener("click", async () => {
      try {
        await api("/api/presets/apply", {
          method: "POST",
          body: JSON.stringify({ preset_id: "quant-ai-cs-math", force: true }),
        });
        showToast("Loaded quant-ai-cs-math preset into voice.md");
        loadSettingsTab();
        loadDashboard();
      } catch (err) {
        showToast(err.message, true);
      }
    });

    $("#btn-upload-audit").addEventListener("click", async () => {
      const file = $("#audit-file-input").files[0];
      if (!file) return showToast("Select an Analytics CSV file", true);
      try {
        const content = await file.text();
        const res = await api("/api/audit/upload", {
          method: "POST",
          body: JSON.stringify({ filename: file.name, content }),
        });
        $("#audit-report-box").textContent = JSON.stringify(res.report, null, 2);
        showToast("Audit completed");
      } catch (err) {
        showToast(err.message, true);
      }
    });

    $("#set-agy-model-select").addEventListener("change", (ev) => {
      const customInput = $("#set-agy-model");
      if (ev.target.value === "__custom__") {
        customInput.classList.remove("hidden");
        customInput.focus();
      } else {
        customInput.classList.add("hidden");
        customInput.value = ev.target.value;
      }
    });

    $("#btn-refresh-agy").addEventListener("click", async () => {
      await loadAgyOptions(true);
      const count = (agyState.capabilities && agyState.capabilities.models ? agyState.capabilities.models.length : 0);
      showToast(`Refreshed agy capabilities (${count} models)`);
    });

    $("#settings-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const selVal = $("#set-agy-model-select").value;
        const modelVal = selVal === "__custom__" ? $("#set-agy-model").value.trim() : selVal;
        const updated = await api("/api/settings", {
          method: "PUT",
          body: JSON.stringify({
            target_followers: Number($("#set-target-followers").value),
            daily_unfollow_cap: Number($("#set-daily-cap").value),
            agy_model: modelVal,
            agy_effort: $("#set-agy-effort").value,
            agy_triage_effort: $("#set-triage-effort").value,
            agy_agent: $("#set-agy-agent").value,
            agy_mode: $("#set-agy-mode").value,
            agy_timeout: $("#set-agy-timeout").value,
            agy_sandbox: $("#set-agy-sandbox").checked,
            agy_disable_slash_commands: $("#set-agy-disable-slash").checked,
          }),
        });
        agyState.defaults = updated;
        renderAllAgyBars();
        syncSettingsAgyControls();
        showToast("Settings saved");
        loadDashboard();
      } catch (err) {
        showToast(err.message, true);
      }
    });
  }

  async function boot() {
    if ("serviceWorker" in navigator) {
      navigator.serviceWorker.register("/sw.js").catch(() => {});
    }
    try {
      const health = await api("/api/health");
      const pill = $("#agy-status-pill");
      if (health.agy && health.agy.available) {
        pill.textContent = `agy ready (${health.agy.version})`;
        pill.className = "status-pill ok";
      } else if (health.agy && health.agy.available === null) {
        pill.textContent = "agy status: sign in";
        pill.className = "status-pill warn";
      } else {
        pill.textContent = "agy offline (tools ready)";
        pill.className = "status-pill warn";
      }
      if (health.require_auth) {
        $("#logout-btn").classList.remove("hidden");
        if (!health.authenticated) {
          $("#auth-modal").classList.remove("hidden");
          return;
        }
      }
      await Promise.all([loadDashboard(), loadAgyOptions(false)]);
    } catch (err) {
      showToast(err.message, true);
    }
  }

  wireEvents();
  boot();
})();

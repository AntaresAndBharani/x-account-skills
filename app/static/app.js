(() => {
  "use strict";

  const $ = (sel) => document.querySelector(sel);
  const $$ = (sel) => Array.from(document.querySelectorAll(sel));

  let toastTimer = null;
  let lintTimer = null;
  let lastHumanizedText = "";
  let cachedDashboard = null;

  function showToast(msg, isError = false) {
    const el = $("#toast");
    el.textContent = msg;
    el.style.borderColor = isError ? "var(--red)" : "var(--accent)";
    el.classList.remove("hidden");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.add("hidden"), 3200);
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

  function renderTodayTasks(tasks) {
    const ul = $("#today-tasks");
    ul.textContent = "";
    const doneCnt = tasks.filter((t) => t.done).length;
    $("#today-progress").textContent = `${doneCnt}/${tasks.length} done`;
    for (const t of tasks) {
      const cb = el("input", {
        type: "checkbox",
        ...(t.done ? { checked: "checked" } : {}),
        onchange: async () => {
          try {
            const res = await api("/api/today/toggle", {
              method: "POST",
              body: JSON.stringify({ task_key: t.task_key, done: cb.checked }),
            });
            renderTodayTasks(res.tasks);
            $("#streak-badge").textContent = `${res.streak}d streak`;
          } catch (e) {
            showToast(e.message, true);
          }
        },
      });
      ul.appendChild(
        el("li", { class: t.done ? "done" : "" }, [
          cb,
          el("span", { class: "task-text", text: t.label }),
          el("span", { class: "task-meta", text: `${t.minutes}m` }),
        ])
      );
    }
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

    const gateList = $("#phase-gates");
    gateList.textContent = "";
    for (const g of dash.phase_gates) {
      const cb = el("input", {
        type: "checkbox",
        ...(g.done ? { checked: "checked" } : {}),
        onchange: async () => {
          try {
            await api("/api/sprints/gate", {
              method: "POST",
              body: JSON.stringify({ gate_key: g.gate_key, done: cb.checked }),
            });
            showToast("Phase gate updated");
          } catch (e) {
            showToast(e.message, true);
          }
        },
      });
      gateList.appendChild(
        el("li", { class: g.done ? "done" : "" }, [cb, el("span", { class: "task-text", text: g.label })])
      );
    }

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
    for (const m of chat.messages) {
      cLog.appendChild(el("div", { class: `chat-msg ${m.role}`, text: m.content }));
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
    if (acc.profile_url) {
      btns.push(
        el("a", {
          href: acc.profile_url,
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
    $("#set-agy-model").value = setRes.agy_model || "";
    $("#set-agy-effort").value = setRes.agy_effort || "";
    $("#set-triage-effort").value = setRes.agy_triage_effort || "low";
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
        await api("/api/sprints/generate", { method: "POST" });
        showToast("Sprint plan saved to sprint.md");
        loadSprintTab();
      } catch (err) {
        showToast(err.message, true);
      }
    });

    $("#btn-gen-retro").addEventListener("click", async () => {
      showToast("Running sprint retro via agy...");
      try {
        await api("/api/sprints/retro", { method: "POST" });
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
      const replyNode = el("div", { class: "chat-msg assistant", text: "" });
      cLog.appendChild(replyNode);
      cLog.scrollTop = cLog.scrollHeight;
      try {
        await streamSSE("/api/coach/chat", { message: msg }, {
          delta: (d) => {
            replyNode.textContent += d.text;
            cLog.scrollTop = cLog.scrollHeight;
          },
          error: (d) => {
            replyNode.textContent = `Error: ${d.error}`;
          },
        });
      } catch (err) {
        replyNode.textContent = `Error: ${err.message}`;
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
          done: () => runLint(),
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

    $("#settings-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        await api("/api/settings", {
          method: "PUT",
          body: JSON.stringify({
            target_followers: Number($("#set-target-followers").value),
            daily_unfollow_cap: Number($("#set-daily-cap").value),
            agy_model: $("#set-agy-model").value,
            agy_effort: $("#set-agy-effort").value,
            agy_triage_effort: $("#set-triage-effort").value,
          }),
        });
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
      await loadDashboard();
    } catch (err) {
      showToast(err.message, true);
    }
  }

  wireEvents();
  boot();
})();

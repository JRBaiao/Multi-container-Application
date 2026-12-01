/*
 * TaskFlow dashboard — vanilla JavaScript (no framework).
 *
 * Sections:
 *   1. Constants & element lookups
 *   2. API client
 *   3. DOM & formatting helpers
 *   4. Notifications (toasts)
 *   5. Theme & sidebar
 *   6. Statistics, charts & activity
 *   7. Task table
 *   8. Create / edit / delete
 *   9. Filters, shortcuts & initialisation
 *
 * Security note: user-provided text is always inserted with textContent
 * (never innerHTML), so task titles cannot inject HTML or scripts.
 */
(() => {
  "use strict";

  // ======================================================================
  // 1. Constants & element lookups
  // ======================================================================
  const STATUS_LABELS = { pending: "Pending", in_progress: "In progress", completed: "Completed" };
  const PRIORITY_LABELS = { low: "Low", medium: "Medium", high: "High" };
  const ACTIVITY = {
    created: { icon: "plus", verb: "Created" },
    updated: { icon: "edit", verb: "Updated" },
    status_changed: { icon: "check", verb: "Moved" },
    deleted: { icon: "trash", verb: "Deleted" },
  };
  const TITLE_MAX = 150;
  const DESCRIPTION_MAX = 2000;
  const AUTO_REFRESH_MS = 30000;
  const SVG_NS = "http://www.w3.org/2000/svg";

  const root = document.documentElement;
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
  const desktopQuery = window.matchMedia("(min-width: 1025px)");
  const darkQuery = window.matchMedia("(prefers-color-scheme: dark)");

  const byId = (id) => document.getElementById(id);
  const els = {
    sidebarToggle: byId("sidebarToggle"),
    collapseBtn: byId("collapseBtn"),
    backdrop: byId("sidebarBackdrop"),
    navLinks: document.querySelectorAll(".nav-link"),
    navTaskCount: byId("navTaskCount"),
    systemStatus: byId("systemStatus"),
    systemStatusLabel: byId("systemStatusLabel"),
    todayLabel: byId("todayLabel"),
    search: byId("searchInput"),
    themeToggle: byId("themeToggle"),
    newTaskBtn: byId("newTaskBtn"),
    refreshBtn: byId("refreshBtn"),
    kpiCards: document.querySelectorAll("[data-kpi-filter]"),
    kpiTotal: byId("kpiTotal"),
    kpiTotalMeta: byId("kpiTotalMeta"),
    kpiCompleted: byId("kpiCompleted"),
    kpiCompletedMeta: byId("kpiCompletedMeta"),
    kpiProgress: byId("kpiProgress"),
    kpiPending: byId("kpiPending"),
    kpiPendingMeta: byId("kpiPendingMeta"),
    kpiOverdue: byId("kpiOverdue"),
    kpiOverdueMeta: byId("kpiOverdueMeta"),
    statusCanvas: byId("statusChart"),
    priorityCanvas: byId("priorityChart"),
    activityList: byId("activityList"),
    statusFilter: byId("statusFilter"),
    priorityFilter: byId("priorityFilter"),
    sortSelect: byId("sortSelect"),
    overdueFilter: byId("overdueFilter"),
    taskCountLabel: byId("taskCountLabel"),
    tableBody: byId("taskTableBody"),
    taskModal: byId("taskModal"),
    taskForm: byId("taskForm"),
    taskModalTitle: byId("taskModalTitle"),
    taskModalSubtitle: byId("taskModalSubtitle"),
    taskSubmitBtn: byId("taskSubmitBtn"),
    titleCount: byId("titleCount"),
    descriptionCount: byId("descriptionCount"),
    formError: byId("formError"),
    confirmModal: byId("confirmModal"),
    confirmTaskName: byId("confirmTaskName"),
    confirmDeleteBtn: byId("confirmDeleteBtn"),
    toastRegion: byId("toastRegion"),
  };

  const state = {
    tasks: [],
    filters: { search: "", status: "all", priority: "all", sort: "newest", overdue: false },
    editingId: null,
    deleting: null,
    listController: null,
    signatures: { tasks: null, activity: null },
  };

  // ======================================================================
  // 2. API client
  // ======================================================================
  class ApiError extends Error {
    constructor(message, status, details) {
      super(message);
      this.name = "ApiError";
      this.status = status;
      this.details = details || null;
    }
  }

  async function api(path, { method = "GET", body, signal } = {}) {
    const options = { method, headers: { Accept: "application/json" }, signal };
    if (body !== undefined) {
      options.headers["Content-Type"] = "application/json";
      options.body = JSON.stringify(body);
    }

    let response;
    try {
      response = await fetch(path, options);
    } catch (err) {
      if (err.name === "AbortError") throw err;
      throw new ApiError("Cannot reach the server. Check that the containers are running.", 0);
    }

    let data = null;
    if ((response.headers.get("Content-Type") || "").includes("application/json")) {
      data = await response.json().catch(() => null);
    }
    if (!response.ok) {
      const message = (data && data.error) || `Request failed with status ${response.status}.`;
      throw new ApiError(message, response.status, data && data.details);
    }
    return data;
  }

  // ======================================================================
  // 3. DOM & formatting helpers
  // ======================================================================
  /** Create an element: h("div", { class: "x", text: "hi" }, child1, child2) */
  function h(tag, props = {}, ...children) {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(props)) {
      if (value === null || value === undefined || value === false) continue;
      if (key === "class") node.className = value;
      else if (key === "text") node.textContent = value;
      else if (key === "dataset") Object.assign(node.dataset, value);
      else node.setAttribute(key, value === true ? "" : String(value));
    }
    for (const child of children.flat()) {
      if (child === null || child === undefined || child === false) continue;
      node.append(child instanceof Node ? child : document.createTextNode(String(child)));
    }
    return node;
  }

  function icon(name, className = "icon") {
    const svg = document.createElementNS(SVG_NS, "svg");
    svg.setAttribute("class", className);
    svg.setAttribute("aria-hidden", "true");
    const use = document.createElementNS(SVG_NS, "use");
    use.setAttribute("href", `#i-${name}`);
    svg.append(use);
    return svg;
  }

  function debounce(fn, wait) {
    let timer;
    return (...args) => {
      clearTimeout(timer);
      timer = setTimeout(() => fn(...args), wait);
    };
  }

  function cssVar(name) {
    return getComputedStyle(root).getPropertyValue(name).trim();
  }

  const dateFormat = new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric", year: "numeric" });
  const dateTimeFormat = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });
  const relativeFormat = new Intl.RelativeTimeFormat(undefined, { numeric: "auto" });

  /** "2025-03-14" -> local Date (avoids the UTC off-by-one-day bug). */
  function parseLocalDate(iso) {
    const [year, month, day] = iso.split("-").map(Number);
    return new Date(year, month - 1, day);
  }

  function startOfToday() {
    const today = new Date();
    today.setHours(0, 0, 0, 0);
    return today;
  }

  function timeAgo(iso) {
    const seconds = Math.round((new Date(iso).getTime() - Date.now()) / 1000);
    const abs = Math.abs(seconds);
    if (abs < 45) return "just now";
    const units = [["minute", 60], ["hour", 3600], ["day", 86400], ["week", 604800], ["month", 2592000], ["year", 31536000]];
    let unit = "minute";
    let size = 60;
    for (const [name, secs] of units) {
      if (abs >= secs) {
        unit = name;
        size = secs;
      }
    }
    return relativeFormat.format(Math.round(seconds / size), unit);
  }

  function plural(count, word) {
    return `${count} ${word}${count === 1 ? "" : "s"}`;
  }

  function setLoading(button, loading) {
    button.disabled = loading;
    button.classList.toggle("is-loading", loading);
    button.setAttribute("aria-busy", String(loading));
  }

  const numberAnimations = new WeakMap();
  function animateNumber(el, target) {
    const current = Number.parseInt(el.textContent, 10);
    const from = Number.isFinite(current) ? current : 0;
    cancelAnimationFrame(numberAnimations.get(el));
    if (reduceMotion.matches || from === target) {
      el.textContent = String(target);
      return;
    }
    const start = performance.now();
    const duration = 600;
    const step = (now) => {
      const progress = Math.min(1, (now - start) / duration);
      const eased = 1 - Math.pow(1 - progress, 3);
      el.textContent = String(Math.round(from + (target - from) * eased));
      if (progress < 1) numberAnimations.set(el, requestAnimationFrame(step));
    };
    numberAnimations.set(el, requestAnimationFrame(step));
  }

  // ======================================================================
  // 4. Notifications (toasts)
  // ======================================================================
  const TOAST_ICONS = { success: "check", error: "alert", info: "info" };

  function toast(type, title, message) {
    const closeBtn = h("button", { type: "button", class: "toast-close", "aria-label": "Dismiss notification" }, icon("x"));
    const node = h(
      "div",
      { class: `toast toast-${type}`, role: type === "error" ? "alert" : "status" },
      h("span", { class: "toast-icon" }, icon(TOAST_ICONS[type] || "info")),
      h("div", { class: "toast-body" }, h("strong", { text: title }), message ? h("p", { text: message }) : null),
      closeBtn,
    );

    const dismiss = () => {
      if (node.classList.contains("is-leaving")) return;
      node.classList.add("is-leaving");
      setTimeout(() => node.remove(), 260);
    };
    closeBtn.addEventListener("click", dismiss);
    setTimeout(dismiss, type === "error" ? 6000 : 3500);

    els.toastRegion.append(node);
    while (els.toastRegion.children.length > 4) els.toastRegion.firstElementChild.remove();
  }

  // ======================================================================
  // 5. Theme & sidebar
  // ======================================================================
  function savedTheme() {
    try {
      return localStorage.getItem("taskflow-theme");
    } catch {
      return null;
    }
  }

  function applyTheme(theme, persist) {
    root.setAttribute("data-theme", theme);
    els.themeToggle.setAttribute("aria-label", theme === "dark" ? "Switch to light mode" : "Switch to dark mode");
    if (persist) {
      try {
        localStorage.setItem("taskflow-theme", theme);
      } catch {
        /* storage unavailable — theme still applies for this visit */
      }
    }
    updateChartTheme();
  }

  function setMobileSidebar(open) {
    root.classList.toggle("sidebar-open", open);
    els.backdrop.hidden = !open;
    els.sidebarToggle.setAttribute("aria-expanded", String(open));
  }

  function toggleSidebar() {
    if (desktopQuery.matches) {
      const collapsed = root.classList.toggle("sidebar-collapsed");
      els.collapseBtn.setAttribute("aria-label", collapsed ? "Expand sidebar" : "Collapse sidebar");
      try {
        localStorage.setItem("taskflow-sidebar", collapsed ? "collapsed" : "expanded");
      } catch {
        /* ignore */
      }
    } else {
      setMobileSidebar(!root.classList.contains("sidebar-open"));
    }
  }

  function setActiveNav(section) {
    els.navLinks.forEach((link) => link.classList.toggle("is-active", link.dataset.section === section));
  }

  async function checkHealth() {
    let online = false;
    try {
      const response = await fetch("/health", { headers: { Accept: "application/json" }, cache: "no-store" });
      online = response.ok;
    } catch {
      online = false;
    }
    els.systemStatus.dataset.state = online ? "online" : "offline";
    els.systemStatusLabel.textContent = online ? "Connected" : "Unreachable";
  }

  // ======================================================================
  // 6. Statistics, charts & activity
  // ======================================================================
  const charts = { status: null, priority: null };

  const centerTextPlugin = {
    id: "centerText",
    afterDatasetsDraw(chart) {
      const { ctx, chartArea } = chart;
      if (!chartArea) return;
      const total = chart.data.datasets[0].data.reduce((sum, value) => sum + value, 0);
      const x = (chartArea.left + chartArea.right) / 2;
      const y = (chartArea.top + chartArea.bottom) / 2;
      const font = cssVar("--font-sans");
      ctx.save();
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillStyle = cssVar("--text");
      ctx.font = `700 28px ${font}`;
      ctx.fillText(String(total), x, y - 8);
      ctx.fillStyle = cssVar("--text-muted");
      ctx.font = `500 12px ${font}`;
      ctx.fillText(total === 1 ? "task" : "tasks", x, y + 16);
      ctx.restore();
    },
  };

  const statusColors = () => [cssVar("--chart-pending"), cssVar("--chart-progress"), cssVar("--chart-completed")];
  const priorityColors = () => [cssVar("--chart-low"), cssVar("--chart-medium"), cssVar("--chart-high")];

  function initCharts() {
    const Chart = window.Chart;
    if (typeof Chart === "undefined") {
      for (const canvas of [els.statusCanvas, els.priorityCanvas]) {
        canvas.parentElement.replaceChildren(
          h("div", { class: "chart-fallback" }, "Charts are unavailable because Chart.js could not be loaded from the CDN. Everything else still works."),
        );
      }
      return;
    }

    Chart.defaults.font.family = cssVar("--font-sans");
    Chart.defaults.font.size = 12;
    const animation = { duration: reduceMotion.matches ? 0 : 700 };

    charts.status = new Chart(els.statusCanvas, {
      type: "doughnut",
      data: {
        labels: Object.values(STATUS_LABELS),
        datasets: [{ data: [0, 0, 0], backgroundColor: statusColors(), borderColor: cssVar("--surface"), borderWidth: 3, borderRadius: 4, hoverOffset: 6 }],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        cutout: "70%",
        animation,
        plugins: {
          legend: {
            position: "bottom",
            labels: { usePointStyle: true, pointStyle: "circle", boxWidth: 8, boxHeight: 8, padding: 16, color: cssVar("--text-2") },
          },
          tooltip: {
            callbacks: {
              label(ctx) {
                const total = ctx.dataset.data.reduce((sum, value) => sum + value, 0);
                const pct = total ? Math.round((ctx.parsed / total) * 100) : 0;
                return ` ${ctx.label}: ${ctx.parsed} (${pct}%)`;
              },
            },
          },
        },
      },
      plugins: [centerTextPlugin],
    });

    charts.priority = new Chart(els.priorityCanvas, {
      type: "bar",
      data: {
        labels: Object.values(PRIORITY_LABELS),
        datasets: [{ label: "Tasks", data: [0, 0, 0], backgroundColor: priorityColors(), borderRadius: 8, borderSkipped: false, maxBarThickness: 56 }],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        animation,
        plugins: {
          legend: { display: false },
          tooltip: { callbacks: { label: (ctx) => ` ${plural(ctx.parsed.y, "task")}` } },
        },
        scales: {
          x: { grid: { display: false }, border: { display: false }, ticks: { color: cssVar("--text-muted") } },
          y: {
            beginAtZero: true,
            ticks: { precision: 0, color: cssVar("--text-muted") },
            grid: { color: cssVar("--border") },
            border: { display: false },
          },
        },
      },
    });
  }

  function updateChartTheme() {
    if (charts.status) {
      const dataset = charts.status.data.datasets[0];
      dataset.backgroundColor = statusColors();
      dataset.borderColor = cssVar("--surface");
      charts.status.options.plugins.legend.labels.color = cssVar("--text-2");
      charts.status.update("none");
    }
    if (charts.priority) {
      charts.priority.data.datasets[0].backgroundColor = priorityColors();
      const { x, y } = charts.priority.options.scales;
      x.ticks.color = cssVar("--text-muted");
      y.ticks.color = cssVar("--text-muted");
      y.grid.color = cssVar("--border");
      charts.priority.update("none");
    }
  }

  function renderStats(stats) {
    animateNumber(els.kpiTotal, stats.total);
    els.kpiTotalMeta.textContent = `${stats.in_progress} in progress`;

    animateNumber(els.kpiCompleted, stats.completed);
    els.kpiCompletedMeta.textContent = `${stats.completion_rate}% completion rate`;
    els.kpiProgress.style.width = `${stats.completion_rate}%`;

    animateNumber(els.kpiPending, stats.pending);
    els.kpiPendingMeta.textContent = "Not started yet";

    animateNumber(els.kpiOverdue, stats.overdue);
    els.kpiOverdueMeta.textContent = `${stats.due_this_week} due in the next 7 days`;

    els.navTaskCount.textContent = String(stats.total);

    if (charts.status) {
      const s = stats.by_status;
      charts.status.data.datasets[0].data = [s.pending, s.in_progress, s.completed];
      charts.status.update();
    }
    if (charts.priority) {
      const p = stats.by_priority;
      charts.priority.data.datasets[0].data = [p.low, p.medium, p.high];
      charts.priority.update();
    }
  }

  async function loadStats() {
    renderStats(await api("/api/statistics"));
  }

  function renderActivity(items) {
    els.activityList.replaceChildren();
    if (!items.length) {
      els.activityList.append(h("li", { class: "activity-empty" }, "No activity yet. Create a task to get started."));
      return;
    }
    items.forEach((item, index) => {
      const meta = ACTIVITY[item.action] || ACTIVITY.updated;
      const when = new Date(item.created_at);
      const li = h(
        "li",
        { class: "activity-item" },
        h("span", { class: `activity-icon activity-${item.action}` }, icon(meta.icon)),
        h(
          "div",
          { class: "activity-text" },
          h("p", {}, `${meta.verb} `, h("strong", { text: item.task_title })),
          h(
            "div",
            { class: "activity-meta" },
            item.details ? h("span", { text: item.details }) : null,
            item.details ? h("span", { "aria-hidden": "true", text: "·" }) : null,
            h("time", { datetime: item.created_at, title: dateTimeFormat.format(when), text: timeAgo(item.created_at) }),
          ),
        ),
      );
      li.style.animationDelay = `${index * 30}ms`;
      els.activityList.append(li);
    });
  }

  async function loadActivity() {
    const data = await api("/api/activity?limit=12");
    const signature = JSON.stringify(data.activity);
    if (signature === state.signatures.activity) return; // unchanged: skip re-render
    state.signatures.activity = signature;
    renderActivity(data.activity);
  }

  // ======================================================================
  // 7. Task table
  // ======================================================================
  function hasActiveFilters() {
    const f = state.filters;
    return Boolean(f.search) || f.status !== "all" || f.priority !== "all" || f.overdue;
  }

  function buildQuery() {
    const f = state.filters;
    const params = new URLSearchParams();
    if (f.search) params.set("search", f.search);
    if (f.status !== "all") params.set("status", f.status);
    if (f.priority !== "all") params.set("priority", f.priority);
    if (f.sort !== "newest") params.set("sort", f.sort);
    if (f.overdue) params.set("overdue", "true");
    const query = params.toString();
    return query ? `?${query}` : "";
  }

  function dueInfo(task) {
    if (!task.due_date) return null;
    const due = parseLocalDate(task.due_date);
    const days = Math.round((due - startOfToday()) / 86400000);
    let hint;
    if (task.status === "completed") hint = "Completed";
    else if (task.is_overdue) hint = days < 0 ? `${plural(-days, "day")} overdue` : "Overdue";
    else if (days <= 0) hint = "Due today";
    else if (days === 1) hint = "Due tomorrow";
    else hint = `In ${days} days`;
    const soon = !task.is_overdue && task.status !== "completed" && days <= 2;
    return { label: dateFormat.format(due), hint, overdue: task.is_overdue, soon };
  }

  function taskRow(task) {
    const statusSelect = h(
      "select",
      { class: `select status-select status-${task.status}`, "aria-label": `Status of ${task.title}`, dataset: { id: task.id } },
      Object.entries(STATUS_LABELS).map(([value, label]) => h("option", { value, selected: value === task.status, text: label })),
    );

    const due = dueInfo(task);
    const dueCell = due
      ? h("div", { class: `due${due.overdue ? " is-overdue" : ""}${due.soon ? " is-soon" : ""}` },
          h("span", { text: due.label }), h("span", { class: "due-hint", text: due.hint }))
      : h("span", { class: "due-none", text: "No due date" });

    return h(
      "tr",
      { class: task.status === "completed" ? "is-completed" : null, dataset: { id: task.id } },
      h("td", { class: "cell-task", "data-label": "Task" },
        h("div", { class: "task-title", text: task.title }),
        task.description ? h("div", { class: "task-desc", text: task.description, title: task.description }) : null),
      h("td", { "data-label": "Status" }, statusSelect),
      h("td", { "data-label": "Priority" },
        h("span", { class: `badge priority-${task.priority}`, text: PRIORITY_LABELS[task.priority] })),
      h("td", { "data-label": "Due date" }, dueCell),
      h("td", { class: "cell-muted", "data-label": "Updated" },
        h("time", { datetime: task.updated_at, title: dateTimeFormat.format(new Date(task.updated_at)), text: timeAgo(task.updated_at) })),
      h("td", { class: "cell-actions" },
        h("button", { type: "button", class: "icon-btn", "aria-label": `Edit ${task.title}`, title: "Edit", dataset: { action: "edit", id: task.id } },
          icon("edit"), h("span", { class: "action-label", text: "Edit" })),
        h("button", { type: "button", class: "icon-btn danger", "aria-label": `Delete ${task.title}`, title: "Delete", dataset: { action: "delete", id: task.id } },
          icon("trash"), h("span", { class: "action-label", text: "Delete" }))),
    );
  }

  function messageRow(iconName, title, text, action) {
    return h("tr", { class: "table-empty" },
      h("td", { colspan: "6" },
        h("div", { class: "empty-state" }, icon(iconName), h("strong", { text: title }), h("span", { text }),
          action ? h("button", { type: "button", class: "btn btn-ghost", dataset: { action: action.name }, text: action.label }) : null)));
  }

  function renderTasks() {
    const count = state.tasks.length;
    els.taskCountLabel.textContent = hasActiveFilters()
      ? `${plural(count, "task")} match your filters`
      : `${plural(count, "task")} in total`;

    if (!count) {
      els.tableBody.replaceChildren(
        hasActiveFilters()
          ? messageRow("search", "No matching tasks", "Try a different search or clear the filters.", { name: "clear-filters", label: "Clear filters" })
          : messageRow("inbox", "No tasks yet", "Create your first task to get started.", { name: "create", label: "Create task" }),
      );
      return;
    }
    const fragment = document.createDocumentFragment();
    state.tasks.forEach((task) => fragment.append(taskRow(task)));
    els.tableBody.replaceChildren(fragment);
  }

  function renderSkeleton() {
    const rows = Array.from({ length: 4 }, () =>
      h("tr", {},
        h("td", {}, h("span", { class: "skeleton w-80" }), h("span", { class: "skeleton w-40" })),
        ...Array.from({ length: 5 }, () => h("td", {}, h("span", { class: "skeleton w-60" })))));
    els.tableBody.replaceChildren(...rows);
  }

  async function loadTasks() {
    if (state.listController) state.listController.abort();
    const controller = new AbortController();
    state.listController = controller;
    try {
      const data = await api(`/api/tasks${buildQuery()}`, { signal: controller.signal });
      state.tasks = data.tasks;
      const signature = buildQuery() + JSON.stringify(data.tasks);
      if (signature !== state.signatures.tasks) {
        state.signatures.tasks = signature;
        renderTasks();
      }
    } catch (err) {
      if (err.name === "AbortError") return;
      state.signatures.tasks = null;
      els.taskCountLabel.textContent = "Could not load tasks";
      els.tableBody.replaceChildren(messageRow("alert", "Could not load tasks", err.message, { name: "retry", label: "Try again" }));
      throw err;
    } finally {
      if (state.listController === controller) state.listController = null;
    }
  }

  /** Reload tasks, statistics and activity in parallel. */
  async function refreshAll({ silent = false } = {}) {
    const results = await Promise.allSettled([loadTasks(), loadStats(), loadActivity()]);
    const failure = results.find((r) => r.status === "rejected");
    if (failure && !silent) toast("error", "Could not load data", failure.reason.message);
    return !failure;
  }

  // ======================================================================
  // 8. Create / edit / delete
  // ======================================================================
  const formField = (name) => els.taskForm.elements.namedItem(name);

  function updateCharCounts() {
    els.titleCount.textContent = `${formField("title").value.length} / ${TITLE_MAX}`;
    els.descriptionCount.textContent = `${formField("description").value.length} / ${DESCRIPTION_MAX}`;
  }

  function clearFormErrors() {
    els.taskForm.querySelectorAll("[data-error-for]").forEach((el) => { el.textContent = ""; });
    els.taskForm.querySelectorAll(".is-invalid").forEach((el) => {
      el.classList.remove("is-invalid");
      el.removeAttribute("aria-invalid");
    });
    els.formError.hidden = true;
    els.formError.textContent = "";
  }

  function showFormErrors(errors) {
    let firstInvalid = null;
    for (const [field, message] of Object.entries(errors)) {
      const slot = els.taskForm.querySelector(`[data-error-for="${CSS.escape(field)}"]`);
      if (!slot) {
        els.formError.textContent = message;
        els.formError.hidden = false;
        continue;
      }
      slot.textContent = message;
      const input = formField(field);
      if (input instanceof HTMLElement) {
        input.classList.add("is-invalid");
        input.setAttribute("aria-invalid", "true");
        firstInvalid = firstInvalid || input;
      }
    }
    if (firstInvalid) firstInvalid.focus();
  }

  function readForm() {
    const description = formField("description").value.trim();
    return {
      title: formField("title").value.trim(),
      description: description || null,
      status: formField("status").value,
      priority: formField("priority").value,
      due_date: formField("due_date").value || null,
    };
  }

  function validateForm(data) {
    const errors = {};
    if (!data.title) errors.title = "Title is required.";
    else if (data.title.length > TITLE_MAX) errors.title = `Title must be at most ${TITLE_MAX} characters.`;
    if (data.description && data.description.length > DESCRIPTION_MAX) {
      errors.description = `Description must be at most ${DESCRIPTION_MAX} characters.`;
    }
    if (formField("due_date").validity.badInput) errors.due_date = "Please enter a valid date.";
    return errors;
  }

  function openTaskModal(task = null) {
    state.editingId = task ? task.id : null;
    els.taskForm.reset();
    clearFormErrors();
    els.taskModalTitle.textContent = task ? "Edit task" : "New task";
    els.taskModalSubtitle.textContent = task ? "Update the details and save your changes." : "Add a task to your workspace.";
    els.taskSubmitBtn.textContent = task ? "Save changes" : "Create task";
    formField("title").value = task ? task.title : "";
    formField("description").value = task && task.description ? task.description : "";
    formField("status").value = task ? task.status : "pending";
    formField("priority").value = task ? task.priority : "medium";
    formField("due_date").value = task && task.due_date ? task.due_date : "";
    updateCharCounts();
    els.taskModal.showModal();
    formField("title").focus();
  }

  async function submitTaskForm(event) {
    event.preventDefault();
    clearFormErrors();

    const payload = readForm();
    const errors = validateForm(payload);
    if (Object.keys(errors).length) {
      showFormErrors(errors);
      return;
    }

    const editingId = state.editingId;
    setLoading(els.taskSubmitBtn, true);
    try {
      const data = editingId
        ? await api(`/api/tasks/${editingId}`, { method: "PUT", body: payload })
        : await api("/api/tasks", { method: "POST", body: payload });
      els.taskModal.close();
      toast("success", editingId ? "Task updated" : "Task created", `“${data.task.title}” was saved.`);
      await refreshAll({ silent: true });
    } catch (err) {
      if (err.details) showFormErrors(err.details);
      if (!err.details) {
        els.formError.textContent = err.message;
        els.formError.hidden = false;
      }
      toast("error", editingId ? "Could not update task" : "Could not create task", err.message);
      if (err.status === 404) refreshAll({ silent: true });
    } finally {
      setLoading(els.taskSubmitBtn, false);
    }
  }

  async function changeStatus(select) {
    const id = Number(select.dataset.id);
    const task = state.tasks.find((t) => t.id === id);
    const previous = task ? task.status : select.value;
    const status = select.value;
    select.className = `select status-select status-${status}`;
    select.disabled = true;
    try {
      const data = await api(`/api/tasks/${id}`, { method: "PUT", body: { status } });
      toast("success", "Status updated", `“${data.task.title}” is now ${STATUS_LABELS[status].toLowerCase()}.`);
      await refreshAll({ silent: true });
    } catch (err) {
      select.value = previous;
      select.className = `select status-select status-${previous}`;
      toast("error", "Could not update status", err.message);
    } finally {
      select.disabled = false;
    }
  }

  function openConfirm(task) {
    state.deleting = task;
    els.confirmTaskName.textContent = task.title;
    els.confirmModal.showModal();
    els.confirmDeleteBtn.focus();
  }

  async function confirmDelete() {
    const task = state.deleting;
    if (!task) return;
    setLoading(els.confirmDeleteBtn, true);
    try {
      await api(`/api/tasks/${task.id}`, { method: "DELETE" });
      els.confirmModal.close();
      toast("success", "Task deleted", `“${task.title}” was removed.`);
      await refreshAll({ silent: true });
    } catch (err) {
      toast("error", "Could not delete task", err.message);
      if (err.status === 404) {
        els.confirmModal.close();
        refreshAll({ silent: true });
      }
    } finally {
      setLoading(els.confirmDeleteBtn, false);
    }
  }

  function wireDialog(dialog, onClose) {
    // Close when clicking the backdrop (only if the click started there too).
    let pressedOnBackdrop = false;
    dialog.addEventListener("mousedown", (e) => { pressedOnBackdrop = e.target === dialog; });
    dialog.addEventListener("click", (e) => {
      if ((e.target === dialog && pressedOnBackdrop) || e.target.closest("[data-close]")) dialog.close();
    });
    dialog.addEventListener("close", onClose);
  }

  // ======================================================================
  // 9. Filters, shortcuts & initialisation
  // ======================================================================
  function syncFilterControls() {
    const f = state.filters;
    els.statusFilter.querySelectorAll("[data-status]").forEach((btn) => {
      const active = btn.dataset.status === f.status;
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-pressed", String(active));
    });
    els.priorityFilter.value = f.priority;
    els.sortSelect.value = f.sort;
    els.overdueFilter.checked = f.overdue;
    if (els.search.value.trim() !== f.search) els.search.value = f.search;

    const activeKpi = f.overdue ? "overdue" : (f.status === "completed" || f.status === "pending" ? f.status : null);
    els.kpiCards.forEach((card) => card.classList.toggle("is-active", card.dataset.kpiFilter === activeKpi));
  }

  function applyFilters(changes) {
    Object.assign(state.filters, changes);
    syncFilterControls();
    loadTasks().catch((err) => toast("error", "Could not load tasks", err.message));
  }

  function resetFilters() {
    applyFilters({ search: "", status: "all", priority: "all", overdue: false });
  }

  function bindEvents() {
    // Sidebar & navigation
    els.sidebarToggle.addEventListener("click", toggleSidebar);
    els.collapseBtn.addEventListener("click", toggleSidebar);
    els.backdrop.addEventListener("click", () => setMobileSidebar(false));
    desktopQuery.addEventListener("change", () => setMobileSidebar(false));
    els.navLinks.forEach((link) => link.addEventListener("click", () => {
      setActiveNav(link.dataset.section);
      if (!desktopQuery.matches) setMobileSidebar(false);
    }));

    // Theme
    els.themeToggle.addEventListener("click", () => {
      applyTheme(root.getAttribute("data-theme") === "dark" ? "light" : "dark", true);
    });
    darkQuery.addEventListener("change", (e) => {
      if (!savedTheme()) applyTheme(e.matches ? "dark" : "light", false);
    });

    // Header actions
    els.newTaskBtn.addEventListener("click", () => openTaskModal());
    els.refreshBtn.addEventListener("click", async () => {
      els.refreshBtn.classList.add("is-spinning");
      const ok = await refreshAll();
      checkHealth();
      setTimeout(() => els.refreshBtn.classList.remove("is-spinning"), 400);
      if (ok) toast("info", "Dashboard refreshed");
    });

    // Filters
    els.search.addEventListener("input", debounce(() => {
      const value = els.search.value.trim();
      if (value !== state.filters.search) applyFilters({ search: value });
    }, 250));
    els.statusFilter.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-status]");
      if (btn) applyFilters({ status: btn.dataset.status });
    });
    els.priorityFilter.addEventListener("change", () => applyFilters({ priority: els.priorityFilter.value }));
    els.sortSelect.addEventListener("change", () => applyFilters({ sort: els.sortSelect.value }));
    els.overdueFilter.addEventListener("change", () => applyFilters({ overdue: els.overdueFilter.checked }));

    // KPI cards act as quick filters
    els.kpiCards.forEach((card) => card.addEventListener("click", () => {
      const kind = card.dataset.kpiFilter;
      if (kind === "all") resetFilters();
      else if (kind === "overdue") applyFilters({ status: "all", overdue: true });
      else applyFilters({ status: kind, overdue: false });
      setActiveNav("tasks");
      byId("tasks").scrollIntoView({ behavior: reduceMotion.matches ? "auto" : "smooth" });
    }));

    // Task table (event delegation: one listener for all rows)
    els.tableBody.addEventListener("change", (e) => {
      const select = e.target.closest(".status-select");
      if (select) changeStatus(select);
    });
    els.tableBody.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-action]");
      if (!btn) return;
      const task = state.tasks.find((t) => t.id === Number(btn.dataset.id));
      switch (btn.dataset.action) {
        case "edit": if (task) openTaskModal(task); break;
        case "delete": if (task) openConfirm(task); break;
        case "clear-filters": resetFilters(); break;
        case "create": openTaskModal(); break;
        case "retry": refreshAll(); break;
        default: break;
      }
    });

    // Modals
    els.taskForm.addEventListener("submit", submitTaskForm);
    els.taskForm.addEventListener("input", (e) => {
      updateCharCounts();
      if (e.target.classList.contains("is-invalid")) {
        e.target.classList.remove("is-invalid");
        e.target.removeAttribute("aria-invalid");
        const slot = els.taskForm.querySelector(`[data-error-for="${e.target.name}"]`);
        if (slot) slot.textContent = "";
      }
    });
    els.confirmDeleteBtn.addEventListener("click", confirmDelete);
    wireDialog(els.taskModal, () => { state.editingId = null; });
    wireDialog(els.confirmModal, () => { state.deleting = null; });

    // Keyboard shortcuts: "/" focuses search, "n" opens the new task modal
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && root.classList.contains("sidebar-open")) setMobileSidebar(false);
      if (e.defaultPrevented || e.metaKey || e.ctrlKey || e.altKey) return;
      const typing = e.target.closest("input, textarea, select, [contenteditable]");
      if (typing || document.querySelector("dialog[open]")) return;
      if (e.key === "/") {
        e.preventDefault();
        els.search.focus();
      } else if (e.key === "n" || e.key === "N") {
        e.preventDefault();
        openTaskModal();
      }
    });

    // Keep data fresh: refresh periodically and when the tab becomes visible.
    const backgroundRefresh = () => {
      if (document.visibilityState !== "visible" || document.querySelector("dialog[open]")) return;
      refreshAll({ silent: true });
      checkHealth();
    };
    setInterval(backgroundRefresh, AUTO_REFRESH_MS);
    document.addEventListener("visibilitychange", backgroundRefresh);
  }

  function init() {
    els.todayLabel.textContent = new Intl.DateTimeFormat(undefined, {
      weekday: "long", month: "long", day: "numeric", year: "numeric",
    }).format(new Date());
    els.collapseBtn.setAttribute("aria-label", root.classList.contains("sidebar-collapsed") ? "Expand sidebar" : "Collapse sidebar");

    initCharts();
    applyTheme(root.getAttribute("data-theme") || "light", false);
    bindEvents();
    syncFilterControls();
    renderSkeleton();
    refreshAll();
    checkHealth();
  }

  init();
})();

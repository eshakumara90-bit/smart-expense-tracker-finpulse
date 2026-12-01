/**
 * Frontend controller for FinPulse AI Smart Expense Tracker & Financial Insights Visualizer.
 */
(function () {
  const DEFAULT_CURRENCIES = {
    INR: { code: "INR", symbol: "₹", locale: "en-IN", rate_from_inr: 1.0 },
    USD: { code: "USD", symbol: "$", locale: "en-US", rate_from_inr: 0.0119 },
    EUR: { code: "EUR", symbol: "€", locale: "de-DE", rate_from_inr: 0.0110 },
    GBP: { code: "GBP", symbol: "£", locale: "en-GB", rate_from_inr: 0.0094 },
    JPY: { code: "JPY", symbol: "¥", locale: "ja-JP", rate_from_inr: 1.80 },
    AUD: { code: "AUD", symbol: "A$", locale: "en-AU", rate_from_inr: 0.0183 },
    CAD: { code: "CAD", symbol: "C$", locale: "en-CA", rate_from_inr: 0.0167 },
    SGD: { code: "SGD", symbol: "S$", locale: "en-SG", rate_from_inr: 0.0160 },
    AED: { code: "AED", symbol: "د.إ", locale: "en-AE", rate_from_inr: 0.0437 },
    CHF: { code: "CHF", symbol: "CHF ", locale: "de-CH", rate_from_inr: 0.0105 },
  };

  const state = {
    user: null,
    currency: "INR",
    currencies: DEFAULT_CURRENCIES,
    selectedMonth: "",
    analytics: null,
    expenses: [],
    budgets: {},
    goals: [],
    anomalyIds: new Set(),
  };

  const $ = (id) => document.getElementById(id);

  function getCurrMeta(code = state.currency) {
    return state.currencies[code] || DEFAULT_CURRENCIES[code] || DEFAULT_CURRENCIES.INR;
  }

  function convertAmount(amount, fromCurr = "INR", toCurr = state.currency) {
    const src = getCurrMeta(fromCurr);
    const dst = getCurrMeta(toCurr);
    if (src.code === dst.code) return Number(amount || 0);
    return (Number(amount || 0) / src.rate_from_inr) * dst.rate_from_inr;
  }

  function fmtMoney(val, code = state.currency) {
    const c = getCurrMeta(code);
    return `${c.symbol}${Number(val || 0).toLocaleString(c.locale, {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    })}`;
  }

  function syncCurrencyGlobals(code) {
    state.currency = code in state.currencies ? code : "INR";
    const meta = getCurrMeta(state.currency);
    window.FinPulseCurrency = { code: meta.code, symbol: meta.symbol, locale: meta.locale };
    if ($("currencySelect")) $("currencySelect").value = state.currency;
    if ($("expCurrency")) $("expCurrency").value = state.currency;
  }

  function showToast(msg) {
    const toast = $("toast");
    toast.textContent = msg;
    toast.classList.add("show");
    clearTimeout(toast._timer);
    toast._timer = setTimeout(() => toast.classList.remove("show"), 3000);
  }

  async function api(url, options = {}) {
    const res = await fetch(url, {
      credentials: "same-origin",
      headers: { "Content-Type": "application/json", ...(options.headers || {}) },
      ...options,
    });
    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.error || `Request failed (${res.status})`);
    }
    return data;
  }

  // ---- Auth ----
  function showAuth(show) {
    $("authScreen").hidden = !show;
    $("appShell").hidden = show;
  }

  async function checkSession() {
    try {
      const [meRes, currRes] = await Promise.all([
        api("/api/auth/me"),
        api("/api/currencies").catch(() => ({ currencies: DEFAULT_CURRENCIES })),
      ]);
      if (currRes && currRes.currencies) state.currencies = currRes.currencies;
      if (meRes.user) {
        state.user = meRes.user;
        syncCurrencyGlobals(meRes.user.currency || "INR");
        $("welcomeUser").textContent = `Welcome, ${meRes.user.name} · AI Financial Insights`;
        showAuth(false);
        await refreshDashboard();
      } else {
        showAuth(true);
      }
    } catch (_) {
      showAuth(true);
    }
  }

  // ---- Renderers ----
  function renderKpis(analytics) {
    const k = analytics.kpis;
    $("kpiTotalBudget").textContent = fmtMoney(k.total_budget);
    const remEl = $("kpiRemainingMeta");
    remEl.textContent = `Remaining balance: ${fmtMoney(k.remaining_balance)} (${analytics.active_month || "—"})`;
    remEl.className = `kpi-meta ${k.remaining_balance < 0 ? "up" : "down"}`;

    $("kpiTotalSpend").textContent = fmtMoney(k.total_spend);
    const momEl = $("kpiMomBadge");
    if (k.mom_change_pct === null || k.mom_change_pct === undefined) {
      momEl.textContent = `${k.transaction_count} transactions`;
      momEl.className = "kpi-meta";
    } else {
      const sign = k.mom_change_pct > 0 ? "+" : "";
      momEl.textContent = `${sign}${k.mom_change_pct}% vs prior month · ${k.transaction_count} txns`;
      momEl.className = `kpi-meta ${k.mom_change_pct > 5 ? "up" : k.mom_change_pct < 0 ? "down" : ""}`;
    }

    $("kpiTotalSavings").textContent = fmtMoney(k.total_savings);
    $("kpiDailyAvg").textContent = `Daily avg: ${fmtMoney(k.avg_daily_spend)} · Top: ${k.top_category || "—"}`;

    $("kpiForecast").textContent = fmtMoney(k.next_month_prediction);
    $("kpiForecastMeta").textContent = `Current month EOM projection: ${fmtMoney(k.projected_month_spend)}`;
  }

  function renderPieLegend(categories) {
    const list = $("pieLegend");
    list.innerHTML = "";
    const colors = window.FinPulseCharts.CATEGORY_COLORS;
    categories
      .filter((c) => c.amount > 0)
      .forEach((c) => {
        const li = document.createElement("li");
        li.innerHTML = `
          <span class="legend-left">
            <span class="swatch" style="background:${colors[c.category] || "#64748b"}"></span>
            <span>${c.category}</span>
          </span>
          <strong>${c.share_pct}%</strong>
        `;
        list.appendChild(li);
      });
  }

  function renderBudgetBars(categories) {
    const wrap = $("budgetBars");
    wrap.innerHTML = "";
    categories.forEach((c) => {
      const row = document.createElement("div");
      const pct = Math.min(100, c.budget_pct);
      const cls = c.status === "over" ? "over" : c.status === "warn" ? "warn" : "";
      row.innerHTML = `
        <div class="budget-row-head">
          <strong>${c.category}</strong>
          <span>${fmtMoney(c.month_amount)} / ${fmtMoney(c.budget)} (${c.budget_pct}%)</span>
        </div>
        <div class="progress-track">
          <div class="progress-fill ${cls}" style="width:${pct}%"></div>
        </div>
      `;
      wrap.appendChild(row);
    });
  }

  function renderTipsAnomaliesNotifications(analytics) {
    const tipsEl = $("tipsList");
    tipsEl.innerHTML = "";
    analytics.saving_tips.forEach((tip) => {
      const div = document.createElement("div");
      div.className = `tip-item ${tip.severity || "info"}`;
      div.innerHTML = `
        <div class="tip-head">
          <strong>${tip.title}</strong>
          <span class="pill pill-accent">${tip.impact}</span>
        </div>
        <p>${tip.detail}</p>
      `;
      tipsEl.appendChild(div);
    });

    const anomEl = $("anomalyList");
    anomEl.innerHTML = "";
    state.anomalyIds = new Set((analytics.anomalies || []).map((a) => a.id));
    if (!analytics.anomalies || analytics.anomalies.length === 0) {
      anomEl.innerHTML = `<p class="card-sub">No unusual spending spikes detected.</p>`;
    } else {
      analytics.anomalies.forEach((a) => {
        const div = document.createElement("div");
        div.className = "anomaly-item";
        div.innerHTML = `
          <div>
            <strong>${a.title}</strong>
            <p>${a.date} · ${a.category} (Avg: ${fmtMoney(a.category_avg)} · ${a.z_score}&sigma;)</p>
          </div>
          <div class="anomaly-amt">${fmtMoney(a.amount)}</div>
        `;
        anomEl.appendChild(div);
      });
    }

    const notifs = analytics.notifications || [];
    const badge = $("notifCount");
    badge.textContent = String(notifs.length);
    badge.hidden = notifs.length === 0;

    const notifList = $("notifList");
    notifList.innerHTML = "";
    if (notifs.length === 0) {
      notifList.innerHTML = `<p class="card-sub">All budgets and goals are healthy.</p>`;
    } else {
      notifs.forEach((n) => {
        const div = document.createElement("div");
        div.className = `notif-item ${n.severity}`;
        div.textContent = n.message;
        notifList.appendChild(div);
      });
    }
  }

  function renderGoals(goals) {
    const list = $("goalsList");
    list.innerHTML = "";
    if (!goals.length) {
      list.innerHTML = `<p class="card-sub">No savings goals yet. Create your first target above!</p>`;
      return;
    }
    goals.forEach((g) => {
      const curConv = convertAmount(g.current_amount, "INR", state.currency);
      const tgtConv = convertAmount(g.target_amount, "INR", state.currency);
      const stepConv = Math.round(convertAmount(500, "INR", state.currency));
      const pct = Math.min(100, Math.round((curConv / Math.max(tgtConv, 1)) * 100));
      const div = document.createElement("div");
      div.className = "goal-item";
      div.innerHTML = `
        <div class="tip-head">
          <strong>${g.name}</strong>
          <span class="pill">${pct}%</span>
        </div>
        <p>${fmtMoney(curConv)} of ${fmtMoney(tgtConv)} ${g.target_date ? `· Due ${g.target_date}` : ""}</p>
        <div class="progress-track"><div class="progress-fill" style="width:${pct}%"></div></div>
        <div class="goal-actions">
          <button class="btn btn-secondary btn-sm" data-contrib="${g.id}" type="button">+ ${fmtMoney(stepConv)} Save</button>
          <button class="btn-del" data-del-goal="${g.id}" title="Delete goal" type="button">&times;</button>
        </div>
      `;
      list.appendChild(div);
    });
  }

  function renderLedger(expenses) {
    const tbody = $("ledgerBody");
    $("ledgerCount").textContent = `${expenses.length} transaction${expenses.length === 1 ? "" : "s"}`;
    tbody.innerHTML = "";
    if (!expenses.length) {
      tbody.innerHTML = `<tr><td colspan="6" style="text-align:center;color:var(--text-muted);padding:1.5rem;">No matching transactions found.</td></tr>`;
      return;
    }
    const colors = window.FinPulseCharts.CATEGORY_COLORS;
    expenses.forEach((tx) => {
      const tr = document.createElement("tr");
      const txCurr = tx.currency || "INR";
      const displayAmt = convertAmount(tx.amount, txCurr, state.currency);
      const foreignBadge = txCurr !== state.currency ? `<div class="tx-notes">Orig: ${fmtMoney(tx.amount, txCurr)} (${txCurr})</div>` : "";
      const anomBadge = state.anomalyIds.has(tx.id) ? ` <span class="pill pill-warn">Spike</span>` : "";
      const notesHtml = tx.notes ? `<div class="tx-notes">${tx.notes}</div>` : "";
      tr.innerHTML = `
        <td>${tx.date}</td>
        <td><strong>${tx.title}</strong>${anomBadge}${notesHtml}</td>
        <td>
          <span class="pill">
            <span class="swatch" style="background:${colors[tx.category] || "#64748b"};margin-right:5px;"></span>
            ${tx.category}
          </span>
        </td>
        <td>${tx.payment_method}</td>
        <td class="num">${fmtMoney(displayAmt)}${foreignBadge}</td>
        <td class="action-cell">
          <button class="btn-edit" data-edit="${tx.id}" title="Edit">✎</button>
          <button class="btn-del" data-del="${tx.id}" title="Delete">&times;</button>
        </td>
      `;
      tbody.appendChild(tr);
    });
  }

  function drawAllCharts() {
    if (!state.analytics) return;
    const k = state.analytics.kpis;
    window.FinPulseCharts.renderTrendChart($("trendCanvas"), state.analytics.daily_trend);
    window.FinPulseCharts.renderPieChart($("pieCanvas"), state.analytics.category_breakdown);
    window.FinPulseCharts.renderBudgetDoughnutChart(
      $("budgetDoughnutCanvas"),
      k.budget_used_pct,
      k.month_spend,
      k.total_budget
    );
    window.FinPulseCharts.renderWeekdayChart($("weekdayCanvas"), state.analytics.weekday_pattern);
    window.FinPulseCharts.renderStackedBarChart($("stackedCanvas"), state.analytics.monthly_category_stacked);
  }

  function syncMonthSelector(months, activeMonth) {
    const sel = $("monthSelect");
    const current = state.selectedMonth || activeMonth || "All";
    sel.innerHTML = `<option value="All">All Months</option>`;
    months.forEach((m) => {
      const opt = document.createElement("option");
      opt.value = m;
      opt.textContent = m;
      sel.appendChild(opt);
    });
    sel.value = months.includes(current) || current === "All" ? current : "All";
    state.selectedMonth = sel.value;
    $("exportPdfBtn").href = `/api/export-pdf?month=${encodeURIComponent(state.selectedMonth)}&currency=${encodeURIComponent(state.currency)}`;
  }

  async function refreshDashboard() {
    const params = new URLSearchParams();
    if (state.selectedMonth) params.set("month", state.selectedMonth);
    params.set("currency", state.currency);
    const [analytics, budgetsRes, goalsRes] = await Promise.all([
      api(`/api/analytics?${params.toString()}`),
      api("/api/budgets"),
      api("/api/goals"),
    ]);

    state.analytics = analytics;
    state.budgets = budgetsRes.budgets;
    state.goals = goalsRes.goals;
    syncMonthSelector(analytics.available_months, analytics.active_month);

    renderKpis(analytics);
    renderPieLegend(analytics.category_breakdown);
    renderBudgetBars(analytics.category_breakdown);
    renderTipsAnomaliesNotifications(analytics);
    renderGoals(state.goals);
    drawAllCharts();
    await refreshLedger();
  }

  async function refreshLedger() {
    const params = new URLSearchParams();
    if (state.selectedMonth && state.selectedMonth !== "All") params.set("month", state.selectedMonth);
    const cat = $("categoryFilter").value;
    if (cat && cat !== "All") params.set("category", cat);
    const search = $("searchInput").value.trim();
    if (search) params.set("search", search);
    if ($("filterFrom").value) params.set("date_from", $("filterFrom").value);
    if ($("filterTo").value) params.set("date_to", $("filterTo").value);
    if ($("filterMin").value) params.set("min_amount", $("filterMin").value);
    if ($("filterMax").value) params.set("max_amount", $("filterMax").value);

    const data = await api(`/api/expenses?${params.toString()}`);
    state.expenses = data.expenses;
    renderLedger(state.expenses);
  }

  // ---- Voice Expense Parser ----
  function startVoiceEntry() {
    const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
    const statusEl = $("voiceStatus");
    if (!SpeechRec) {
      showToast("Voice recognition is supported in Chrome/Edge browsers");
      return;
    }
    const rec = new SpeechRec();
    rec.lang = "en-US";
    rec.interimResults = false;
    statusEl.hidden = false;
    statusEl.textContent = "Listening... say e.g. 'Spent 250 rupees on Starbucks coffee'";

    rec.onresult = (event) => {
      const transcript = event.results[0][0].transcript;
      statusEl.textContent = `Heard: "${transcript}"`;
      const amtMatch = transcript.match(/(\d+(?:\.\d{1,2})?)/);
      if (amtMatch) $("expAmount").value = amtMatch[1];
      const cleanedTitle = transcript
        .replace(/^(add|log|spent|paid|bought)\s+/i, "")
        .replace(/(\$|dollars?|bucks|rupees?)\s*/gi, "")
        .replace(amtMatch ? amtMatch[0] : "", "")
        .replace(/\b(on|for)\b/gi, "")
        .trim();
      $("expTitle").value = cleanedTitle || transcript;
      $("expTitle").dispatchEvent(new Event("input"));
      showToast("Voice command parsed! Review and click Add Expense.");
    };
    rec.onerror = () => {
      statusEl.textContent = "Could not capture voice. Please try again.";
    };
    rec.start();
  }

  // ---- Chatbot ----
  async function sendChat(question) {
    const box = $("chatMessages");
    const uDiv = document.createElement("div");
    uDiv.className = "chat-msg user";
    uDiv.textContent = question;
    box.appendChild(uDiv);
    box.scrollTop = box.scrollHeight;

    try {
      const res = await api("/api/chat", {
        method: "POST",
        body: JSON.stringify({ question, month: state.selectedMonth, currency: state.currency }),
      });
      const bDiv = document.createElement("div");
      bDiv.className = "chat-msg bot";
      bDiv.textContent = res.reply;
      box.appendChild(bDiv);
      box.scrollTop = box.scrollHeight;
    } catch (err) {
      showToast(err.message);
    }
  }

  function setupEvents() {
    $("expDate").value = new Date().toISOString().slice(0, 10);

    // Auth tabs & forms
    $("tabLogin").addEventListener("click", () => {
      $("tabLogin").classList.add("active");
      $("tabRegister").classList.remove("active");
      $("loginForm").hidden = false;
      $("registerForm").hidden = true;
      $("authError").hidden = true;
    });
    $("tabRegister").addEventListener("click", () => {
      $("tabRegister").classList.add("active");
      $("tabLogin").classList.remove("active");
      $("registerForm").hidden = false;
      $("loginForm").hidden = true;
      $("authError").hidden = true;
    });

    $("loginForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const res = await api("/api/auth/login", {
          method: "POST",
          body: JSON.stringify({ email: $("loginEmail").value, password: $("loginPassword").value }),
        });
        state.user = res.user;
        syncCurrencyGlobals(res.user.currency || "INR");
        $("welcomeUser").textContent = `Welcome, ${res.user.name} · AI Financial Insights`;
        showAuth(false);
        await refreshDashboard();
      } catch (err) {
        $("authError").hidden = false;
        $("authError").textContent = err.message;
      }
    });

    $("registerForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const res = await api("/api/auth/register", {
          method: "POST",
          body: JSON.stringify({
            name: $("regName").value,
            email: $("regEmail").value,
            password: $("regPassword").value,
          }),
        });
        state.user = res.user;
        syncCurrencyGlobals(res.user.currency || "INR");
        $("welcomeUser").textContent = `Welcome, ${res.user.name} · AI Financial Insights`;
        showAuth(false);
        await refreshDashboard();
      } catch (err) {
        $("authError").hidden = false;
        $("authError").textContent = err.message;
      }
    });

    $("demoLoginBtn").addEventListener("click", async () => {
      try {
        const res = await api("/api/auth/demo", { method: "POST", body: "{}" });
        state.user = res.user;
        syncCurrencyGlobals(res.user.currency || "INR");
        $("welcomeUser").textContent = `Welcome, ${res.user.name} (Demo) · AI Financial Insights`;
        showAuth(false);
        await refreshDashboard();
      } catch (err) {
        showToast(err.message);
      }
    });

    $("logoutBtn").addEventListener("click", async () => {
      await api("/api/auth/logout", { method: "POST", body: "{}" });
      state.user = null;
      showAuth(true);
    });

    // Notifications toggle
    $("notifBtn").addEventListener("click", (e) => {
      e.stopPropagation();
      $("notifDropdown").hidden = !$("notifDropdown").hidden;
    });
    document.addEventListener("click", (e) => {
      if (!e.target.closest(".notif-wrap")) $("notifDropdown").hidden = true;
    });

    $("currencySelect").addEventListener("change", async (e) => {
      const nextCurr = e.target.value;
      syncCurrencyGlobals(nextCurr);
      try {
        await api("/api/preferences", {
          method: "PUT",
          body: JSON.stringify({ currency: nextCurr }),
        });
        showToast(`Currency switched to ${nextCurr}`);
        await refreshDashboard();
      } catch (err) {
        showToast(err.message);
      }
    });

    // Filters
    $("monthSelect").addEventListener("change", (e) => {
      state.selectedMonth = e.target.value;
      refreshDashboard().catch((err) => showToast(err.message));
    });
    ["categoryFilter", "filterFrom", "filterTo", "filterMin", "filterMax"].forEach((id) => {
      $(id).addEventListener("change", () => refreshLedger());
    });
    $("searchInput").addEventListener("input", () => refreshLedger());

    // Live auto-categorize preview
    let catTimer;
    const previewCategory = () => {
      clearTimeout(catTimer);
      const title = $("expTitle").value.trim();
      if (!title) {
        $("autoCatHint").textContent = "Type a merchant to preview smart category prediction";
        return;
      }
      catTimer = setTimeout(async () => {
        try {
          const res = await api("/api/categorize", {
            method: "POST",
            body: JSON.stringify({ title, notes: $("expNotes").value }),
          });
          $("autoCatHint").textContent = `Smart prediction: ${res.category} (${Math.round(res.confidence * 100)}% confidence)`;
        } catch (_) {}
      }, 180);
    };
    $("expTitle").addEventListener("input", previewCategory);
    $("expNotes").addEventListener("input", previewCategory);

    $("voiceBtn").addEventListener("click", startVoiceEntry);

    // Add Expense
    $("expenseForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        await api("/api/expenses", {
          method: "POST",
          body: JSON.stringify({
            date: $("expDate").value,
            title: $("expTitle").value,
            category: $("expCategory").value,
            amount: parseFloat($("expAmount").value),
            currency: $("expCurrency").value,
            payment_method: $("expMethod").value,
            notes: $("expNotes").value,
          }),
        });
        $("expTitle").value = "";
        $("expAmount").value = "";
        $("expNotes").value = "";
        $("voiceStatus").hidden = true;
        showToast("Expense logged & analytics updated");
        await refreshDashboard();
      } catch (err) {
        showToast(err.message);
      }
    });

    // Ledger Edit & Delete
    $("ledgerBody").addEventListener("click", async (e) => {
      const delBtn = e.target.closest("[data-del]");
      if (delBtn) {
        try {
          await api(`/api/expenses/${delBtn.dataset.del}`, { method: "DELETE" });
          showToast("Transaction deleted");
          await refreshDashboard();
        } catch (err) {
          showToast(err.message);
        }
        return;
      }
      const editBtn = e.target.closest("[data-edit]");
      if (editBtn) {
        const tx = state.expenses.find((x) => String(x.id) === editBtn.dataset.edit);
        if (!tx) return;
        $("editId").value = tx.id;
        $("editDate").value = tx.date;
        $("editAmount").value = tx.amount;
        $("editCurrency").value = tx.currency || state.currency;
        $("editExpTitle").value = tx.title;
        $("editCategory").value = tx.category;
        $("editMethod").value = tx.payment_method;
        $("editNotes").value = tx.notes || "";
        $("editModal").hidden = false;
      }
    });

    $("saveEditBtn").addEventListener("click", async () => {
      try {
        await api(`/api/expenses/${$("editId").value}`, {
          method: "PUT",
          body: JSON.stringify({
            date: $("editDate").value,
            title: $("editExpTitle").value,
            category: $("editCategory").value,
            amount: parseFloat($("editAmount").value),
            currency: $("editCurrency").value,
            payment_method: $("editMethod").value,
            notes: $("editNotes").value,
          }),
        });
        $("editModal").hidden = true;
        showToast("Expense updated");
        await refreshDashboard();
      } catch (err) {
        showToast(err.message);
      }
    });

    // Goals
    $("goalForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        await api("/api/goals", {
          method: "POST",
          body: JSON.stringify({
            name: $("goalName").value,
            target_amount: parseFloat($("goalTarget").value),
            target_date: $("goalDate").value,
          }),
        });
        $("goalName").value = "";
        $("goalTarget").value = "";
        $("goalDate").value = "";
        showToast("Savings goal created");
        await refreshDashboard();
      } catch (err) {
        showToast(err.message);
      }
    });

    $("goalsList").addEventListener("click", async (e) => {
      const contribBtn = e.target.closest("[data-contrib]");
      if (contribBtn) {
        try {
          await api(`/api/goals/${contribBtn.dataset.contrib}/contribute`, {
            method: "POST",
            body: JSON.stringify({ amount: 500 }),
          });
          showToast("Added ₹500 to savings goal");
          await refreshDashboard();
        } catch (err) {
          showToast(err.message);
        }
        return;
      }
      const delGoal = e.target.closest("[data-del-goal]");
      if (delGoal) {
        try {
          await api(`/api/goals/${delGoal.dataset.delGoal}`, { method: "DELETE" });
          showToast("Savings goal removed");
          await refreshDashboard();
        } catch (err) {
          showToast(err.message);
        }
      }
    });

    // Chatbot
    $("chatForm").addEventListener("submit", (e) => {
      e.preventDefault();
      const q = $("chatInput").value.trim();
      if (!q) return;
      $("chatInput").value = "";
      sendChat(q);
    });
    document.querySelectorAll(".chip[data-q]").forEach((chip) => {
      chip.addEventListener("click", () => sendChat(chip.dataset.q));
    });

    // Trend chart hover tooltip
    $("trendCanvas").addEventListener("mousemove", (e) => {
      const canvas = $("trendCanvas");
      const meta = canvas._trendMeta;
      if (!meta || !meta.data.length) return;
      const rect = canvas.getBoundingClientRect();
      const idx = Math.round((e.clientX - rect.left - meta.pad.left) / (meta.stepX || 1));
      if (idx >= 0 && idx < meta.data.length) {
        window.FinPulseCharts.renderTrendChart(canvas, meta.data, idx);
      }
    });
    $("trendCanvas").addEventListener("mouseleave", () => {
      if (state.analytics) window.FinPulseCharts.renderTrendChart($("trendCanvas"), state.analytics.daily_trend, -1);
    });

    // Theme, Seed, Modals
    $("themeToggleBtn").addEventListener("click", () => {
      const root = document.documentElement;
      const next = root.getAttribute("data-theme") === "dark" ? "light" : "dark";
      root.setAttribute("data-theme", next);
      $("themeToggleBtn").textContent = next === "dark" ? "☀" : "☾";
      drawAllCharts();
    });

    $("seedBtn").addEventListener("click", async () => {
      try {
        const res = await api("/api/seed", { method: "POST", body: "{}" });
        state.selectedMonth = "";
        showToast(`Loaded ${res.seeded_count} sample transactions`);
        await refreshDashboard();
      } catch (err) {
        showToast(err.message);
      }
    });

    document.querySelectorAll("[data-close]").forEach((btn) => {
      btn.addEventListener("click", () => {
        $(btn.dataset.close).hidden = true;
      });
    });

    $("openImportBtn").addEventListener("click", () => {
      $("importReport").hidden = true;
      $("importModal").hidden = false;
    });

    $("csvFileInput").addEventListener("change", (e) => {
      const file = e.target.files[0];
      if (!file) return;
      const reader = new FileReader();
      reader.onload = () => { $("csvTextarea").value = reader.result; };
      reader.readAsText(file);
    });

    $("runImportBtn").addEventListener("click", async () => {
      const csvText = $("csvTextarea").value.trim();
      if (!csvText) return showToast("Please select a CSV file or paste CSV data");
      try {
        const res = await api("/api/import-csv", {
          method: "POST",
          body: JSON.stringify({ csv: csvText }),
        });
        const r = res.report;
        $("importReport").hidden = false;
        $("importReport").innerHTML = `
          <strong>Cleaning Complete:</strong> Rows: ${r.total_rows} · Imported: <strong>${r.imported_rows}</strong> ·
          Auto-categorized: ${r.auto_categorized_rows} · Duplicates skipped: ${r.duplicates_skipped}
        `;
        showToast(`Imported ${r.imported_rows} cleaned transactions`);
        await refreshDashboard();
      } catch (err) {
        showToast(err.message);
      }
    });

    $("openBudgetBtn").addEventListener("click", () => {
      const form = $("budgetForm");
      form.innerHTML = "";
      Object.entries(state.budgets).forEach(([cat, val]) => {
        const label = document.createElement("label");
        label.innerHTML = `<span>${cat}</span><input type="number" name="${cat}" min="0" step="10" value="${val}" />`;
        form.appendChild(label);
      });
      $("budgetModal").hidden = false;
    });

    $("saveBudgetBtn").addEventListener("click", async () => {
      const updates = {};
      $("budgetForm").querySelectorAll("input").forEach((inp) => {
        updates[inp.name] = parseFloat(inp.value) || 0;
      });
      try {
        await api("/api/budgets", { method: "PUT", body: JSON.stringify({ budgets: updates }) });
        $("budgetModal").hidden = true;
        showToast("Monthly budgets updated");
        await refreshDashboard();
      } catch (err) {
        showToast(err.message);
      }
    });

    window.addEventListener("resize", () => drawAllCharts());
  }

  setupEvents();
  checkSession();
})();

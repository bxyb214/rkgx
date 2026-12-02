(() => {
  "use strict";

  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

  const state = {
    user: null,
    stats: { attempts: 0, correct: 0, accuracy: 0, wrong: 0, questions: 0 },
    chapters: [],
    tab: "chapters",
    quiz: null,
    wrong: [],
    admin: { page: 1, size: 20, chapter: "", q: "", total: 0, pages: 1, items: [], loaded: false },
  };

  function esc(value) {
    return String(value ?? "").replace(/[&<>"']/g, (ch) => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
    }[ch]));
  }

  async function api(path, { method = "GET", body = null, silent401 = false } = {}) {
    const opts = { method, credentials: "same-origin", headers: {} };
    if (body !== null) {
      opts.headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(body);
    }
    let res;
    try {
      res = await fetch(path, opts);
    } catch (err) {
      throw new Error("网络连接失败，请检查服务是否正常");
    }
    let data = null;
    try { data = await res.json(); } catch (_) { data = null; }
    if (!res.ok) {
      if (res.status === 401 && !silent401) showLogin();
      const error = new Error((data && data.error) || `请求失败（${res.status}）`);
      error.status = res.status;
      throw error;
    }
    return data;
  }

  // ------------------------------------------------------------ toast / view
  let toastTimer = null;
  function toast(message, type = "info", ms = 2200) {
    const el = $("#toast");
    el.textContent = message;
    el.className = `toast ${type === "err" ? "err" : type === "ok" ? "ok" : ""}`;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.add("hidden"), ms);
  }

  function openSheet(html) {
    $("#sheet-content").innerHTML = html;
    $("#sheet-backdrop").classList.remove("hidden");
    $("#sheet").classList.remove("hidden");
    document.body.classList.add("no-scroll");
  }

  function closeSheet() {
    $("#sheet").classList.add("hidden");
    $("#sheet-backdrop").classList.add("hidden");
    document.body.classList.remove("no-scroll");
  }

  function openModal(html) {
    $("#modal-card").innerHTML = html;
    $("#modal").classList.remove("hidden");
    document.body.classList.add("no-scroll");
    window.scrollTo(0, 0);
  }

  function closeModal() {
    $("#modal").classList.add("hidden");
    document.body.classList.remove("no-scroll");
  }

  function openImageViewer(src) {
    $("#image-viewer-img").src = src;
    $("#image-viewer").classList.remove("hidden");
    document.body.classList.add("no-scroll");
  }

  function closeImageViewer() {
    $("#image-viewer").classList.add("hidden");
    $("#image-viewer-img").removeAttribute("src");
    document.body.classList.remove("no-scroll");
  }

  // ------------------------------------------------------------ screens
  function showLogin() {
    state.user = null;
    state.quiz = null;
    $("#screen-login").classList.remove("hidden");
    $("#screen-main").classList.add("hidden");
    $("#screen-quiz").classList.add("hidden");
    closeSheet();
    closeModal();
    closeImageViewer();
    document.body.classList.remove("no-scroll");
    $("#login-password").value = "";
  }

  function showMain(tab) {
    $("#screen-login").classList.add("hidden");
    $("#screen-quiz").classList.add("hidden");
    $("#screen-main").classList.remove("hidden");
    switchTab(tab || state.tab || "chapters");
  }

  function switchTab(tab) {
    if (tab === "admin" && (!state.user || state.user.role !== "admin")) tab = "chapters";
    state.tab = tab;
    $$("#screen-main .tab").forEach((el) => el.classList.add("hidden"));
    const target = $(`#tab-${tab}`);
    if (target) target.classList.remove("hidden");
    $$(".nav-item").forEach((btn) => btn.classList.toggle("active", btn.dataset.tab === tab));
    window.scrollTo({ top: 0 });
    if (tab === "chapters") renderHome();
    if (tab === "wrong") loadWrong();
    if (tab === "admin") openAdmin();
    if (tab === "profile") { renderProfile(); refreshMe(true); }
  }

  // ------------------------------------------------------------ auth
  async function enterApp(me) {
    state.user = me.user;
    state.stats = me.stats || state.stats;
    $("#nav-admin").classList.toggle("hidden", me.user.role !== "admin");
    $("#screen-login").classList.add("hidden");
    $("#screen-main").classList.remove("hidden");
    await loadChapters();
    populateAdminChapterSelect();
    renderHome();
    renderProfile();
    showMain("chapters");
  }

  function bindLogin() {
    $("#login-form").addEventListener("submit", async (event) => {
      event.preventDefault();
      const btn = $("#login-btn");
      const error = $("#login-error");
      const username = $("#login-username").value.trim();
      const password = $("#login-password").value;
      error.classList.add("hidden");
      if (!username || !password) {
        error.textContent = "请输入账号和密码";
        error.classList.remove("hidden");
        return;
      }
      btn.disabled = true;
      btn.textContent = "登录中…";
      try {
        await api("/api/login", { method: "POST", body: { username, password }, silent401: true });
        const me = await api("/api/me", { silent401: true });
        await enterApp(me);
        toast("登录成功", "ok");
      } catch (e) {
        error.textContent = e.message;
        error.classList.remove("hidden");
      } finally {
        btn.disabled = false;
        btn.textContent = "登 录";
      }
    });

    $("#logout-btn").addEventListener("click", async () => {
      if (!confirm("确定退出登录？")) return;
      try { await api("/api/logout", { method: "POST" }); } catch (_) { /* ignore */ }
      showLogin();
      toast("已退出登录");
    });
  }

  async function refreshMe(silent = false) {
    try {
      const me = await api("/api/me");
      state.user = me.user;
      state.stats = me.stats;
      renderStatsStrip();
      renderProfile();
    } catch (e) {
      if (!silent) toast(e.message, "err");
    }
  }

  async function loadChapters() {
    try {
      const data = await api("/api/chapters");
      state.chapters = data.chapters || [];
      renderChapters();
    } catch (e) {
      $("#chapter-list").innerHTML = `<div class="error-panel">章节加载失败：${esc(e.message)}<br><button class="btn ghost small" onclick="location.reload()">重新加载</button></div>`;
    }
  }

  async function refreshAll(silent = true) {
    await Promise.all([loadChapters(), refreshMe(silent)]);
    renderHome();
  }

  // ------------------------------------------------------------ home
  function renderStatsStrip() {
    const s = state.stats;
    const el = $("#home-stats");
    if (!el) return;
    el.innerHTML = `
      <div class="stat-card"><span>累计答题</span><strong>${Number(s.attempts || 0)}</strong></div>
      <div class="stat-card"><span>正确率</span><strong>${Number(s.accuracy || 0)}<em>%</em></strong></div>
      <div class="stat-card"><span>错题</span><strong>${Number(s.wrong || 0)}</strong></div>`;
    const dot = $("#nav-wrong-dot");
    if (dot) dot.classList.toggle("hidden", !Number(s.wrong));
  }

  function renderHome() {
    renderStatsStrip();
    renderChapters();
  }

  function renderChapters() {
    const list = $("#chapter-list");
    if (!list) return;
    if (!state.chapters.length) {
      list.innerHTML = `<div class="empty-card"><span class="emoji">📚</span><strong>还没有章节</strong>请联系管理员导入题库。</div>`;
      $("#chapter-total").textContent = "";
      return;
    }
    const active = state.chapters.filter((c) => c.total > 0);
    const total = active.reduce((sum, c) => sum + c.total, 0);
    $("#chapter-total").textContent = `${active.length} 章 · ${total} 题`;
    list.innerHTML = state.chapters.map((c) => {
      const pct = c.total ? Math.min(100, Math.round((c.answered / c.total) * 100)) : 0;
      const num = String(c.number).padStart(2, "0");
      const done = c.total > 0 && c.answered >= c.total ? "done" : "";
      return `<button class="chapter-card ${done}" data-chapter="${c.number}" data-total="${c.total}">
        <div class="chapter-badge">${num}</div>
        <div class="chapter-main">
          <div class="chapter-top"><h3>${esc(c.title)}</h3><span class="chapter-count">${c.total}题</span></div>
          <div class="chapter-meta"><span>已练 ${c.answered}/${c.total}</span><span class="wrong ${c.wrong ? "" : "zero"}">错题 ${c.wrong}</span></div>
          <div class="chapter-progress"><i style="width:${pct}%"></i></div>
        </div>
        <svg class="chevron" viewBox="0 0 24 24" aria-hidden="true"><path d="m9 18 6-6-6-6"/></svg>
      </button>`;
    }).join("");
    $$(".chapter-card", list).forEach((el) => {
      el.addEventListener("click", () => openChapterSheet(Number(el.dataset.chapter)));
    });
  }

  function openChapterSheet(number) {
    const chapter = state.chapters.find((c) => c.number === number);
    if (!chapter) return;
    const actions = [];
    if (chapter.total > 0) {
      actions.push(`<button class="btn primary" data-mode="seq">顺序练习<small>${chapter.total} 题</small></button>`);
      actions.push(`<button class="btn ghost" data-mode="random">随机练习<small>${chapter.total} 题</small></button>`);
    }
    if (chapter.wrong > 0) {
      actions.push(`<button class="btn ghost" data-mode="wrong">错题重练<small>${chapter.wrong} 题</small></button>`);
    }
    openSheet(`
      <h2>第${chapter.number}章 ${esc(chapter.title)}</h2>
      <p class="sheet-sub">共 ${chapter.total} 题 · 已练 ${chapter.answered} 题 · 错题 ${chapter.wrong} 题</p>
      <div class="sheet-actions">
        ${actions.join("") || '<p class="muted">本章暂无题目，可等待管理员导入。</p>'}
        <button class="btn ghost" data-close>取消</button>
      </div>`);
    const content = $("#sheet-content");
    $$("[data-mode]", content).forEach((btn) => {
      btn.addEventListener("click", () => {
        closeSheet();
        startQuiz(chapter.number, btn.dataset.mode);
      });
    });
    const close = $("[data-close]", content);
    if (close) close.addEventListener("click", closeSheet);
  }

  // ------------------------------------------------------------ quiz
  async function startQuiz(chapter, mode) {
    const query = new URLSearchParams({ mode });
    if (chapter) query.set("chapter", String(chapter));
    try {
      const data = await api(`/api/quiz?${query.toString()}`);
      if (!data.questions || !data.questions.length) {
        toast(mode === "wrong" ? "错题本是空的" : "本章暂无题目");
        return;
      }
      state.quiz = {
        chapter,
        mode,
        chapterTitle: data.chapter ? data.chapter.title : "",
        questions: data.questions,
        index: 0,
        correct: 0,
        mastered: 0,
        answered: false,
        selected: null,
        result: null,
        busy: false,
        finished: false,
      };
      $("#screen-main").classList.add("hidden");
      $("#screen-login").classList.add("hidden");
      $("#screen-quiz").classList.remove("hidden");
      renderQuizQuestion();
    } catch (e) {
      toast(e.message, "err");
    }
  }

  function renderQuizQuestion() {
    const qz = state.quiz;
    if (!qz) return;
    const q = qz.questions[qz.index];
    const total = qz.questions.length;
    const answered = qz.answered;
    const result = qz.result;

    if (qz.mode === "wrong") {
      $("#quiz-title").textContent = qz.chapterTitle ? `${qz.chapterTitle} · 错题重练` : "全部错题重练";
    } else {
      $("#quiz-title").textContent = qz.chapterTitle || `第${q.chapter}章`;
    }
    $("#quiz-progress-label").textContent = `${qz.index + 1} / ${total}`;
    $("#quiz-progress-bar").style.width = `${((qz.index + (answered ? 1 : 0)) / total) * 100}%`;

    const options = Object.entries(q.options).map(([key, value]) => {
      let cls = "option";
      if (answered) {
        if (key === result.answer) cls += " correct";
        else if (key === qz.selected) cls += " wrong";
        else cls += " dimmed";
      }
      return `<button class="${cls}" data-choice="${esc(key)}" ${answered ? "disabled" : ""}>
        <span class="letter">${esc(key)}</span>
        <span class="opt-text">${esc(value)}</span>
      </button>`;
    }).join("");

    const figure = q.image_url
      ? `<figure class="q-figure"><img src="${esc(q.image_url)}" alt="题目配图" loading="lazy"><figcaption>点击查看大图</figcaption></figure>`
      : "";

    const meta = [
      `<span class="chip">第 ${qz.index + 1} 题</span>`,
      qz.mode === "wrong" && q.chapter_title ? `<span class="chip subtle">第${q.chapter}章 ${esc(q.chapter_title)}</span>` : "",
      q.section ? `<span class="chip subtle">${esc(q.section)}${q.section_title ? " " + esc(q.section_title) : ""}</span>` : "",
      q.source ? `<span class="chip subtle">${esc(q.source)}</span>` : "",
      qz.mode === "wrong" && q.wrong_count ? `<span class="chip red">累计错 ${q.wrong_count} 次</span>` : "",
    ].join("");

    let feedback = "";
    if (answered) {
      feedback = `<div class="feedback ${result.correct ? "ok" : "bad"}">
        <div class="feedback-title">${result.correct ? "✓ 回答正确" : "✕ 回答错误"}</div>
        <div class="answer">正确答案：<strong>${esc(result.answer)}</strong>${result.correct ? "" : ` · 你的选择：${esc(qz.selected)}`}</div>
        ${result.analysis ? `<div class="analysis-label">解析</div><div class="analysis">${esc(result.analysis)}</div>` : ""}
      </div>`;
    }

    $("#quiz-main").innerHTML = `
      <div class="question-card">
        <div class="q-meta">${meta}</div>
        <div class="q-stem">${esc(q.stem)}</div>
        ${figure}
        <div class="options">${options}</div>
        ${feedback}
      </div>`;

    if (!answered) {
      $$("#quiz-main .option").forEach((btn) => {
        btn.addEventListener("click", () => submitAnswer(btn.dataset.choice));
      });
    }
    const img = $("#quiz-main .q-figure img");
    if (img) img.addEventListener("click", () => openImageViewer(img.src));

    const footer = $("#quiz-footer");
    if (!answered) {
      footer.innerHTML = `<div class="hint">选择答案后自动提交</div>`;
    } else {
      const last = qz.index + 1 >= total;
      footer.innerHTML = `<button class="btn primary block" id="quiz-next">${last ? "查看结果" : "下一题"}</button>`;
      $("#quiz-next").addEventListener("click", nextQuestion);
      setTimeout(() => {
        const box = $("#quiz-main .feedback");
        if (box) box.scrollIntoView({ behavior: "smooth", block: "nearest" });
      }, 60);
    }
    window.scrollTo(0, 0);
  }

  async function submitAnswer(choice) {
    const qz = state.quiz;
    if (!qz || qz.answered || qz.busy) return;
    qz.busy = true;
    const q = qz.questions[qz.index];
    const buttons = $$("#quiz-main .option");
    buttons.forEach((btn) => {
      btn.disabled = true;
      if (btn.dataset.choice === choice) btn.classList.add("pending");
    });
    try {
      const result = await api("/api/answer", {
        method: "POST",
        body: { question_id: q.id, choice },
      });
      qz.selected = choice;
      qz.result = result;
      qz.answered = true;
      qz.busy = false;
      if (result.correct) {
        qz.correct += 1;
        if (result.mastered) {
          qz.mastered += 1;
          toast("答对了，已从错题本移出", "ok");
        }
      }
      renderQuizQuestion();
    } catch (e) {
      qz.busy = false;
      buttons.forEach((btn) => {
        btn.disabled = false;
        btn.classList.remove("pending");
      });
      toast(e.message, "err");
    }
  }

  function nextQuestion() {
    const qz = state.quiz;
    if (!qz) return;
    if (qz.index + 1 >= qz.questions.length) {
      renderSummary();
      return;
    }
    qz.index += 1;
    qz.answered = false;
    qz.selected = null;
    qz.result = null;
    qz.busy = false;
    renderQuizQuestion();
  }

  function renderSummary() {
    const qz = state.quiz;
    if (!qz) return;
    qz.finished = true;
    const total = qz.questions.length;
    const correct = qz.correct;
    const wrong = total - correct;
    const pct = total ? Math.round((correct * 100) / total) : 0;
    const message = pct >= 90 ? "非常稳，继续保持！" : pct >= 70 ? "不错，再巩固一下错题。" : pct >= 50 ? "基础还需加强，建议重刷本章。" : "别灰心，先把错题吃透。";
    $("#quiz-title").textContent = "练习结果";
    $("#quiz-progress-label").textContent = `${total} / ${total}`;
    $("#quiz-progress-bar").style.width = "100%";
    $("#quiz-main").innerHTML = `
      <div class="question-card">
        <div class="quiz-summary">
          <div class="score-ring" style="--pct:${pct}"><div class="inner"><strong>${pct}%</strong><span>正确率</span></div></div>
          <h2>${esc(message)}</h2>
          <p>${qz.mode === "wrong" ? "错题重练" : "本章练习"}已完成${qz.mastered ? ` · ${qz.mastered} 道错题已移出` : ""}</p>
          <div class="summary-stats">
            <div><span>答对</span><strong style="color:var(--green)">${correct}</strong></div>
            <div><span>答错</span><strong style="color:var(--red)">${wrong}</strong></div>
            <div><span>总题数</span><strong>${total}</strong></div>
          </div>
          <div class="summary-actions">
            <button class="btn primary block" id="summary-retry">再练一次</button>
            <button class="btn ghost block" id="summary-back">返回${qz.mode === "wrong" ? "错题本" : "章节"}</button>
            ${wrong > 0 && qz.mode !== "wrong" ? '<button class="btn ghost block" id="summary-wrong">查看错题本</button>' : ""}
          </div>
        </div>
      </div>`;
    $("#quiz-footer").innerHTML = "";
    $("#summary-retry").addEventListener("click", () => startQuiz(qz.chapter, qz.mode));
    $("#summary-back").addEventListener("click", () => exitQuiz(qz.mode === "wrong" ? "wrong" : "chapters"));
    const sw = $("#summary-wrong");
    if (sw) sw.addEventListener("click", () => exitQuiz("wrong"));
    refreshAll(true);
  }

  function exitQuiz(tab) {
    state.quiz = null;
    $("#screen-quiz").classList.add("hidden");
    $("#screen-main").classList.remove("hidden");
    refreshAll(true);
    switchTab(tab || "chapters");
  }

  function bindQuiz() {
    const back = () => {
      if (!state.quiz) { showMain(); return; }
      if (state.quiz.finished) { exitQuiz(state.quiz.mode === "wrong" ? "wrong" : "chapters"); return; }
      if (confirm("退出本次练习？当前进度不会保存。")) {
        exitQuiz(state.quiz.mode === "wrong" ? "wrong" : "chapters");
      }
    };
    $("#quiz-back").addEventListener("click", back);
    $("#quiz-quit").addEventListener("click", back);
  }

  // ------------------------------------------------------------ wrong book
  async function loadWrong() {
    const list = $("#wrong-list");
    const summary = $("#wrong-summary");
    list.innerHTML = `<div class="loading"><span class="spinner"></span>加载错题…</div>`;
    summary.innerHTML = "";
    try {
      const data = await api("/api/wrong");
      state.wrong = data.questions || [];
      renderWrong();
    } catch (e) {
      list.innerHTML = `<div class="error-panel">错题加载失败：${esc(e.message)}<br><button class="btn ghost small" id="wrong-retry">重试</button></div>`;
      const retry = $("#wrong-retry");
      if (retry) retry.addEventListener("click", loadWrong);
    }
  }

  function renderWrong() {
    const items = state.wrong;
    const summary = $("#wrong-summary");
    const list = $("#wrong-list");
    summary.innerHTML = `<div class="wrong-hero">
      <div><div class="count">${items.length}<small>道错题</small></div><p>答错自动收录，答对后自动移出</p></div>
      ${items.length ? '<button class="btn primary small" id="wrong-practice-all">全部重练</button>' : ""}
    </div>`;
    const practiceAll = $("#wrong-practice-all");
    if (practiceAll) practiceAll.addEventListener("click", () => startQuiz(null, "wrong"));

    if (!items.length) {
      list.innerHTML = `<div class="empty-card" style="margin-top:16px"><span class="emoji">🎉</span><strong>错题本是空的</strong>继续保持，去章节里练几题吧。</div>`;
      return;
    }

    const groups = new Map();
    for (const q of items) {
      const key = q.chapter;
      if (!groups.has(key)) groups.set(key, { title: q.chapter_title || `第${key}章`, number: key, items: [] });
      groups.get(key).items.push(q);
    }
    list.innerHTML = Array.from(groups.values()).map((group) => `
      <div class="wrong-group">
        <div class="wrong-group-head">
          <h3>第${group.number}章 ${esc(group.title)}</h3>
          <button class="text-btn" data-practice-chapter="${group.number}">重练本章</button>
        </div>
        ${group.items.map((q) => renderWrongItem(q)).join("")}
      </div>`).join("");

    $$("[data-practice-chapter]", list).forEach((btn) => {
      btn.addEventListener("click", () => startQuiz(Number(btn.dataset.practiceChapter), "wrong"));
    });
    $$("[data-remove]", list).forEach((btn) => {
      btn.addEventListener("click", () => removeWrong(Number(btn.dataset.remove)));
    });
    $$(".wrong-body img", list).forEach((img) => {
      img.addEventListener("click", () => openImageViewer(img.src));
    });
  }

  function renderWrongItem(q) {
    const options = Object.entries(q.options).map(([key, value]) =>
      `<div class="opt-line ${key === q.answer ? "correct" : ""}">${esc(key)}. ${esc(value)}</div>`
    ).join("");
    return `<details class="wrong-item" data-id="${q.id}">
      <summary>
        <span class="tag">错${q.wrong_count}次</span>
        <span class="stem">${esc(q.stem)}</span>
      </summary>
      <div class="wrong-body">
        ${options}
        <div class="answer-line">正确答案：<strong>${esc(q.answer)}</strong></div>
        ${q.image_url ? `<div class="q-figure"><img src="${esc(q.image_url)}" alt="题目配图" loading="lazy"></div>` : ""}
        ${q.analysis ? `<div class="analysis">${esc(q.analysis)}</div>` : ""}
        <div class="wrong-actions">
          <button class="btn ghost small" data-remove="${q.id}">移出错题本</button>
        </div>
      </div>
    </details>`;
  }

  async function removeWrong(id) {
    if (!confirm("确定从错题本移除这道题？")) return;
    try {
      await api(`/api/wrong/${id}`, { method: "DELETE" });
      toast("已移出错题本", "ok");
      await loadWrong();
      refreshMe(true);
    } catch (e) {
      toast(e.message, "err");
    }
  }

  // ------------------------------------------------------------ profile
  function renderProfile() {
    if (!state.user) return;
    const user = state.user;
    const stats = state.stats;
    const initial = (user.username || "?").slice(0, 1).toUpperCase();
    $("#profile-card").innerHTML = `
      <div class="avatar">${esc(initial)}</div>
      <div>
        <div class="profile-name">${esc(user.username)}</div>
        <span class="profile-role ${user.role === "admin" ? "admin" : ""}">${user.role === "admin" ? "管理员" : "学员"}</span>
      </div>`;
    $("#profile-stats").innerHTML = `
      <div class="stat"><span>累计答题</span><strong>${Number(stats.attempts || 0)}</strong></div>
      <div class="stat"><span>正确率</span><strong>${Number(stats.accuracy || 0)}<small>%</small></strong></div>
      <div class="stat"><span>错题数</span><strong style="color:var(--red)">${Number(stats.wrong || 0)}</strong></div>
      <div class="stat"><span>已练章节</span><strong>${state.chapters.filter((c) => c.answered > 0).length}<small>章</small></strong></div>`;
    $("#info-questions").textContent = `${Number(stats.questions || 0)} 题`;
  }

  // ------------------------------------------------------------ admin
  function populateAdminChapterSelect() {
    const select = $("#admin-chapter");
    if (!select) return;
    const current = state.admin.chapter;
    select.innerHTML = `<option value="">全部章节</option>` + state.chapters.map((c) =>
      `<option value="${c.number}" ${String(current) === String(c.number) ? "selected" : ""}>第${c.number}章 ${esc(c.title)}</option>`
    ).join("");
  }

  function openAdmin() {
    populateAdminChapterSelect();
    loadAdmin();
  }

  async function loadAdmin() {
    const admin = state.admin;
    const list = $("#admin-list");
    list.innerHTML = `<div class="loading"><span class="spinner"></span>加载题目…</div>`;
    const params = new URLSearchParams({ page: String(admin.page), size: String(admin.size) });
    if (admin.chapter) params.set("chapter", String(admin.chapter));
    if (admin.q) params.set("q", admin.q);
    try {
      const data = await api(`/api/admin/questions?${params.toString()}`);
      admin.items = data.items;
      admin.total = data.total;
      admin.pages = data.pages;
      admin.page = data.page;
      admin.loaded = true;
      renderAdmin();
    } catch (e) {
      list.innerHTML = `<div class="error-panel">题目加载失败：${esc(e.message)}<br><button class="btn ghost small" id="admin-retry">重试</button></div>`;
      const retry = $("#admin-retry");
      if (retry) retry.addEventListener("click", loadAdmin);
    }
  }

  function renderAdmin() {
    const admin = state.admin;
    $("#admin-meta").textContent = `共 ${admin.total} 题 · 第 ${admin.page} / ${admin.pages} 页`;
    const list = $("#admin-list");
    if (!admin.items.length) {
      list.innerHTML = `<div class="empty-card"><span class="emoji">🔍</span><strong>没有找到题目</strong>换个关键词，或新增一道题。</div>`;
    } else {
      list.innerHTML = admin.items.map((q) => `
        <div class="admin-item" data-id="${q.id}">
          <div class="admin-item-top">
            <span class="chip">第${q.chapter}章</span>
            <span>${esc(q.chapter_title || "")}</span>
            ${q.number ? `<span>· 题${q.number}</span>` : ""}
            ${q.section ? `<span>· ${esc(q.section)}</span>` : ""}
            ${q.page ? `<span>· 原书P${q.page}</span>` : ""}
            <span>· #${q.id}</span>
          </div>
          <div class="admin-stem">${esc(q.stem)}</div>
          <div class="admin-item-bottom">
            <span class="ans">答案 <strong>${esc(q.answer)}</strong>${q.source ? " · " + esc(q.source) : ""}</span>
            <button class="btn ghost small" data-edit="${q.id}">编辑</button>
            <button class="btn danger ghost small" data-del="${q.id}">删除</button>
          </div>
        </div>`).join("");
    }
    $$("[data-edit]", list).forEach((btn) => {
      const q = admin.items.find((item) => item.id === Number(btn.dataset.edit));
      btn.addEventListener("click", () => openEditor(q));
    });
    $$("[data-del]", list).forEach((btn) => {
      const q = admin.items.find((item) => item.id === Number(btn.dataset.del));
      btn.addEventListener("click", () => deleteQuestion(q));
    });
    $("#admin-pager").innerHTML = `
      <button class="btn ghost small" id="admin-prev" ${admin.page <= 1 ? "disabled" : ""}>上一页</button>
      <span>${admin.page} / ${admin.pages}</span>
      <button class="btn ghost small" id="admin-next" ${admin.page >= admin.pages ? "disabled" : ""}>下一页</button>`;
    const prev = $("#admin-prev");
    const next = $("#admin-next");
    if (prev) prev.addEventListener("click", () => { if (admin.page > 1) { admin.page -= 1; loadAdmin(); } });
    if (next) next.addEventListener("click", () => { if (admin.page < admin.pages) { admin.page += 1; loadAdmin(); } });
  }

  function bindAdmin() {
    let timer = null;
    $("#admin-search").addEventListener("input", (event) => {
      clearTimeout(timer);
      timer = setTimeout(() => {
        state.admin.q = event.target.value.trim();
        state.admin.page = 1;
        loadAdmin();
      }, 320);
    });
    $("#admin-chapter").addEventListener("change", (event) => {
      state.admin.chapter = event.target.value;
      state.admin.page = 1;
      loadAdmin();
    });
    $("#admin-add").addEventListener("click", () => openEditor(null));
  }

  function openEditor(question) {
    const editing = Boolean(question);
    const q = question || {};
    const selectedChapter = q.chapter || Number(state.admin.chapter) || (state.chapters.find((c) => c.total > 0) || {}).number || 1;
    const answer = q.answer || "A";
    const options = q.options || {};
    const chapterOptions = state.chapters.map((c) =>
      `<option value="${c.number}" ${c.number === selectedChapter ? "selected" : ""}>第${c.number}章 ${esc(c.title)}</option>`
    ).join("");
    const imageBlock = q.image_url
      ? `<div><label class="form-label">配图（只读）</label><div class="editor-image"><img src="${esc(q.image_url)}" alt="题目配图"></div><p class="editor-hint">图表题配图来自原书，暂不支持在后台替换。</p></div>`
      : "";
    openModal(`
      <div class="modal-head">
        <button class="icon-btn" id="editor-close" aria-label="关闭">✕</button>
        <h2>${editing ? "编辑题目" : "新增题目"}</h2>
        <span style="width:42px"></span>
      </div>
      <div class="modal-body">
        <form id="editor-form" class="form-grid" autocomplete="off">
          <div id="editor-error" class="form-error hidden"></div>
          <div class="form-row">
            <div>
              <label class="form-label" for="edit-chapter">章节 *</label>
              <select id="edit-chapter" class="input" required>${chapterOptions}</select>
            </div>
            <div>
              <label class="form-label" for="edit-number">题号</label>
              <input id="edit-number" class="input" type="number" min="1" step="1" value="${q.number ?? ""}" placeholder="可选">
            </div>
          </div>
          <div class="form-row">
            <div>
              <label class="form-label" for="edit-section">小节编号</label>
              <input id="edit-section" class="input" value="${esc(q.section || "")}" placeholder="如 1.1">
            </div>
            <div>
              <label class="form-label" for="edit-section-title">小节名称</label>
              <input id="edit-section-title" class="input" value="${esc(q.section_title || "")}" placeholder="可选">
            </div>
          </div>
          <div>
            <label class="form-label" for="edit-source">来源</label>
            <input id="edit-source" class="input" value="${esc(q.source || "")}" placeholder="如 2024年上半年 / 自编模拟题">
          </div>
          <div>
            <label class="form-label" for="edit-stem">题干 *</label>
            <textarea id="edit-stem" class="input" required placeholder="请输入题干">${esc(q.stem || "")}</textarea>
          </div>
          <div>
            <label class="form-label">选项 *</label>
            ${["A", "B", "C", "D"].map((key) => `
              <div style="display:flex;gap:8px;align-items:center;margin-bottom:8px">
                <span class="option-letter" style="flex:0 0 30px;height:30px;border-radius:9px;background:var(--primary-soft);color:var(--primary);display:grid;place-items:center;font-weight:800;font-size:12px">${key}</span>
                <input class="input" id="edit-option-${key.toLowerCase()}" value="${esc(options[key] || "")}" placeholder="选项 ${key}" required>
              </div>`).join("")}
          </div>
          <div>
            <label class="form-label">正确答案 *</label>
            <div class="answer-picker">
              ${["A", "B", "C", "D"].map((key) => `
                <label><input type="radio" name="edit-answer" value="${key}" ${answer === key ? "checked" : ""}><span>${key}</span></label>`).join("")}
            </div>
          </div>
          <div>
            <label class="form-label" for="edit-analysis">解析</label>
            <textarea id="edit-analysis" class="input" placeholder="请输入解析">${esc(q.analysis || "")}</textarea>
          </div>
          ${imageBlock}
        </form>
      </div>
      <div class="modal-foot">
        <button class="btn ghost" id="editor-cancel">取消</button>
        <button class="btn primary" id="editor-save">${editing ? "保存修改" : "新增题目"}</button>
      </div>`);
    $("#editor-close").addEventListener("click", closeModal);
    $("#editor-cancel").addEventListener("click", closeModal);
    $("#editor-save").addEventListener("click", () => saveEditor(editing ? q : null));
    $("#editor-form").addEventListener("submit", (event) => { event.preventDefault(); saveEditor(editing ? q : null); });
  }

  async function saveEditor(question) {
    const error = $("#editor-error");
    const save = $("#editor-save");
    const chapter = Number($("#edit-chapter").value);
    const stem = $("#edit-stem").value.trim();
    const options = {
      A: $("#edit-option-a").value.trim(),
      B: $("#edit-option-b").value.trim(),
      C: $("#edit-option-c").value.trim(),
      D: $("#edit-option-d").value.trim(),
    };
    const answerInput = $('input[name="edit-answer"]:checked');
    const answer = answerInput ? answerInput.value : "";
    const numberRaw = $("#edit-number").value.trim();
    if (!chapter || !stem || Object.values(options).some((v) => !v) || !answer) {
      error.textContent = "请完整填写章节、题干、四个选项和正确答案";
      error.classList.remove("hidden");
      return;
    }
    const payload = {
      chapter,
      number: numberRaw ? Number(numberRaw) : null,
      section: $("#edit-section").value.trim(),
      section_title: $("#edit-section-title").value.trim(),
      source: $("#edit-source").value.trim(),
      stem,
      options,
      answer,
      analysis: $("#edit-analysis").value.trim(),
    };
    save.disabled = true;
    save.textContent = "保存中…";
    try {
      if (question) {
        await api(`/api/admin/questions/${question.id}`, { method: "PUT", body: payload });
        toast("修改已保存", "ok");
      } else {
        await api("/api/admin/questions", { method: "POST", body: payload });
        toast("题目已新增", "ok");
        state.admin.page = 1;
      }
      closeModal();
      await Promise.all([loadAdmin(), loadChapters(), refreshMe(true)]);
    } catch (e) {
      error.textContent = e.message;
      error.classList.remove("hidden");
      save.disabled = false;
      save.textContent = question ? "保存修改" : "新增题目";
    }
  }

  async function deleteQuestion(question) {
    if (!question) return;
    if (!confirm(`确定删除这道题？\n\n${question.stem.slice(0, 60)}`)) return;
    try {
      await api(`/api/admin/questions/${question.id}`, { method: "DELETE" });
      toast("题目已删除", "ok");
      if (state.admin.page > 1 && state.admin.items.length === 1) state.admin.page -= 1;
      await Promise.all([loadAdmin(), loadChapters(), refreshMe(true)]);
    } catch (e) {
      toast(e.message, "err");
    }
  }

  // ------------------------------------------------------------ boot
  function bindStatic() {
    bindLogin();
    bindQuiz();
    bindAdmin();
    $$(".nav-item").forEach((btn) => btn.addEventListener("click", () => switchTab(btn.dataset.tab)));
    $("#btn-refresh").addEventListener("click", async () => {
      toast("正在刷新…");
      await refreshAll(true);
      if (state.tab === "wrong") loadWrong();
      if (state.tab === "admin") loadAdmin();
      toast("已刷新", "ok");
    });
    $("#sheet-backdrop").addEventListener("click", closeSheet);
    $("#image-viewer-close").addEventListener("click", closeImageViewer);
    $("#image-viewer").addEventListener("click", (event) => {
      if (event.target === $("#image-viewer")) closeImageViewer();
    });
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape") {
        if (!$("#image-viewer").classList.contains("hidden")) closeImageViewer();
        else if (!$("#sheet").classList.contains("hidden")) closeSheet();
        else if (!$("#modal").classList.contains("hidden")) closeModal();
      }
    });
  }

  async function boot() {
    bindStatic();
    try {
      const me = await api("/api/session", { silent401: true });
      if (!me.user) {
        showLogin();
        return;
      }
      await enterApp(me);
    } catch (e) {
      showLogin();
      if (e.status !== 401) {
        const error = $("#login-error");
        error.textContent = e.message;
        error.classList.remove("hidden");
      }
    }
  }

  document.addEventListener("DOMContentLoaded", boot);
})();

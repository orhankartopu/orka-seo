"use strict";
const api = async (path, opts) => {
  const r = await fetch(path, Object.assign({ headers: { "Content-Type": "application/json" } }, opts));
  if (!r.ok) {
    let d; try { d = (await r.json()).detail; } catch (_) { d = r.statusText; }
    throw new Error(d || ("HTTP " + r.status));
  }
  return r.status === 204 ? null : r.json();
};
const esc = (s) => (s == null ? "" : String(s)).replace(/[&<>]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c]));

const App = {
  conv: null,

  init() {
    document.querySelectorAll("#nav a").forEach(a =>
      a.addEventListener("click", () => App.show(a.dataset.view)));
    document.getElementById("chat-input").addEventListener("keydown", e => {
      if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); App.sendChat(); }
    });
    this.refreshActiveModel();
    this.show("dashboard");
  },

  show(view) {
    document.querySelectorAll(".view").forEach(v => v.classList.add("hide"));
    document.getElementById("view-" + view).classList.remove("hide");
    document.querySelectorAll("#nav a").forEach(a => a.classList.toggle("active", a.dataset.view === view));
    this.load(view);
  },

  async refreshActiveModel() {
    try { const m = await api("/models/active"); document.getElementById("active-model").textContent = m.active; }
    catch (_) {}
  },

  load(view) {
    const fn = {
      dashboard: this.loadDashboard, conversations: this.loadConvs, tools: this.loadTools,
      models: this.loadModels, tasks: () => this.loadTasks(""), history: this.loadHistory,
      settings: this.loadSettings, chat: this.loadChat, agents: () => {}, knowledge: this.loadKnowledge,
    }[view];
    if (fn) fn.call(this);
  },

  // --- Dashboard ---
  async loadDashboard() {
    try {
      const [h, tasks, models] = await Promise.all([
        api("/health").catch(e => ({ status: "hata", _e: e.message })),
        api("/tasks"), api("/models").catch(() => []),
      ]);
      const done = tasks.filter(t => t.status === "completed").length;
      const fail = tasks.filter(t => t.status === "failed").length;
      document.getElementById("dash-stats").innerHTML = `
        <div class="stat"><div class="k">AI servisi</div><div class="v ${h.status === "ok" ? "green" : ""}">${h.status === "ok" ? "Aktif" : esc(h.status)}</div></div>
        <div class="stat"><div class="k">Aktif model</div><div class="v" style="font-size:18px">${esc(h.model || "—")}</div></div>
        <div class="stat"><div class="k">Yüklü model</div><div class="v">${models.length}</div></div>
        <div class="stat"><div class="k">Tamamlanan görev</div><div class="v">${done}</div></div>
        <div class="stat"><div class="k">Başarısız görev</div><div class="v">${fail}</div></div>`;
      document.getElementById("dash-tasks").innerHTML = this.tasksTable(tasks.slice(0, 6));
    } catch (e) { document.getElementById("dash-stats").innerHTML = `<div class="err">${esc(e.message)}</div>`; }
  },

  // --- Chat ---
  loadChat() { this.renderChat([]); if (this.conv) this.openConv(this.conv); },
  newChat() { this.conv = null; document.getElementById("chat-conv").textContent = "(yok — yeni başlat)"; this.renderChat([]); },
  renderChat(msgs) {
    const box = document.getElementById("chat-box");
    box.innerHTML = msgs.map(m =>
      `<div class="msg ${m.role}"><div><div class="bubble">${esc(m.content)}</div></div></div>`).join("")
      || `<div class="muted" style="text-align:center;padding:20px">Mesaj yok. Yazmaya başla.</div>`;
    box.scrollTop = box.scrollHeight;
  },
  async openConv(cid) {
    this.conv = cid;
    document.getElementById("chat-conv").textContent = cid;
    const msgs = await api(`/conversations/${cid}/messages`);
    this.renderChat(msgs);
    this.show("chat");
  },
  async sendChat() {
    const inp = document.getElementById("chat-input");
    const text = inp.value.trim(); if (!text) return;
    inp.value = "";
    if (!this.conv) {
      const c = await api("/conversations", { method: "POST", body: JSON.stringify({ title: text.slice(0, 40) }) });
      this.conv = c.id; document.getElementById("chat-conv").textContent = c.id;
    }
    const box = document.getElementById("chat-box");
    box.insertAdjacentHTML("beforeend", `<div class="msg user"><div><div class="bubble">${esc(text)}</div></div></div>`);
    box.insertAdjacentHTML("beforeend", `<div class="msg assistant" id="pending"><div><div class="bubble muted">…</div></div></div>`);
    box.scrollTop = box.scrollHeight;
    try {
      const res = await api("/chat", { method: "POST", body: JSON.stringify({ message: text, conversation_id: this.conv }) });
      document.getElementById("pending").outerHTML =
        `<div class="msg assistant"><div><div class="bubble">${esc(res.reply)}</div><div class="meta">${res.duration_ms} ms · ${res.tokens_completion} token</div></div></div>`;
    } catch (e) {
      document.getElementById("pending").outerHTML = `<div class="msg assistant"><div><div class="bubble err">${esc(e.message)}</div></div></div>`;
    }
    box.scrollTop = box.scrollHeight;
  },

  // --- Conversations ---
  async loadConvs() {
    const list = await api("/conversations");
    document.getElementById("conv-list").innerHTML = list.map(c => `
      <div class="list-item">
        <div><b>${esc(c.title)}</b> <span class="muted mono">${c.id}</span>
          <div class="muted">${c.message_count} mesaj · ${c.updated_at.slice(0, 16).replace("T", " ")}</div></div>
        <div class="row">
          <button class="sm" onclick="App.openConv('${c.id}')">Aç</button>
          <button class="sm ghost" onclick="App.renameConv('${c.id}')">Ad değiştir</button>
          <button class="sm danger" onclick="App.deleteConv('${c.id}')">Sil</button>
        </div>
      </div>`).join("") || `<p class="muted">Henüz konuşma yok.</p>`;
  },
  async createConv() {
    const t = document.getElementById("conv-new-title").value.trim() || "Yeni konuşma";
    await api("/conversations", { method: "POST", body: JSON.stringify({ title: t }) });
    document.getElementById("conv-new-title").value = ""; this.loadConvs();
  },
  async renameConv(cid) {
    const t = prompt("Yeni başlık:"); if (!t) return;
    await api(`/conversations/${cid}`, { method: "PATCH", body: JSON.stringify({ title: t }) });
    this.loadConvs();
  },
  async deleteConv(cid) {
    if (!confirm("Konuşma silinsin mi?")) return;
    await api(`/conversations/${cid}`, { method: "DELETE" });
    if (this.conv === cid) this.newChat();
    this.loadConvs();
  },

  // --- Agents ---
  async runAgent() {
    const task = document.getElementById("agent-task").value.trim(); if (!task) return;
    const box = document.getElementById("agent-result");
    box.classList.remove("hide"); box.innerHTML = `<span class="muted">Çalışıyor…</span>`;
    try {
      const r = await api("/agent", { method: "POST", body: JSON.stringify({ task }) });
      box.innerHTML = `<div class="flex-between"><b>Sonuç</b>
        <span class="pill tag">araç: ${esc(r.tool_used || "yok")}</span></div>
        <p class="mono">${esc(r.result)}</p>
        <details><summary class="muted">adımlar</summary>
        ${r.steps.map(s => `<div class="muted">• <b>${esc(s.stage)}</b>: ${esc(s.detail)}</div>`).join("")}</details>`;
    } catch (e) { box.innerHTML = `<div class="err">${esc(e.message)}</div>`; }
  },

  // --- Tools ---
  async loadTools() {
    const tools = await api("/tools");
    document.getElementById("tools-list").innerHTML = tools.map(t => `
      <div class="card">
        <div class="flex-between"><div><b>${esc(t.name)}</b> <span class="pill tag">${esc(t.category)}</span></div></div>
        <div class="muted" style="margin:4px 0 8px">${esc(t.description)}</div>
        <div class="row">
          <input id="tin-${t.name}" placeholder="${esc(t.input_hint || "girdi")}">
          <button class="sm" onclick="App.runTool('${t.name}')">Çalıştır</button>
        </div>
        <div class="mono" id="tout-${t.name}" style="margin-top:8px"></div>
      </div>`).join("");
  },
  async runTool(name) {
    const input = document.getElementById("tin-" + name).value;
    const out = document.getElementById("tout-" + name);
    out.textContent = "…";
    try { const r = await api(`/tools/${name}/run`, { method: "POST", body: JSON.stringify({ input }) }); out.textContent = r.result; }
    catch (e) { out.innerHTML = `<span class="err">${esc(e.message)}</span>`; }
  },

  // --- Models ---
  async loadModels() {
    try {
      const models = await api("/models");
      document.getElementById("models-list").innerHTML = `<div class="card"><table>
        <tr><th>Model</th><th>Boyut</th><th>Parametre</th><th>Quant</th><th></th></tr>
        ${models.map(m => `<tr>
          <td><b>${esc(m.name)}</b> ${m.active ? '<span class="pill completed">aktif</span>' : ''}</td>
          <td>${m.size_mb} MB</td><td>${esc(m.parameter_size || "—")}</td><td>${esc(m.quantization || "—")}</td>
          <td>${m.active ? "" : `<button class="sm" onclick="App.setModel('${m.name}')">Seç</button>`}</td>
        </tr>`).join("")}</table></div>`;
    } catch (e) { document.getElementById("models-list").innerHTML = `<div class="err">${esc(e.message)}</div>`; }
  },
  async setModel(name) {
    try { await api("/models/active", { method: "POST", body: JSON.stringify({ model: name }) });
      this.refreshActiveModel(); this.loadModels(); }
    catch (e) { alert(e.message); }
  },

  // --- Tasks ---
  tasksTable(tasks) {
    if (!tasks.length) return `<p class="muted">Görev yok.</p>`;
    return `<table><tr><th>Görev</th><th>Durum</th><th>Araç</th><th>Sonuç/Hata</th><th>Zaman</th></tr>
      ${tasks.map(t => `<tr>
        <td>${esc(t.description)}</td>
        <td><span class="pill ${t.status}">${t.status}</span></td>
        <td>${esc(t.tool_used || "—")}</td>
        <td class="mono">${esc((t.result || t.error || "").slice(0, 80))}</td>
        <td class="muted">${t.created_at.slice(11, 19)}</td></tr>`).join("")}</table>`;
  },
  async loadTasks(status) {
    const tasks = await api("/tasks" + (status ? "?status=" + status : ""));
    document.getElementById("tasks-list").innerHTML = `<div class="card">${this.tasksTable(tasks)}</div>`;
  },

  // --- History ---
  async loadHistory() {
    const h = await api("/history");
    document.getElementById("history-list").innerHTML = `<div class="card"><table>
      <tr><th>Tür</th><th>Model</th><th>Süre</th><th>Prompt tok.</th><th>Yanıt tok.</th><th>Not</th><th>Zaman</th></tr>
      ${h.map(x => `<tr><td><span class="pill tag">${esc(x.kind)}</span></td><td>${esc(x.model || "—")}</td>
        <td>${x.duration_ms ?? "—"} ms</td><td>${x.tokens_prompt ?? "—"}</td><td>${x.tokens_completion ?? "—"}</td>
        <td class="muted">${esc(x.detail || "")}</td><td class="muted">${(x.created_at || "").slice(11, 19)}</td></tr>`).join("")
      || `<tr><td colspan="7" class="muted">Kayıt yok.</td></tr>`}</table></div>`;
  },

  // --- Settings ---
  async loadSettings() {
    try {
      const [h, info] = await Promise.all([api("/health"), api("/models/info").catch(() => ({}))]);
      document.getElementById("settings-info").innerHTML = `
        <b>Sistem</b>
        <table style="margin-top:8px">
          <tr><td>Durum</td><td>${esc(h.status)}</td></tr>
          <tr><td>Ollama</td><td>${esc(h.ollama)}</td></tr>
          <tr><td>Aktif model</td><td>${esc(h.model)}</td></tr>
          <tr><td>Parametre</td><td>${esc(info.parameter_size || "—")} / ${esc(info.quantization || "—")}</td></tr>
        </table>`;
    } catch (e) { document.getElementById("settings-info").innerHTML = `<div class="err">${esc(e.message)}</div>`; }
    this.loadMemory();
  },
  async loadMemory() {
    const mem = await api("/memory");
    document.getElementById("memory-list").innerHTML = mem.map(m => `
      <div class="list-item"><div><b>${esc(m.key)}</b>: ${esc(m.value)}</div>
        <button class="sm danger" onclick="App.delMemory('${esc(m.key)}')">Sil</button></div>`).join("")
      || `<p class="muted">Kalıcı hafıza boş.</p>`;
  },
  async addMemory() {
    const key = document.getElementById("mem-key").value.trim();
    const value = document.getElementById("mem-val").value.trim();
    if (!key) return;
    await api("/memory", { method: "POST", body: JSON.stringify({ key, value }) });
    document.getElementById("mem-key").value = ""; document.getElementById("mem-val").value = "";
    this.loadMemory();
  },
  async delMemory(key) { await api("/memory/" + encodeURIComponent(key), { method: "DELETE" }); this.loadMemory(); },

  // --- Knowledge (RAG) ---
  async loadKnowledge() {
    try {
      const docs = await api("/rag/documents");
      document.getElementById("rag-docs").innerHTML = docs.length ? docs.map(d => `
        <div class="list-item"><div><b>${esc(d.name)}</b> <span class="pill tag">${esc(d.kind)}</span>
          <div class="muted">${d.chunks} parça · ${d.chars} karakter ${d.category ? "· " + esc(d.category) : ""}</div></div>
          <button class="sm danger" onclick="App.ragDelete('${d.id}')">Sil</button></div>`).join("")
        : `<p class="muted">Henüz doküman yok. Aşağıdan metin ekle.</p>`;
    } catch (e) { document.getElementById("rag-docs").innerHTML = `<div class="err">${esc(e.message)}</div>`; }
  },
  async ragAsk() {
    const q = document.getElementById("rag-q").value.trim(); if (!q) return;
    const box = document.getElementById("rag-answer");
    box.innerHTML = `<span class="muted">Yerel model kaynakları okuyor…</span>`;
    try {
      const r = await api("/rag/ask", { method: "POST", body: JSON.stringify({ query: q, k: 4 }) });
      box.innerHTML = `<div class="card" style="background:var(--panel-2)"><div style="white-space:pre-wrap">${esc(r.answer)}</div>
        ${r.note ? `<div class="meta" style="color:var(--yellow)">⚠ ${esc(r.note)}</div>` : ""}
        ${r.sources.length ? `<div style="margin-top:8px"><b class="muted" style="font-size:11px">KAYNAKLAR</b>
          ${r.sources.map((s, i) => `<div class="meta">[${i + 1}] ${esc(s.document)} — ${esc(s.section || "bölüm " + s.chunk_index)} (skor ${s.score})</div>`).join("")}</div>` : ""}</div>`;
    } catch (e) { box.innerHTML = `<div class="err">${esc(e.message)}</div>`; }
  },
  async ragAddText() {
    const name = document.getElementById("rag-name").value.trim();
    const text = document.getElementById("rag-text").value.trim();
    const cat = document.getElementById("rag-cat").value.trim();
    const msg = document.getElementById("rag-msg");
    if (!name || !text) { msg.textContent = "Ad ve metin gerekli."; return; }
    msg.textContent = "İndeksleniyor (embedding)…";
    try {
      const r = await api("/rag/documents/text", { method: "POST", body: JSON.stringify({ name, kind: "md", text, category: cat || null }) });
      msg.textContent = `Eklendi: ${r.chunks} parça.`;
      document.getElementById("rag-name").value = ""; document.getElementById("rag-text").value = "";
      this.loadKnowledge();
    } catch (e) { msg.innerHTML = `<span class="err">${esc(e.message)}</span>`; }
  },
  async ragDelete(id) { await api("/rag/documents/" + id, { method: "DELETE" }); this.loadKnowledge(); },
};
document.addEventListener("DOMContentLoaded", () => App.init());

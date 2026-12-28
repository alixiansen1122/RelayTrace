"use strict";
const pages = {
  workspace: "home",
  live: "liveTab",
  history: "historyTab",
  books: "booksTab",
  evaluation: "metrics",
};
const sources = {
  live: "MQTT 模拟",
  sample: "内置样例",
  import: "本地导入",
  lab: "隔离实验",
  http: "HTTP 接入",
};
let page = "workspace",
  epoch = 0,
  latest,
  auditId = 0,
  auditData,
  job;
const info = api("info")
  .then((data) => {
    $("runtime").textContent = data.model ? "本地模型就绪" : "离线规则模式";
    $("useModel").disabled = !data.model;
    $("useModel").checked = data.model;
    return data;
  })
  .catch(() => ({ model: false, mqtt: false }));
document
  .querySelectorAll("[data-close]")
  .forEach((b) => (b.onclick = () => $(b.dataset.close).close()));
function showPage(id) {
  epoch++;
  page = id;
  for (const [name, key] of Object.entries(pages)) {
    $(name).hidden = id !== name;
    $(key).classList.toggle("active", id === name);
  }
  $("legacy").hidden = !pages[id];
  window.dispatchEvent(new CustomEvent("relay-page", { detail: id }));
  if (id === "live" && latest) renderFlow(latest);
  if (id === "history") refreshHistory();
  if (id === "books") lookup();
}
for (const name of ["books", "live", "history"])
  $(pages[name]).onclick = () => showPage(name);

function renderFlow(d) {
  const phases = {
    idle: "等待启动",
    starting: "连接本地消息代理…",
    running: "正在接收",
    complete: "模拟完成",
    failed: "运行失败",
    stopped: "已停止",
  };
  const busy = ["starting", "running"].includes(d.phase);
  $("phase").textContent = d.installed ? phases[d.phase] : "请先安装 MQTT 依赖";
  $("transportInfo").textContent =
    d.error ||
    (!d.installed
      ? "python -m pip install -r requirements.txt"
      : d.topic || "选择场景，随时可停止");
  $("start").hidden = !d.installed || busy;
  $("halt").hidden = !busy;
  $("scenario").disabled = $("speed").disabled = busy;
  if (busy) $("scenario").value = d.mode;
  $("sent").textContent = d.sent + " / " + d.expected;
  $("broker").textContent = d.port ? "127.0.0.1:" + d.port : "本地端口";
  $("received").textContent = d.rows.length;
  $("restored").textContent = d.sessions.length;
  $("progress").max = d.expected || 1;
  $("progress").value = d.rows.length;
  $("freeze").disabled = !d.rows.length;
  $("feed").innerHTML =
    d.rows
      .slice()
      .reverse()
      .map(
        (m) =>
          "<div><small>" +
          new Date(m.at).toLocaleTimeString("zh-CN", { hour12: false }) +
          "." +
          m.at.split(".")[1].slice(0, 3) +
          "</small><code>" +
          esc(m.line) +
          "</code></div>",
      )
      .join("") || '<p class="empty">启动后在此查看订阅端收到的原始事件</p>';
  $("liveSessions").innerHTML =
    d.sessions
      .map(
        (s) =>
          '<div class="row"><code>' +
          esc(s.device) +
          " / " +
          esc(s.run) +
          "</code>" +
          pill(s.state) +
          "</div>",
      )
      .join("") || '<p class="empty">尚无数据</p>';
  return busy;
}
async function control(action) {
  try {
    const data = await api(
      action,
      action === "start"
        ? { mode: $("scenario").value, delay: Number($("speed").value) }
        : {},
    );
    if (!latest || !window.relayBridge.connected) renderFlow(data);
  } catch (e) {
    notice(e.message);
  }
}
$("start").onclick = () => control("start");
$("halt").onclick = () => control("stop");
$("freeze").onclick = async () => {
  if (!latest?.rows.length) return;
  try {
    const raw = latest.rows.map((r) => r.line).join("\n");
    await load(raw, false, false, "live");
    showPage("workspace");
    notice("已载入接收记录的副本，可保存快照");
  } catch (e) {
    notice(e.message);
  }
};

$("save").onclick = () => {
  $("snapshotName").value =
    sources[originKind] +
    " · " +
    new Date().toLocaleTimeString("zh-CN", { hour12: false });
  $("saveError").textContent = "";
  $("saveDlg").showModal();
  $("snapshotName").select();
};
$("saveForm").onsubmit = async (e) => {
  e.preventDefault();
  const b = e.currentTarget.querySelector(".primary");
  b.disabled = true;
  try {
    const data = await api("save", {
      log,
      source: originKind,
      title: $("snapshotName").value,
    });
    $("saveDlg").close();
    notice("已保存快照 #" + data.id + " · 在历史分析中对比");
  } catch (err) {
    $("saveError").textContent = err.message;
  } finally {
    b.disabled = false;
  }
};
const counts = ["ok", "waiting", "failed", "review"];
function bar(s) {
  return (
    '<div class="segments" aria-label="会话分布">' +
    counts
      .filter((k) => s.counts[k])
      .map(
        (k) =>
          '<progress class="' +
          k +
          '" title="' +
          stateName[k] +
          " " +
          s.counts[k] +
          '" max="1" value="1"></progress>',
      )
      .join("") +
    "</div>"
  );
}
async function refreshHistory() {
  const view = $("history"),
    step = ++epoch;
  try {
    const data = await api("history");
    if (step !== epoch) return;
    const list = data.snapshots;
    view.innerHTML =
      '<div class="heading row"><div><h1>历史分析</h1><p>本机保存 ' +
      list.length +
      ' / 100 份 · 按设备与轮次对比 · 各快照独立统计</p></div><button id="reloadHistory">刷新</button></div>';
    $("reloadHistory").onclick = refreshHistory;
    if (!list.length) {
      view.insertAdjacentHTML(
        "beforeend",
        '<section class="panel empty"><h2>从一次对照实验开始</h2><p>回到诊断台，先保存原始样例，再补入 ACK 并保存第二份。这里会列出变化的设备与轮次。</p><button id="begin" class="tint">前往诊断台</button></section>',
      );
      $("begin").onclick = () => showPage("workspace");
      return;
    }
    const options = list
      .map(
        (s) =>
          '<option value="' +
          s.id +
          '">#' +
          s.id +
          " " +
          esc(s.title) +
          "</option>",
      )
      .join("");
    if (list.length > 1) {
      view.insertAdjacentHTML(
        "beforeend",
        '<section class="panel pad compare"><div class="row"><h2>快照对比</h2><div class="buttons"><select id="before" aria-label="基准快照">' +
          options +
          '</select> → <select id="after" aria-label="目标快照">' +
          options +
          '</select><button id="compare" class="tint">对比</button></div></div><div id="delta"></div></section>',
      );
      $("before").selectedIndex = 1;
      let compareId = 0;
      $("compare").onclick = async () => {
        const req = ++compareId;
        const before = Number($("before").value),
          after = Number($("after").value);
        if (before === after) {
          $("delta").textContent = "请选择两份不同的快照";
          return;
        }
        const a = list.find((s) => s.id === before),
          b = list.find((s) => s.id === after);
        if (a.source !== b.source) {
          $("delta").textContent = "请选择相同来源，避免混合模拟与导入数据。";
          return;
        }
        try {
          const cmp = await api("compare", { before, after });
          if (req !== compareId || step !== epoch) return;
          const diffs = cmp.changes;
          const cell = (x) =>
            x
              ? pill(x.state) +
                " <code>" +
                esc(x.target || "—") +
                " · " +
                esc(x.code) +
                "</code>"
              : "—";
          $("delta").innerHTML =
            "<p>已确认 " +
            (a.counts.ok || 0) +
            " → " +
            (b.counts.ok || 0) +
            "　 ·　" +
            diffs.length +
            " 个会话新增、移除或判定有变化</p>" +
            differenceTable(diffs, cell);
        } catch (e) {
          notice(e.message);
        }
      };
      $("before").onchange = $("after").onchange = () => $("compare").click();
      $("compare").click();
    }
    view.insertAdjacentHTML(
      "beforeend",
      '<section class="panel pad"><div class="row"><h2>快照与故障分布</h2><div class="legend">' +
        counts.map((k) => pill(k)).join("") +
        '</div></div><div id="snapshots"></div></section>',
    );
    for (const s of list) {
      const row = document.createElement("div");
      row.className = "snap";
      const rate = Math.round((100 * (s.counts.ok || 0)) / s.total);
      const failures = Object.entries(s.reasons)
        .sort((a, b) => b[1] - a[1])
        .map(([k, n]) => esc(k) + " × " + n)
        .join("　");
      row.innerHTML =
        "<div><b>#" +
        s.id +
        "　" +
        esc(s.title) +
        "</b><small>" +
        sources[s.source] +
        " · " +
        new Date(s.created).toLocaleString("zh-CN") +
        '</small></div><div><div class="row"><small>' +
        s.total +
        " 次升级</small><b>确认率 " +
        rate +
        "%</b></div>" +
        bar(s) +
        "<small>" +
        (failures || "全部已确认") +
        '</small></div><div class="buttons"><button class="open">回放</button><button class="remove">删除</button></div>';
      const parts = counts.filter((k) => s.counts[k]);
      row
        .querySelectorAll("progress")
        .forEach((c, i) => (c.style.flexGrow = String(s.counts[parts[i]])));
      row.querySelector(".open").onclick = async () => {
        try {
          const saved = await api("snapshot", { id: s.id });
          await load(saved.raw, false, false, saved.source);
          showPage("workspace");
          notice("已载入 #" + s.id + " · 当前为快照副本");
        } catch (e) {
          notice(e.message);
        }
      };
      row.querySelector(".remove").onclick = async () => {
        if (!confirm("删除本机快照 #" + s.id + "？此操作无法撤销。")) return;
        try {
          await api("delete", { id: s.id });
          refreshHistory();
        } catch (e) {
          notice(e.message);
        }
      };
      $("snapshots").append(row);
    }
  } catch (e) {
    notice(e.message);
  }
}
function differenceTable(diffs, cell) {
  if (!diffs.length) return "";
  return (
    '<div class="table-wrap"><table><thead><tr><th>设备</th><th>轮次</th><th>之前</th><th>之后</th></tr></thead><tbody>' +
    diffs
      .map(
        (d) =>
          "<tr><td>" +
          esc(d.device) +
          "</td><td>" +
          esc(d.run) +
          "</td><td>" +
          cell(d.before) +
          "</td><td>" +
          cell(d.after) +
          "</td></tr>",
      )
      .join("") +
    "</tbody></table></div>"
  );
}
function card(b) {
  return (
    '<article class="panel pad"><small class="model">' +
    esc(b.id) +
    "</small><h3>" +
    esc(b.title) +
    "</h3><p>" +
    esc(b.text) +
    "</p><ol>" +
    b.checks.map((t) => "<li>" + esc(t) + "</li>").join("") +
    "</ol></article>"
  );
}
async function lookup() {
  const step = ++epoch;
  try {
    const data = await api("knowledge", { query: $("query").value });
    if (step === epoch)
      $("results").innerHTML =
        data.books.map(card).join("") ||
        '<div class="panel empty">未匹配，清空检索词可查看全部手册。</div>';
  } catch (e) {
    notice(e.message);
  }
}
$("lookup").onsubmit = (e) => {
  e.preventDefault();
  lookup();
};
$("query").onsearch = () => lookup();

function context() {
  return {
    log,
    device: selected.device,
    run: selected.run,
    source: originKind,
    question: $("question").value,
  };
}
function download(report, ctx) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(
    new Blob([report], { type: "text/markdown;charset=utf-8" }),
  );
  a.download = "relaytrace-" + ctx.device + "-" + ctx.run + ".md";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
$("export").onclick = async () => {
  const payload = context();
  try {
    const data = await api("investigate", { ...payload, use_model: false });
    download(data.report, payload);
  } catch (e) {
    notice(e.message);
  }
};
$("agent").onclick = async () => {
  job = context();
  $("caseName").textContent = job.device + " / " + job.run;
  $("audit").showModal();
  $("agentBody").innerHTML = "";
  await info;
  if ($("audit").open) plan([]);
};
$("audit").onclose = () => {
  auditId++;
  auditData = null;
};
const marked = () =>
  Array.from(
    document.querySelectorAll("#audit .check:checked"),
    (x) => x.value,
  );
$("again").onclick = () => plan(marked());
$("useModel").onchange = () => plan(marked());
$("report").onclick = () => download(auditData.report, job);
async function plan(done) {
  const id = ++auditId;
  $("again").disabled = $("report").disabled = true;
  $("agentStatus").textContent = "分析中…";
  $("agentMode").textContent = $("useModel").checked
    ? "本地模型推理中…"
    : "手册检索中…";
  $("agentBody").innerHTML =
    '<p class="empty">核对事件 → 查询同轮历史 → 检索手册 → 规划核查项</p>';
  try {
    const d = await api("investigate", {
      ...job,
      done,
      use_model: $("useModel").checked,
    });
    if (id !== auditId) return;
    auditData = d;
    $("agentMode").textContent = d.status;
    $("agentStatus").textContent =
      "已核对 " + d.done.length + " / " + Object.keys(d.actions).length + " 项";
    const intent = d.intent
      ? "工单分类　" + esc(d.intent.name) + " · " + guards[d.intent.guard][1]
      : "未填写工单描述";
    $("agentBody").innerHTML =
      '<div class="insight"><small>下一步 · ' +
      esc(d.ref) +
      "</small><h3>" +
      esc(
        d.choice ? d.actions[d.choice] : "请补充日志后复核，设备结论未改变。",
      ) +
      "</h3>" +
      (d.purpose ? "<p>核查目的　" + esc(d.purpose) + "</p>" : "") +
      (d.choice
        ? '<p class="evidence">相关事件　' +
          esc(d.tools[d.tools.length - 1].out) +
          "</p>"
        : "") +
      (d.reason ? "<p>模型建议，须核对　" + esc(d.reason) + "</p>" : "") +
      "</div>" +
      "<h3>证据核查 · " +
      esc(d.title) +
      "</h3><p>" +
      esc(d.fact) +
      " " +
      esc(d.trace.join(" ")) +
      "</p><p>" +
      intent +
      "</p><p>" +
      (d.previous
        ? "同来源最近快照 #" + d.previous.id + "　" + esc(d.previous.title)
        : "同来源历史中没有匹配的设备与轮次。") +
      "</p>" +
      '<h3>核查清单</h3><small>勾选已核对的项目，再点重新规划。助手不会向设备下发指令。</small><div class="checks">' +
      Object.entries(d.actions)
        .map(
          ([k, v]) =>
            '<label><input type="checkbox" class="check" value="' +
            k +
            '" ' +
            (d.done.includes(k) ? "checked" : "") +
            "><code>" +
            k +
            "</code><span>" +
            esc(v) +
            "</span></label>",
        )
        .join("") +
      "</div>" +
      "<details open><summary>工具调用与复现结果</summary>" +
      d.tools
        .map(
          (t) => "<p><code>" + esc(t.tool) + "</code>　" + esc(t.out) + "</p>",
        )
        .join("") +
      "</details>" +
      d.citations
        .map(
          (c) =>
            "<blockquote>" +
            esc(c.ref) +
            " · " +
            esc(c.title) +
            " · 第 " +
            c.page +
            " 页<p>" +
            esc(c.body) +
            "</p></blockquote>",
        )
        .join("") +
      "<h3>对客回复草稿</h3><p>" +
      esc(d.reply) +
      "</p><details><summary>查看 " +
      d.books.length +
      " 条手册依据</summary>" +
      d.books.map(card).join("") +
      "</details>";
    $("report").disabled = false;
    document.querySelectorAll(".check").forEach(
      (c) =>
        (c.onchange = () => {
          $("report").disabled = true;
          $("agentStatus").textContent = "清单已更新，请重新规划后下载";
        }),
    );
  } catch (e) {
    if (id !== auditId) return;
    $("agentBody").textContent = e.message;
    $("agentMode").textContent = "请求失败";
    $("agentStatus").textContent = "请重试";
  } finally {
    if (id === auditId) $("again").disabled = false;
  }
}

window.relayBridge = {
  connected: false,
  go(id) {
    if (id === "evaluation") $("metrics").click();
    else showPage(id);
  },
  state() {
    return { sessions, log, source: originKind };
  },
  flow(d) {
    latest = d;
    if (page === "live") renderFlow(d);
  },
  async open(text, source, device, run) {
    if (text !== log || source !== originKind)
      await load(text, false, false, source);
    selected =
      sessions.find((x) => x.device === device && x.run === run) || sessions[0];
    $("search").value = $("filter").value = "";
    renderList();
    renderDetail();
    showPage("workspace");
  },
  notice,
};
$("newTicket").onclick = async () => {
  if (!confirm("将本批完整日志和报告存入本机工单？请先确认已脱敏。")) return;
  $("newTicket").disabled = true;
  try {
    const t = await api("tickets", { ...context(), use_model: false });
    notice("已创建工单 #" + t.id);
    showPage("tickets");
  } catch (e) {
    notice(e.message);
  } finally {
    $("newTicket").disabled = !selected;
  }
};

"use strict";
const $ = (id) => document.getElementById(id);
const icons = {
  upload: "M12 16V3m-5 5 5-5 5 5M4 14v6h16v-6",
  file: "M14 3H5v18h14V8l-5-5v5h5M9 12h6m-6 4h6",
  arrow: "M4 12h16m-6-6 6 6-6 6",
  search: "M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0zm-2 5 6 6",
  star: "M10 3c1 7 2 8 9 9-7 1-8 2-9 9-1-7-2-8-8-9 6-1 7-2 8-9zm9-1v6m-3-3h6",
  all: "M3 6l9-4 9 4-9 4-9-4zm0 6 9 4 9-4M3 18l9 4 9-4",
  ok: "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0zM8 12l3 3 5-6",
  waiting: "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0zM12 7v5l3 2",
  failed: "M12 3 2 20h20L12 3zm0 6v4m0 3v.5",
  review: "M4 3h16v15H9l-5 3V3zm6 6a2 2 0 1 1 3 1.7L12 12m0 2v.3",
  restart: "M4 5v5h5m-5 0a8 8 0 1 1 1 7",
  play: "M7 4v16l12-8z",
  down: "M12 3v12m-5-5 5 5 5-5M4 20h16",
  power: "M12 2v9M7 5a9 9 0 1 0 10 0",
};
function icon(k, size = 17) {
  return (
    '<svg aria-hidden="true" viewBox="0 0 24 24" width="' +
    size +
    '" height="' +
    size +
    '" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="' +
    icons[k] +
    '"/></svg>'
  );
}
document
  .querySelectorAll("[data-icon]")
  .forEach((b) => b.insertAdjacentHTML("afterbegin", icon(b.dataset.icon)));
$("search-icon").innerHTML = icon("search", 16);
$("star").innerHTML = icon("star", 20);
const stateName = {
  all: "全部会话",
  ok: "已确认",
  waiting: "待确认",
  failed: "已失败",
  review: "需复核",
};
const eventInfo = {
  START: ["发起升级", "all", "play"],
  DOWNLOAD: ["开始下载", "all", "down"],
  TIMEOUT: ["下载超时", "waiting", "waiting"],
  RETRY: ["重新请求", "all", "restart"],
  VERIFY_OK: ["固件校验通过", "ok", "ok"],
  BOOT: ["设备启动", "ok", "power"],
  ACK: ["平台确认", "ok", "ok"],
  ROLLBACK: ["设备回滚", "failed", "restart"],
  VERIFY_FAIL: ["校验失败", "failed", "failed"],
};
// Illustrative customer tickets belong only to the demo, never to imported logs.
const examples = {
  "NX-1042": "设备已经升级，为什么平台还在升级中？",
  "NX-1048": "发生了自动回滚",
  "NX-1060": "下载总是超时，已经重试了三次",
  "NX-1051": "固件校验失败是怎么回事",
  "NX-1089": "运行版本与目标不一致怎么办",
  "NX-1073": "为什么同一个序号有不同事件",
};
const guards = {
  aligned: ["ok", "描述与日志一致，可按上方建议排查。"],
  mismatch: ["waiting", "描述与日志不一致，保留原判定，转人工复核。"],
  abstain: ["review", "相似度不足或分类接近，请补充具体症状。"],
};
const esc = (s) =>
  String(s)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;");
let demo,
  log = "",
  sessions = [],
  selected,
  sample = true,
  patched = false,
  serial = 0,
  update = 0,
  noticeTimer;
async function api(path, payload) {
  const res = await fetch(
    "/api/" + path,
    payload
      ? {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        }
      : {},
  );
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || "请求失败");
  return data;
}
function notice(msg) {
  $("notice").textContent = msg;
  $("notice").hidden = false;
  clearTimeout(noticeTimer);
  noticeTimer = setTimeout(() => ($("notice").hidden = true), 3600);
}
const pill = (s) =>
  '<span class="pill ' + s + '"><i></i>' + stateName[s] + "</span>";
const stat = (tone, title, value) =>
  '<div class="stat ' +
  tone +
  '"><span class="symbol">' +
  icon(tone, 23) +
  "</span><div><small>" +
  title +
  "</small><b>" +
  value +
  "</b></div></div>";
let originKind = "sample";
async function load(
  text,
  isSample,
  extra = false,
  origin = isSample ? "sample" : "import",
) {
  const req = ++update;
  const data = await api("analyze", { log: text });
  if (req !== update) return;
  sessions = data.sessions;
  log = text;
  sample = isSample;
  originKind = origin;
  patched = extra;
  $("reset").hidden = sample && !patched;
  window.dispatchEvent(new Event("relay-state"));
  $("source").textContent =
    (sample
      ? "模拟设备组 · fleet.log" + (patched ? " + late-ack.log" : "")
      : originKind === "live"
        ? "MQTT 模拟日志"
        : originKind === "sample"
          ? "样例快照"
          : sources[originKind]) +
    "　/　" +
    new Set(sessions.map((s) => s.device)).size +
    " 台设备　/　合并重复记录 " +
    sessions.reduce((n, s) => n + s.duplicates, 0) +
    " 条";
  $("stats").innerHTML = Object.entries(stateName)
    .map(([k, v]) =>
      stat(
        k,
        v,
        k === "all"
          ? sessions.length
          : sessions.filter((s) => s.state === k).length,
      ),
    )
    .join("");
  $("search").value = $("filter").value = "";
  selected = sessions[0];
  $("sessions").scrollTop = 0;
  renderList();
  renderDetail();
}
function renderList() {
  const needle = $("search").value.trim().toUpperCase(),
    state = $("filter").value;
  const rows = sessions.filter(
    (s) =>
      (!state || s.state === state) &&
      [s.device, s.run].some((v) => v.toUpperCase().includes(needle)),
  );
  $("listcount").textContent = rows.length + " 条";
  if (!rows.includes(selected)) {
    selected = rows[0];
    renderDetail();
  }
  $("sessions").innerHTML =
    rows
      .map(
        (s, i) =>
          '<button class="session" data-row="' +
          i +
          '" aria-pressed="' +
          (s === selected) +
          '"><span><strong>' +
          esc(s.device) +
          "</strong><small>" +
          esc(s.run) +
          " · " +
          s.title +
          "</small></span>" +
          pill(s.state) +
          "</button>",
      )
      .join("") || '<p class="empty">没有匹配会话</p>';
  $("sessions").onclick = (e) => {
    const b = e.target.closest("[data-row]");
    if (!b) return;
    selected = rows[Number(b.dataset.row)];
    for (const item of $("sessions").children)
      item.setAttribute("aria-pressed", item === b);
    renderDetail();
  };
}
function renderDetail() {
  ++serial;
  const s = selected;
  $("newTicket").disabled = $("export").disabled = $("agent").disabled = !s;
  document.querySelector("aside").hidden = !s;
  if (!s) {
    $("detail").innerHTML = '<p class="empty">调整筛选条件后查看事件</p>';
    return;
  }
  const lines = log.split(/\r\n|[\r\n\v\f\x1c-\x1e\x85\u2028\u2029]/);
  const track = s.events
    .map((e) => {
      const [name, tone, symbol] = eventInfo[e.kind];
      const src = e.lines.map((n) => "L" + n + "  " + lines[n - 1]).join("\n");
      return (
        '<div class="step ' +
        tone +
        '"><span class="node">' +
        icon(symbol, 16) +
        '</span><div class="step-info"><div class="row"><strong>' +
        name +
        " " +
        esc(e.version) +
        "</strong><code>" +
        e.kind +
        "</code></div><details><summary>序号 " +
        String(e.seq).padStart(2, "0") +
        "　·　行 " +
        e.lines[0] +
        (e.lines.length > 1 ? "　·　合并 " + e.lines.length + " 条" : "") +
        "</summary><pre>" +
        esc(src) +
        "</pre></details></div></div>"
      );
    })
    .join("");
  const change = sample && s.device === "NX-1042";
  $("detail").innerHTML =
    '<div class="row"><div class="device">' +
    esc(s.device) +
    "</div>" +
    pill(s.state) +
    '</div><div class="fields"><div><small>升级轮次</small><b>' +
    esc(s.run) +
    "</b></div><div><small>目标版本</small><b>" +
    esc(s.target || "待核实") +
    "</b></div><div><small>去重后事件</small><b>" +
    s.events.length +
    "</b></div></div>" +
    '<div class="row timeline-head"><h2>事件时间线</h2><span class="sub">按序号排序 · 展开查看原文</span></div><div class="track">' +
    track +
    "</div>" +
    (s.code === "ack"
      ? '<div class="missing">' +
        icon("waiting") +
        "等待平台确认 · 尚无 ACK 记录</div>"
      : "") +
    (change
      ? '<button class="tint change" id="patch">' +
        icon("restart") +
        (patched ? "撤销补录，回到原始样例" : "模拟补入迟到的 ACK") +
        "</button>"
      : "");
  if (change)
    $("patch").onclick = async () => {
      try {
        await load(
          patched ? demo.log : demo.log.trimEnd() + "\n" + demo.extra,
          true,
          !patched,
        );
        notice(
          patched ? "NX-1042　待确认 → 已确认，其他会话不变" : "已恢复模拟日志",
        );
      } catch (e) {
        notice(e.message);
      }
    };
  $("diagnosis").innerHTML =
    '<h2>诊断结论</h2><div class="' +
    s.state +
    '"><h3>' +
    icon(s.state, 19) +
    s.title +
    "</h3><p>" +
    s.fact +
    '</p></div><div class="next"><b>下一步排查</b><p>' +
    s.check +
    "</p></div>";
  $("question").value = sample ? examples[s.device] || "" : "";
  $("question").placeholder = "输入客户描述，匹配相似工单";
  $("answer").innerHTML = "";
  if ($("question").value) ask();
}
async function ask() {
  const current = ++serial;
  const { device, run } = selected;
  try {
    const d = await api("route", {
      log,
      device,
      run,
      question: $("question").value,
    });
    if (current !== serial) return;
    const [tone, hint] = guards[d.guard];
    $("answer").innerHTML =
      '<div class="row"><b>' +
      esc(d.name) +
      '</b><span class="sub">相似度 ' +
      d.similarity.toFixed(2) +
      "</span></div>" +
      (d.match ? "<p>相近样例「" + esc(d.match) + "」</p>" : "") +
      '<div class="hint ' +
      tone +
      '">' +
      hint +
      "</div>";
  } catch (e) {
    if (current === serial) notice(e.message);
  }
}
$("ask").onsubmit = (e) => {
  e.preventDefault();
  ask();
};
$("question").oninput = () => {
  ++serial;
  $("answer").innerHTML = "";
};
$("search").oninput = $("filter").onchange = renderList;
$("reset").onclick = () => load(demo.log, true).catch((e) => notice(e.message));
$("import").onclick = () => {
  $("raw").value = sample ? "" : log;
  $("file").value = "";
  $("input-error").textContent = "";
  $("modal").showModal();
};
$("close").onclick = () => $("modal").close();
$("file").onchange = async () => {
  const f = $("file").files[0];
  if (!f) return;
  $("input-error").textContent = "";
  $("raw").value = "";
  try {
    if (f.size > 262144) throw Error("文件超过 256 KiB");
    $("raw").value = new TextDecoder("utf-8", { fatal: true }).decode(
      await f.arrayBuffer(),
    );
  } catch (e) {
    $("input-error").textContent = e.message;
  }
};
$("load").onsubmit = async (e) => {
  e.preventDefault();
  try {
    await load($("raw").value, false);
    $("modal").close();
  } catch (err) {
    $("input-error").textContent = err.message;
  }
};
function tab(evalMode) {
  showPage(evalMode ? "evaluation" : "workspace");
}
$("home").onclick = () => tab(false);
$("metrics").onclick = async () => {
  tab(true);
  const view = $("evaluation");
  if (view.childElementCount) return;
  try {
    const d = await api("eval");
    view.innerHTML =
      '<div class="heading"><h1>工单分类评测</h1><p>独立合成测试集 · ' +
      d.train +
      " 条训练语句 · " +
      d.size +
      " 条测试语句 · 6 类故障意图及域外拒答</p></div>" +
      '<div class="numbers">' +
      stat("all", "分类正确（含拒答）", d.correct + " / " + d.size) +
      stat("review", "关键词规则正确", d.baseline + " / " + d.size) +
      stat("ok", "域外问题拒答", d.rejected + " / " + d.other) +
      stat("waiting", "域内问题作答", d.covered + " / " + d.known) +
      "</div>" +
      '<div class="panel evalbody"><div class="row"><h2>逐条核对</h2><label><input type="checkbox" id="errors" checked> 只看错例</label></div><p>中文字符 TF-IDF + 3 近邻投票。相似度衡量文本接近程度，不代表正确概率。这里展示自编语句的结果，不能推断线上准确率。</p><div class="table-wrap"><table><thead><tr><th>工单原文</th><th>预期</th><th>关键词规则</th><th>分类器</th></tr></thead><tbody id="cases"></tbody></table></div></div>';
    const draw = () => {
      $("cases").innerHTML = d.rows
        .filter((r) => !$("errors").checked || r.predicted !== r.actual)
        .map(
          (r) =>
            "<tr><td>" +
            esc(r.text) +
            "</td><td>" +
            d.labels[r.actual] +
            "</td><td>" +
            d.labels[r.baseline] +
            '</td><td class="' +
            (r.predicted === r.actual ? "good" : "bad") +
            '">' +
            d.labels[r.predicted] +
            "</td></tr>",
        )
        .join("");
    };
    $("errors").onchange = draw;
    draw();
  } catch (e) {
    notice(e.message);
  }
};
api("demo")
  .then((data) => {
    demo = data;
    if (!log && !update) return load(demo.log, true);
  })
  .catch((e) => notice(e.message));

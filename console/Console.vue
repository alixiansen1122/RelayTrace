<script setup lang="ts">
import { ref, shallowRef, computed, onMounted, onUnmounted } from "vue";
import {
  LayoutDashboard,
  Layers,
  MonitorSmartphone,
  Radio,
  Activity,
  ChartNoAxesCombined,
  BookOpen,
  FlaskConical,
  ClipboardList,
  History,
  ChevronRight,
  PanelLeft,
  ArrowUpRight,
  TriangleAlert,
  ShieldCheck,
  Network,
  Cpu,
} from "lucide-vue-next";
import Charts from "./Charts.vue";
import Experiments from "./Experiments.vue";
import Knowledge from "./Knowledge.vue";
import Tickets from "./Tickets.vue";
import {
  bridge,
  request,
  save,
  sources,
  names,
  type Session,
  type Flow,
  type Batch,
} from "./api";
const nav = [
  ["overview", "运行总览", LayoutDashboard],
  ["devices", "设备中心", MonitorSmartphone],
  ["workspace", "升级诊断", Activity],
  ["live", "实时设备", Radio],
  ["history", "历史分析", History],
  ["library", "知识库", BookOpen],
  ["tickets", "工单中心", ClipboardList],
  ["lab", "故障实验室", FlaskConical],
  ["evaluation", "模型评测", ChartNoAxesCombined],
] as const;
const current = ref("overview"),
  compact = ref(false),
  online = ref(false),
  llm = ref(false),
  dense = ref(false);
const state = shallowRef<Batch>(bridge.state()),
  flow = shallowRef<Flow>();
const search = ref(""),
  scope = ref("batch"),
  filter = ref(""),
  all = ref(false);
const rows = computed(() => state.value.sessions);
const pending = computed(() => rows.value.filter((x) => x.state !== "ok"));
const cards = computed(
  () =>
    [
      [
        "设备总数",
        new Set(rows.value.map((s) => s.device)).size,
        MonitorSmartphone,
        "blue",
      ],
      [
        "已确认",
        rows.value.filter((x) => x.state === "ok").length,
        ShieldCheck,
        "green",
      ],
      [
        "待确认",
        rows.value.filter((x) => x.state === "waiting").length,
        History,
        "amber",
      ],
      [
        "失败或需复核",
        pending.value.filter((x) => x.state !== "waiting").length,
        TriangleAlert,
        "rose",
      ],
    ] as const,
);
const visible = computed(() => {
  const params =
    scope.value === "batch"
      ? state.value.sessions
      : flow.value?.external.sessions || [];
  return params.filter(
    (s) =>
      (!filter.value || s.state === filter.value) &&
      [s.device, s.run, s.target].some((t) =>
        t?.toLowerCase().includes(search.value.toLowerCase()),
      ),
  );
});
const devices = computed(() => flow.value?.external.devices || []);
function detail(s: Session, external = false) {
  bridge
    .open(
      external ? flow.value!.external.log : state.value.log,
      external ? "http" : state.value.source,
      s.device,
      s.run,
    )
    .catch((e) => bridge.notice(e.message));
}
function show(id: string) {
  bridge.go(id);
}
function onPage(event: Event) {
  current.value = (event as CustomEvent<string>).detail;
  window.scrollTo(0, 0);
}
function update() {
  state.value = bridge.state();
}
let socket: WebSocket,
  retry: number,
  active = true;
function connect() {
  socket = new WebSocket(
    (location.protocol === "https:" ? "wss://" : "ws://") +
      location.host +
      "/ws",
  );
  socket.onopen = () => {
    bridge.connected = online.value = true;
  };
  socket.onmessage = (event) => {
    const data: Flow = JSON.parse(event.data);
    flow.value = data;
    bridge.flow(data.live);
  };
  socket.onclose = () => {
    bridge.connected = online.value = false;
    if (active) retry = window.setTimeout(connect, 1800);
  };
}

onMounted(() => {
  window.addEventListener("relay-page", onPage);
  window.addEventListener("relay-state", update);
  request<{ model: boolean; dense: boolean }>("info")
    .then((d) => {
      llm.value = d.model;
      dense.value = d.dense;
    })
    .catch((e) => bridge.notice(e.message));
  connect();
});
onUnmounted(() => {
  active = false;
  clearTimeout(retry);
  socket?.close();
  window.removeEventListener("relay-page", onPage);
  window.removeEventListener("relay-state", update);
});
</script>
<template>
  <div class="rail" :class="{ mini: compact }">
    <div class="mark">
      <span><Layers :size="23" /></span>RelayTrace
    </div>
    <div class="link-list">
      <template v-for="[id, label, icon] in nav" :key="id">
        <div v-if="id === 'overview' || id === 'library'" class="nav-section">
          {{ id === "overview" ? "设备运维" : "分析与验证" }}
        </div>
        <button
          :data-nav="id"
          :class="{ chosen: current === id }"
          @click="show(id)"
        >
          <component :is="icon" :size="18" />{{ label
          }}<i v-if="id === 'live' && flow?.live.phase === 'running'"></i>
        </button>
      </template>
    </div>
    <div class="rail-foot">
      <div><Cpu :size="17" />{{ llm ? "本地 Qwen 推理" : "手册推荐模式" }}</div>
      <small>{{ dense ? "BGE 中文检索" : "BM25 关键词检索" }}　·　v1.5</small>
    </div>
  </div>
  <div class="topline">
    <div>
      <button class="toggle" aria-label="切换导航" @click="compact = !compact">
        <PanelLeft :size="18" /></button
      >RelayTrace <ChevronRight :size="15" />
      <b>{{ nav.find((n) => n[0] === current)?.[1] }}</b>
    </div>
    <div class="connection" :class="{ offline: !online }">
      <i></i>{{ online ? "WebSocket 已连接" : "正在重新连接" }}
    </div>
  </div>
  <div v-if="current === 'overview' || current === 'devices'" class="desk">
    <div class="lead">
      <div>
        <h1>{{ current === "overview" ? "设备运行总览" : "设备中心" }}</h1>
        <p v-if="current === 'overview'">
          {{ sources[state.source] }}　/　{{ rows.length }} 次升级会话　/　{{
            rows.reduce((a, x) => a + x.duplicates, 0)
          }}
          条重复记录已合并
        </p>
        <p v-else>按设备与升级轮次查看版本、事件和当前判定</p>
      </div>
      <div class="buttons">
        <button @click="show('live')"><Radio :size="16" />MQTT 模拟</button
        ><button class="primary" @click="show('workspace')">
          进入诊断台<ArrowUpRight :size="16" />
        </button>
      </div>
    </div>
    <template v-if="current === 'overview'">
      <div class="metricgrid">
        <section
          v-for="[title, value, icon, color] in cards"
          :key="title"
          class="panel metric"
        >
          <span :class="color"><component :is="icon" :size="23" /></span>
          <div>
            <small>{{ title }}</small
            ><strong>{{ value }}</strong>
          </div>
        </section>
      </div>
      <Charts :rows="rows" />
      <section class="panel inset">
        <div class="cap">
          <h2>
            待排查会话<span class="counter">{{ pending.length }}</span>
          </h2>
          <button class="link" @click="show('devices')">
            全部设备 <ChevronRight :size="15" />
          </button>
        </div>
        <div class="scroll">
          <table>
            <thead>
              <tr>
                <th>设备编号</th>
                <th>轮次</th>
                <th>目标版本</th>
                <th>诊断结论</th>
                <th>状态</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="s in pending.slice(0, all ? pending.length : 5)"
                :key="s.device + '#' + s.run"
              >
                <td>
                  <b>{{ s.device }}</b>
                </td>
                <td>{{ s.run }}</td>
                <td>{{ s.target || "—" }}</td>
                <td>{{ s.title }}</td>
                <td>
                  <span class="pill" :class="s.state"
                    ><i></i>{{ names[s.state] }}</span
                  >
                </td>
                <td>
                  <button class="link" @click="detail(s)">
                    查证据 <ChevronRight :size="14" />
                  </button>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <p class="empty" v-if="!pending.length">当前批次没有待排查会话</p>
        <button v-if="pending.length > 5" class="link more" @click="all = !all">
          {{ all ? "收起" : "展开其余 " + (pending.length - 5) + " 条" }}
        </button>
      </section>
    </template>
    <template v-else>
      <div class="tabs">
        <button
          :class="{ current: scope === 'batch' }"
          @click="scope = 'batch'"
        >
          当前批次 · {{ sources[state.source] }}</button
        ><button :class="{ current: scope === 'http' }" @click="scope = 'http'">
          HTTP 接入 · {{ devices.length }} 台
        </button>
      </div>
      <section class="panel inset" v-if="scope === 'http'">
        <div class="cap">
          <h2><Network :size="18" />本机接入</h2>
          <button
            v-if="flow?.external.log"
            @click="save(flow.external.log, 'events.log')"
          >
            导出事件
          </button>
        </div>
        <p>
          向 /api/ingest 发送 JSON 心跳或单条事件。超过 60
          秒无心跳标记离线，重启服务清空缓冲。
        </p>
        <pre>
{"device":"A7","model":"ESP32","battery":86,"rssi":-67,"event":"A7 R1 1 START 2.4.1"}</pre
        >
        <div class="scroll" v-if="devices.length">
          <table>
            <thead>
              <tr>
                <th>设备</th>
                <th>型号</th>
                <th>电量</th>
                <th>信号</th>
                <th>心跳</th>
                <th>最近接收</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="d in devices" :key="d.device">
                <td>{{ d.device }}</td>
                <td>{{ d.model }}</td>
                <td>{{ d.battery }}%</td>
                <td>{{ d.rssi }} dBm</td>
                <td>{{ d.online ? "在线" : "离线" }}</td>
                <td>{{ new Date(d.seen).toLocaleTimeString() }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
      <section class="panel inset">
        <div class="cap">
          <h2>
            升级记录<span class="counter">{{ visible.length }}</span>
          </h2>
          <div class="buttons">
            <input v-model="search" placeholder="搜索设备、版本或轮次" /><select
              v-model="filter"
            >
              <option value="">全部状态</option>
              <option
                v-for="s in ['ok', 'waiting', 'failed', 'review']"
                :value="s"
              >
                {{ names[s] }}
              </option>
            </select>
          </div>
        </div>
        <div class="scroll">
          <table>
            <thead>
              <tr>
                <th>设备编号</th>
                <th>轮次</th>
                <th>目标</th>
                <th>启动版本</th>
                <th>事件数</th>
                <th>结论</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="s in visible" :key="s.device + '#' + s.run">
                <td>{{ s.device }}</td>
                <td>{{ s.run }}</td>
                <td>{{ s.target || "—" }}</td>
                <td>
                  {{ s.events.find((e) => e.kind === "BOOT")?.version || "—" }}
                </td>
                <td>{{ s.events.length }}</td>
                <td>{{ s.title }}</td>
                <td>
                  <button class="link" @click="detail(s, scope === 'http')">
                    打开诊断
                  </button>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <p v-if="!visible.length" class="empty">没有匹配的接入记录</p>
      </section></template
    >
  </div>
  <Experiments v-if="current === 'lab'" />
  <Knowledge v-if="current === 'library'" :dense="dense" />
  <Tickets v-if="current === 'tickets'" />
</template>

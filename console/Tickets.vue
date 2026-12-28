<script setup lang="ts">
import { ref, onMounted } from "vue";
import {
  request,
  bridge,
  save,
  names,
  sources,
  type Snapshot,
  type Ticket,
} from "./api";
const rows = ref<Snapshot[]>([]),
  active = ref<Ticket>(),
  raw = ref(""),
  error = ref("");
async function select(id: number) {
  error.value = "";
  active.value = await request<Ticket>("tickets/" + id);
  raw.value = active.value.retest || active.value.raw;
}
async function refresh() {
  rows.value = await request("tickets");
  if (rows.value.length) await select(rows.value[0].id);
  else active.value = undefined;
}
onMounted(() => refresh().catch((e) => (error.value = String(e))));
async function action(a: string) {
  if (!active.value) return;
  if (a === "delete" && !confirm("永久删除本机工单、报告和关联日志？")) return;
  const id = active.value.id;
  try {
    await request("tickets/" + id, { action: a, log: raw.value });
    if (a === "delete") await refresh();
    else {
      await select(id);
      rows.value = await request("tickets");
    }
  } catch (e) {
    error.value = String(e);
  }
}
function exportReport(t: Ticket) {
  save(
    t.report +
      "\n## 处理记录\n\n" +
      t.timeline.map((x) => "- " + x).join("\n") +
      "\n",
    "ticket-" + t.id + ".md",
  );
}
</script>
<template>
  <div class="desk">
    <div class="lead">
      <div>
        <h1>工单中心</h1>
        <p>
          保留原始诊断。只有同设备、同轮次的补充证据通过复核，工单才能关闭。
        </p>
      </div>
      <button class="primary" @click="bridge.go('workspace')">
        前往诊断台建单
      </button>
    </div>
    <p v-if="error" class="bad" role="alert">{{ error }}</p>
    <div class="docgrid" v-if="active">
      <section class="panel inset">
        <h2>
          本地工单<span class="counter">{{ rows.length }}</span>
        </h2>
        <button
          class="trow"
          v-for="r in rows"
          :key="r.id"
          :class="{ selected: r.id === active.id }"
          @click="select(r.id)"
        >
          <div>
            <b>#{{ r.id }} · {{ r.device }}</b
            ><small>{{ r.title }} · {{ sources[r.source] }}</small>
          </div>
          <span class="pill" :class="r.status === 'closed' ? 'ok' : 'review'">{{
            r.status === "review" ? "排查中" : names[r.status]
          }}</span>
        </button>
      </section>
      <section class="panel inset">
        <div class="cap">
          <h2>#{{ active.id }}　{{ active.device }} / {{ active.run }}</h2>
          <div class="buttons">
            <button class="link" @click="exportReport(active)">下载报告</button
            ><button class="link" @click="action('delete')">删除</button>
          </div>
        </div>
        <div class="steps">
          <p v-for="(t, i) in active.timeline">{{ i + 1 }}　{{ t }}</p>
        </div>
        <button
          class="primary"
          v-if="active.status === 'open'"
          @click="action('review')"
        >
          开始排查
        </button>
        <div v-if="active.status === 'review'">
          <h3>原记录与补录</h3>
          <p>
            追加同轮次的新事件，保留所有原始记录。若是不可逆的失败终态，可标记为归档。
          </p>
          <textarea v-model="raw" rows="7" aria-label="复核日志"></textarea>
          <div class="buttons">
            <button class="primary" @click="action('retest')">运行复核</button
            ><button @click="action('archive')">归档未解决项</button>
          </div>
        </div>
        <details open>
          <summary>初次诊断报告</summary>
          <pre>{{ active.report }}</pre>
        </details>
        <details v-if="active.retest">
          <summary>最后复核记录</summary>
          <pre>{{ active.retest }}</pre>
        </details>
      </section>
    </div>
    <div v-else class="panel empty">
      <h3>尚未创建工单</h3>
      <p>在升级诊断页选中会话，点击「建工单」即可开始跟踪。</p>
    </div>
  </div>
</template>

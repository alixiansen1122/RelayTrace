<script setup lang="ts">
import { computed, ref, onMounted } from "vue";
import { Play, Download, FlaskConical } from "lucide-vue-next";
import { request, bridge, save, type Experiment, type Suite } from "./api";
const items = ref<Experiment[]>([]),
  keys = ref<string[]>([]),
  seed = ref(42),
  repeat = ref(1),
  version = ref("2.4.1");
const data = ref<Suite>(),
  loading = ref(false),
  only = ref(false);
const groups = computed(() => [...new Set(items.value.map((c) => c.group))]);
const visible = computed(
  () => data.value?.cases.filter((c) => !only.value || !c.passed) || [],
);
function all() {
  keys.value = items.value.map((c) => c.key);
}
onMounted(async () => {
  try {
    items.value = await request("scenarios");
    all();
  } catch (e) {
    bridge.notice(String(e));
  }
});
async function run() {
  loading.value = true;
  try {
    data.value = await request("experiments", {
      keys: keys.value,
      seed: seed.value,
      repeat: repeat.value,
      version: version.value,
    });
    only.value = false;
  } catch (e) {
    bridge.notice(String(e));
  } finally {
    loading.value = false;
  }
}
</script>
<template>
  <div class="desk">
    <div class="lead">
      <div>
        <h1>故障实验室</h1>
        <p>
          对合成升级流施加扰动，独立比对预期诊断和去重结果。不会连接真实设备。
        </p>
      </div>
      <button
        class="primary"
        :disabled="loading || !keys.length"
        id="runBatch"
        @click="run"
      >
        <Play :size="15" />运行 {{ keys.length * repeat }} 项测试
      </button>
    </div>
    <div class="labgrid">
      <section class="panel inset">
        <div class="cap">
          <h2>场景选择</h2>
          <button
            class="link"
            @click="keys.length === items.length ? (keys = []) : all()"
          >
            {{ keys.length === items.length ? "清空" : "全选" }}
          </button>
        </div>
        <div v-for="g in groups" class="group">
          <b>{{ g }}</b>
          <label
            v-for="s in items.filter((x) => x.group === g)"
            :key="s.key"
            :title="s.expectation"
            ><input type="checkbox" v-model="keys" :value="s.key" />{{
              s.name
            }}</label
          >
        </div>
      </section>
      <div>
        <section class="panel inset settings">
          <label>目标版本<input v-model.trim="version" maxlength="40" /></label
          ><label
            >随机种子<input
              type="number"
              v-model.number="seed"
              min="0"
              max="999999" /></label
          ><label
            >重复轮数<input
              type="number"
              v-model.number="repeat"
              min="1"
              max="20"
          /></label>
        </section>
        <section class="panel inset" v-if="data">
          <div class="cap">
            <h2>最近一次执行</h2>
            <button
              class="link"
              @click="save(JSON.stringify(data, null, 2), 'test-report.json')"
            >
              <Download :size="15" />导出 JSON
            </button>
          </div>
          <div class="resultline">
            <strong>{{ data.passed }} / {{ data.total }}</strong>
            通过　·　引擎耗时 {{ data.elapsed_ms }} ms<label
              ><input type="checkbox" v-model="only" />只看失败</label
            >
          </div>
          <div class="scroll testrows">
            <table>
              <thead>
                <tr>
                  <th>场景</th>
                  <th>种子</th>
                  <th>预期 / 实际</th>
                  <th>断言</th>
                  <th></th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="c in visible" :key="c.key + c.seed">
                  <td>{{ c.name }}</td>
                  <td>{{ c.seed }}</td>
                  <td>
                    <code>{{ c.expected }} / {{ c.actual }}</code>
                  </td>
                  <td>
                    <span class="pill" :class="c.passed ? 'ok' : 'failed'">{{
                      c.passed ? "通过" : "失败"
                    }}</span>
                  </td>
                  <td>
                    <button class="link" @click="bridge.open(c.log, 'lab')">
                      回放
                    </button>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <p v-if="!visible.length" class="empty">本批次没有失败用例</p>
        </section>
        <section v-else class="panel empty">
          <FlaskConical :size="38" />
          <h3>从正常升级链开始</h3>
          <p>选择故障类型，再运行测试。每个结果都能回放原始日志。</p>
          <pre>START → DOWNLOAD → VERIFY_OK → BOOT → ACK</pre>
        </section>
      </div>
    </div>
  </div>
</template>

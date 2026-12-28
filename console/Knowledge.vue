<script setup lang="ts">
import { ref, onMounted } from "vue";
import { Upload, Search, BookOpen } from "lucide-vue-next";
import { request, bridge, type Hit, type Document } from "./api";
defineProps<{ dense: boolean }>();
const docs = ref<Document[]>([]),
  hits = ref<Hit[]>([]),
  input = ref<HTMLInputElement>(),
  q = ref("缺少平台确认"),
  busy = ref(false),
  error = ref("");
async function search() {
  if (!q.value) return;
  busy.value = true;
  error.value = "";
  try {
    hits.value = await request("search?q=" + encodeURIComponent(q.value));
  } catch (e) {
    error.value = String(e);
    hits.value = [];
  } finally {
    busy.value = false;
  }
}
async function refresh() {
  docs.value = await request("documents");
  await search();
}
onMounted(() => refresh().catch((e) => (error.value = String(e))));
async function importDoc() {
  const file = input.value?.files?.[0];
  if (!file) return;
  const b = new FormData();
  b.append("file", file);
  busy.value = true;
  error.value = "";
  try {
    await request("documents", b);
    await refresh();
    bridge.notice("索引完成，可按问题检索");
  } catch (e) {
    error.value = String(e);
  } finally {
    busy.value = false;
    if (input.value) input.value.value = "";
  }
}
async function remove(id: number) {
  if (!confirm("删除该文档的本地文本和索引？已保存的报告不会被改写。")) return;
  try {
    await request("documents/" + id, undefined, "DELETE");
    await refresh();
  } catch (e) {
    error.value = String(e);
  }
}
</script>
<template>
  <div class="desk">
    <div class="lead">
      <div>
        <h1>技术知识库</h1>
        <p>
          {{
            dense
              ? "BGE 中文向量 + BM25 关键词混合检索"
              : "BM25 关键词检索 · 未配置 BGE"
          }}　/　8 份内置手册
        </p>
      </div>
      <div class="buttons">
        <button @click="bridge.go('books')">
          <BookOpen :size="16" />内置手册</button
        ><button
          class="primary"
          id="uploadDoc"
          :disabled="busy"
          @click="input?.click()"
        >
          <Upload :size="16" />导入文档</button
        ><input
          type="file"
          hidden
          ref="input"
          accept=".md,.txt,.pdf"
          @change="importDoc"
        />
      </div>
    </div>
    <div class="docgrid">
      <section class="panel inset">
        <h2>
          我的文档<span class="counter">{{ docs.length }}</span>
        </h2>
        <p>
          支持 4 MiB 以内的文本 PDF、TXT 和 Markdown。只导入有权处理的脱敏文件。
        </p>
        <p>
          分段和索引保存在本机，可作为本地模型的参考材料。扫描件请先做 OCR。
        </p>
        <div v-for="d in docs" class="doc" :key="d.id">
          <b>D{{ d.id }}　{{ d.title }}</b
          ><small>{{ d.chunks }} 个片段 · {{ d.indexed }} 个向量</small
          ><button class="link" @click="remove(d.id)">删除</button>
        </div>
        <p v-if="!docs.length" class="empty">还没有导入文档</p>
      </section>
      <section class="panel inset">
        <form class="kbsearch" @submit.prevent="search">
          <input
            v-model.trim="q"
            maxlength="240"
            id="terms"
            placeholder="输入故障现象、术语或事件码"
            required
          /><button class="primary" :disabled="busy">
            <Search :size="16" />{{ busy ? "处理中" : "检索" }}
          </button>
        </form>
        <p class="bad" role="alert" v-if="error">{{ error }}</p>
        <article v-for="d in hits" :key="d.ref" class="doc">
          <b>{{ d.ref }}　{{ d.title }}　·　第 {{ d.page }} 页</b>
          <p>{{ d.body }}</p>
          <small
            >BM25 {{ d.bm25 }}　{{
              d.cosine !== null ? "余弦相似度 " + d.cosine : ""
            }}</small
          >
        </article>
        <p v-if="!busy && !error && !hits.length" class="empty">
          没有足够相近的片段，请尝试换一个关键词。
        </p>
      </section>
    </div>
  </div>
</template>

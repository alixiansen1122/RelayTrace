<script setup lang="ts">
import { onMounted, onBeforeUnmount, watch, ref, computed } from "vue";
import { init, use, type ECharts } from "echarts/core";
import { BarChart, PieChart } from "echarts/charts";
import { TooltipComponent, GridComponent } from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";
import { names, type Session } from "./api";
use([BarChart, PieChart, TooltipComponent, GridComponent, CanvasRenderer]);
const props = defineProps<{ rows: Session[] }>();
const bar = ref<HTMLElement>(),
  pie = ref<HTMLElement>();
let chart: ECharts, ring: ECharts, observer: ResizeObserver;
const palette = ["#2d62e6", "#f5ad36", "#ea6263", "#8958d7"];
const stats = computed(() =>
  ["ok", "waiting", "failed", "review"].map((k, i) => ({
    name: names[k],
    value: props.rows.filter((s) => s.state === k).length,
    color: palette[i],
  })),
);
const volumes = computed(() => {
  const map = new Map<string, number>();
  for (const s of props.rows)
    map.set(
      s.device,
      (map.get(s.device) || 0) +
        s.events.reduce((n, e) => n + e.lines.length, 0),
    );
  return [...map].sort((a, b) => b[1] - a[1]).slice(0, 10);
});
function draw() {
  if (!chart) return;
  const v = volumes.value;
  chart.setOption({
    animation: false,
    grid: { left: 25, right: 15, bottom: 32, top: 22 },
    tooltip: {
      trigger: "axis",
      renderMode: "richText",
      axisPointer: { type: "shadow" },
    },
    xAxis: {
      type: "category",
      data: v.map((x) => x[0]),
      axisTick: { show: false },
      axisLine: { show: false },
      axisLabel: {
        fontSize: 11,
        color: "#627696",
        formatter: (x: string) =>
          x.length > 8 ? "…" + x.slice(-6) : x.replace("NX-", ""),
      },
    },
    yAxis: {
      type: "value",
      minInterval: 1,
      axisLabel: { color: "#8091a9" },
      splitLine: { lineStyle: { color: "#e7eef8", type: "dashed" } },
    },
    series: [
      {
        type: "bar",
        name: "原始事件",
        barMaxWidth: 32,
        itemStyle: {
          borderRadius: [5, 5, 1, 1],
          color: {
            type: "linear",
            x: 0,
            y: 0,
            x2: 0,
            y2: 1,
            colorStops: [
              { offset: 0, color: "#3562e6" },
              { offset: 1, color: "#80a7ff" },
            ],
          },
        },
        data: v.map((x) => x[1]),
        label: {
          show: true,
          position: "top",
          color: "#4663a0",
          fontWeight: 600,
        },
      },
    ],
  });
  ring.setOption({
    animation: false,
    color: palette,
    tooltip: { renderMode: "richText" },
    series: [
      {
        type: "pie",
        radius: ["68%", "88%"],
        label: { show: false },
        itemStyle: { borderRadius: 4, borderColor: "#fff", borderWidth: 2 },
        data: stats.value,
      },
    ],
  });
}
onMounted(() => {
  chart = init(bar.value!);
  ring = init(pie.value!);
  draw();
  observer = new ResizeObserver(() => {
    chart.resize();
    ring.resize();
  });
  observer.observe(bar.value!);
  observer.observe(pie.value!);
});
onBeforeUnmount(() => {
  observer.disconnect();
  chart.dispose();
  ring.dispose();
});
watch(() => props.rows, draw);
</script>
<template>
  <div class="charts">
    <section class="panel">
      <div class="cap">
        <h2>设备事件量</h2>
        <small>按原始记录数排序 · 前 10 台</small>
      </div>
      <div ref="bar" class="bars"></div>
    </section>
    <section class="panel">
      <div class="cap">
        <h2>升级结果分布</h2>
        <small>按会话统计</small>
      </div>
      <div class="circleRow">
        <div class="circle">
          <div ref="pie" class="ring"></div>
          <div class="center">
            <strong>{{
              rows.length
                ? Math.round((100 * stats[0].value) / rows.length) + "%"
                : "—"
            }}</strong
            ><small>确认率</small>
          </div>
        </div>
        <div class="keys">
          <div v-for="stat in stats" :key="stat.name">
            <i :style="{ color: stat.color }"></i>{{ stat.name
            }}<b>{{ stat.value }}</b>
          </div>
        </div>
      </div>
    </section>
  </div>
</template>

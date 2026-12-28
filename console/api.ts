export type Session = {
  device: string;
  run: string;
  state: string;
  title: string;
  target: string;
  code: string;
  duplicates: number;
  events: { kind: string; version: string; lines: number[] }[];
};
export type Batch = { source: string; log: string; sessions: Session[] };
export type Heartbeat = {
  device: string;
  model: string;
  battery: number;
  rssi: number;
  online: boolean;
  seen: string;
};
export type Flow = {
  live: { phase: string; rows: { line: string }[]; sessions: Session[] };
  external: { sessions: Session[]; devices: Heartbeat[]; log: string };
};
export type Snapshot = {
  id: number;
  title: string;
  status: string;
  source: string;
  device: string;
  run: string;
  updated: string;
};
export type Ticket = Snapshot & {
  report: string;
  raw: string;
  timeline: string[];
  retest: string | null;
};
export type Hit = {
  title: string;
  ref: string;
  page: number;
  cosine: number | null;
  bm25: number;
  body: string;
};
export type Document = {
  title: string;
  id: number;
  indexed: number;
  chunks: number;
};
export type Experiment = {
  key: string;
  name: string;
  expected: string;
  group: string;
  expectation: string;
};
export type Result = {
  key: string;
  name: string;
  seed: number;
  expected: string;
  actual: string;
  title: string;
  passed: boolean;
  log: string;
};
export type Suite = {
  cases: Result[];
  passed: number;
  total: number;
  elapsed_ms: number;
};
export type Bridge = {
  go: (id: string) => void;
  open: (
    text: string,
    source: string,
    device?: string,
    run?: string,
  ) => Promise<void>;
  state: () => Batch;
  flow: (data: Flow["live"]) => void;
  connected: boolean;
  notice: (text: string) => void;
};
export const bridge = (window as unknown as { relayBridge: Bridge })
  .relayBridge;
export async function request<T>(
  path: string,
  body?: unknown,
  method?: string,
): Promise<T> {
  const init: RequestInit = { method: method ?? (body ? "POST" : "GET") };
  if (body instanceof FormData) init.body = body;
  else if (body) {
    init.headers = { "Content-Type": "application/json" };
    init.body = JSON.stringify(body);
  }
  const result = await fetch("/api/" + path, init);
  const d = await result.json();
  if (!result.ok)
    throw Error(d.error || d.detail?.[0]?.msg || "请求未完成，请检查输入");
  return d;
}
export function save(content: string, name: string) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(
    new Blob([content], { type: "text/plain;charset=utf-8" }),
  );
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1500);
}
export const names: Record<string, string> = {
  ok: "已确认",
  waiting: "待确认",
  failed: "已失败",
  review: "需复核",
  open: "待处理",
  archived: "已归档",
  closed: "已关闭",
};
export const sources: Record<string, string> = {
  sample: "内置样例",
  live: "MQTT 模拟",
  http: "HTTP 接入",
  lab: "隔离实验",
  import: "本地导入",
};

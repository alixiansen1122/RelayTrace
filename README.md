# RelayTrace 1.5

**设备启动了新固件，为什么平台还在等待确认？** RelayTrace 按设备和轮次重建 OTA 事件，用本地手册和模型辅助排查，再用补录日志验证结论。

Local-first OTA diagnostics, MQTT simulation, hybrid document retrieval and reproducible fault injection. Python 3.12 · Vue 3 · TypeScript · MIT.

[开始运行](docs/deployment.md) · [设备与工具接口](docs/integration.md) · [一份真实运行生成的样例报告](docs/sample-report.md) · [分类实验](docs/model-card.md)

![RelayTrace 设备总览](docs/overview.png)

## 在本机启动

推荐 Python 3.12。仓库包含前端构建产物，运行无需 Node。首次使用需安装依赖。

```sh
python -m venv .venv
# Windows PowerShell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\run.cmd
```

```sh
# Linux / macOS，创建 .venv 后执行
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m relaytrace serve --open
```

默认地址 http://127.0.0.1:8787 ，端口冲突时加 `--port 0`。Windows 启动器默认自动选端口。关闭终端或按 Ctrl+C 停止。GGUF 生成与 BGE 向量检索均可独立选装。无模型时仍可运行日志诊断、MQTT、BM25 检索、手册规划和复测。

## 三分钟复现

1. **定位异常**　进入总览，打开 NX-1042 / R208。序号 6 的 BOOT 先于 5 到达，还被重复记录。确认目标版本已启动，找不到同轮 ACK。
2. **核查证据**　在「知识库」导入 [示例手册](samples/support.md)，搜索 E7603。回到会话，在描述中写入 E7603，打开「智能排障」。查看工具结果、来源编号和原始行号。勾选一个核查项并重新规划。
3. **复测关单**　在诊断台创建工单，点击「开始排查」，在复核日志末尾另起一行追加 `NX-1042 R208 7 ACK 2.4.1`。点击「运行复核」，匹配后关闭。把 R208 改成 R209 则不能关闭。
4. **隔离复现**　在「故障实验室」运行全部 18 种场景，打开「同序号双终态」回放。相同序号的冲突保留两条记录。点击导出 JSON 可获取原始输入、种子与断言。
5. **查看实时消息**　打开「实时设备」并启动多设备模拟。43 条合成消息经本机 MQTT 代理传输，归并为 10 个升级会话。载入诊断台后可以保存快照。外部客户端上报的心跳和事件在设备中心另列。

## 模块与证据

| 能力 | 实现与入口 |
|---|---|
| 运行总览、设备中心 | [Vue 3 控制台](console/Console.vue)、[ECharts 图表](console/Charts.vue)、[设备截图](docs/devices.png) |
| FastAPI / WebSocket | [同源网关](relaytrace/gateway.py) 接收 HTTP 设备上报并向浏览器推送状态 |
| MQTT | [aMQTT + Paho](relaytrace/stream.py) · QoS 1 · 回环端口 · [运行截图](docs/stream.png) |
| 升级判定 | [事件解析与规则](relaytrace/engine.py) · 会话隔离、精确去重、乱序还原、失败与证据冲突 |
| 文档库 | [PDF 逐页抽取与混合检索](relaytrace/knowledge.py) · 本地 SQLite · [搜索截图](docs/library.png) |
| 辅助排障 | [受约束的规划器](relaytrace/assistant.py) · [MCP stdio 服务](relaytrace/tools.py) · [助手截图](docs/assistant.png) |
| 复核闭环 | [工单状态转换](relaytrace/tickets.py) · [工单截图](docs/ticket.png) · [快照对比](docs/history.png) |
| 隔离故障注入 | [18 种场景及独立判定预期](relaytrace/experiments.py) · [实验室截图](docs/experiments.png) |

## 实验设计

![故障实验室](docs/experiments.png)

输入是程序生成的标准升级链。实验器在副本上施加丢失、重发、乱序、错误版本、验包失败和冲突等扰动，随后调用真实解析器。每条用例对照预设诊断码与重复数。重复运行时种子逐次递增，只有随机扰动的样本顺序会改变。360 次执行不能等同于 360 种独立故障。

文本分类使用中文字符 TF-IDF + kNN。留出集为 32 条合成语句，分类器含拒答正确 28 条，关键词规则正确 14 条。详见[错例和限制](docs/model-card.md)。这组数据不衡量生成质量、RAG 召回率或真实客户工单表现。

## 验证与二次开发

```sh
python -m unittest discover -s tests -v
python -m relaytrace analyze samples/fleet.log
python -m relaytrace eval --split test
python -m relaytrace report samples/fleet.log NX-1042 R208 --rules
```

使用 pytest 时先安装 pytest，再运行 `python -m pytest -q`。前端源码在 console 目录，使用 Node 24、`npm ci` 和 `npm run build`。旧版诊断、历史、实时流和评测页面由 [原生 JavaScript](web/studio.js) 提供，Vue 通过类型化适配层切换页面和传递会话。构建后将 web/ui 与 console 源码一同提交。第三方前端许可见 [THIRD_PARTY](web/ui/THIRD_PARTY.md)。

Windows 本机的 63 项测试全部通过，含模型推理、向量编码、WebSocket、MQTT 和 MCP。未配置两种模型时跳过对应两项集成测试。浏览器验证涉及文档上传、工单复核和 360–1440 像素的页面宽度。Docker Compose 配置已解析，容器构建启动和 GitHub Actions 尚未实跑。

## 边界

这是本机单用户工程示例。设备输入采用合成数据，未接入实物，不控制 OTA、下发命令或执行模型生成的脚本。仅使用获准处理的脱敏日志和文档。不要公开数据库、权重、私有手册或导出的客户报告。

[MIT License](LICENSE) · [v1.0 历史说明](docs/v1.md)

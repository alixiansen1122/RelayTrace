# 接口、证据与边界

启动后访问 http://127.0.0.1:8787/openapi.json 查看路由。Windows 双击启动时请使用终端显示的实际端口。POST 默认使用 application/json，文档上传使用 multipart/form-data。

## 设备接入

```python
import json
from urllib.request import Request, urlopen

url = "http://127.0.0.1:8787/api/ingest"
for event in ("A7 R1 1 START 2.4.1", "A7 R1 2 BOOT 2.4.1", "A7 R1 3 ACK 2.4.1"):
    payload = dict(device="A7", model="ESP32", battery=86, rssi=-67, event=event)
    req = Request(url, data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
    print(urlopen(req, timeout=3).read())
```

省略 event 表示纯心跳。电量取 0–100，信号取 -150–0 dBm。60 秒没有心跳则标为离线，前端最迟在下一次 10 秒保活更新后反映。仅接收本机回环请求，有外部设备时需另行设计认证网关。本次未验证实物开发板。

每条事件用空白字符分成设备编号、升级轮次、正整数序号、事件名和可选版本。序号 1–7 位且无前导零。设备、轮次、版本、型号用 1–40 位 ASCII 字母数字或 ._- 表示，首位为字母或数字。START、BOOT、ACK 分别必须带目标版本、启动版本、平台确认版本，其他事件不得带版本。另支持 DOWNLOAD、TIMEOUT、RETRY、VERIFY_OK、VERIFY_FAIL、ROLLBACK。

平台 ACK 必须表示同设备、同轮次的运行版本已确认。若协议只表示命令签收，或两侧没有统一序号，接入前必须先转换和关联，不可直接合并。序号跳跃和单次超时都不能证明根因。

## 应用路由

| 方法与路径 | 用法 |
|---|---|
| POST /api/ingest，GET /api/devices | 上报或查看内存设备缓冲，上限 500 台、3000 条事件、256 KiB |
| WS /ws | 返回 live 和 external 两个独立通道；有变化即推送，无变化每 10 秒更新。当前为全量状态，不面向大规模并发。 |
| POST /api/start、/api/stop，GET /api/live | 前者传 mode 和 delay，模式 fleet、late、conflict，延迟 0.03–2 秒。停止传空对象。 |
| POST /api/analyze、/api/route | 前者传 log；后者另传 device、run、question，比较工单描述与日志 |
| POST /api/investigate | 传 log、device、run，可选 question、source、use_model、done。返回建议、工具调用、手册引用、模拟结果和 Markdown |
| POST /api/save、/api/snapshot、/api/compare、/api/delete | 保存快照传 log、title、source。读取和删除传 id。比较传 before、after 两个快照编号 |
| GET /api/history、/api/info、/api/eval、/api/demo | 快照索引、运行配置、工单分类评测和演示数据 |
| GET 或 POST /api/documents、DELETE /api/documents/{id} | 列表、以 file 字段导入、删除 |
| GET /api/search?q=E7603 | 文本检索，返回片段、来源编号、页码和分数 |
| GET /api/scenarios，POST /api/experiments | 可用场景；执行传 keys 列表、version、seed 和 repeat（1–20） |
| GET 或 POST /api/tickets | 工单列表；创建输入与 investigate 一致。界面快捷建单默认使用可复现的手册规则 |
| GET 或 POST /api/tickets/{id} | 读取详情；操作传 action 为 review、retest、archive 或 delete。retest 另传 log |

## 知识检索与排障

每份文件最多 4 MiB。支持有文本层的 PDF（最多 60 页）和 UTF-8 TXT、Markdown。每页独立切片，窗口 300 字符，重叠 40 字符。单份最多 150 段，全库最多 2000 段。文字文件按单页处理。PDF 表格顺序可能变化，扫描件需另行 OCR。向量检索使用本地 BGE ONNX、512 维归一化向量和 NumPy 全量比较；BM25 使用中文二元组和英文词。当前按 45% 归一化 BM25、55% 余弦相似度融合，属于工程起点，未做真实行业基准校准。

受限助手先独立还原会话和历史，再查内置手册与最多两条本地片段。模型只能从尚未勾选的核查项中选择。选择结果经校验后映射到只读事件检查，不能修改升级判定。模拟工具使用相近诊断码构造标准样例，不构成现场根因证据。手册和文档内容视为参考数据。用户可能导入不可靠的文字，模型理由必须人工复核。

## MCP stdio

在仓库根目录使用装有依赖的 Python 运行 `python -m relaytrace.tools`，或 Windows 下 `run.cmd --mcp`。客户端需要将工作目录指向仓库，指定同一 RELAY_DB 和可选 RELAY_BGE，避免读到不同资料库。明确授权给能访问本机资料的客户端再启用。以下工具没有设备控制能力。

| 工具 | 输入 | 输出 |
|---|---|---|
| inspect_log | log | 事件、原始行号、状态 |
| search_manuals | query | 本机文档与手册命中片段 |
| lookup_snapshot | device、run、source | 最近一次同来源快照判定 |
| reproduce | code、version | 隔离场景、日志和断言 |

Web 应用在进程内调用相同的功能，MCP 为外部客户端提供独立入口。当前未修改任何客户端的全局配置。

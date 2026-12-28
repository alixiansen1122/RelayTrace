# 安装与运行

推荐 Python 3.12 64 位。源码包包含可直接使用的 Web 资源。运行服务前先安装 requirements.txt。脚本不会静默下载模型或启动定时任务。

## Windows

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\run.cmd --test
.\run.cmd
```

建议安装在 .venv。当前工作区的便携运行目录位于仓库旁边的 .relay-runtime，包含 venv15、bge 和 GGUF，随本机启动脚本自动识别，未打进发布包。只使用可信的 Python 运行环境。若更换电脑，按这里的命令重新安装。

## Linux / macOS

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m relaytrace serve --open
```

## 本地模型可独立选装

**向量检索**　将 [Xenova/bge-small-zh-v1.5](https://huggingface.co/Xenova/bge-small-zh-v1.5) 的 tokenizer.json 和 onnx/model_quantized.onnx 放在同一个目录，将环境变量 RELAY_BGE 指向该目录。仅支持下列已验证文件，摘要不匹配时请更换为正确文件或取消设置该变量。

| 文件 | SHA-256 |
|---|---|
| tokenizer.json | 48cea5d44424912a6fd1ea647bf4fe50b55ab8b1e5879c3275f80e339e8fae26 |
| model_quantized.onnx | 15b717c382bcb518ba457b93ea6850ede7f4f1cd8937454aa06972366cd19bcc |

**本地推理**　使用 [Qwen2.5-1.5B-Instruct Q4_K_M](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF) 的 GGUF。安装 llama-cpp-python，设置 RELAY_MODEL 指向模型文件。模型文件约 1.12 GB。所测 GGUF 的 SHA-256 为 6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e。仅使用可信发布者的权重，遵循其许可。

```powershell
.\.venv\Scripts\python.exe -m pip install --only-binary=llama-cpp-python --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu -r requirements-llm.txt
$env:RELAY_BGE=(Resolve-Path '.\models\bge').Path
$env:RELAY_MODEL=(Resolve-Path '.\models\qwen2.5-1.5b-instruct-q4_k_m.gguf').Path
.\run.cmd --test
.\run.cmd
```

Linux 使用 export 设置相同的环境变量。推理按需加载、串行执行。模型不可用或输出不符合限定格式时，助手按手册优先顺序推荐核查项。侧栏显示检测到的配置，弹窗显示本次是否实际使用了模型。

## Docker Compose

```sh
docker compose config --quiet
docker compose up --build -d --wait
docker compose ps
docker compose down
```

打开 http://127.0.0.1:8787 。基础镜像使用 BM25、手册规划和 MQTT。可选 GGUF 变体面向 Linux amd64。先在宿主机设置 RELAY_MODEL 为 GGUF 的绝对路径，再运行：

```sh
docker compose -f compose.yaml -f compose.llm.yaml config --quiet
docker compose -f compose.yaml -f compose.llm.yaml up --build -d --wait
docker compose -f compose.yaml -f compose.llm.yaml down
```

BGE 未放入镜像。需要 BGE 时，用 Compose 覆盖配置把本机 BGE 目录只读挂载到 /models/bge，并把容器 RELAY_BGE 设为该目录。存储卷 archive 挂载到 /data，常规 down 会保留数据。不得把未认证的本地演示服务发布到公网。当前维护环境没有 Docker 引擎，已验证两份配置解析，未运行镜像。

## 数据管理

SQLite 默认位于用户目录 .relaytrace/history.sqlite3，可通过 RELAY_DB 指定独立文件。快照只在主动保存时写入。创建工单会保存本批完整日志、诊断报告及复核日志。文档导入会保存抽取文本和可选向量。删除文档不会同步擦除已生成报告。无用户认证和磁盘加密，切勿导入敏感资料。

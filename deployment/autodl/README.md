# AutoDL 服务部署与复核

本轮环境为 Ubuntu 22.04、Python 3.12、RTX 4090 D 24GB、PyTorch 2.8.0+cu128。
应用、解析和模型服务使用独立 Python 环境，数据放在持久数据盘。
AutoDL 普通容器内不支持 Docker，PostgreSQL 和 Elasticsearch 以独立服务运行。
项目在公司已有服务环境可以沿用原来的配置，无需迁移数据库。

| 服务 | 回环端口 | 版本与配置 |
|---|---:|---|
| PostgreSQL | 5432 | 本轮 14，项目 Compose 定义为 17，应用数据库测试在 14 上通过 |
| Elasticsearch | 9200 | 8.19.22，独立非 root 用户，单节点，1 GiB 堆 |
| Xinference | 9997 | 4.2.0，BGE-M3 1024 维、BGE Reranker v2 M3 |
| MinerU | 8001 | 4.0.12，任务档位 advanced，CUDA/TurboMind |
| Datasheet Agent REST/MCP | 8002 | 单主进程，MCP URL 指向该端口 |

## 环境安装

应用使用项目 `uv.lock`。公司镜像地址需配置为实际可用来源。
本轮公开安装使用 `uv export --frozen --all-groups --no-hashes --no-emit-project` 导出相同版本，
再用 uv pip 从可达的 PyPI 镜像安装；原锁文件保留。实际项目检查使用 `uv sync --locked --dev`。

外部模型环境的核心版本见同目录两个 requirements 文件。用已验证的 GPU Python 创建
带 `--system-site-packages` 的独立环境时，应先确认 `torch.cuda.is_available()`，
安装过程保持该 GPU 版 PyTorch。不要让模型服务的依赖覆盖应用虚拟环境。

```bash
python -m venv --system-site-packages /path/to/mineru-env
/path/to/mineru-env/bin/python -m pip install -r deployment/autodl/requirements-mineru.txt
python -m venv --system-site-packages /path/to/xinference-env
/path/to/xinference-env/bin/python -m pip install -r deployment/autodl/requirements-xinference.txt
```

## MinerU 最高档与兼容边界

4.0.12 的服务启动档位只接受 flash/basic/standard；服务运行在 standard 时接受 advanced 任务。
应用设置 `DATASHEET_MINERU_TIER=advanced`，同时核对 `/v1/tiers`、实际 job 的 `tier` 和产物。
4.1 及之后版本改变了任务 API，升级需要另外适配 uploads/parse-jobs 客户端。

本轮确认可运行的启动参数如下，所有地址及缓存路径由运行环境设置。

```bash
export MINERU_MODEL_SOURCE=modelscope
export MINERU_MODEL_VLM_ENGINE=lmdeploy
export MINERU_LMDEPLOY_BACKEND=turbomind
export USE_HUB_KERNELS=NO
export OMP_NUM_THREADS=4
export CUDA_VISIBLE_DEVICES=0
/path/to/mineru-env/bin/mineru-kit api-server --host 127.0.0.1 --port 8001 --tier standard
```

已定位的环境问题包括以下几项。

- Transformers 默认远程 kernel 在网络受限环境下加载失败，关闭可选 hub kernel 后保留原生算子。
- 该实例的 llama.cpp Vulkan 路径未识别 NVIDIA 设备，曾落到 CPU；采用已验证 CUDA/TurboMind 路径。
- LMDeploy PyTorch 后端在此固定 Torch/Triton 组合下编译失败，TurboMind 完成真实解析。
- 一次长序列预热告警后，两页样本仍成功完成；生产规模须继续检查任务状态与整页覆盖。

## Xinference 与应用

启动 Xinference 后按其实际管理接口初始化管理员并创建服务 Key。
模型加载使用管理员登录令牌，应用 Key 只用于模型查询和推理。
应用 Embedding/Rerank 指向同一服务根 URL，模型名填写实际 UID。

```bash
export XINFERENCE_MODEL_SRC=modelscope
/path/to/xinference-env/bin/xinference-local --host 127.0.0.1 --port 9997
```

API Key、数据库密码、SSH 凭据只进入环境变量或未跟踪的 `.env`。
应用配置包含 `DATASHEET_PORT=8002`、`DATASHEET_AGENT_MCP_URL=http://127.0.0.1:8002/mcp`，
其他参数参考仓库 `.env.example`。本轮实例无法直连 OpenAI 时通过本机回环 SSH 隧道联调，
隧道依赖本机持续在线，正式部署应使用可直接访问且获授权的模型端点。

## 数据和验证

先验证 `/health/ready`，再上传公开手册并轮询文档状态。
检查 MinerU job 的 `tier=advanced`、每个文件的 `parse.duration_ms`、完整页数以及产物文件。
文档 ready 后依次调用搜索、完整证据、目录/章节和问答，最后运行独立 Judge。

项目默认将阶段日志写入存储根目录的 `traces.jsonl`。

```bash
uv run datasheet-agent-trace --document-id <实际文档ID> --output runtime/document-trace.html
```

换解析器、规范化规则或文档版本时使用独立数据库、文件目录和 ES 索引做完整重跑，
保留旧记录供比较。公开手册保存厂商 URL、文件哈希、原 SRM 映射及差异。
空密码 PDF 的解密属于入库前转换，保留前后哈希和页数。
无法取得原件的题须保留缺件记录，不能据公开替代版本声称复现原 20 题成绩。

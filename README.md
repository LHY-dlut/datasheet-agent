# Datasheet Agent

器件手册证据问答服务。当前完成实施计划阶段 0：工程骨架、领域契约、配置、
结构化日志和外部依赖健康探测。

## 环境

- Python 3.10+
- uv

## 安装与运行

```bash
uv sync --dev
cp .env.example .env
uv run datasheet-agent
```

默认监听 `http://127.0.0.1:8001`，健康接口为：

```bash
curl http://127.0.0.1:8001/health
```

也可以不启动 API，直接探测依赖：

```bash
uv run datasheet-agent-health
```

服务地址和能力参数统一使用 `DATASHEET_` 前缀的环境变量配置，完整示例见
`.env.example`。没有配置的外部服务报告为 `not_configured`，不会使用推测值。

## 开发检查

```bash
uv run ruff format --check .
uv run ruff check .
uv run mypy
uv run pytest
```

## 当前边界

阶段 0 不包含 PDF 入库、切块、Elasticsearch 索引、检索和答案生成。这些能力按
`器件手册问答服务实施计划.md` 的后续阶段实现。


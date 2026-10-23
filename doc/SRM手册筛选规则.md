# SRM 手册筛选规则

本文记录当前服务的实际行为，适用于 REST 和 MCP 共用的手册查询、入库逻辑。

## 1. 候选手册筛选

按以下顺序处理 SRM 返回的物料拆分记录（`bo.list`）：

| 步骤 | 规则 |
|---|---|
| 状态过滤 | 跳过非对象记录及 `status == "QX"`（取消）的记录；其他状态不因此排除，包括 `PL`（批量）、`WD`（未打样） |
| 附件选择 | 先检查 `specpdfFile`，仅当其无有效附件时才检查 `specwordFile`；每条记录最多选一份附件 |
| 格式校验 | 附件地址必须为非空字符串；从 URL 路径解码并提取文件名，扩展名仅接受 `.pdf`、`.docx`、`.doc`，忽略扩展名大小写；RAR 等格式排除 |
| 排序 | 先按器件代码排序，再按 PDF、DOCX、DOC 的顺序排列 |
| 重复记录去重 | `(item_uuid, file_name, file_url)` 三者完全相同时合并为一个候选，同时合并其 SRM 来源信息；仅 URL 相同但 `item_uuid` 不同的记录仍会保留 |
| 返回候选 | `total_count` 为去重后的候选数；仅 PDF 标记 `ingestible=true`；响应不暴露下载 URL |

注意：

- SRM 返回的是物料拆分记录，可能涉及不同品牌、型号和供应商，记录条数不等于手册份数。
- 两个附件字段都按实际扩展名判断格式，因此 `specwordFile` 中的 PDF 也可保留。
- 当前文件名取自 URL，不使用 `specpdfFileName` / `specwordFileName`。
- 不根据 `Spec+数字` 等文件名推断新旧版本，也不因前缀相同删除附件。
- 候选筛选仅检查字段和扩展名，不下载验证文件内容；`ingestible=true` 表示可尝试 PDF 入库。
- 当前只请求第 1 页，`pageSize=100`，未自动遍历后续页。

## 2. 入库时的进一步选择

调用入库接口时，先执行上述候选筛选，再只保留 PDF；如果指定 `file_name`，还须与候选文件名精确匹配（区分大小写）。

| 匹配的 PDF 数量 | 处理 |
|---|---|
| 0 | REST 返回 404：无匹配 PDF |
| 1 | 下载该 PDF，进入现有文件校验和入库流程 |
| 大于 1 | REST 返回 409：存在歧义，需要明确选择；不会自动选择“最新”文件 |

`file_name` 也不能消除歧义时仍返回 409。下载及入库阶段另行校验大小、空文件和 PDF 有效性。

选中附件的 SRM 来源随文件入库到 `documents.srm_sources`，规则见 [SRM 来源入库说明](SRM来源入库说明.md)。

## 3. 示例：044050400033

本次核查的 SRM 响应共 12 条记录：

| 原始记录序号 | 情况 | 结果 |
|---|---|---|
| 1～8、11 | `QX`（取消） | 排除 9 条 |
| 9 | `PL`；Word 字段存放 `Spec2022051600143.pdf`；型号 `1252100002ZT` | 保留贝特 PDF |
| 10 | `WD`；PDF 字段存放 `Spec2023061100165.pdf`；型号 `S1206-FA-10.0A` | 保留萨特 PDF |
| 12 | `PL`；两个附件均为 RAR | 排除 |

最终返回 **2 份 PDF**，本次去重不减少数量。两者属于不同型号，虽然 URL 文件名都以 `Spec` 开头，仍全部保留。

## 4. 代码及回归测试

- [SRM 响应解析、状态与格式过滤](../src/datasheet_agent/adapters/srm.py)：`SRMClient.query_documents()`、`_attachment()`。
- [重复记录去重、候选返回与入库选择](../src/datasheet_agent/datasheets/service.py)：`_dedupe_attachments()`、`resolve_datasheet()`、`ingest_datasheet()`。
- [客户端单测](../tests/unit/test_srm_client.py)：同一物料拆分项下不同数字后缀的附件均保留。
- [REST 回归测试](../tests/integration/test_srm_api.py)：使用[本次响应的精简样本](../tests/fixtures/srm_044050400033.json)，经真实 SRM 客户端验证返回两份手册。

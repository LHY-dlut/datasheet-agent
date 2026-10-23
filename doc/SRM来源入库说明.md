# SRM 来源入库说明

`Document.srm_sources` 保存手册的 SRM 来源，数据库对应 `documents.srm_sources`，类型为 `JSONB NOT NULL`，默认值为 `[]`。

同一份文件按 SHA-256 复用一个 Document；来源使用数组，允许保留不同供应商等多条记录。

## 保存字段

| JSON 字段 | SRM 字段或来源 |
|---|---|
| `item_no`、`item_uuid`、`item_name` | `itemNo`、`itemUuid`、`itemName` |
| `brand_no`、`brand_name`、`brand_enname` | `brandNo`、`brandName`、`brandEnname` |
| `brand_style`、`srm_mpn` | `brandStyle`、`mpn`，分别保存，不混用 |
| `supplier_no`、`supplier_name`、`supplier_record_id` | `supplierNo`、`supplierName`、`baItemSupplierId` |
| `material_status`、`material_status_name` | `status`、`statusName`，与 Document 处理状态独立 |
| `attachment_field` | 实际选中的 `specpdfFile` 或 `specwordFile` |
| `original_file_name` | 对应的 `specpdfFileName` 或 `specwordFileName`，缺失时使用 URL 文件名 |
| `file_url` | 选中附件的原始下载地址 |
| `spec_updated_at` | `specLastUpdateDate` 原值字符串，缺失时为 null |
| `param_raw` | `param` 原始参数字符串，未从 PDF 核实 |
| `fetched_at` | 服务查询 SRM 的 UTC 时间，包含时区 |

标识字段统一保存为字符串。可选文本字段缺失时保存为空字符串。只提取上述来源字段，不保存认证请求头或签名。

## 示例

贝特 `Spec2022051600143.pdf` 的来源对象示意如下；`fetched_at` 以实际查询时间为准：

```json
{
  "item_no": "044050400033",
  "item_uuid": "4380972",
  "item_name": "1206封装贴片保险管",
  "brand_no": "16987",
  "brand_name": "BETTER",
  "brand_enname": "BETTER",
  "brand_style": "1252100002ZT",
  "srm_mpn": "M22052000017",
  "supplier_no": "44050100",
  "supplier_name": "东莞市贝特电子科技股份有限公司",
  "supplier_record_id": "108147988",
  "material_status": "PL",
  "material_status_name": "批量",
  "attachment_field": "specwordFile",
  "original_file_name": "贝特-规格书-1252100002ZT.pdf",
  "file_url": "http://srm-file-server.internal/STEP_FILE/Tech/Research/SpecFile/Spec2022051600143.pdf",
  "spec_updated_at": "2022-05-20 09:12:45",
  "param_raw": "额定电压:Nom24(V);额定电流:Nom10(A);硫化风险等级:低;",
  "fetched_at": "2026-10-23T00:00:00Z"
}
```

## 合并与复用

1. 查询阶段收集每条有效附件的来源。重复附件合并为一个候选时，保留各条来源。
2. 入库时只保存选中 PDF 的来源；单独查询候选不会写库。
3. 以 `(item_no, item_uuid, supplier_record_id, attachment_field, file_url)` 标识一条来源。
4. 不同来源追加；同一来源保留 `fetched_at` 较新的快照，重复查询不会无限增加数组长度。
5. 已上传过相同 PDF 时，合并来源后复用原文档，不重新解析；失败文档仍按原有规则重试。
6. 合并与器件代码绑定在同一数据库行锁内完成，避免并发丢失来源；其他来源不因本次查询缺失而删除。

来源中的 `item_no` 必须与入库的 `component_code` 一致。已有文档绑定不同器件代码时仍返回冲突，不覆盖原绑定或来源。

## 兼容与访问

- 服务初始化时自动增加 JSONB 列；历史文档默认 `[]`，不会自动回查 SRM。再次从 SRM 入库相同 PDF 时补充来源。
- 普通 PDF 上传不要求来源信息，也不会清空已有来源。
- 来源数据保留在 Document 中，现有 REST/MCP 候选和文档响应不新增该字段，下载 URL 不对外返回。
- 来源不自动覆盖 `manufacturer`、`mpn`、`revision`，不会直接改变后续分块的器件元数据。

代码入口：[来源模型](../src/datasheet_agent/domain/models.py)、[来源合并](../src/datasheet_agent/domain/srm.py)、[数据库读写](../src/datasheet_agent/ingestion/repository.py)。

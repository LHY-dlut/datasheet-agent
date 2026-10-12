# 完整 tuning/test 对比评测准备检查

当前尚未开始完整问答运行。tuning 19 题、test 13 题可运行；另外 2 题按原黄金集 runnable=false 保留跳过。

25 份可运行手册中，9 份已有器件代码，16 份待补；本服务 5 份 ready，20 份未入库。
首轮 8 题仅为已有报告，不复用作完整评测的最终结果。

| split | 手册 | 题目 | 器件代码 | 本服务状态 |
|---|---|---|---|---|
| tuning | SPEC2025111900060 | 1,14,42,64 | 003060100051 | ready |
| tuning | Spec2026030900056 | 4 | 待补 | missing |
| tuning | 20160818023428littelfuse_fuse_501_datasheet | 7 | 044050400034 | ready |
| tuning | SPEC2021060400162 | 8,23 | 待补 | missing |
| tuning | SPEC2023041800171 | 13 | 待补 | missing |
| tuning | MX25L4006EM1I-12G_MXIC | 16 | 待补 | missing |
| tuning | Spec2025092900174 | 22 | 待补 | missing |
| tuning | SPEC2026050800146 | 29 | 待补 | missing |
| tuning | SPEC2023022200027 | 30,46 | 待补 | missing |
| tuning | Spec2024030700136 | 32 | 待补 | missing |
| tuning | SPT202105247875849 | 49 | 003010200242 | ready |
| tuning | SPEC2025112800104 | 70 | 待补 | missing |
| tuning | SPEC2022060200146 | 76 | 待补 | missing |
| test | Spec2023091200151 | 9 | 006010200024 | ready |
| test | Spec2025061800332 | 15 | 待补 | missing |
| test | SPT20260617504497 | 12 | 待补 | missing |
| tuning | SPEC2024092400170 | 33,78 | 待补 | missing |
| test | 005100800007-on-MC74VHC1G04DFT2G | 36 | 005100800007 | missing |
| test | SPEC2024123000182 | 43 | 005100800007 | missing |
| test | Spec2026021100096 | 44 | 042081200048 | missing |
| test | SPT202005283059216 | 45 | 待补 | missing |
| test | 2015010809050574CBTLV3126 | 50,72 | 待补 | missing |
| test | Spec2026072700530 | 51 | 042081200043 | missing |
| test | NewItemSSCM202112022961782 | 54 | 003030200180 | ready |
| test | SPEC2026082400178 | 63 | 待补 | missing |
| test | Spec2026072700534 | 65 | 042081200044 | missing |
| test | SPT201910296388162 | 87 | 待补 | missing |

新增可定位映射：

- `005100800007-on-MC74VHC1G04DFT2G` → `005100800007`（文件名）。
- `Spec2026072700530` → `042081200043`（解析 Markdown 第 6 行）。
- `Spec2026072700534` → `042081200044`（解析 Markdown 第 6、76 行）。

16 份缺少器件代码的手册见 JSON 的 missing_codes；简易版接口没有仅凭手册名调用的参数。
上一轮约束“不自动入库”仍保留；完整运行需要确认是否允许本次补齐本服务入库和索引。

SRM 进一步核验：

- `005100800007` 同时返回 `SPEC2024123000182.pdf`，补齐题 43。
- `042081200043` 当前仅返回 `Spec2026081800133.docx`，不包含黄金集的 `Spec2026072700530.docx`。
- `042081200044` 当前仅返回 `Spec2026081800134.docx`，不包含黄金集的 `Spec2026072700534.docx`。
- 以上两道 DOCX 题需确认能否取得同一版本手册，不能将新旧文件默认视为相同。

后续任务已改用 `tmpexport_1791776424123.xlsx` 的单手册题目筛选与评测，结果见 [Excel 对比报告](excel-review.md)。本文件保留原黄金集准备检查，不表示新数据集尚未执行。

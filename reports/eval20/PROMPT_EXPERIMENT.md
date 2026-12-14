# 提示词/别名优化定向实验记录

日期：2026-12-03  
范围：q013、q014、q015、q019（多手册）  
约束：不改多手册编排/预算，仅改 Agent 规则 + 检索别名。

## 1. 实验内容

1. 应用 review prompt 规则（补丁：`reports/eval20/prompt_rules_experiment.patch`）：
   - 手册未描述不等于不具备，不能据此归入 b/c，按题目口径归 e 或 ambiguous；
   - Min/Typ/Max 按列头绑定，DIR 等条件分支逐条提交；
   - 穷举题逐型号/逐管脚覆盖，未找到标 not_found。
2. 应用 `ff26515` 的多手册分类/引脚别名，并 reindex 相关 12 份文档：
   - 三态 / tri-state、Bus Hold、P/N 沟道、level translator、阈值/额定/材质/连接器；
   - pin N / 引脚N / PN、ball N9 / BGA N9。

## 2. 结果

| 题号 | 优化前 | 本次 | 耗时 | 说明 |
|---|---|---|---|---|
| q013 | partial | **pass** | 190s | 无 warnings，DIR 上拉/下拉分支完整 |
| q019 | partial | partial | 197s | 两个型号正确；VISHAY 引脚与 BSO301SP 仍缺失，BSO 工具预算耗尽 |
| q014 | fail | 无效 | 15s | 5 份手册全部“查证失败”，疑似 LLM 429 限流 |
| q015 | fail | 无效 | 2s | 2 份手册全部“查证失败”，疑似 LLM 429 限流 |

q014/q015 的失败发生在数秒内、所有手册同时失败，和前一批 429
（`code=1302 您的账户已达到速率限制`）特征一致，不能作为模型质量结论。

## 3. 结论

- **q013 有明确改善**：partial → pass，且无 warnings；但这是 prompt 规则 + 别名/reindex 的联合结果，尚未做单变量归因。
- **q019 仍 partial**：主要受 BSO301SP 图片文字缺失和工具预算限制，prompt 规则不能解决。
- **q014/q015 无法判定**：被 LLM 速率限制污染，需要等额度恢复后重跑。
- prompt 规则**未提交**：实验后已回滚生产代码，补丁保留在 `reports/eval20/prompt_rules_experiment.patch`；等 q014/q015 验证通过后再决定是否合入。
- 检索别名 `ff26515` 已提交，且有单元测试；索引侧需要 reindex 才能完全生效。

## 4. 下一步

1. 等 LLM 429 恢复；
2. 单独重跑 q014/q015（concurrency 1，间隔调用，避免再次限流）；
3. 若 q015 改善且 q014 不退化为 429，再评估是否提交 prompt；
4. q019 转向数据修复（BSO301SP 引脚图 OCR/人工补录），不靠 prompt；
5. 若要正式更新 20 题报告，需在同一配置下全量重跑，不能只合并单题结果。

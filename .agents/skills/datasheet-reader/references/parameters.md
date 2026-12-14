# 参数抽取专项参考（对齐yj实现）

依据同事[JIEpr0/datasheet-agent ghb@64912d9的合入说明第4、6节](https://github.com/JIEpr0/datasheet-agent/blob/64912d9f30e4b0ef0e44f4d05cb279570ba5af4f/doc/参数抽取实现合入说明--yj.md)。
其Skill相关内容是该文档的REST API与编排说明，并没有另一个完整的参数抽取Skill包。
本Skill已将其作为独立子流程纳入。后端接口以当前项目OpenAPI为准。

## 两个核心接口

1. `POST /v1/parameter-extractions`：优先用wait=false提交一次。
2. `GET /v1/parameter-extractions/{job_id}`：轮询同一个任务。

模板GET是辅助发现；缓存GET和compare POST属于可选能力。Skill自己按事实和条件生成多册报告，
不需要为了输出比较表把全部流程再次交给后端Agent。

## 参数选择

| 用户需要 | 建议 |
|---|---|
| 明确若干指标 | parameter_keys精确指定，避免无谓全表抽取 |
| 一整类器件参数 | profile_id：ldo、mosfet、logic_interface、crystal、fuse、generic_ic |
| 中文/符号或标准模板以外指标 | parameter_names，后端优先查别名，未命中则自由参数抽取 |
| 需要约束语义域、量纲、别名或条件 | custom_parameters，按OpenAPI中的ParameterSpec填写 |

关键标准key例：supply_voltage_operating（推荐工作供电）、vin_abs_max（输入极限）、
voh/vol/vih/vil、quiescent_current、dropout_voltage、min_output_capacitor、vgs_th、rds_on。
完整定义请GET /v1/parameter-profiles；总共29个标准key，不能凭空猜key。
自由参数名不是无限完备词典：例如“工作电压”当前映射为supply_voltage_operating，
“工作电源电压”可能成为custom_键，缓存语义不同。只在确定定义时用标准key，不替用户偷换指标。

多种参数入口可混合并按key去重。每个请求只有一个target_mpn；多册对应不同型号时分别限定，
或仅在原件本身型号唯一且用户不要求更严格限定时不传。不能为命中缓存省略必要的型号约束。

## 最小调用

request.json：
```json
{"document_ids":["doc-a","doc-b"],"parameter_keys":["supply_voltage_operating"],"wait":false}
```
```bash
python '<SKILL_DIR>/scripts/datasheet_client.py' --output submit.json request POST /v1/parameter-extractions --body-file request.json
python '<SKILL_DIR>/scripts/datasheet_client.py' --output finished.json wait extraction ext-xxx --timeout 300
```
如果等待超时，继续原ext-xxx。终态completed仅说明流程结束；仍需逐册检查results[].status，
逐参数检查facts[].status、conflict和warnings。系统/模型失败不能被改写为“未在手册找到”。

## 事实对齐与证据

- 保留parameter_key、raw_name/raw_symbol、section_domain和value_type。
- `found`和真实引用仅证明流程取得了候选，不证明参数键绑定正确。用于回答或比较前，核对目标参数定义、
  原文名称/符号、管脚角色与章节：例如数字收发器的VCCA/VCCB供电范围不能混入VI信号输入范围。
  不把VI/VIN一律排除，电源器件可能用这些符号表示供电，须按本册管脚角色判断。
- 名称/符号/角色存在冲突时将该候选单列“参数归属待确认”，回读原文；不得把它作为已证实范围求交或选型。
  原任务结果保留，不修改其fact、缓存或后端status。必要时请用户/参数模块维护者复核，不反复force_refresh刷结果。
- raw_values中的Min/Typ/Max/Nominal保持原属性，空列不从邻列复制。
- normalized_values便于按SI单位比较，但公式如VCC−0.1仍是相对表达式，不能直接当固定电压。
- conditions、raw_condition_text、applicable_mpn、package、footnotes影响适用性，必须一起看。
- normalized_values的数值为null但expression_*非空时，表示保留了表达式，不是抽取失败。
  例如`4.5 (±2.25)`是总供电与对称双电源的并列表示；先核对表头/VS定义，再选对应口径，
  不把±2.25直接与另一册的总供电4 V比较。保留raw_values并通过原文确认后才计算交集。
- evidence的chunk_id/page/bbox/section_title/quote用于回查真实原文；有必要时再GET evidence核对归属。
- not_found/ambiguous先局部检索/章节读取补查一次，不编造数值或反复force_refresh。
- 推荐工作、极限额定和不同温区不能混为共同结论；数值交集只在可比区间内计算并列来源。

## 缓存与边界

当前项目仅对同文档产物/Schema/抽取器版本的内置规格共享事实缓存。
target_mpn和自定义规格按请求抽取，避免缓存键不完整导致串用；这是本次合入后的兼容修正，
与同事原说明中“所有请求均优先缓存”的概述需区别。
缓存读取可重复query参数：`--query parameter_keys=voh --query parameter_keys=vol`。
force_refresh不默认开启。服务正常关停会标记未完成任务失败；强杀后的自动恢复还未实现。

参数已抽取完后若调用可选`/v1/parameters:compare`，用auto_extract=false确认仅使用缓存；
返回conditional_difference时逐项查看原条件，它可能只是不同的条件写法，不能直接解释为器件参数冲突。

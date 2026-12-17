# 参数抽取专项参考（对齐参数抽取模块实现）

本Skill将参数抽取作为独立子流程纳入。后端接口以当前项目OpenAPI为准。

## 两个核心接口

1. `POST /v1/parameter-extractions`：优先用wait=false提交一次。
2. `GET /v1/parameter-extractions/{job_id}`：轮询同一个任务。

模板GET是辅助发现；缓存GET和compare POST属于可选能力。Skill自己按事实和条件生成多册报告，
不需要为了输出比较表把全部流程再次交给后端Agent。

## 参数选择与内置速查表

| 用户需要 | 建议 |
|---|---|
| 明确若干指标 | `parameter_keys`精确指定，避免无谓全表抽取 |
| 一整类器件参数 | `profile_id`（见下表7套内置模板） |
| 中文/符号或标准模板以外指标 | `parameter_names`，后端优先查别名，未命中则自由参数抽取（建议带英文/符号如`"关断电流 (Shutdown current, ISD)"`） |
| 需要约束语义域、量纲、别名或条件 | `custom_parameters`，按服务`GET /openapi.json`中的`ParameterSpec`填写 |

### 内置 7 套模板与 40 个标准 `parameter_keys`（无需每次前置调 `GET /v1/parameter-profiles`）

| `profile_id` | 适用场景 | 包含的标准 `parameter_keys` |
|---|---|---|
| `ldo` | LDO 稳压器（9 项） | `supply_voltage_operating`, `vin_abs_max`, `output_voltage`, `dropout_voltage`, `quiescent_current`, `output_current_max`, `min_output_capacitor`, `min_input_capacitor`, `operating_temperature` |
| `mosfet` | MOSFET（7 项） | `vds_max`, `vgs_max`, `vgs_th`, `rds_on`, `id_continuous`, `qg_total`, `operating_temperature` |
| `logic_interface` | 逻辑/接口芯片（9 项） | `supply_voltage_operating`, `vin_abs_max`, `voh`, `vol`, `vih`, `vil`, `quiescent_current`, `propagation_delay`, `operating_temperature` |
| `crystal` | 晶振（7 项） | `nominal_frequency`, `load_capacitance`, `esr_max`, `shunt_capacitance`, `crystal_type`, `oscillation_mode`, `operating_temperature` |
| `fuse` | 保险丝（4 项） | `rated_current`, `rated_voltage`, `body_material`, `operating_temperature` |
| `generic_ic` | 通用 IC（8 项） | `supply_voltage_operating`, `vin_abs_max`, `quiescent_current`, `voh`, `vol`, `vih`, `vil`, `operating_temperature` |
| `thermal_package` | 热特性与封装外形（12 项） | `package_type`, `package_length`, `package_width`, `package_height`, `package_height_tolerance`, `operating_temperature`, `tc_max`, `tj_max`, `r_theta_jt`, `r_theta_jc`, `r_theta_jb`, `r_theta_ja` |

严禁凭空猜测上表之外的标准key；仅在需要查看字段完整描述时再查`GET /v1/parameter-profiles`。
自由参数名不是无限完备词典：例如“工作电压”当前映射为`supply_voltage_operating`，
“工作电源电压”可能成为`custom_`键，缓存语义不同。只在确定定义时用标准key，不替用户偷换指标。

多种参数入口可在同一次POST里混合并按key去重。每个请求只有一个`target_mpn`；多册对应不同型号时分别限定，
或仅在原件本身型号唯一且用户不要求更严格限定时不传。不能为命中缓存省略必要的型号约束。

## 最小调用（短请求直接用 `--body`，默认不落盘 `--output`）

```bash
<PY> "<SKILL_DIR>/scripts/datasheet_client.py" request POST /v1/parameter-extractions \
  --body '{"document_ids":["doc-a"],"profile_id":"thermal_package","wait":false}'
<PY> "<SKILL_DIR>/scripts/datasheet_client.py" wait extraction "<job_id>" --timeout 600
```
复杂JSON可改用`--body-file request.json`；用户明确要求留档时再在子命令前加`--output <new.json>`。
如果等待超时，继续轮询原`<job_id>`。终态completed仅说明流程结束；先在**已返回结果内**检查
`results[].status`与facts的status/conflict/型号/工况/artifact_version，**不要先发请求再判断**。
系统/模型失败不能被改写为“未在手册找到”。

### 何时才定向复核（风险信号）

正常`found`且无下列信号的记录，直接用返回自带的`page`、`section_title`、`quote`出表，**禁止额外调用`GET outline`、`sections:read`或逐条回读**；仅对命中信号的个别记录调一次`GET /v1/evidence`或局部检索补查，同一chunk一次读取、复用于相关事实：

| 信号 | 处理 |
|---|---|
| `conflict=true` / `not_found` / `ambiguous` | 定向复核或补查一次后如实标注缺项 |
| `value_not_verbatim_in_cited_chunk` / `ordering_violation` | 必复核数值与Min/Typ/Max列归属 |
| `applicable_mpn`与`target_mpn`**明确冲突** | 单列并回读原文 |
| 型号**未知**（无target_mpn且原文未限定型号） | 与上者分开：标注适用范围未知，不当作冲突 |
| `raw_name`为空或`section_domain`与参数不匹配 | 判为“参数归属待确认”并按需回读 |
| 关键表头、脚注缺失，或`artifact_version`已变化 | 复核后再引用 |

说明：`evidence_quote_replaced_with_source`与`domain_outside_preferred`属于提示级信号（后端已将`evidence.quote`回填为真实原文，数值真实性由`value_not_verbatim_in_cited_chunk`把关），**不单独触发`GET /v1/evidence`回读**；仅当回填摘录明显不含目标参数名/数值或伴随上表其他信号时才回读。

定向回读与缺项补查的标准命令（查询参数必须用`--query`，禁止把`?`拼进路径）：
```bash
# 定向回读单个chunk原文
<PY> "<SKILL_DIR>/scripts/datasheet_client.py" request GET /v1/evidence/<chunk_id> \
  --query expected_document_id=<doc_id>

# 仅针对not_found/ambiguous缺项补查一次（注意单数document_id与对象数组queries）
<PY> "<SKILL_DIR>/scripts/datasheet_client.py" request POST /v1/search:batch \
  --body '{"document_id":"doc-a","queries":[{"query_id":"q1","query":"package height dimensions","limit":6}],"mode":"hybrid","rerank":true}'
```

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
与模块原说明中“所有请求均优先缓存”的概述需区别。
缓存读取可重复query参数：`--query parameter_keys=voh --query parameter_keys=vol`。
force_refresh不默认开启。服务正常关停会标记未完成任务失败；强杀后的自动恢复还未实现。

参数已抽取完后若调用可选`/v1/parameters:compare`，用auto_extract=false确认仅使用缓存；
返回conditional_difference时逐项查看原条件，它可能只是不同的条件写法，不能直接解释为器件参数冲突。

# 独立查证子图与多手册试验

历史原题分组为3单册和17多册。12月1日原环境的17道多册得到10 pass、5 partial、2 fail。
12月4日AutoDL公开资料环境实跑8题，1 pass、7 partial，另外9题无就绪手册。

本次测试提交 `41d3f1c` 的逐册子图，选择原多册题 q015 和 q017。
每道题固定手册、题干、参考、Prompt、Agent和Judge模型、MCP与240秒总预算，单册最多12次查证工具和16次查证模型调用。
先跑并发1，再跑并发2，均使用原理图评审图和就绪手册。Agent和Judge为 gpt-6.2-sol。
使用既有8008 MCP。q015有2/2册，q017有6/7册，原题分母保留。
同册字段试验与部分运行重叠，服务器负载及模型随机性也会影响耗时。每套配置单次测量。

| 原题 | 册并发 | Agent秒 | 有支持结论 / 就绪册 | 查证超时 | Agent | Judge | 裁判窗未收录引用 |
|---|---:|---:|---:|---:|---|---|---:|
| q015 | 1 | 111.201 | 1/2 | 0 | partial | fail | 0 |
| q015 | 2 | 85.351 | 1/2 | 0 | partial | fail | 0 |
| q017 | 1 | 94.559 | 0/6 | 1 | failed | 未评分 | 0 |
| q017 | 2 | 205.031 | 0/6 | 1 | failed | 未评分 | 0 |

逐册轨迹与结果见 [multi-results.json](multi-results.json)。报告校验了引用的手册归属。
来源替换或缺失会影响金标适用性，全17题最新环境表现仍待有完整资料后验证。

- q015 并发1。核心分类有误：两份手册均确认引脚 1 是 S 选择输入，但未说明其输入级结构或内部上下拉，按题设两款均应归 e 类。
- q015 并发2。The central classification is wrong for TI and unresolved for 3PEAK. Both are category e because pin 1 is a select input and neither datasheet specifies its input-stage topology or internal pulls.

q017执行期间，本机到官方模型API的连接异常。预算中继输入计数失败返回503，传输失败另见502。
独立输入计数探针复核出现ConnectTimeout，直连探针出现ConnectError。
该阶段缺少有效Judge结果，耗时仅记录故障下的运行过程，用于核对缺项与失败保留。

同册 q011 的TCA9617B子题另外执行一次字段并发2，结果为 未评分。
完成0/7个计划项，Agent耗时78.981秒。
字段预算为32次工具调用和24次查证模型调用，另有规划调用。
各项依赖、子图状态、耗时和引用见 [field-result.json](field-result.json)。
这次字段配置和旧试点预算不同，结果用于检查真实链路。

完整自动化测试582项通过，1项跳过，4项可选实时测试未执行。Ruff、mypy和uv依赖锁检查通过。
首次远端测试包缺少SRM JSON和OPA188 HTML夹具，补齐后重跑通过。
启用方式见项目 [README](../../../README.md) 和 [设计文档](../../../doc/复杂问题字段工作流与子图并行设计.md)。

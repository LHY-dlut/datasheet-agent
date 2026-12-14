# 器件手册解读Skill交付验证

日期：2026-12-10。基于已合入yj参数抽取的`db60d6a`制作；本轮不修改后端接口和Agent。

Leader要求按同一个Skill处理物料代码或上传文件，通过REST对接服务，API文档内置为reference，
针对局部问答、章节/全文阅读、参数抽取及多册比较使用不同工作流。Skill已完成可复制安装包。
用户确认Harness只在公司电脑使用，因此**公司Harness自然语言触发与130部署尚未验收**。

## 交付

- [SKILL.md](../../../.agents/skills/datasheet-reader/SKILL.md)：两入口、场景路由、原文与条件/引用要求。
- [API参考](../../../.agents/skills/datasheet-reader/references/api.md)：实际REST结构和请求示例。
- [OpenAPI快照](../../../.agents/skills/datasheet-reader/references/openapi.json)：从当前FastAPI模型生成，含17个路径的请求/响应Schema。
- [调用脚本](../../../.agents/skills/datasheet-reader/scripts/datasheet_client.py)：标准库HTTP、multipart上传、JSON请求和文档/抽取任务轮询。
- [公司安装与验收](../../../.agents/skills/datasheet-reader/references/install.md)：默认扫描目录、环境变量、触发检查和已知边界。
- `deployment/package_datasheet_skill.py`：单目录ZIP，不打包配置或密钥；`export_skill_openapi.py --check`防止文档漂移。

## 证据

| 检查 | 结果与边界 |
|---|---|
| Skill结构检查 | skill-creator quick_validate通过；UTF-8中文描述、合法kebab-case名称 |
| 客户端真实HTTP协议测试 | 12项通过；上传→轮询、SRM身份头范围、抽取只提交一次、超时保留ID、POST不重放、输出不覆盖、非法路由拒绝、缓存多参数查询保留重复query key |
| 完整工程回归 | 653 passed、1 skipped、4项可选实时模型检查未执行，40.14秒；随后增加重复query参数支持，最终客户端12项单独通过；见tests.log |
| 真实应用REST验证 | 既有公开OPA188资料：ready→批量混合检索→带document_id验证的原文→目录两页→章节2块，6次HTTP均200；见rest-smoke.json |
| 接口快照 | 从本项目实际FastAPI导出，不启动lifespan、不读取.env；与当前源码一致 |
| Python环境 | 包内客户端仅标准库，Python3.10+，Windows/Linux均可执行 |
| 公司Harness/SRM | 尚未执行，安装包携带了实际验收步骤；SRM身份由公司环境提供 |

真实REST验证使用现有应用读接口与公开语料，没有通过Harness执行，也未重新解析/索引手册。
上传/抽取的HTTP协议采用受控本地服务器验证；后端抽取与数据库本身沿用已通过的集成测试，
本轮未新跑付费LLM抽取，不能据此声称模型精度或公司接入已验收。

[安装包完整性与独立Python检查](package-check.json)验证ZIP内7个文件、17个API路径，
解压后使用不加载项目依赖的独立Python运行脚本帮助命令成功。安装包只包含Skill目录，不包含.env或公司凭据。

## 关键取舍

1. Skill负责语义路由及证据作答，脚本只负责HTTP、上传、轮询与响应记录；复用现有服务而非新造一套RAG。
2. 以REST原文由Harness模型回答，避免默认调用后端Agent形成不必要的双层推理；后端`/v1/ask`仅可选。
3. 参数抽取用wait=false+原job_id轮询；正文读取按目录/章节分页，避免把TopK检索当全文。
4. 只对GET轮询有限重试；POST超时标记提交可能发生，既不盲重传，也不把执行异常解释为手册无信息。
5. 新多册Review未通过q017的质量门槛，本Skill使用REST阅读/抽取事实自行汇总，不默认依赖该实验路径。
6. 130上的`/data`部署与Compose运维仍是服务器任务；本包不自动重启或修改共享MinerU服务。

## 格式来源

核对官方[Harness filesystem provider](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/skill/skill-filesystem/README.md)：
支持项目`.agents/skills`、`.dsh/skills`和用户技能目录，只扫描下一层的SKILL.md目录包。
未复制其他项目代码或新增运行时依赖，采用现有Skill目录约定。

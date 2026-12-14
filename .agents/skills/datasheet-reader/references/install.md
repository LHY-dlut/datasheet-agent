# 公司DeepSeek Harness安装与验收

中文名称：器件手册解读；技能ID：`datasheet-reader`。包包含SKILL.md、REST调用脚本及API reference，
不需要配置MCP。Python3.10+，仅标准库；运行时需从Harness所在机器访问datasheet-agent应用。

## 安装

方式一：公司拉取本项目已交付功能分支，在该仓库目录启动Harness。
Skill位于`.agents/skills/datasheet-reader/SKILL.md`，属于Harness默认扫描位置。

方式二：解压交付ZIP，将其中整个`datasheet-reader/`目录放到以下任一位置：

```text
<你的工作项目>/.agents/skills/datasheet-reader/SKILL.md
<你的工作项目>/.dsh/skills/datasheet-reader/SKILL.md
~/.dsh/skills/datasheet-reader/SKILL.md
```

必须是根下一级Skill目录；不要变成`skills/zip-name/datasheet-reader/SKILL.md`两层嵌套。
自定义用户根由`DSH_HOME`/Harness配置决定，以实际安装为准。
配置应包含filesystem skill provider与skill loader；官方默认预设通常已提供，见下方官方参考。
若旧会话看不到新技能，刷新/重新打开会话，并查看技能目录或插件日志；不为此另装MCP服务器。

## 环境变量

在启动Harness的终端或其受保护配置中设置，不能把真实值提交Git。

PowerShell示例：
```powershell
$env:DATASHEET_API_BASE_URL = 'http://<应用服务器>:<应用端口>'
python '<SKILL_DIR>/scripts/datasheet_client.py' request GET /health/ready
```

Linux示例：
```bash
export DATASHEET_API_BASE_URL='http://<应用服务器>:<应用端口>'
python3 '<SKILL_DIR>/scripts/datasheet_client.py' request GET /health/ready
```

按部署需要设置`DATASHEET_API_TOKEN`（网关Bearer）及`DATASHEET_SRM_EMPNO`、
`DATASHEET_SRM_TOKEN`、`DATASHEET_SRM_APPCODE`（SRM用户身份）。服务不使用网关Bearer时不设置该变量。
配置后重新启动Harness以继承变量。只配置Harness所需的应用身份，不把服务LLM Key复制给Skill。

公司应用地址、端口必须以130实际部署为准；MinerU的7000不是datasheet-agent应用端口。
截图还要求应用部署在130服务器的`/data`新目录，该部署属于本包以外的服务器工作；
本次没有130访问条件，也没有在公司Harness执行真实验收，不能宣称它们已完成。

## 检查

1. 健康请求成功，并从服务`/openapi.json`确认存在参数抽取及阅读接口；404说明部署仍是旧版本。
2. Harness技能列表中出现`datasheet-reader`；用自然语言“解读这份器件手册”及物料代码请求触发。
3. 按[场景验收](workflows.md)实际检查上传、SRM、局部问答、章节分页、抽取轮询及多册。
4. 保存响应和Harness实际选择的工作流。输出到项目外或未跟踪的验证目录，不保存凭据。

脚本等待示例：
```bash
python '<SKILL_DIR>/scripts/datasheet_client.py' --output /tmp/document-ready.json wait document doc-xxx --timeout 600
python '<SKILL_DIR>/scripts/datasheet_client.py' --output /tmp/extraction-job.json wait extraction ext-xxx --timeout 300
```

超时返回timeout_waiting和原任务ID，稍后继续等待；不是失败，也不是重新提交的理由。
脚本JSON错误可定位HTTP状态、服务业务错误和请求ID，不会自动修复或重启远端服务。

## API文档更新

随服务升级，在仓库开发环境执行：
```bash
uv run python deployment/export_skill_openapi.py
uv run python deployment/export_skill_openapi.py --check
```
重新打包完整目录；只改脚本/文档而不改description时，已加载的会话可能需要重新加载Skill正文。

## 官方格式依据

- [DeepSeek Harness filesystem Skill provider](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/skill/skill-filesystem/README.md)：目录包、单层扫描、项目与用户位置。
- [Harness技能子系统](https://github.com/deepseek-ai/deepseek-harness/blob/master/docs/subsystems/skills.md)：发现/加载接口与配置边界。

Harness只要求SKILL.md格式，agents/openai.yaml是本包提供的可选Codex中文显示信息，
不代表Harness必然显示同样的UI标题。中文名称在正文与description中也已给出。

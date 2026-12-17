# 目标：开发一个器件手册问答服务

方案：
@doc/器件手册PDF智能问答助手技术方案.md

实施计划：
@doc/器件手册问答服务实施计划.md

短期目标：
1. 输入问题+pdf手册，通过解析、分块、混合检索处理，回答问题


长期目标：
器件参数库：结构化
同时缓存源文件、解析后的md


# 评测数据
dataset/                          
└── datasheets/
    └── <datasheet_name>/              # 器件手册名称作为目录名
        └── <datasheet_name>.pdf/.docx # 器件手册原始文件
        └── parse/                     # 解析文件夹 
            ├── <datasheet_name>.md           # 解析后的器件手册
            ├── images/                   # （非必须）对于MinerU，可能还包含images
└── eval_datas.yaml    # 评测数据, 每条数据包含了 问题/标准答案/依赖的器件手册名称 等信息

# 基础设施
mineru服务访问方式见@resources/pdfmanual-to-markdown

# 工程约束
采用uv管理依赖
原子功能开发完成，需要使用git commit提交代码，提交信息主体用中文
非主线任务，比如额外的数据处理任务，不要提交代码，如果不好判断，询问是否需要提交。

# 实现要求
只根据用户要求做最小必要实现，不自行扩展
如果对我提的需求有疑问，不要犹疑，使用 grill me skill进行提问

# 工作区整洁规则
- 过程文件（探针脚本、实验产物、临时 json/md/log）一律写入 `runtime/<任务名>-<日期>/`，
  禁止散落在仓库根目录或 src/tests 下；不确定归属就进 runtime。
- `runtime/` 内目录超过 14 天未修改即视为可删除；需要长期保留的移入 `runtime/archive/`。
- 查看其他分支用 `git worktree`，且 worktree 路径必须在仓库目录之外（如 `../<名>/`），
  用完执行 `git worktree remove`；禁止在仓库内部留下分支检出副本或独立 clone。
- 缓存目录（uv/pip/hf）通过环境变量外置到 $HOME 或数据盘
  （如 `PIP_CACHE_DIR`/`HF_HOME`/`UV_CACHE_DIR`），不占用项目目录。
- 需要交付的成品（打包子目录、文档快照）放仓库外或 `delivery/`（git 忽略），
  与过程文件分开。
- 服务运行时对象存储根 `runtime/datasheet-agent/`（DATASHEET_STORAGE_ROOT）是
  已入库手册的源文件/解析md/chunks 缓存，不属于临时产物，清理前需单独确认。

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

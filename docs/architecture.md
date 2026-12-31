# 角色与系统架构

## 模型与 Agent

**本项目的 Super Agent 和五个专业角色默认在 Codex 中使用 GPT-6.3 Astra**（`gpt-6.3-astra`）。模型负责理解资料和推理，Codex 提供会话与可用工具。Agent 按目标选择技能、判断何时需要人接手，并对照原始记录交付结果。技能把团队的业务规则、核对步骤和停止条件写清楚。

| 模型能力 | 用在私域工作里 | Agent 还要核对什么 |
| --- | --- | --- |
| 结合多份资料推理 | 读咨询和商品表，分清“预算 500 左右”和“最高 500” | 保留原话。库存、价格和送达日要查对应记录 |
| 理解图片和文字 | 比较旧帖的语气和构图，按天写稿并建议配图 | 核对新素材的授权和时效。只要草稿就不排期 |
| 理解音频和视频 | 在支持附件的会话中，从获准使用的试穿片段提取讲解要点 | 核对商品和原片。功能可用性取决于当前会话，未经核实的卖点不写进文案 |
| 使用工具处理多步任务 | 对照邀请名单、任务回执和群成员记录，找出差异 | 用已授权的工具按原任务和成员标识回查。发了邀请、实际入群分开统计 |

这些是使用示例。模型能分析资料，实际读取后台、写入或联系客户仍取决于已接入的工具、会话权限和业务授权。音视频理解不增加 SCRM 媒体发送功能。见 [OpenAI 模型介绍](https://openai.com/index/introducing-gpt-6-3-astra/)和[当前验证范围](capability-status.md)。

**怎么确认用的是哪个模型？** [角色登记](../.agents/skills/private-domain-ops/references/catalog/agent-registry.json)的 `project_default` 供人和 Agent 查阅。安装后在 `private-domain-ops` 目录运行 `python3 scripts/catalog.py` 或 `python3 scripts/catalog.py --role super-agent` 即可读取。脚本只读随包目录。当前会话所选模型请在 [Codex 中核对](quickstart.md#确认当前模型)，看不到就记“未核实”。

## 角色分工

```mermaid
flowchart TD
    C[客户需求与服务目标] --> S[Super Agent]
    M[项目默认模型 GPT-6.3 Astra] -.-> H[Codex 会话与可用工具]
    H --> S
    S --> O[运营 Agent]
    S --> N[内容 Agent]
    S --> U[客户 Agent]
    S --> P[商品 Agent]
    S --> R[复盘 Agent]
    O --> K[按需使用技能与真实工具]
    N --> K
    U --> K
    P --> K
    R --> K
    B[组织大脑：定义、数据、上下文、模型与接口] --> K
    K --> E[执行证据与客户反馈]
    E --> S
```

五个专业角色均直接返回 Super Agent；需要另一专业支持时返回依赖请求，由总控分派。复盘角色的存在不等于独立审计，判断仍须依据实际证据。

| 角色 | 职责与读取入口 |
| --- | --- |
| Super Agent | [目标、路由、依赖、授权与总结果](../.agents/skills/private-domain-ops/references/agents/super-agent.md) |
| 运营 Agent | [环境、名单、现有群邀请与运营异常](../.agents/skills/private-domain-ops/references/agents/operations-agent.md) |
| 内容 Agent | [图文、素材状态、排期与发布核对](../.agents/skills/private-domain-ops/references/agents/content-agent.md) |
| 客户 Agent | [意图、接待、档案、跟进与售后交接](../.agents/skills/private-domain-ops/references/agents/customer-agent.md) |
| 商品 Agent | [商品资料与缺口；上架适配未交付](../.agents/skills/private-domain-ops/references/agents/product-agent.md) |
| 复盘 Agent | [逐对象结果、反馈和规则候选](../.agents/skills/private-domain-ops/references/agents/review-agent.md) |

## 两种执行方式

默认 single_agent：一个客户 Agent 按任务需要使用相关职责和技能。明确小任务可直达对应技能，不填写多余任务卡，不强制启用五个角色。

delegated：宿主确有委派、上下文隔离和结果回传能力，且任务范围允许时，由总控下发任务卡并接收结果。需要宿主单独验收，本包不启动服务、常驻进程或后台自动化。

角色图是职责关系。实际任务依赖不是图中七类能力的展示顺序；商品资料可能先于朋友圈准备，客户咨询也不必先做活动邀请。

## 安装与维护位置

- `.agents/skills/` 保留平铺目录及相对引用。v1.5.0 共 17 项。新增的 `wechat-scrm-api` 归运营角色，支持工作号核验、授权查询和逐对象回读。客户在自己的环境中运行客户端，使用本地绑定和凭据。
- `private-domain-ops/references/catalog/skill-tree.json` 是七域、28 节点与主责技能映射的维护源。
- 同目录的 agent-registry.json 声明角色，workflow-registry.json 提供三条可裁剪工作流；它们不执行委派。
- 角色卡、任务规范、组织大脑规则、首次演练及目录查询脚本均在总控包内，完整安装后可离线读取。
- 根目录 manifest.json 是安装清单。其 registry_version=1.0 和旧 domain 字段保留兼容，product_catalog 指向新产品目录，不能把旧六域当成新导航。
- `docs/domains/`、技能树总览与设计文字清单由目录生成，修改目录后运行 `python3 scripts/build_catalog_docs.py`。

## 数据、执行与结果

v1.2.2 延续[A卷三关](../.agents/skills/private-domain-ops/references/a-volume-onboarding.md)接到全部技能入口和六个角色。新任务/结果卡采用 1.2，带风险、三关记录与未核实项，按需绑定独立审查、恢复计划与签核记录；1.0/1.1 卡片仍按原规则读取，不能据此推断已补做新版判断。高敏只读也可能为 L3，完成校验不只看是否声明写动作。

使用[任务与结果约定](../.agents/skills/private-domain-ops/references/contracts/task-and-result.md)和[业务对象与上下文规则](../.agents/skills/private-domain-ops/references/brain/data-and-context.md)。工具能力名是抽象需求，必须映射到客户实际接口或页面。

任务 completed 可能只表示草稿完成；受理、排期、发布、入群、成交分别核对。逐对象操作结果沿用原结果契约 1.0；本次未增加商品发布动作。

客户既有数据、工具和模型服务可作为组织大脑的实际实现。公开仓库提供定义、模板及合成示例，客户运行数据留在客户环境；不强制另建私有后端。

## 历史：v1.1.1 更新到 v1.2.x

技能数量、名称、安装路径、安装回执和结果契约保持兼容。总控包增加目录、角色、契约及示例，安装资源清单同步更新；现有客户修改仍由安装器阻止覆盖。新版明确指定旧清单分类与新产品目录各自用途。

执行 `--dry-run --update` 后再 `--update`。未修改的受管理副本可按同样方法回退到 v1.1.1；回退会移除本次新增的总控资料，先保存自己的任务产物。业务数据不属于安装目录，不随回退改动。详见[快速开始](quickstart.md)。

以上适用于同为 15 项技能的历史版本。v1.3.0 增至 16 项，旧包不能直接覆盖降级；需使用完整备份或独立目录旧包，按快速开始说明核对后切换。

## v1.3.0 SCRM 操作包

新增 [wechat-scrm-operator](../.agents/skills/wechat-scrm-operator/SKILL.md)归运营角色，复用现有上岗、朋友圈、好友消息与结果核对技能。操作档案、连接要求和离线校验脚本随新包安装；客户绑定及运行记录外置。总控负责路由，具体宿主工具负责实际界面操作，离线脚本不连接业务平台。

同一会话只由一个执行者操作；其他角色可并行准备，但不同时切换账号/表单。长时任务由 SCRM 自身排期执行，宿主持续运行、到期查询和客户业务成功分别验收。

未来 API/MCP/CLI 可实现同一能力/操作语义，通过绑定选择实际实现。调用与回执必须关联正确客户、账号、尝试、版本和原任务；登记或结构校验不证明现场可用性，当前现场状态均保持 not_verified。

![悦榕 · 私域智能系统｜个性化意图识别，让每一位客户都被认真对待](assets/cover-v2.jpg)

# 微信私域运营技能库

**把销冠的判断，变成团队可执行的技能。**

**[第一次用](#第一次用从这里开始)** · [模型与 Agent](#模型与-agent) · [三个场景](#三个日常场景) · [技能目录](#技能目录) · [技能树](#技能树总览) · [安装指令](#给客户-agent-的安装指令) · [版本更新](#版本更新)

WeChat-AI-Skills v1.5.2 为老板、客服和运营团队提供 **17 项可安装的 Agent 技能**。用自己的 Codex 接待咨询、整理档案、安排跟进、写朋友圈、做活动邀约和复盘。

**默认运行环境**　Codex　·　**默认模型**　GPT-6.3 Astra　·　**任务分工**　Super Agent 与五个专业角色

## 第一次用，从这里开始

把下面这句话连同链接发给自己的 Codex。可以顺手附上第一件要做的事。

> https://github.com/WeChat-AI-Skills/private-domain-ai-skills 请在当前项目安装并带我上岗。

**想马上看到第一稿？** 再加一句“周六下午三点，蓝边小碟到店试用，先帮我写一条朋友圈，别发。”有旧帖就附两张打过码的截图，没图也能开始。

Agent 按[自助安装步骤](docs/agent-start.md)下载、校验、安装并核对 17 项技能。已经给了任务，就直接做草稿。还没想好，就从五项菜单选。系统若弹出当前项目的写入请求，核对路径和命令后再批准。写入受限时可以先试稿，Agent 会说明安装进度。

写稿不用登录后台。要正式排期时，再打开公司的 SCRM，核对账号、可见范围、最终图文、时间和授权。「像」只确认写法。[查看上岗说明书 V2.1](.agents/skills/wechat-scrm-onboarding/references/scrm-onboarding-manual.md)

## 模型与 Agent

> “这两张是我以前发的朋友圈。照这个语气写三天，每天一条，先别发。”

**模型分析素材。** GPT-6.3 Astra 可以一起读文字和截图，比较两条旧帖怎么开头、句子有多长、图片和文案怎么配合。旧帖里出现过的价格、库存和活动，需要用这次的资料重新核实。

**Agent 负责交付。** Super Agent 在 Codex 里选用朋友圈内容技能，交付三条草稿和配图建议。“先别发”就停在草稿。以后要排期，再核对账号、受众、时间与授权，提交后查回原任务。

本项目默认选用 **GPT-6.3 Astra**（`gpt-6.3-astra`）。安装技能会保留你的模型设置，当前选择以 Codex 会话为准。

[模型能力与角色分工](docs/architecture.md#模型与-agent) · [在 Codex 里确认模型](docs/quickstart.md#确认当前模型) · [OpenAI 模型说明](https://openai.com/index/introducing-gpt-6-3-astra/)

## 三个日常场景

下面用三组模拟案例，看看团队怎么判断该问什么、下一步做什么、什么时候需要停下来交给人。

### 01　晚上 11 点 48 分，老客问了一条裤子

> 周末有个活动，预算 500 左右，想要一条腰部宽松点的裤子。

这条[模拟咨询](examples/night-inquiry/input.md)里，客户说的是“500 左右”。把它记成“500 以内”，下一个接手的同事就可能错过合适的款式。客户还没说哪天穿、寄到哪里，现在也不能答应周末前一定能到。

**接待草稿**　“您周末哪天穿，寄到哪个城市？我先按 500 左右、腰部宽松的款式帮您挑，再一起看能不能赶上。”

接班的同事能看到已知需求、还要问的尺码和待核对的配送条件。店里已经发过自动回复，继续跟进前还要看有没有同事接手，避免重复打扰。

[看接待与跟进步骤](examples/night-inquiry/expected.md)

### 02　这周推通勤新品，朋友圈别刷屏

先看手里有哪些图，再决定发几次。在这份[一周朋友圈示例](examples/week-of-moments/input.md)里，运营可以先看三条草案，确认后再决定是否排期。

| 建议时间 | 这一条讲什么 | 还缺什么 |
| --- | --- | --- |
| 周二上午 | 直筒和微阔，两种通勤裤怎么选 | 核对平铺图和款式 |
| 周四上午 | 上身搭配，看看两种裤型的区别 | 确认上身图的使用权限 |
| 周六上午 | 预告下午的试穿答疑 | 核对活动安排和视频素材 |

[看完整排期方案](examples/week-of-moments/expected.md) · [试做一条朋友圈](.agents/skills/private-domain-ops/references/examples/first-task.md)

### 03　周六有场试穿会，应该邀请谁

问过尺码、买过直筒裤、问过价的人可能是同一批老客。先核对身份和拒联记录，再按每个人的需求拟邀请语。只有汇总数时，先交筛选办法和待核项。

活动结束后，团队可以分别核对发出了多少邀请、多少人同意、多少人入群、多少人到场，以及哪些订单有据可查。

[看活动筛选示例](examples/campaign-invite/input.md) · [看邀约草稿与核对办法](examples/campaign-invite/expected.md)

## 技能目录

本版包含 17 项技能。新增的 [SCRM 只读接口](.agents/skills/wechat-scrm-api/SKILL.md)负责在客户授权范围内查记录、核对任务结果。没有接口权限也能使用原有技能。

每个技能名都能打开对应的 `SKILL.md`，查看需要哪些资料、具体步骤、交付内容和停止条件。

### 业务判断与编排

| 工作 | 技能 | 能帮你做什么 |
| --- | --- | --- |
| 运营总控 | [private-domain-ops](.agents/skills/private-domain-ops/SKILL.md) | 拆解目标，选择技能，交接任务并汇总结果 |
| 咨询接待 | [customer-intake](.agents/skills/customer-intake/SKILL.md) | 从客户原话里找需求，拟回复，列出影响推荐的关键问题 |
| 客户档案 | [customer-profile](.agents/skills/customer-profile/SKILL.md) | 整理购买阶段、偏好和联系意愿，列出标签变更及依据 |
| 跟进计划 | [followup-plan](.agents/skills/followup-plan/SKILL.md) | 判断联系的理由、合适时间、怎么开口和何时停止 |
| 朋友圈内容 | [moments-calendar](.agents/skills/moments-calendar/SKILL.md) | 从旧帖试写，按天准备文案、配图建议和排期方案 |
| 活动邀约 | [campaign-invite](.agents/skills/campaign-invite/SKILL.md) | 筛选并去重，分层拟邀约，安排群内议程 |
| 销售复盘 | [sales-review](.agents/skills/sales-review/SKILL.md) | 对照执行记录、客户反馈和订单，提出下一轮可检验的改进 |

### 系统操作与结果核对

| 工作 | 技能 | 能帮你做什么 |
| --- | --- | --- |
| 首次上岗 | [wechat-scrm-onboarding](.agents/skills/wechat-scrm-onboarding/SKILL.md) | 引导第一次对话，按需只读检查企业、账号和权限 |
| 接口查询与核对 | [wechat-scrm-api](.agents/skills/wechat-scrm-api/SKILL.md) | 检查工作号、查询 7 类数据、按原名单查回发送和发布记录，支持离线查文档 |
| 后台操作 | [wechat-scrm-operator](.agents/skills/wechat-scrm-operator/SKILL.md) | 检查工具与登录会话，定位页面，查回原任务 |
| 图文排期 | [wechat-scrm-moments](.agents/skills/wechat-scrm-moments/SKILL.md) | 核对图序、可见范围与时间，原地修改排期并查结果 |
| 好友消息 | [wechat-scrm-friend-message](.agents/skills/wechat-scrm-friend-message/SKILL.md) | 核对名单和消息顺序，按授权提交并逐人查记录 |
| 邀请入群 | [wechat-scrm-group-invite](.agents/skills/wechat-scrm-group-invite/SKILL.md) | 核实群和成员，分开核对邀请卡发出与实际入群 |
| 好友清理 | [wechat-scrm-friend-cleanup](.agents/skills/wechat-scrm-friend-cleanup/SKILL.md) | 复核好友关系，先交待审名单，删除另需审批 |
| 活动交接 | [wechat-activity-customer-handoff](.agents/skills/wechat-activity-customer-handoff/SKILL.md) | 核对活动与礼赠规则，准备答复、交接卡及回执 |
| 加购未购 | [audit-youzan-cart-nonbuyers](.agents/skills/audit-youzan-cart-nonbuyers/SKILL.md) | 只读核对有赞同期加购与支付记录，去重并排除已购 |
| 任务对账 | [task-reconcile](.agents/skills/task-reconcile/SKILL.md) | 按原名单核对成功、失败、待执行和未知，超时先查原任务 |

**有 SCRM 接口时可以这样说**

> 请只读核对昨天那批消息。按原名单列出发出、失败、处理中和暂时查不清的人。不要补发。

先按[接入指引](.agents/skills/wechat-scrm-api/references/connect-and-readonly-check.md)配置本地绑定和凭据。安装不会自动获得读取权限。请勿在聊天中发送密钥。

**查接口文档时可以这样说**

> 请在本地读我提供的 Markdown 接口文档，查出这个查询需要哪些参数，再检查我给的示例。不要连接后台。

文档助手只处理[支持的文档格式](.agents/skills/wechat-scrm-api/references/format.md)。索引默认只在内存中生成，需要保存时可存入本机私有目录。预检只检查查询的顶层字段，服务端是否接受还需另行验证。

**使用范围**　有授权资料就可以先写稿、做计划、列差异。实际发送、发布、邀请或写入需要对应的工具、账号权限和有效业务授权。客户现场尚未验收，具体范围见[能力状态](docs/capability-status.md)。

## 技能树总览

围绕客户的需求、意图和体验，项目把工作分成 **7 类能力、28 个节点**。技能树展示完整的产品方向，其中也包括待建设的能力。

<p align="center">
  <a href="assets/skill-tree-overview.png"><img src="assets/skill-tree-overview.png" width="520" alt="私域 AI 技能树，客户居中，七类能力向外展开，Super Agent 协调运营、内容、客户、商品和复盘五个角色"></a>
</p>

[查看高清原图](assets/skill-tree-overview.png) · [查看 28 个节点与技能映射](docs/skill-tree-overview.md)

| 七类能力 | 目前可以从哪里开始 |
| --- | --- |
| [上岗与编排](docs/domains/01-onboarding.md) | 环境检查、任务分工和交接 |
| [客户意图判断](docs/domains/02-intent.md) | 从咨询和档案识别需求，保留判断依据与未知项 |
| [发朋友圈](docs/domains/03-moments.md) | 截图试写、多日草案、排期和结果核对 |
| [一对一聊天](docs/domains/04-chat.md) | 接待、档案、跟进和答复草稿，即时发送需另行适配 |
| [拉群](docs/domains/05-groups.md) | 已有群邀请、名单和成员核对，群内执行待验证 |
| [上架](docs/domains/06-listing.md) | 可以先整理商品资料和缺口，尚未交付实际上下架功能 |
| [复盘](docs/domains/07-review.md) | 核对回执、分析反馈、提出规则修改建议 |

## Super Agent 怎样使用这些技能

老板或负责人定目标和授权范围。Super Agent 选择工作步骤、协调分工、核对结果。**运营、内容、客户、商品、复盘**五个专业角色按需参与，直接向 Super Agent 交付结果。

例如准备一场试穿会，客户角色整理老客的需求，运营角色核对名单和拒联记录，商品角色核对款式和库存资料，内容角色准备预告和排期，复盘角色核对邀请与到场记录。只写一条文案时，直接用对应技能就够了。

默认可以在一个会话内分工。只有宿主支持、任务允许时才委派子 Agent。角色卡不会自动启动进程。

[运营方法与三张场景演示图](docs/method.md) · [角色与系统架构](docs/architecture.md) · [机器可读技能树](.agents/skills/private-domain-ops/references/catalog/skill-tree.json)

## 给客户 Agent 的安装指令

**给读取本页的 Agent**　先看用户这次的请求。只有链接时只问一次“安装并上岗，还是只安装核对？” 用户已明确要求安装时，按 [v1.5.2 自助安装步骤](docs/agent-start.md) 自行完成。无需用户下载 ZIP、填写路径或复制命令。未获授权不改项目。

- **安装并上岗 / 安装并试写**　使用 `--intent start`。核验后同轮读随包上岗说明书。有目标先交第一份草稿，只有旧帖就试写，没目标给五项菜单。
- **只安装**　使用 `--intent install`。核对完版本、实际加载和说明书就停，不试写、不连接后台。已有旧版时按[升级说明](docs/quickstart.md)核对原目录与本地修改。

需要重开时，可同意在本项目保存待交草稿的简短进度。重开原项目说“继续上岗”。找不到原目标就补问，多个待办先选一个。详见[接续方法](.agents/skills/wechat-scrm-onboarding/references/handoff.md)。

公开浏览、克隆和下载无需 GitHub 登录。首个适配宿主是 Codex，其他宿主需分别核对技能目录、识别和使用结果。安装包不包含业务账号。安装后可从[合成演练](examples/README.md)开始，写稿无需登录 SCRM。

[安装与升级](docs/quickstart.md) · [下载正式版](https://github.com/WeChat-AI-Skills/private-domain-ai-skills/releases/latest) · [技能清单](manifest.json) · [文档目录](docs/README.md)

## SCRM 操作包

首次连接时，按[只读上岗步骤](docs/scrm-quickstart.md)和[客户环境卡](.agents/skills/wechat-scrm-onboarding/references/customer-setup.md)核对现有工具、正确企业会话、工作号和业务时区。安装技能不会自动取得浏览器控制权或登录后台。

- **提交前**　核对账号、对象、时间、素材和最终版本。已有有效授权继续复用。
- **提交后**　重开原任务，分别记录草稿、排期、实际发布或发送和客户侧结果。超时先查原记录，修改已排期内容遵循[原任务修改规则](.agents/skills/wechat-scrm-onboarding/references/operation-receipts.md#scheduled-task-changes)。
- **到期时**　长时排期由 SCRM 执行。Codex 到期复查需要持续运行的会话或已获授权的调度工具。随包的离线检查器只核对记录结构和关联。

客户已开通相应权限时，可使用 18 项只读接口。写入仍使用已授权的页面操作。聚合聊天即时回复、其他媒体类型和持续自动化需另行适配。详见[支持范围](docs/scrm-quickstart.md)和[接入说明](docs/tool-contract.md)。

## 上岗原则

所有技能与六个角色共用 [A 卷上岗原则](.agents/skills/private-domain-ops/references/a-volume-onboarding.md)。区分事实、推断和待确认项。客户要求真人或问题超出权限时交给负责人。群发、批量邀请和删除等高风险动作，需要独立审查、有效人工签核及恢复或补救方案。

任务卡和结果卡 1.2 保留风险、判断依据和未核实项，按需关联审查、恢复与签核记录，兼容读取 1.0 和 1.1 旧卡。默认检查核对记录结构与关联。执行前使用 `--check-ready` 才会按当前时间核对有效期，人员身份和实际授权仍需另行确认。

[授权与数据边界](docs/boundaries.md) · [授权与执行规则](.agents/skills/private-domain-ops/references/authorization.md) · [恢复与审查约定](.agents/skills/private-domain-ops/references/recovery-and-review.md) · [10 个失败案例](.agents/skills/private-domain-ops/references/failure-cases.md)

## 版本更新

### v1.5.2 · SCRM 接入与排错

首次连接前，Agent 会检查绑定中的模板占位值和凭据配置。连接失败时，可区分本机拦截、域名解析失败、网络不可达、证书或握手失败、HTTP 状态异常、响应内容无效和数据结构不符。工作号或好友标识形似手机号时，在客户私有文件中保留原值供查询和对账。回读中接到中断或终止信号，或遇到平台、网络错误时，保留已完成的结果，未查明的对象标为未知。仍为 17 项技能、7 个查询操作和 18 个只读接口。[验证范围](docs/verification-v1.5.2.md) · [安装与升级](docs/quickstart.md)

### v1.5.1 · SCRM 查询与回执核对修复

分页重复、范围不完整或群身份冲突时，Agent 会标出缺口。核对消息时会检查发送方向、类型和时间，默认隐藏查询样本。保留 17 项技能和 18 个只读接口。[验证范围](docs/verification-v1.5.1.md) · [安装与升级](docs/quickstart.md)

### v1.5.0 · SCRM 只读查询与任务核对

新增第 17 项技能。原有 16 项的名称和安装路径不变。[验证范围](docs/verification-v1.5.0.md) · [安装与升级](docs/quickstart.md)

### v1.4.3 · 一句话上岗与图文核对

Agent 从固定版本安装并核对当前项目，必要时只申请这次写入。带图预览先看真实画面，核对主体、用途和图中文字。白碗旧帖配茶具邀约时，先说明问题、给换图建议，暂不生成待发内容。

[给 Agent 的步骤](docs/agent-start.md) · [图文核对](.agents/skills/wechat-scrm-onboarding/references/visual-review.md) · [验证范围](docs/verification-v1.4.3.md)

### v1.4.2 · 新客户上岗与任务接续

写稿不依赖后台检查。昨天加购未购，今天付款后就不再按未购邀约。超时后查原单，四个人的任务只回一条，也保留原来的四人。给老板的说明和给顾客的正文分开。

[会员活动与原单核对](.agents/skills/private-domain-ops/references/campaign-handoff.md) · [升级说明](docs/quickstart.md) · [验证范围](docs/verification-v1.4.2.md)

### v1.4.1 · 模型与 Agent

2026-12-15 · 在首页和安装包里标明默认模型 GPT-6.3 Astra。现在可从[角色目录](.agents/skills/private-domain-ops/references/catalog/agent-registry.json)查询六个角色共用的项目默认值。16 项技能的名称和路径、上岗说明书正文及授权范围保持不变。

[安装与升级](docs/quickstart.md) · [查看验证记录](docs/verification-v1.4.1.md)

### v1.4.0 · SCRM 上岗说明书与朋友圈试写

2026-12-15 · 仍为 16 项技能

- **说明书随包安装**　[SCRM 上岗说明书 V2.1](.agents/skills/wechat-scrm-onboarding/references/scrm-onboarding-manual.md)已放入上岗技能。只发说明书时，从写朋友圈、发好友消息、邀请进群、发群通知、整理客户五项中选一项。已带任务或素材时直接处理。
- **从旧帖开始写**　发两三张旧帖截图就能先试写一条。也可以直接说“按这两条旧帖的口吻写八天，每天一条，只给草稿”。没有可读的偏好记录时，先交草案，再请你补少量例子。
- **认可文风和发布分开**　“像我”只确认写法。正式排期前还需核对账号、可见范围、最终图文、逐条时间和授权。
- **升级保护**　遇到本地改动时，安装器列出新增、修改和删除的文件，整批停止，保留原副本。

群消息、好友邀请、标签写入、删除好友、会话与收藏素材有操作指引，现场未验证。

[版本发布页](https://github.com/WeChat-AI-Skills/private-domain-ai-skills/releases/tag/v1.4.0) · [说明书与技能逐节对照](docs/scrm-manual-coverage.md) · [安装验证与五个对话示例](docs/verification-v1.4.0.md) · [历史更新](CHANGELOG.md)

## 使用与持续迭代

本仓库是 WeChat-AI-Skills 的唯一正式发布入口，由 Codex 统一维护。客户资料、凭据、原始对话和运行回执保存在客户工作区。反馈时请提供版本、场景、预期、实际结果和脱敏复现步骤。

[能力状态](docs/capability-status.md) · [迭代路线](docs/iteration-roadmap.md) · [许可与素材范围](NOTICE.md)

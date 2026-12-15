# WeChat-AI-Skills

**私域智能系统 · 客户 Agent 的上岗与运营技能库**

围绕客户的需求、意图与体验，把业务判断、内容准备、系统操作和结果核对整理成客户自己的 Agent 可以安装使用的技能。

**当前版本 v1.4.0 · 2026-12-15 · 16 项技能**

[SCRM 上岗说明书 V2.1](.agents/skills/wechat-scrm-onboarding/references/scrm-onboarding-manual.md) 已随技能包安装。想试试写朋友圈，发两三张旧帖截图，Agent 会先试写一条。已经想好要做几天，直接说天数就能先拿到逐日草案。写稿无需登录 SCRM。

**认可文风只代表内容方向合适。** 设置排期前还要核对账号、受众、最终图文、时间和授权。客户现场尚未验收。

七类目录、28 个节点和六个角色保持不变，旧任务卡继续可读。详见[技能树总览](docs/skill-tree-overview.md)和[能力状态](docs/capability-status.md)。

[开始安装](docs/quickstart.md) · [SCRM 上岗说明书](.agents/skills/wechat-scrm-onboarding/references/scrm-onboarding-manual.md) · [连接 SCRM](docs/scrm-quickstart.md) · [正式版本](https://github.com/WeChat-AI-Skills/private-domain-ai-skills/releases/latest) · [第一次演练](.agents/skills/private-domain-ops/references/examples/first-task.md) · [文档目录](docs/README.md)

[说明书与技能逐节对照](docs/scrm-manual-coverage.md) · [安装验证与五个对话示例](docs/verification-v1.4.0.md) · [修改已排期任务的规则](.agents/skills/wechat-scrm-onboarding/references/operation-receipts.md#scheduled-task-changes)

## 给客户 Agent 的安装指令

> 请阅读 https://github.com/WeChat-AI-Skills/private-domain-ai-skills 的 README 和 docs/quickstart.md，安装或升级到固定版本 v1.4.0 的完整 16 项技能。保留我已有的技能和修改，有冲突就停止并列出差异。核对 Codex 是否识别这 16 项，并从 wechat-scrm-onboarding/SKILL.md 打开随包的《SCRM 上岗说明书 V2.1》。只安装和核对，不连接业务后台、发送、排期或启用自动化。

公开浏览和下载无需 GitHub 登录。首个适配宿主是 Codex；其他 Agent/Cortex 等宿主需单独核对技能目录、识别和使用结果。安装包不包含业务账号或私有运行服务依赖；实际执行使用客户自己的工具、资料与授权。

## SCRM 上岗说明书 · Codex 新手引导试用版 V2.1

打开 [SCRM 上岗技能](.agents/skills/wechat-scrm-onboarding/SKILL.md)或直接把[说明书](.agents/skills/wechat-scrm-onboarding/references/scrm-onboarding-manual.md)发给 Codex。

- **第一次用**　只发说明书，先从写朋友圈、发好友消息、邀请进群、发群通知、整理客户五项里选一项。带任务或素材时，直接处理。
- **想先看文案**　试试说“按这两条旧帖的口吻写八天，每天一条，只给草稿”。没有可读的偏好记录时，Agent 先交草案，再请你补少量例子。
- **需要连接后台**　按[只读上岗步骤](docs/scrm-quickstart.md)检查工具、会话与权限。群消息、好友邀请、标签写入、删除好友、会话与收藏素材有操作指引，现场未验证。

## SCRM 操作包

[wechat-scrm-operator](.agents/skills/wechat-scrm-operator/SKILL.md)把已安装技能与客户当前 SCRM 页面连接起来：

- 核对 Codex 实际可用的浏览器/桌面工具、正确企业会话和授权工作号，缺项只补必要设置。
- 按页面语义定位图文朋友圈和任务消息表单，核对账号、对象、时间、素材及最终版本后执行。
- 找回原任务，区分排期、实际发布/出站、失败和未知；超时先查原记录。
- 随包提供客户绑定模板与离线调用/回执检查。检查器不联网、不授权、不替代浏览器操作或平台回读。

技能安装不会自动获得浏览器控制权或登录 SCRM。聚合聊天即时回复、其他媒体类型、持续自动化和真实 API 适配按[支持范围](docs/scrm-quickstart.md)分别验证。

## 技能树总览

[![私域 AI 技能树：客户居中，七类能力，Super Agent 直接连接五个专业角色](assets/skill-tree-overview.png)](docs/skill-tree-overview.md)

这张图展示完整产品方向；下表及能力状态说明当前能做到哪一步。

| 七类能力 | 入口与当前范围 |
| --- | --- |
| [上岗与编排](docs/domains/01-onboarding.md) | 环境检查、任务路由、职责与交接 |
| [客户意图判断](docs/domains/02-intent.md) | 复用接待和档案中的判断，独立判断产物待扩展 |
| [发朋友圈](docs/domains/03-moments.md) | 截图试写、多日草案、提交与回读规范；现场执行需适配 |
| [一对一聊天](docs/domains/04-chat.md) | 接待、档案、跟进与答复；按真实商品和服务规则执行 |
| [拉群](docs/domains/05-groups.md) | 现有群邀请、名单和成员核对；群内执行待扩展 |
| [上架](docs/domains/06-listing.md) | 当前为规划节点；商品角色可整理提供的资料与缺口，真实上架未交付 |
| [复盘](docs/domains/07-review.md) | 任务回执核对、反馈分析与规则候选 |

## Super Agent 怎样使用这些技能

Super Agent 负责目标、选择路径、必要分工和总结果。运营、内容、客户、商品、复盘五个专业角色直接向它返回结果。简单任务可直接调用技能；复杂任务使用相关角色，无需每次全部参与。

默认可在一个会话中按职责执行。只有宿主实际支持且任务允许时才委派子 Agent；角色文件不会自动启动五个进程。参见[角色与系统架构](docs/architecture.md)。

## 上岗原则

所有技能入口与六份角色职责接入同一份[A卷](.agents/skills/private-domain-ops/references/a-volume-onboarding.md)。轻任务用简短判断，高风险动作保留独立审查与人工签核证据；有效授权继续复用。新任务/结果卡 1.2 保留风险、三关依据和未核实项，并在需要时关联审查、恢复与签核记录；继续读取 1.0/1.1 卡片。检查器验证结构与记录关联，当前就绪检查另核有效期；它不会认证审查人身份、启动执行或替代真实授权。参见[恢复与审查约定](.agents/skills/private-domain-ops/references/recovery-and-review.md)和[10 个失败案例](.agents/skills/private-domain-ops/references/failure-cases.md)。

## 16 项可安装技能

| 主要用途 | 技能 |
| --- | --- |
| 上岗与总控 | [private-domain-ops](.agents/skills/private-domain-ops/SKILL.md)、[wechat-scrm-onboarding](.agents/skills/wechat-scrm-onboarding/SKILL.md) |
| SCRM 工具操作 | [wechat-scrm-operator](.agents/skills/wechat-scrm-operator/SKILL.md)：连接检查、页面操作、原任务回读与关联核验 |
| 客户接待与档案 | [customer-intake](.agents/skills/customer-intake/SKILL.md)、[customer-profile](.agents/skills/customer-profile/SKILL.md) |
| 跟进与消息 | [followup-plan](.agents/skills/followup-plan/SKILL.md)、[wechat-scrm-friend-message](.agents/skills/wechat-scrm-friend-message/SKILL.md) |
| 朋友圈 | [moments-calendar](.agents/skills/moments-calendar/SKILL.md)、[wechat-scrm-moments](.agents/skills/wechat-scrm-moments/SKILL.md) |
| 活动与群邀请 | [campaign-invite](.agents/skills/campaign-invite/SKILL.md)、[wechat-scrm-group-invite](.agents/skills/wechat-scrm-group-invite/SKILL.md)、[wechat-activity-customer-handoff](.agents/skills/wechat-activity-customer-handoff/SKILL.md)、[audit-youzan-cart-nonbuyers](.agents/skills/audit-youzan-cart-nonbuyers/SKILL.md) |
| 结果与复盘 | [task-reconcile](.agents/skills/task-reconcile/SKILL.md)、[sales-review](.agents/skills/sales-review/SKILL.md) |
| 扩展维护 | [wechat-scrm-friend-cleanup](.agents/skills/wechat-scrm-friend-cleanup/SKILL.md)，仅按具体授权使用 |

## 使用与持续迭代

可先完成[合成演练](.agents/skills/private-domain-ops/references/examples/first-task.md)，再按 [SCRM 首次使用](docs/scrm-quickstart.md)与[客户环境卡](.agents/skills/wechat-scrm-onboarding/references/customer-setup.md)只读上岗。实际任务在客户环境核对工具、账号、对象和有效授权；已有有效授权继续复用。草稿、排期、实际发布和客户结果分别报告。长时排期由 SCRM 执行，Codex 到期核对需要会话持续运行或客户已有的获授权调度能力。

本仓库是唯一正式发布入口，由 Codex 统一维护。客户资料、凭据、原始对话和运行回执保存在客户工作区。反馈提供版本、场景、预期、实际结果和脱敏复现步骤；升级保留客户修改。

[版本变化](CHANGELOG.md) · [能力状态](docs/capability-status.md) · [迭代路线](docs/iteration-roadmap.md) · [安装清单](manifest.json) · [许可与素材范围](NOTICE.md)

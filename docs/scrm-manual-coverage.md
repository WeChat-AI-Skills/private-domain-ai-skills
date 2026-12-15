# SCRM 上岗说明书 V2.1 与 16 项技能对照

本表对照 [并入前的仓库 53d4726](https://github.com/WeChat-AI-Skills/private-domain-ai-skills/tree/53d4726f34da1ffc4635fa1f769b4989fe5a4703) 中的说明书、16 个技能入口和相关规则。行号按[说明书正文](../.agents/skills/wechat-scrm-onboarding/references/scrm-onboarding-manual.md)计算。表中链接指向当前文件，便于从本页继续查阅。

**“已有对应”只说明原技能写明了做法。** v1.4.0 把说明书随 [SCRM 上岗技能](../.agents/skills/wechat-scrm-onboarding/SKILL.md)安装，补充对话和操作指引。客户现场仍为 `not_verified`，实际入口、权限和执行结果见[能力状态](capability-status.md)与[操作范围](scrm-quickstart.md)。

## 逐节对照

| 节与行号 | 要做的事 | 并入前 | 原有依据与差异 |
| --- | --- | --- | --- |
| 00 · 3–48 | 第一次对话 | 没有对应 | [总控](../.agents/skills/private-domain-ops/SKILL.md)支持明确任务直达，未规定无任务时的开场白、五项菜单和每轮只问一件事。已附任务或素材时跳过菜单。 |
| 09 · 52–97 | 看截图、试写、保存偏好 | 没有对应 | [朋友圈方案](../.agents/skills/moments-calendar/SKILL.md)接收店铺语气，未规定截图去重、先试写一条或经同意保存偏好小卡。小卡仅存于企业授权目录。 |
| 09 · 99–116 | 按天交稿 | 部分对应 | [朋友圈方案第 1–5 步](../.agents/skills/moments-calendar/SKILL.md)已有素材、图序、时间和整批确认。说明书补充缺日期也写足天数、没有可读记录时不声称记得。“像我”只确认内容方向。 |
| 01 · 120–143 | 查后台前做只读检查 | 已有对应 | [上岗第 1–4 步](../.agents/skills/wechat-scrm-onboarding/SKILL.md)和[工具与会话检查](../.agents/skills/wechat-scrm-operator/references/tool-and-session-check.md)核对企业、会话、账号、权限和入口。只写稿可直接开始。表内不同业务的支持范围见下方各行。 |
| 01 · 139–143 | 给新手的检查回执 | 互相矛盾 | 未索要详情时，是否主动列出四项入口，见下方原文对照。 |
| 02 · 147–172 | 授权、收件人、时间与冲突 | 部分对应 | [授权规则](../.agents/skills/private-domain-ops/references/authorization.md)、[提交与回执第 1–4 条](../.agents/skills/wechat-scrm-onboarding/references/operation-receipts.md)和[跟进计划](../.agents/skills/followup-plan/SKILL.md)已有分动作授权、稳定身份、拒联、时区和停发。说明书细化跨号永久排除及无法排除受限群成员时暂缓。仅拒绝某次活动仍须区分拒绝范围。 |
| 03 · 176–187 | 排期图文朋友圈 | 已有对应 | [朋友圈图文排期](../.agents/skills/wechat-scrm-moments/SKILL.md)和[填表与回读](../.agents/skills/wechat-scrm-operator/references/moments-operation.md)覆盖查重、图序、时间、可见范围和按账号核对。防折叠、提醒、到期删除等开关仍须单独核实。 |
| 03 · 189–199 | 给指定好友定时发送 | 已有对应 | [好友消息](../.agents/skills/wechat-scrm-friend-message/SKILL.md)和[任务式消息第 2–4 节](../.agents/skills/wechat-scrm-operator/references/message-operation.md)区分人数、任务数与消息块，固定顺序用独立消息块。只在确认无副作用时用“使用任务配置”查看，不提交副本。 |
| 04 · 203–216 | 给多个已有群定时发消息 | 部分对应 | [群邀请末段](../.agents/skills/wechat-scrm-group-invite/SKILL.md)有历史入口与检查要点，[迭代路线](iteration-roadmap.md)将执行和回读列为另行适配。说明书补充逐时点分任务、群间隔与逐群查询。 |
| 04 · 218–224 | 邀请好友进入已有群 | 部分对应 | [活动邀约](../.agents/skills/campaign-invite/SKILL.md)和[现有群邀请](../.agents/skills/wechat-scrm-group-invite/SKILL.md)覆盖资格、成员排除、原生群卡出站和入群核验。[操作包末段](../.agents/skills/wechat-scrm-operator/SKILL.md)仍要求现场确认。不能据此直接拉人或新建群。 |
| 05 · 228–240 | 标签差异与后台写入 | 部分对应 | [客户档案第 3–6 步](../.agents/skills/customer-profile/SKILL.md)已有变更草稿、授权和回读要求。说明书补充账号与公司标签、首条试验、保留无关项和自动触发检查。须先核实写入入口及影响范围。 |
| 05 · 242–257 | 复核关系、删除获批好友 | 部分对应 | [好友清理](../.agents/skills/wechat-scrm-friend-cleanup/SKILL.md)已有拒收与删除线索、原号复核、额度、排期和逐人结果。[操作包](../.agents/skills/wechat-scrm-operator/SKILL.md)仍需核实主动删除能力。删除需满足 L3 要求。 |
| 06 · 261–270 | 查工作会话、拟回复 | 部分对应 | [接待](../.agents/skills/customer-intake/SKILL.md)可依据获授权资料拟稿，[活动答疑交接](../.agents/skills/wechat-activity-customer-handoff/SKILL.md)交员工审核。说明书补充可见时段、分页缺口与系统提示。聚合聊天即时回复另需适配与授权。 |
| 06 · 272–276 | 调用收藏卡片 | 部分对应 | [好友消息第 3 步](../.agents/skills/wechat-scrm-friend-message/SKILL.md)已核对收藏小程序的标题和缩略图。个人、部门、公司收藏的搜索权限、版本和有效期需现场核对。 |
| 06 · 278–287 | 自动化、其他媒体与交易分析 | 部分对应 | [操作范围](scrm-quickstart.md)列出单独验证项。[运营复盘](../.agents/skills/sales-review/SKILL.md)要求交易证据，[有赞核验](../.agents/skills/audit-youzan-cart-nonbuyers/SKILL.md)仅核对特定窗口的名单，不能从聊天推断成交或据此开启自动化。 |
| 07 · 291–319 | 修改原任务、核对结果 | 已有对应 | [提交与回执第 5 条](../.agents/skills/wechat-scrm-onboarding/references/operation-receipts.md#scheduled-task-changes)、[原任务与恢复](../.agents/skills/wechat-scrm-operator/references/readback-and-recovery.md)和[结果核对](../.agents/skills/task-reconcile/SKILL.md)要求保留原任务，修改异常时停止，超时先查，逐对象报告。 |
| 07 · 293–299 | 无任务编号时修改 | 互相矛盾 | 仅在能找到唯一记录却拿不到原 ID 的情况下，修改所需证据的表述不同，见下方原文。 |
| 08 · 323–353 | 可直接使用的指令 | 部分对应 | [快速上手](scrm-quickstart.md)有只读核对与排期示例。说明书扩展到筛选、回复、群消息、标签、删除和查结果等。方括号须按任务替换，示例本身不授予执行权限。 |

## 两处需确认的条件

下表并列原文，链接固定到并入前的提交。两处差异均未用改写说明书的方式消除。

| 触发条件 | 说明书 V2.1 原文 | 原技能文字 | 待确认的问题 |
| --- | --- | --- | --- |
| 新手完成首次只读检查，未要求明细 | [第 01 节](https://github.com/WeChat-AI-Skills/private-domain-ai-skills/blob/53d4726f34da1ffc4635fa1f769b4989fe5a4703/docs/scrm-onboarding-manual.md#L143)“只给新手一句能懂的结论和最小下一步。”“只有用户想看详细检查结果时才展开。” | [上岗检查](https://github.com/WeChat-AI-Skills/private-domain-ai-skills/blob/53d4726f34da1ffc4635fa1f769b4989fe5a4703/.agents/skills/wechat-scrm-onboarding/SKILL.md#L28)“汇报企业、角色、授权账号和四项入口的「可见」「无权限」或「未定位」，同时列出缺失配置。” | 四项明细能否只放环境卡，用户提出需要时再展开？ |
| 待执行任务可唯一定位，但后台不显示原 ID | [第 07 节](https://github.com/WeChat-AI-Skills/private-domain-ai-skills/blob/53d4726f34da1ffc4635fa1f769b4989fe5a4703/docs/scrm-onboarding-manual.md#L293-L299)“没有编号时，用账号、对象、创建时间、计划时间及内容组合确认唯一记录。”“保存一次，再按同一编号或唯一记录重开，逐项核对修改内容、排版和所有未改字段。” | [操作包](https://github.com/WeChat-AI-Skills/private-domain-ai-skills/blob/53d4726f34da1ffc4635fa1f769b4989fe5a4703/.agents/skills/wechat-scrm-operator/SKILL.md#L28)“原 ID 定位、原地保存、同 ID 重开核对” | 双方均允许用组合条件查找。缺少原 ID 时，唯一记录能否作为修改依据？ |

以上差异不增加写入权限。群发、批量邀请、删除等高风险动作仍需按 [A 卷](../.agents/skills/private-domain-ops/references/a-volume-onboarding.md)和[恢复与审查记录](../.agents/skills/private-domain-ops/references/recovery-and-review.md)核对独立审查、有效人工签核及恢复或补救方案。证据不足时只做获准的准备和查询。

### v1.4.2 执行口径

上表保留历史原文。首次只读核对仍查四项入口，明细记入获准的环境卡，默认说明结论、阻断和下一步，按需展开。无编号可以组合查找和预览，不保存、不新建。只有找回稳定编号、确认待执行及当前授权，才原地修改一次并重开核对。说明书 V2.1 正文未改。

---
name: wechat-scrm-moments
description: 在微信私域 SCRM 中准备、排期、原地修改或核验朋友圈图文，回读正文、图序、可见范围和逐账号发布结果。
---

# SCRM 朋友圈图文排期

接令时按[A卷上岗原则](../private-domain-ops/references/a-volume-onboarding.md)核对事实、真实问题与失败路径；按风险调整留证，同一任务复用已完成判断与有效授权。

本场景停止条件：无据数字、承诺、过期价格或未知库存不得作为对外发布内容；提交前先核对事实与最终版本授权。提交后回读原配置，到期再核对实际发布；缺回执不重建任务，不把排期当发布。参照[无据比例](../private-domain-ops/references/failure-cases.md#case-01)、[过期信息](../private-domain-ops/references/failure-cases.md#case-04)、[排期与发布](../private-domain-ops/references/failure-cases.md#case-06)。

执行前阅读[提交与回执](../wechat-scrm-onboarding/references/operation-receipts.md)。**已排期任务的修改统一遵循[第 5 条](../wechat-scrm-onboarding/references/operation-receipts.md#scheduled-task-changes)**：只改内容时留在原任务，保存后重开同一 ID，确认账号、可见范围和时间不变；无修改入口、修改失败或读回不一致时停在原任务并报告，不取消重建或重发。

本套 SCRM 的当前字段定位、上传和恢复步骤见 [SCRM 操作包](../wechat-scrm-operator/SKILL.md)。下列菜单是定位线索；先按客户当前页面核对，不依赖旧坐标或仅凭历史菜单提交。

以下步骤用于新排期及回读；修改已有排期先按第 5 条处理，不重新走新建提交。

1. 核对最终正文、配图原件和顺序、授权工作号、绝对发布时间、业务时区及可见范围。附评论时核对评论正文和延迟。其他开关按本条要求或企业已批准的默认值。
2. 从「朋友圈管理 → 发圈管理 → 发表朋友圈」选择工作号，录入图文。逐张检查上传后的缩略图及顺序，逐行核对正文。在日期控件失焦后回读实际日期及时间。
3. 查同账号同时间附近的已有任务。获准新建后提交一次，从「任务列表」重开原任务核对账号、时间、正文换行、图序、可见范围、评论及适用开关。发现同一任务时不重复新建；内容修改转到第 5 条。
4. 原任务显示待执行时报告排期已保存。确认发布时查逐账号结果及上报时间。确认客户侧可见时用授权观察账号查具体内容及可见范围。

本技能描述图文排期、原地修改和逐账号结果核对。使用视频或分享链接前先查当前企业的字段和素材支持。

### 老板摘要与顾客正文

正文另列，老板摘要、内部评分、诊断和任务号不能随正文发给顾客。生成可发送的文字与附件载荷时，按[正文核对](../wechat-scrm-onboarding/references/handoff.md)对照独立的审批快照。缺字段、内容或顺序不同、混入内部信息时退回草稿。原生群卡片、链接、小程序等仍按对应类型单独核对，不能靠文字校验代替。要改已排期内容，先按[原单规则](../private-domain-ops/references/campaign-handoff.md)核对。

# 从会员活动到售后交接

以下为合成案例。脚本均在已授权的本机项目使用，既不会联系顾客，也不会为执行提供许可。资料只放在客户受控工作区。单纯写稿不进后台。执行、真实导出或高风险读取时遵循[授权规则](authorization.md)。

## 一次只判断一件事

1. 昨天加购去重 9 人。按[加购未购核验](../../audit-youzan-cart-nonbuyers/SKILL.md)核对两份完整导出，扣掉重叠的 1 人，历史未购 8 人。未通过就停止下发名单。缺身份依据不做跨号合并。
2. 到今天，8 人中 1 人拒联、1 人已在群、5 人身份未核，剩下的 1 人又付款。保留昨日的 8，当前可邀 0。不要补位。若仍有候选，按本场同意、已有邀请、入群状态、最近频次和售后情况逐人确认。未回复不是同意。需要征询先拟一对一草稿，不因此自动发消息。
3. 检查交接单中的原文及素材。“服务通知”内容实为活动推广就按营销处理，暂停补发，复核已发对象的授权和联系资格。另行处理顾客主动提出的破损换货，拟回复不附带推广，无接手确认就标待接手。
4. 受理后断线，使用原企业、原账号、原命令和原任务编号回查。按[任务对账](../../task-reconcile/SKILL.md)向核验器提供独立原单，逐人对比。4 人的单只看到 1 人也保留原来的 4 人。查询成功、已排期、已发送、同意、入群、到场和成交逐层给证据，不能互推，缺数据记未知。
5. 给老板一段结论和下一步，另列[顾客纯正文](../../wechat-scrm-onboarding/references/handoff.md)，内部记录保留任务卡、素材引用、审批版本和原单。无调度能力时写明负责人和下次检查时间，不承诺自动唤醒。沉睡唤醒先核准本店时间窗口，再按[跟进规则](../../followup-plan/SKILL.md)排除不适合营销的对象。

## 本地复核临发资格

运行 `python3 scripts/campaign.py 快照.json`，将脚本路径指向本技能内[筛选工具](../scripts/campaign.py)。由可信来源准备历史核准名单与最新观察，脚本只判断所给字段。时间上限由业务规则决定，提交前再查有无变化。只拿到历史数据时不把未购人数当成可邀人数。

```json
{
  "tenant_id": "T1", "account_id": "W1", "campaign_id": "A1",
  "source_ref": "verified-history-1", "verified_history": true,
  "as_of": "2026-12-15T15:00:00+08:00", "targets": ["C03"],
  "current": [{
    "id": "C03", "evidence_ref": "state-03", "identity_verified": true,
    "checked_at": "2026-12-15T14:58:00+08:00", "recheck_at": "2026-12-15T15:05:00+08:00",
    "consented": true, "consent_ref": "invite-consent-03", "paid": false,
    "do_not_contact": false, "in_service": false, "member": false,
    "already_invited": false, "frequency_limit": false
  }]
}
```

`service_request` 是可选的主动售后标记。候选、待征询、排除、待核四类互斥。售后可以与上述类别并存。候选还要单独核实时效、人员权限、群容量、独立审查、签核、恢复安排和素材。不将本地字段视为已证实的身份、审批或平台状态。

## 修改已排期内容

先核[原任务规则](../../wechat-scrm-onboarding/references/operation-receipts.md)。无稳定编号时，用企业、号、对象、创建时间、排期和内容只读查找。零条或多条不动，唯一命中仅预览。不能新建、自动重发或挪用其他任务编号。

可运行 `python3 scripts/check_edit.py 修改记录.json` 辅助对照。记录含 original（含 platform_ref、tenant_id、account_id、targets、created_at、scheduled_at、content_version、status、content 的原始快照）、matches（当前匹配快照数组）、observed_at、patch（待改内容字段）、new_version、reviewed、approved_target（独立获批的完整目标快照）。同一编号、状态为 scheduled、内容未漂移且授权仍有效时，才在真实工具原地保存一次。重开后附上 saves 和 readback，再运行[比对工具](../scripts/check_edit.py)检查全部字段。工具只比对显式提供的同格式业务字段，不读取平台、不核实审批人的真实身份。任何不一致暂停并交负责人，不自动重试。

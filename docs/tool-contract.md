# 接入说明与适配记录

v1.3.0 新增 [SCRM 操作包](../.agents/skills/wechat-scrm-operator/SKILL.md)，通过客户宿主已有工具进行页面操作。包内绑定、调用/结果校验是离线工具，不是本页候选 API 的生产实现。首次配置见 [SCRM 使用说明](scrm-quickstart.md)；现有任务卡、A卷与逐对象回执规则保持不变。

v1.5.0 新增 [SCRM 只读接口](../.agents/skills/wechat-scrm-api/SKILL.md)。`supplied-scrm-api` 的传输方式为 `api`，复用网页适配的三份记录契约，独立维护[能力表](../.agents/skills/wechat-scrm-api/references/capabilities.json)。7 个操作覆盖 18 项只读接口。安装后须在客户环境核实绑定、权限和实际返回。当前现场状态为 `not_verified`。仓库不分发 SCRM 服务端实现或完整接口文档。

## 首次适配记录

每项动作记录：系统及版本、租户与账号、实际工具或页面、读写权限、必要字段、稳定对象标识、提交结果、任务查询入口、重试去重方式、验证时间及证据。

只有网页时按当前页面操作；不能把网页路径描述成官方 API。菜单可见、能填写、能提交、实际执行分别验证。连接失败时交付草稿或待接入清单。

## 将来工具接口的设计参考

下列名称用于映射业务需求。仅上方能力表中登记的只读操作可通过本版客户端调用。其他能力须逐项核实。

| 候选能力 | 需核对的内容 |
| --- | --- |
| customers.search / customers.get | 客户稳定身份、数据范围、来源时间 |
| catalog.search | 商品、规格、价格、库存及更新时间 |
| customers.upsert_profile / tags.apply | 原版本、变更 diff、写权限与回读 |
| messages.draft / messages.send | 草稿版本、授权引用、对象、幂等标识与出站查询 |
| moments.schedule | 账号、时间及时区、内容版本、任务 ID 与执行查询 |
| campaigns.invite | 资格、同意规则、群标识、出站与成员结果 |
| metrics.query | 口径、时间窗口、去重、缺失与归因范围 |

具体字段和响应以实际接口文档为准。服务端负责真实权限校验；技能文本不替代系统控制。对未知结果先查原任务，不按固定重试次数重复提交。

## v1.1.0 可运行的模拟契约

[结果契约 1.0](../.agents/skills/task-reconcile/references/receipt-contract.md)和本地 SQLite 模拟器覆盖明确单次/批次命令绑定、必需授权/证据字段、持久幂等键、超时查询、逐对象结果及阶段校验。运行 `python3 .agents/skills/task-reconcile/scripts/mock_scrm.py --demo` 可复现。

模拟器不联网，不能发送消息；它不是上述候选 API 的生产实现，也未验证持续授权、真实用户鉴权或客户联系意愿。真实平台适配仍需核实接口能力和客户环境授权。

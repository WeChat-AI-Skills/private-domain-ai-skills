# 连接与只读上岗检查

客户只提供入口时，先记录入口来源，核对是否已有同一企业、同一工作号的有效绑定和读取授权。缺条件时可先做离线文档检查，交付环境卡中能确认的部分。请管理员通过客户的受控配置补足必要资料，无需在对话中发送凭据。

## 准备一份工作号绑定

复用[绑定契约](../../wechat-scrm-operator/references/contracts/customer-binding.schema.json)。将[新客户模板](examples/binding.example.json)复制到客户私有工作区，保留 `scrm-binding/1.0`。用下面的项目逐项检查。

| 项目 | 在客户副本中填写或核实 |
| --- | --- |
| 绑定与工作号 | `binding_id` 为本地绑定标识，`binding_revision` 从正整数起。用管理员确认的企业标识填 `tenant_id`，用平台工作号主键填 `account_id`。每个工作号单独绑定。 |
| 入口与时区 | `entry_url` 填正式接口入口，去掉凭据、查询串和片段。优先 HTTPS，`allow_http` 默认 `false`，仅在客户明确允许的部署才开启。填写实际业务时区 `time_zone`。 |
| 环境与适配 | `environment` 为 `customer`。保留模板中的 `customer-scrm`、`supplied-scrm-api`、版本 `1.0` 和传输方式 `api`。示例域名不能用于现场查询。[合成绑定](examples/synthetic-binding.json)仅用于本机回环测试。 |
| 宿主与凭据 | 如实记录宿主名称与版本，`host.tool_ref` 指向随包客户端。保留 `host.session_ref` 为 `env:WECHAT_SCRM_API_TOKEN`。只在受控运行环境中配置凭据。 |
| 操作可用性 | 模板中七项均为 `unknown`，可在授权内只读探测。`unsupported` 时停止该操作。同一操作下未检查的接口仍须注明缺口。 |

请接口方确认只读凭据、请求头名称、加密入口与测试工作号。默认请求头名为 `token`，约定不同才由宿主设置 `WECHAT_SCRM_API_TOKEN_HEADER`。凭据只从 `WECHAT_SCRM_API_TOKEN` 取得。不要把值写进命令参数、绑定、输入、日志、截图或会话。

## 离线检查与联网探测

在客户项目根目录运行。使用 Python 3.10 或更高版本，随包脚本只需标准库。下面假定 `BINDING` 已指向客户私有工作区的绑定文件。

```sh
CLIENT=".agents/skills/wechat-scrm-api/scripts/scrm_api.py"
python3 -B "$CLIENT" doctor --binding "$BINDING"
```

`doctor` 离线核对绑定、入口、凭据环境变量是否存在和随包规格。它无法判断凭据值是否有效或平台允许读哪些数据。若检查未通过，先解决对应缺口。

**下一条命令会联网。** 仅当本次授权覆盖该入口、企业与测试工作号，且本地检查通过后执行。

```sh
python3 -B "$CLIENT" probe --binding "$BINDING"
```

`probe` 通过 `getAccounts` 核对目标工作号，并在客户工作区保留后续查询所需的账号映射。检查命中是否唯一、分页是否完整、工作号是否启用及是否在线。账号不符、状态异常或标识不足时，先报告具体缺口，不尝试其他工作号。只有这次探测成功，才继续[按任务读取](read-operations.md)。

`probe` 输出的 `data_path` 指向账号与绑定快照。用 `read` 或 `readback` 时，可传 `--probe-file "$PROBE_FILE"` 指向该文件。省略时使用同一输出目录中最近的匹配快照。工作号、绑定修订或探测条件发生变化后重新运行 `doctor` 和 `probe`，不手改快照。

默认工作区为项目下的 `runtime/scrm-api/`。若客户项目在会同步或提交的目录，使用 `--output-dir` 指向客户另行授权的私有位置。探测、查询和回读使用同一输出目录。不要把结果放进技能安装目录。

## 将观察填入环境卡

| [环境卡](../../wechat-scrm-onboarding/references/customer-setup.md)项目 | 依据 |
| --- | --- |
| 企业、角色、业务时区 | 客户提供的企业资料、绑定与权限记录。账号列表不能单独证明企业归属、角色权限或平台时区。 |
| 工作号及归属 | `getAccounts` 中的 `account_id` 对照绑定，分别保留 `wx_id` 和可能为空的 `wx_account`。用 `nickname` 辅助辨认，`staff_username` 记录归属客服。 |
| 启用与在线 | `getAccounts.status` 中 0 表示启用、1 表示停用。`online` 中 1 表示在线、0 表示离线。两项分开记录。 |
| 设备与规模 | 如任务需要，在 `getAccounts` 查 `device_id`、`device_name`、`friend_num`、`group_num`。另用 `getDevices.id` 核对该设备的型号与状态。设备状态不能代替工作号状态。 |
| 宿主、读取范围与首个任务 | 宿主实际可用工具、管理员授权记录、请求对象及观察时间。数据来源、排除条件、负责人和页面权限另行核实。未检查项明确记作未检查。 |

将具体操作、时间、证据引用和未覆盖项留在客户工作区。确认某一操作可用时另存绑定新修订，只更新该项的 `availability`、`checked_at` 和 `evidence_ref`，保存原快照。修订后重新检查并探测，避免复用旧账号映射。不得据一次探测把其他操作一并填成 `supported`，也不更改包内 `not_verified` 状态。

客户简报先说本次能查什么、最关键的阻断及下一步。完整环境卡留在私有工作区，不展开其他工作号的信息。

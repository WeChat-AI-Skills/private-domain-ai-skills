# 连接与只读上岗检查

客户只提供入口时，先记录入口来源，核对是否已有同一企业、同一工作号的有效绑定和读取授权。缺条件时可先做离线文档检查，交付环境卡中能确认的部分。请管理员通过客户的受控配置补足必要资料，无需在对话中发送凭据。

## Codex 客户侧准备

在首次运行前，先确认下面六项。需要授权的步骤由客户管理员在受控环境完成。

1. **联网许可**　`doctor` 全程离线。`probe`、`read` 和 `readback` 可能联网。默认的 `workspace-write` 沙箱限制出站连接，实际以当前会话策略为准。先核对业务读取授权。若命令需要额外联网许可，仅为这次具体命令申请，核对入口、工作号、查询范围和输出目录。策略不允许申请或审批被拒时停止并说明原因。不要关闭沙箱、修改全局配置或换工具绕过。遇到 `local_blocked` 同时核对本机防火墙。禁网时域名入口也可能表现为解析失败或连接超时。遇到 `dns_failed` 先查当前命令的联网许可，再核对入口拼写和 DNS。
2. **凭据**　由管理员在启动 Codex CLI 前通过受控凭据管理器将 `WECHAT_SCRM_API_TOKEN` 注入本次进程环境，按需限制到该任务，结束后撤销注入。不要在聊天中索取值，勿将值写入命令行、shell 历史、绑定、文件或日志。使用下方 `doctor` 检查，禁止打印环境。子命令能否获得变量取决于宿主的 `shell_environment_policy`。默认 `ignore_default_excludes=true`，变量名含 `TOKEN` 本身不会触发默认剔除。若提示缺少变量，请管理员核查继承和过滤规则。桌面端如何继承凭据仍待核实。
3. **工作目录**　绑定与查询结果均放在技能目录之外的私有工作区。默认结果目录为项目下的 `runtime/scrm-api/`。首次存盘前仅在该目录创建内容为 `*` 的 `.gitignore`，不改项目根目录。已有规则不兼容时停止写入。该规则无法防止强制添加、已跟踪文件更新或云盘同步。客户绑定、原单及自选目录要单独排除。优先用 `--output-dir` 选用不提交、不同步的私有目录。探测和后续读取使用同一目录。
4. **网络条件**　客户端只做直连，不读取代理设置，不支持配置代理、自定义证书或客户端证书。若网络强制使用代理，请停下并告知管理员。服务端限制出口 IP 时，只在获准且出口固定的机器上运行。
5. **Python 与时区数据**　用 `python3 --version` 确认实际解释器为 Python 3.10 或以上。若默认解释器较旧，在以下所有命令中改用已安装的兼容版本。用同一解释器执行 `python3 -B -c 'from zoneinfo import ZoneInfo; ZoneInfo("Asia/Taipei")'`，按业务时区替换名称。遇到 `ZoneInfoNotFoundError` 先核对名称。系统缺 IANA 时区库时请管理员为该环境提供 `tzdata`。Windows 实机情况待核实。
6. **业务时区**　模板使用 `Asia/Taipei`。请改成企业实际业务时区，并请接口方核实日期边界。所有带时间的查询先选一条可核对的记录验证时间转换。

## 准备一份工作号绑定

复用[绑定契约](../../wechat-scrm-operator/references/contracts/customer-binding.schema.json)。将[新客户模板](examples/binding.example.json)复制到客户私有工作区，保留 `scrm-binding/1.0`。用下面的项目逐项检查。

| 项目 | 在客户副本中填写或核实 |
| --- | --- |
| 绑定与工作号 | `binding_id` 为本地绑定标识，`binding_revision` 从正整数起。用管理员确认的企业标识填 `tenant_id`，用平台工作号主键填 `account_id`。每个工作号单独绑定。 |
| 入口与时区 | `entry_url` 填正式接口入口，去掉凭据、查询串和片段。优先 HTTPS，`allow_http` 默认 `false`，仅在客户明确允许的部署才开启。非本机 HTTP 会明文传输凭据和数据，`doctor` 和每次联网命令都会提醒。警告不会把连接升级为 HTTPS。填写实际业务时区 `time_zone`。 |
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

`doctor` 离线核对绑定、入口、凭据格式和随包规格。客户模板中的示例域名、企业、工作号、宿主名称与版本都需要替换。凭据缺失、空白或格式有误时也会停止。看到 `status=incomplete` 时按 `unfilled` 中的字段名补齐再检查。若提示 `entry_url`，移除查询串和片段。若提示 `allow_http`，先核实 HTTPS 入口。若提示 `time_zone`，检查时区库和名称，例如中国内地使用 `Asia/Shanghai`。`valid` 只说明本地检查通过，凭据有效性及后台权限还需另行核实。

**下一条命令会联网。** 仅当本次授权覆盖该入口、企业与测试工作号，且本地检查通过后执行。

```sh
python3 -B "$CLIENT" probe --binding "$BINDING"
```

`probe` 通过 `getAccounts` 核对目标工作号，并在客户工作区保留后续查询所需的账号映射。检查命中是否唯一、分页是否完整、工作号是否启用及是否在线。账号不符、状态异常或标识不足时，先报告具体缺口，不尝试其他工作号。只有这次探测成功，才继续[按任务读取](read-operations.md)。

`probe` 输出的 `data_path` 指向账号与绑定快照。用 `read` 或 `readback` 时，可传 `--probe-file "$PROBE_FILE"` 指向该文件。省略时使用同一输出目录中最近的匹配快照。工作号、绑定修订或探测条件发生变化后重新运行 `doctor` 和 `probe`，不手改快照。升级后也请重新探测，旧快照中已遮盖的标识无法还原。终端保留可直接使用的文件路径，输出目录请避免包含电话、身份或凭据。

凭据可以看到多个工作号时，客户端只保留授权绑定匹配的结果，其余正常过滤项计入 `scope_filtered`。请管理员核对是否可以进一步缩小凭据权限。好友不匹配、归属缺失或跨企业冲突仍需查看 `warnings` 和 `truncated`。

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

# v1.5.2 验证范围

本次维护保留 17 项技能、7 个 SCRM 查询操作和 18 项只读接口。使用合成数据与本机回环，未连接客户系统。客户端接口规格和共用的操作契约保持原样。部署状态仍为 `not_verified`。

## 如何复核

在完整包根目录使用 Python 3.10 或更高版本运行 `python3 -B scripts/check_all.py`。本机须允许进程在回环地址监听及连接。运行时无需提供业务凭据。出现被拦截的测试请保留失败记录，在获准使用回环的环境重新核对。

| 检查项 | 自动化测试 | 通过条件 |
| --- | --- | --- |
| 1. 请求诊断 | [客户端](../scripts/test_scrm_api_client.py)中的 `test_diagnostic_http_and_transport`、`test_diagnostic_permission_and_tls`、`test_diagnostic_response_shape_and_size` | 区分七类连接与响应故障，区分尝试连接、收到响应和完成读取。本机拒绝连接只尝试一次。307 不跟随，503 最多尝试三次。 |
| 2. 多工作号 | `test_scope_filters_expected_accounts_only`、`test_scope_filter_requires_explicit_other_owner` | 正常筛除其他工作号时仅计数。好友不匹配、跨企业和不明确的群归属仍保留警告。 |
| 3. 离线预检 | `test_doctor_rejects_unfilled_template_and_bad_credential`、`test_blank_binding_fields_are_named_before_contract_check`、`test_t01_doctor_is_offline_and_requires_credential_reference` | 列出未填字段，拒绝模板、空凭据和格式错误。完整绑定仅通过本地检查。 |
| 4. 客户端准备 | [安装后文档](../scripts/test_scrm_api_guide.py)中的 `test_installed_connection_checklist_and_diagnostics` | 覆盖联网许可、凭据、私有目录、直连条件、解释器和时区，提供诊断字段说明。 |
| 5. 名单回读 | [中断与间隔](../scripts/test_scrm_api_interrupt.py)中的 `test_fourth_target_business_error_preserves_first_three_and_reconciles`、`test_default_and_configured_request_spacing_at_server` | 六人名单第 4 人出现业务错误，前 3 项保留，后 3 项未知，查询共 4 次。独立原单对账可读取。实测默认 200 毫秒和指定 300 毫秒的请求间隔。 |
| 6. 业务错误详情 | `test_private_business_error_redacts_before_truncation`、`test_error_note_storage_failure_keeps_private_business_status`、`test_t03_credential_echo_in_data_and_errors` | 终端不出现平台提示和凭据。私有文件先脱敏再限长，保存失败仍返回业务错误。 |
| 7. 安装冲突 | [安装预检](../scripts/test_start_143.py)中的 `test_conflicts_list_each_enabled_path_without_overwriting`、`test_conflicts_stay_blocked_when_host_path_is_missing_or_invalid` | 显示实际冲突路径或标明路径不可用，停止安装，保护原文件。 |
| 8. 网络限制 | `test_installed_network_limits` | 安装后的[限制说明](../.agents/skills/wechat-scrm-api/references/gaps-and-limits.md)明确直连要求和不支持的配置。 |

## 标识、连接与中断复核

| 场景 | 复核方式与判据 |
| --- | --- |
| 标识完整性 | [标识用例](../scripts/test_scrm_api_identifiers.py)用同一串合成数字分别作为工作号、好友和电话。核对标签请求的实际参数、群与动态编号、三人独立原单对账和探测文件回读。摘要使用固定格式的合成样本。正文、备注、昵称、电话与错误提示仍遮盖。 |
| 外部停止 | [信号测试](../scripts/test_scrm_api_interrupt.py)在第 4 个请求等待响应时分别发 SIGINT、SIGTERM。退出码分别为 130、143，保留前 3 人，后 3 人未知，无后续查询。 |
| 配置与 HTTP | [客户端测试](../scripts/test_scrm_api_client.py)检查未放行 HTTP、入口含查询参数、时区错误，诊断点名字段且不回显输入。模拟非本机 HTTP，四条命令均提示明文风险。 |
| 本地文件 | 临时 Git 项目的默认目录内生成快照、查询结果和错误详情，检查状态与批量添加后的索引。确认自选目录和已有规则未被改写。 |
| 连接分类 | 检查普通解析失败、明确禁网时的解析失败与连接超时。已连接后的超时不能断言请求尚未发出。 |

## 本机回环对照

在 macOS 的 Codex CLI 0.154.0 中，以随机合成凭据和临时绑定运行 `probe`，仅访问临时回环模拟服务。使用默认 `codex sandbox` 与当前已允许本机回环的会话分别验证。未修改全局网络设置，未测试交互审批流程。

| 条件 | v1.5.1 | v1.5.2 |
| --- | --- | --- |
| 默认沙箱 | 退出 4，提示连接、响应结构或工作号范围核对失败，服务收到 0 次请求 | 退出 4，`failure_kind=local_blocked`，`responses_received=0`，服务收到 0 次请求 |
| 已允许本机回环 | 退出 0，命中 1 个合成工作号 | 退出 0，命中 1 个合成工作号，`responses_received=1` |

另用合成客户绑定和保留域名 `scrm.customer.test` 在默认沙箱运行。修复前尝试解析 3 次，报告 `unreachable`。修复后在明确禁网时只尝试解析 1 次，报告 `local_blocked`。两次均未建立连接，未收到 HTTP 响应。该结果只描述本次测试环境。

旧版仅凭报错无法判断故障位置。对照服务端计数和同一模拟环境的成功结果，可定位为本机连接受限。其他操作系统的拒绝信号、桌面端凭据继承、Windows 时区数据和真实平台限频仍需按环境核实。客户端默认间隔不构成服务端配额承诺。

客户侧说明参考 [Codex 沙箱与审批](https://learn.chatgpt.com/docs/agent-approvals-security)、[子命令环境策略](https://learn.chatgpt.com/docs/config-file/config-advanced#shell-environment-policy)和 [Python 时区数据来源](https://docs.python.org/3/library/zoneinfo.html#data-sources)。

## 安装与升级

使用[独立项目安装](agent-start.md#已核验的本地包)并核对 17 个技能路径。在另一独立项目安装 v1.5.1，保存合成绑定，按[升级步骤](quickstart.md)预演、更新和核验。比对两个安装目录内所有文件和安装回执，确保外置绑定保持原样。安装结果和合成测试只覆盖本次验证环境。真实客户入口、权限与数据仍需单独核实。

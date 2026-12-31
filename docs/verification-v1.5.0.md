# v1.5.0 验证范围

[自助安装](agent-start.md) · [升级与回退](quickstart.md) · [SCRM 只读接口](../.agents/skills/wechat-scrm-api/SKILL.md) · [离线检索](verification-scrm-api-guide.md)

## 安装和兼容性

在隔离的本地项目中检查 v1.5.0 完整清单和安装回执，核对 Codex 逐项返回的 17 个启用路径。对 v1.4.3 的 16 项安装演练显式升级，保留原有技能目录。另测冲突、客户修改、重复安装和旧包拒绝覆盖。固定下载地址的响应使用本地归档模拟。发布后须独立验收公开标签、免登录下载、附件摘要和全新安装。

## 接口客户端

从完整仓库运行 `python3 -B scripts/check_all.py`。以下检查只用本地文件、合成数据和回环模拟服务。

| 覆盖 | 依据 |
| --- | --- |
| 入口、凭据、绑定工作号、不可任意选择路径、分页、时间格式、错误与重试、字段裁剪 | [客户端测试](../scripts/test_scrm_api_client.py) |
| 消息、本人动态、邀群与成员分别核对，保留撤回、缺失、重复和截断的证据缺口 | [回读测试](../scripts/test_scrm_api_readback.py) 与 [合成回执](../.agents/skills/wechat-scrm-api/references/examples/synthetic-readback-receipt.json) |
| 7 项只读操作、18 项接口、三份契约、示例绑定、敏感信息模式和接口清单 | [接口检查](../scripts/validate_scrm_api.py) |
| 只有地址、要求群发、聊天夹带指令、缺行、排期未到、请求导出 | [六个演练题](../examples/v1.5.0-scrm-api/input.md) 和 [判据](../examples/v1.5.0-scrm-api/expected.md)，供人工或独立 Agent 复核 |

## 证据限制

客户现场状态为 `not_verified`。测试未使用客户凭据、连接真实 SCRM、写入业务系统或发送消息。仍需核实 [现场条件](../.agents/skills/wechat-scrm-api/references/gaps-and-limits.md)，包括只读权限、认证头、HTTPS、测试账号、时间解释及返回字段。未获稳定对象标识或查全证据时保留未知。客户凭据、数据和运行记录留在授权工作区。

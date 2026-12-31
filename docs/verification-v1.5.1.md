# v1.5.1 验证范围

本次维护版保留 17 项技能、7 个 SCRM 查询操作和 18 项只读接口。安装不会授予任何后台权限。客户现场状态沿用 `not_verified`，须按本企业授权核对实际环境。

## 在完整包中复核

用 Python 3.10 或更高版本运行 `python3 -B scripts/check_all.py`。接口测试使用合成数据和本地模拟服务，无需提供客户凭据。

| 检查 | 通过条件 |
| --- | --- |
| [分页与范围](../scripts/test_scrm_page_checks.py) | 检查重复页、遗漏和筛选范围，证据不全时保留缺口。 |
| [只读查询](../scripts/test_scrm_api_client.py) | 只允许固定接口，限制敏感输出和嵌套字段。异常统计字段保留核对提示。 |
| [回执核对](../scripts/test_scrm_api_readback.py) | 发送方向、类型、时间和群标识参与判断。证据不足时保留未核实状态。 |
| [安装](../scripts/test_install_skills.py)与[下载入口](../scripts/test_get_started_143.py) | 核对固定版本、附件摘要、17 项技能及附属资源，保护原有文件。 |

## 正式包复核

按[自助安装](agent-start.md)在独立项目核对版本和 17 个技能路径。在另一项目安装 v1.5.0，按[升级说明](quickstart.md)预演、更新、复核。安装成功只说明技能已就位。实际数据范围、时间口径和统计字段仍需按[现场核对说明](../.agents/skills/wechat-scrm-api/references/gaps-and-limits.md)逐项确认。

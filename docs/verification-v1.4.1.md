# v1.4.1 验证记录

2026-12-15 · [模型与 Agent](architecture.md#模型与-agent) · [安装与升级](quickstart.md) · [前版记录](verification-v1.4.0.md)

这次验证的是技能包声明的默认模型，以及安装后人和 Agent 能否查到它。当前会话用什么模型，要从 Codex 的模型选择处另行核对。

## 可以自己复查的内容

在已安装的 `private-domain-ops` 目录里运行下面两条命令，分别查看总览和内容角色。

```bash
python3 scripts/catalog.py
python3 scripts/catalog.py --role content-agent
```

两次输出都应包含以下字段。

```json
{
  "project_default": {
    "host": "Codex",
    "model": "GPT-6.3 Astra",
    "model_id": "gpt-6.3-astra"
  },
  "runtime_status": "role_contract_only"
}
```

`role_contract_only` 表示目录记录的是角色职责。查询只读取本地文件，不启动子 Agent、不调用模型，也不改变 Codex 选项。

## 隔离环境的检查结果

在 macOS 上使用 Python 3.12.15 和 Codex CLI 0.178.0-alpha.5，升级起点为 [v1.4.0](https://github.com/WeChat-AI-Skills/private-domain-ai-skills/releases/tag/v1.4.0)。

| 项目 | 观察结果 |
| --- | --- |
| 自动检查 | `python3 scripts/check_all.py` 通过 118 项测试。原 115 项保留，[新增 3 项](../scripts/test_architecture.py)覆盖目录查询、错误声明和配置保护。 |
| 目录查询 | 在安装副本中查询总览、Super Agent 与五个专业角色，项目默认值一致。删去默认声明、漏填或错填模型 ID 时校验失败。 |
| 首次安装和升级 | 两种方式都安装了 16 项技能，90 个文件与包及安装回执的摘要一致。说明书 V2.1 与前版逐字节相同。升级预演没有写入，升级保留无关文件。 |
| 宿主识别 | 两个隔离工作区分别通过 Codex 的 `skills/list` 强制重扫，各识别 16 个已启用且路径匹配的技能，无加载错误。 |
| 客户修改保护 | 在旧版模拟新增、修改、删除文件。预演和升级均报告具体路径并停止，未改变已有文件和回执。 |
| 模型配置保护 | 在临时用户目录和自定义 `CODEX_HOME` 放入不同的模拟配置。新装和模拟旧版升级后，两个配置文件的内容及修改时间均未改变。 |

本次没有用模型实测客户业务效果、音视频理解或真实多 Agent 委派，也没有连接客户后台或发送消息。客户现场状态仍为 `not_verified`。

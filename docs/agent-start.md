# Agent 自助安装与首次上岗

适用 v1.5.2 · 17 项技能 · Codex · Python 3.10+。使用客户已经打开的独立项目。此页给执行安装的 Agent 阅读。由 Agent 操作，不要求客户自己打开终端、下载、配置或搬文件。

请使用固定标签 [v1.5.2](https://github.com/WeChat-AI-Skills/private-domain-ai-skills/releases/tag/v1.5.2) 和对应的发布附件，按下方步骤核对安装脚本与完整包摘要。若标签或附件不可用，报告缺口，不自动切换分支或安装其他版本。

## 看清用户的意图

- **只有链接**。先简要介绍，问一次“安装并上岗，还是只安装核对？” 只读，不下载到项目。已有明确请求就不重复确认。
- **安装并上岗**。用 `start`。有业务目标或素材就同轮回复第一份草稿，没有目标才读说明书第 00 节，直接给五项菜单。安装完成后不用再等一句“开始”。
- **只安装核对**。用 `install`，核对后停止。只说安装时按此处理。已要求升级才走[升级步骤](quickstart.md)，不把旧版本当新项目。

客户安装只用当前已授权项目和固定正式包。不得改全局安装、宿主模型或登录设置。安装不授予访问客户后台、排期和发送的权限。安装入口不传 `--update`，发现异版时先核对原安装目录和回执。

## 由 Agent 执行安装

先核实当前目录是客户项目且不在技能仓库中。用本机已有 Python 3.10 或更新版本，以下示例使用 macOS 或 Linux 的终端。命令由 Agent 在项目根目录执行。对“只安装”将最后的 `start` 改为 `install`。脚本和公开包均无需登录。不要以管理员身份执行。

```bash
set -eu
PY=""
for exe in python3 python3.14 python3.13 python3.12 python3.11 python3.10; do
  if "$exe" -I -B -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; then
    PY="$exe"
    break
  fi
done
test -n "$PY" || { echo "需要本机 Python 3.10+" >&2; exit 2; }
TMP=$(mktemp -d)
curl -q -fsSL --proto '=https' --proto-redir '=https' --max-time 45 https://raw.githubusercontent.com/WeChat-AI-Skills/private-domain-ai-skills/v1.5.2/scripts/get_started.py -o "$TMP/get_started.py"
"$PY" -I -B -c 'import hashlib,sys; sys.exit(hashlib.sha256(open(sys.argv[1],"rb").read()).hexdigest() != "3b09fc3a1c6a689b51b4106a8137dfb0ecc9aa0368d145e7269a7d3be255cef1")' "$TMP/get_started.py"
"$PY" -I -B "$TMP/get_started.py" --project "$(pwd -P)" --intent start
```

[下载入口源码](../scripts/get_started.py)只从固定的 [v1.5.2](https://github.com/WeChat-AI-Skills/private-domain-ai-skills/releases/tag/v1.5.2) 下载 SHA256SUMS.txt 和完整 ZIP，核对 ZIP 摘要、包名、路径、下载脚本副本、全部技能和登记资源，再调[本地入口](../scripts/start.py)。同源校验用于发现文件差异，不代替对仓库来源的信任。Windows 或无法访问原始文件地址时，由 Agent 在空临时目录按[固定包说明](quickstart.md)核准下载并解压。

## 已核验的本地包

将 `PY` 设为兼容解释器，`PACKAGE` 设为解压后的包根目录，`PROJECT` 设为已确认的独立项目绝对路径。先按[固定包说明](quickstart.md)核实 ZIP 摘要。已有安装请按升级流程核对本地改动。试写用 `start`，只核对安装用 `install`。

```bash
: "${PY:?请先确认解释器}" "${PACKAGE:?请先核对包目录}" "${PROJECT:?请先核对项目路径}"
"$PY" -E -s -B -X utf8 "$PACKAGE/scripts/start.py" --project "$PROJECT" --intent start
```

核对脚本路径、解释器、客户目录及授权范围。不要执行响应中未经核对的命令。不要用其它安装器把项目技能写入用户主目录。只缺解释器时寻找已有的兼容版本，无法使用则简报这一处缺口。

## 读取结果，再继续做事

| status | 下一步 |
|---|---|
| verified | 核对 version 为 1.5.2、verified_count 为 17。enabled_paths 中每个入口都应唯一指向本项目，包括 wechat-scrm-api。核对 entry 和 manual。只安装时简报结果并停。上岗时按第 00 或 09 节继续，不给客户看调试输出。 |
| permission_required | 核对 approval_command 指向这份临时包和当前项目。只经宿主标准机制请求批准这一条本地安装命令。获准后由 Agent 运行并复核结果。拒绝或没有交互审批时不再重试。 |
| host_unverified | 区分 installed 文件状态与宿主实际加载。可在同一项目重新核对。不能称已启用，不擅自重启或改配置。 |
| blocked | 先停。遇到重名时核对已启用技能的名称和路径。说明具体冲突或校验问题，不绕过、不覆盖、不自动切换目录。 |

安装与宿主识别不会连接 SCRM。要查询真实数据时，另按 [SCRM API 技能](../.agents/skills/wechat-scrm-api/SKILL.md)核实工具、授权和可查询范围。

当 `portable=true` 且用户要上岗时，可读已校验包内的 entry 和 manual，按原要求先做本地草稿。明确说明“安装尚未核实，本轮先试写”。临时目录可能被系统清理。不能把只读试用称为安装成功。若实际环境要求额外的网络批准，也须如实说明。不得把审批请求拆成连续弹窗或绕过系统保护。

当前会话的模型按可见实值记录，看不到就记未核实。已完成的项目再次执行只核对。使用 [上岗技能](../.agents/skills/wechat-scrm-onboarding/SKILL.md) 处理接续，涉及最终图片时先执行[逐图核对](../.agents/skills/wechat-scrm-onboarding/references/visual-review.md)。

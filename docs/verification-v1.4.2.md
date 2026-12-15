# v1.4.2 复核与边界

[安装、升级与回退](quickstart.md) · [上岗进度与正文](../.agents/skills/wechat-scrm-onboarding/references/handoff.md) · [会员活动](../.agents/skills/private-domain-ops/references/campaign-handoff.md)

本版保留 16 项技能和说明书 V2.1。默认模型仍是 GPT-6.3 Astra，安装不会更改模型。请把当前项目、安装回执、实际加载路径和模型实值分开记录。

## 本地验证记录

2026-12-15，在 macOS、Python 3.12 和 Codex CLI 0.178.0-alpha.5 下执行了自动检查。原 118 项和本版新增 40 项通过。用独立工作区从 v1.4.1 升级、回退和再升级，核对宿主 16 条路径与测试资料。合成案例覆盖 4 人原单中只回 1 人、三种错号查询、跨日支付、身份列歧义、预览污染和进度卡缺失。当前通过范围仅限这些本地检查。

## 在干净工作区复现

1. 从固定标签取得完整 ZIP，核对 SHA256SUMS.txt。在包根目录运行 `python3 scripts/check_all.py`。检查目录生成物、旧版用例、新用例与本地模拟器。
2. 按快速上手指引指定独立项目路径安装，并用 `scripts/verify_install.py` 核对实际加载。再在另一个目录从 v1.4.1 升级。保留客户偏好、企业技能和未完目标。遇到重名、其他路径或本地修改时停下核实。
3. 分别用只安装、五项菜单、带两张脱敏旧帖的首稿、八天计划、重启无卡和多个待办等场景验证。人工计时到老板明确认可为止。出稿不等于认可。
4. 用合成数据测试时区边界、缺页、重名身份列、付款变化、授权到期、超时查询、只回成功者、同数换人、原单修改和顾客正文污染。脚本不能证明上游完整性、获批范围或实际出站。
5. 新版名单工具需要独立总行数、明确来源时区和完整窗口确认，具体见[数据约定](../.agents/skills/audit-youzan-cart-nonbuyers/references/youzan-data-contract.md)。对账传独立的 `--source`，不得从回执临时拼接原件。

## 证据边界

公开发布时，具体构建、测试及下载核验数据见[发布页](https://github.com/WeChat-AI-Skills/private-domain-ai-skills/releases/tag/v1.4.2)。测试覆盖合成流程，真实客户接入、实际触达、跨日运行、成交及老板认可均需在各自现场另外确认。客户资料不进入公共发行包。

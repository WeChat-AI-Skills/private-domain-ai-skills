# 安装、上岗与更新

适用 v1.5.2，共 17 项技能。新项目按下方步骤安装。已安装旧版本的项目请先查看[从 v1.5.1 升级至 v1.5.2](#从-v151-升级至-v152)。

首次使用可把[一句话指令](../README.md#第一次用从这里开始)交给 Agent，由它按[自助安装步骤](agent-start.md)直接处理。以下步骤供手动部署、升级及故障核查。新项目优先安装在当前项目，用户级安装仅在明确指定时使用。

## 1. 准备

客户需要 Python 3.10 或更新版本。使用克隆方式时还需要 Git；也可下载固定版本完整 ZIP 后解压。本仓库公开可读，下载和克隆无需 GitHub 登录。Codex 是首个核验宿主。其他 Agent 可按其技能目录配置安装目标，识别能力需在该宿主单独验证。

技能安装完成后，使用客户自己的 SCRM 会话及业务工具配置；业务凭据通过对应受控入口提供，不需要交给 GitHub。

### 确认当前模型

本项目默认用 **Codex + GPT-6.3 Astra**（`gpt-6.3-astra`）。在 Codex 桌面端打开输入框下方的模型与推理选项。如果看到 Power 滑杆，可在 Advanced（高级）里查看具体模型。希望使用项目默认模型时，可在列表中选择 GPT-6.3 Astra。见 [OpenAI 模型选择指南](https://learn.chatgpt.com/docs/models)。

安装器只复制技能和安装回执，不更改 Codex 配置。核对时把项目默认与会话所选模型分开记录。若选项不可用，说明差异。若无法查看当前选择，记“未核实”。读图、文件、浏览器等按任务需要单独核实，能完成的文字工作可以继续。

## 2. 取得固定版本

可从 [v1.5.2 发布页](https://github.com/WeChat-AI-Skills/private-domain-ai-skills/releases/tag/v1.5.2) 下载 `private-domain-ai-skills-v1.5.2.zip` 与 `SHA256SUMS.txt`。在空目录中核对这两个附件。固定 ZIP 顶层目录须为 `private-domain-ai-skills-v1.5.2/`。选择下载附件或克隆标签其中一种方式即可。

**使用发布附件**　在下载目录运行以下命令。摘要文件只包含一行，使用完整 ZIP 的 SHA-256。不要用源码自动归档替换发布附件。

```bash
set -eu
python3 -I -B - <<'CHECK'
from pathlib import Path
import hashlib
name = "private-domain-ai-skills-v1.5.2.zip"
digest = hashlib.sha256(Path(name).read_bytes()).hexdigest()
if Path("SHA256SUMS.txt").read_text(encoding="ascii").removesuffix("\n") != f"{digest}  {name}":
    raise SystemExit("ZIP 校验未通过，停止安装")
CHECK
python3 -I -B -m zipfile -e private-domain-ai-skills-v1.5.2.zip .
cd private-domain-ai-skills-v1.5.2
```

**使用固定标签**　在目标项目以外的空目录执行。

```bash
set -eu
git clone --branch v1.5.2 --single-branch https://github.com/WeChat-AI-Skills/private-domain-ai-skills.git
cd private-domain-ai-skills
test "$(git rev-parse HEAD)" = "$(git rev-parse 'refs/tags/v1.5.2^{commit}')"
```

核对安装包版本为 `1.5.2`，保留隐藏目录 `.agents`。在完整包根目录运行 `python3 -B scripts/check_all.py`。检查使用合成数据和本机回环服务。若宿主拦截本机连接，记录拦截原因，不能把未完成的检查记为通过。检查通过后，新项目按第 3 节安装，已有旧版请看第 5 节。固定版本不可用时不改用其他分支。

安装器只向指定目标复制技能和安装回执，不登录业务系统，不自动更新。手动调用 `install.sh` 或 `scripts/install_skills.py` 时要写明 `--target`，省略会使用用户级目录。

已有同名技能、符号链接或被客户修改过的安装副本会阻止整批覆盖。先保留客户版本并比较，不能为了安装直接删除冲突。若此前使用旧项目的链接式安装，先备份并核对链接目标，再由客户决定迁移方式。

也可从本仓库根目录打开 Codex，直接使用 `.agents/skills` 中的项目技能。选一种部署方式，避免同时加载不同版本的同名技能。

## 3. 核对宿主识别

下面的安装示例适用于首次项目级安装。用户级安装后，使用相同的核验命令并把目标改为用户级目录，不要重复执行安装。建议从固定发行包根目录为指定项目安装。下面的 PROJECT 是实际客户项目的绝对路径，不能在源码目录下。若已有用户级安装，优先核对原安装位置，不重复安装。示例假设已获准核对用户级技能目录，可重复使用 `--also-check` 指定其他获准目录。若用户仅给链接，先说明可选“只安装”或“安装并试写”，不要开始安装。

```bash
set -eu
: "${PROJECT:?请先设置已确认的客户项目路径}"
python3 -B scripts/install_skills.py --target "$PROJECT/.agents/skills" --also-check "$HOME/.agents/skills" --dry-run
python3 -B scripts/install_skills.py --target "$PROJECT/.agents/skills" --also-check "$HOME/.agents/skills"
python3 -B scripts/verify_install.py --project "$PROJECT" --target "$PROJECT/.agents/skills"
```

核验工具比对安装回执、全部技能文件与当前包，调用本机 Codex 的 `skills/list` 强制重扫，检查已启用的真实路径。需在与客户相同的宿主环境运行。只在文件一致、路径唯一且当前版本正确时报告就绪。宿主不可用或旧会话有缓存时，说明缺口，重新打开客户项目再核验，不代替当前模型或业务授权检查。重开前经允许可[保存未完成的草稿](../.agents/skills/wechat-scrm-onboarding/references/handoff.md)。

下一轮对话或重载宿主后，要求 Agent 列出已识别技能及实际路径，对照所用安装包根目录的 `manifest.json` 逐项核对。v1.5.2 的[安装清单](../manifest.json)含 17 项，应包括 [wechat-scrm-api](../.agents/skills/wechat-scrm-api/SKILL.md)。能读取文件不等于宿主已加载。

从已安装的 `wechat-scrm-onboarding/SKILL.md` 打开同一技能下的 `references/scrm-onboarding-manual.md`。这是[说明书 V2.1](../.agents/skills/wechat-scrm-onboarding/references/scrm-onboarding-manual.md)的完整正文。只发说明书可从五项菜单开始，也可以跳过菜单直接写稿。安装核对到这里就可以结束。

需要连接后台时，可另行发出只读上岗指令。

> 使用 $wechat-scrm-operator，复用我已提供的企业入口与业务资料，检查实际可用控制工具及已登录会话，只读核对当前企业、工作号、权限和可用功能。列出可推进任务与缺口。仅本次安装/上岗请求不发送、排期、邀请或修改业务数据。

完整的连接步骤和两条首个任务见 [SCRM 首次使用](scrm-quickstart.md)。新包不自动安装控制工具或登录客户系统。

## 4. 客户环境与首个任务

按[客户环境卡](../.agents/skills/wechat-scrm-onboarding/references/customer-setup.md)准备品牌与商品资料、活动与服务规则、授权范围、人工接管人。资料和回执存于仓库外的客户工作区。

先用[合成示例](../examples/README.md)检查输出。随后选一个小任务，例如一条朋友圈：确认最终图文、测试账号、时间与时区 → 明确提交授权 → 查原任务 → 到期查逐账号结果。只有排期成功时，报告“已排期”。

## 5. 后续更新与回退

### 从 v1.5.1 升级至 v1.5.2

17 项技能的名称和安装路径均不变。请按下方步骤用 v1.5.2 完整包更新原安装，保留项目配置与本地资料。首次安装入口遇到旧版本会停下，避免覆盖已有文件。

升级后用 [SCRM 接入指南](../.agents/skills/wechat-scrm-api/references/connect-and-readonly-check.md)中的 `doctor` 离线核对绑定。若提示未填写项，先在客户私有环境补全。升级后在获准范围内重新运行 `probe`。旧快照、原结果或回执中若含误遮盖的标识，请从独立原单和授权接口重新核对。保留旧记录用于对照，不猜测缺失数字。

从 v1.5.0 升级也请先核对原安装目录与回执，再按下方步骤预演。历史步骤见 [v1.5.1 升级说明](https://github.com/WeChat-AI-Skills/private-domain-ai-skills/blob/v1.5.1/docs/quickstart.md)。

### 从 v1.4.3 升级至 v1.5.x

新增 `wechat-scrm-api`。原有 16 项技能的名称和路径保持不变。安装不会赋予任何查询权限。接口文档、凭据、索引和业务数据均保留在客户的私有环境，避免放进安装目录或源码仓库。

### 预演、升级与回退

先备份原安装目录和隐藏回执 `.wechat-ai-skills-receipt.json`，保留客户修改。旧版的自助入口不会自动升级。仅在用户已要求升级时，按第 2 节核验完整新包，在该包根目录执行以下步骤。将 `PROJECT` 设为原项目绝对路径，`TARGET` 设为已核实的原安装目录。示例假设项目级安装且已获准核对用户级目录。若原来安装在用户级目录，请保持原目标，另行核对获准的项目级目录。

```bash
set -eu
: "${PROJECT:?请核对原项目路径}" "${TARGET:?请核对原安装目标}"
python3 -B scripts/install_skills.py --target "$TARGET" --also-check "$HOME/.agents/skills" --dry-run --update
python3 -B scripts/install_skills.py --target "$TARGET" --also-check "$HOME/.agents/skills" --update
python3 -B scripts/verify_install.py --project "$PROJECT" --target "$TARGET"
```

预演发现本地文件新增、修改、删除、重名、软链接或回执缺失时先核对差异，不能删除回执或强制覆盖。升级后按第 3 节核对版本、17 个实际路径与说明书。回退时在独立目录恢复原备份或安装旧包，核对后再切换。16 项旧包会拦截原地覆盖 17 项安装。

### 开发版兼容性

若先前试装了含 `wechat-scrm-api-guide` 的开发包，新版清单已改用 `wechat-scrm-api`。安装器会保护原有目录并阻止直接替换。保留原项目及回执，用独立测试项目安装新包，再按第 3 节核对。不要改名、手动删除旧技能或同时启用两份安装。

### 已发布版本

**v1.4.2 → v1.4.3**　先在原位置备份安装文件与回执，核对目标与重复技能，再按本节开头的步骤预演和升级。保留客户偏好、企业技能和原单。旧版带图草稿在生成顾客预览前须补齐获批主体、用途和[逐图记录](../.agents/skills/wechat-scrm-onboarding/references/visual-review.md)，不代签。纯文字格式沿用。回退可从备份恢复，或在无本地改动时用可信 v1.4.2 包对同一目录预演再更新。回退会失去本版图文检查，带图内容须另行复查。

**v1.4.1 → v1.4.2**　保留原有客户环境卡、项目偏好和原单。备份原技能与回执，在新包对同一目标按本节开头的步骤预演和升级，重新核对实际加载路径。回退用备份在单独目录还原后切换，或用可信 v1.4.1 包对未改动目标预演后更新。旧版无法利用新进度卡和新保护，待办保留并人工复核。新版核名单需独立的导出依据，核全单需原始提交。详见[本版验证](verification-v1.4.2.md)。

**v1.4.0 → v1.4.1**　保留 16 项技能的名称、目录和说明书正文。备份原目录和安装回执，在新版包中对同一目标预演和升级。更新后从已安装的 `private-domain-ops` 目录运行 `python3 scripts/catalog.py --role super-agent`，核对 `project_default.model_id` 为 `gpt-6.3-astra`。需要回退时，在独立目录恢复原备份并核对后再切换。[本版验证](verification-v1.4.1.md)。

**v1.3.1 → v1.4.0**　原 16 项技能保持同名同路径。备份技能目录及安装回执，在新版完整包中预演和升级。遇到 `added`、`modified`、`deleted` 时，按列出的文件路径比较客户副本与上次安装内容。先保留本地改动，整批停止，不能删除回执或强制覆盖。更新成功后按第 3 节从安装副本打开说明书。回退可在独立目录恢复旧备份，核对后切换，保留工作区资料。见[v1.4.0 验证](verification-v1.4.0.md)。

上述历史版本的升级也应先核对对应版本的 CHANGELOG 和完整包，再按本节开头的更新步骤使用同一个原安装目标。回退前核对相应版本的迁移条件。

v1.0.0 → v1.1.0 会新增 task-reconcile。反向回退时旧版清单缺少这项技能，安装器会阻止覆盖；请先在另一个目录安装并验证 v1.0.0，再切换宿主的技能目录，保留原副本供恢复，避免同时加载两个版本。

更新后重新核对宿主识别、相关合成案例与客户环境变化。客户业务配置和执行回执独立保存，升级不改动这些资料。

更新期间暂停修改目标技能。若安装进程被强制终止且留下安装锁或 staging 目录，先保留目录并检查回执及 previous 备份，完成恢复后再重试；不要直接删除锁后重复覆盖。


## 6. 安装后先完成一个无业务连接的任务

请 Agent 读取安装目录中的 `private-domain-ops/SKILL.md`，按其中链接完成 `references/examples/first-task.md`。这是合成朋友圈草稿任务，不要求真实账号，也不会发布内容。

预期得到：所用角色和技能、仅基于给定事实的草稿、素材需求、完成状态和缺口。宿主没有子 Agent 时，记录 single_agent，不把职责说明说成已启动进程。

从已安装的 `private-domain-ops` 目录可运行：

```bash
python3 scripts/catalog.py
python3 scripts/catalog.py --domain moments
python3 scripts/catalog.py --role content-agent
python3 scripts/catalog.py --workflow moments-delivery
python3 scripts/catalog.py --check-task references/examples/first-task.json --result references/examples/first-result.json
```

这些命令只读取目录或检查示例结构，不联网、不委派、不发布。角色查询中的 profile_path 指向当前安装副本的可读文件，profile_base 说明原相对路径的解析基准；没有固定开发机路径。没有本地命令工具的 Agent 可直接读取对应 JSON 和 Markdown。查询结果不是宿主识别证据，仍需按第 3 节检查宿主加载。

v1.1.1 → v1.2.0 保留 15 项名称及路径，增加总控资料。用完整安装包执行 --update，不能只复制 SKILL.md。未修改副本可回退到 v1.1.1；任务产物始终保存在安装目录之外。迁移细节见[架构说明](architecture.md)。

v1.2.0 → v1.2.1 仍是相同 15 项技能；A卷、方法许可及任务卡 1.1 随包安装。新任务采用 1.1，旧 1.0 卡片保持可读，但不代表补做了三关。执行前仍须按当前 A卷补齐必要判断；检查器不代替真实授权审核。未修改的技能副本可用旧包 --update 回退到 v1.2.0；新增任务卡留在工作区，用新检查器读取，旧检查器不支持 1.1。

## v1.2.2 升级与兼容

使用 v1.2.2 完整包，对已有目标先执行 `--dry-run --update`，再执行 `--update`。15 项技能名称和路径、安装回执版本及逐对象结果契约 1.0 保持不变。安装器检测到客户修改会整批停止，先备份并比较修改，不自动合并或覆盖。

新任务/结果卡采用 1.2；旧 1.0/1.1 卡仍按原规则读取，不能据此推断已补做新版证据检查。升级任务须显式转换并重新核对，不能只把新字段混入旧版本。首次合成草稿仍只用一张 L1 短卡；独立审查或 L3 完成声明才需要对应证据记录，见[约定](../.agents/skills/private-domain-ops/references/recovery-and-review.md)。

未修改副本可以用 v1.2.1 或 v1.1.1 的完整包对同一目标执行 `--update` 回退，再用 v1.2.2 包重新升级。任务、客户配置和运行证据应一直保存在安装目录以外；回退只换技能文件，不转换或删除工作区卡片。v1.2.1 检查器会拒绝 1.2 卡片，v1.1.1 不提供该任务卡检查器；需要读取新卡时使用 v1.2.2 检查器。

[本版本验证](verification-v1.2.2.md)分别记录新装、直升、客户修改保护、回退、再升级和宿主识别。该历史版本未包含本套 SCRM 操作包；v1.3.0 增量与现场边界见下节。

## v1.3.0 升级与回退

完整包新增 wechat-scrm-operator，总数 16；原 15 项的名称和安装路径保持不变。先保留旧安装目录及安装回执的完整副本，在副本之外保存客户配置/任务，再用本版 --dry-run --update 与 --update。客户修改仍阻止覆盖。

任务/结果卡仍为 1.2，继续读取 1.0/1.1；原逐对象回执仍为 1.0。新增 SCRM 绑定及调用/结果契约独立核验，不改写旧卡，不授予权限，也不替代 A卷的风险与证据检查。

**不能直接用 15 项旧包覆盖降级 16 项安装。** 旧安装器会安全拒绝，保持原文件。需要回退时，在另一个目录恢复升级前的完整副本（含安装回执），或用旧固定版本重新安装到独立目录；核对宿主后切换到该目录，避免同时加载同名技能。保留 v1.3.0 副本与客户新记录供核对，不手工删除新增技能来绕过保护。

[本版验证](verification-v1.3.0.md)记录安装、旧版本升级、拒绝覆盖降级、隔离恢复与再升级、原生识别及合成行为。真实客户 SCRM 仍需按部署/宿主/动作逐项验收；本版无默认启用的业务自动化。

## v1.3.1 规则修订

v1.3.0 可用本版完整包执行 --dry-run --update、--update 升级，仍为16项；被客户修改的副本继续阻止覆盖。任务卡和运行代码未改变。本次更新已排期任务的内容修改、原任务回读、失败停报与负责人取消决策规则，朋友圈、好友消息及SCRM操作包共用提交回执第5条。不要只复制一个SKILL.md而漏掉随包参考。

[修订与三场景验证](verification-v1.3.1.md)明确区分合成规则验收和真实现场操作。升级不会修改客户正在排期的任务。

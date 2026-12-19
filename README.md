# Facebook Instant Games 提审前测试

当前版本 **V2.3.0**。仍只需游戏名称、玩家入口和构建版本。首轮从第一局的实际玩法选择[探索场景](references/exploration/README.md)，专项回归按[首轮原编号](prompts/ReviewPrompt.md#专项回归验收)验收。无需另加提示词。

**Codex 首轮测试 → 人工二测 → 研发修复 → 按原 Bug 编号回归 → 人工放行。** 新测试使用[当前 ReviewPrompt](prompts/ReviewPrompt.md)，历史报告按[登记版本查阅规范](#prompt-版本与归档)。各环节的职责和交付物见[阶段验收](references/StageAcceptance.md)。

## 研发打包前自检

将[研发通用 Checklist V1.6](references/PrebuildChecklist.md) 工具包解压到游戏源码根目录，保留 `FB-Prebuild/`，向工程 AI 发送 **按 FB-Prebuild/AGENTS.md 只自检**。先查看报告和分阶段用时，再由研发选择是否按编号修复。指定修复与已有 ZIP 核对见[研发使用说明](templates/prebuild/README.md)。维护者可按[打包说明](scripts/README.md#研发自检工具包与报告)在本地生成分发包。

工程 AI 按[执行入口](templates/prebuild/AGENTS.template.md)填写一份[记录](templates/prebuild/PrebuildReport.template.md)，生成修复及影响明细、QA 重点回归清单、可搜索和打印的离线 HTML。工具包、报告和证据全部放在发布目录外。

优先核对 [F01–F18 高频专项](references/PrebuildChecklist.md#高频问题专项必检)，逐号记录已有实现和实测结果。有效限次和频控保留，确认缺失才给建议。同账号多端同步单独验收。包名和游戏名禁用感叹号，逐页对照名称及图内文字。研发完成工程识别、共用模块和适用的 Cocos Creator 专项检查，修复并复验后核对最终 ZIP。**暂缓交测**先修已知问题，**待研发核验**先补本地证据，**可交平台首测**由研发核对文件摘要后上传测试版本。T01–T15、H01–H13、D01–D30 和[官方发布核验](references/PrebuildChecklist.md#meta-官方发布前检查表)逐号保留结果。双方独立测试定稿后再对照明细。提审与上线仍由人工确认。

## 研发自检周报

每轮从 `FB-Prebuild-Reports/提交/` 收一份自动命名的 HTML 或 Markdown，含修复后的后续报告。兼容旧版固定文件名。放入 `validation/prebuild-weekly/inbox/` 后发送 **汇总研发自检周报**，也可附报告、目录或 ZIP 并指定周次。输出按游戏统计用时、问题、最新修复状态和跨游戏重复项的离线周报。详见[周报说明](scripts/PrebuildWeekly.md)。周报独立于玩家页测试流程。

## 开始一次测试

在本项目的 Codex 会话中复制对应提示词，填好三项后发送。

### 首轮测试

```text
对以下新游戏执行提审前测试
游戏名称：<游戏名>
玩家入口：<玩家页链接，或写“已在 Chrome 打开”>
构建版本：<版本号>
```

每款游戏首轮都会逐项检查[团队提审前必检清单](references/GameTestingChecklist.md#团队提审前必检清单)，无需在提示词中另写 15 项。查看 `ReviewChecklist.md` 的 T01–T15 可追溯实测证据和待补验条件，`TestReport.md` 汇总五种状态。首轮另按游戏功能执行[历史拒审检查 H01–H13](references/GameTestingChecklist.md#团队历史回归检查)，在 `TestCases.md` 查看对应编号和证据。专项回归只检查受影响的项。

例如，通关后先核对承诺奖励与余额增量，回到首页查同一笔账，再看下一次正常操作能否使用。若只在首页显示旧值，单独记录显示差异和实际可用性。可在 TestCases 的“现场”和“专项”用例查到对照、变化和证据。收尾时[反查遗漏](prompts/ReviewPrompt.md#9-收尾检查)，用[本地辅助脚本](scripts/README.md#开测登记)登记和核对数量，保留七份记录及原交付流程。

### 一个 Chrome 窗口同时测试三款游戏

在同一 Chrome 窗口打开三款不同游戏，三个 ChatGPT（Codex）桌面会话分别打开**同一个本地项目目录**，各发送一份原首轮或回归指令。无需另填并行参数。升级前结束旧会话，避免混用版本。每个会话只认领自己的玩家标签。后台可以观察，点击、拖动、按键、切换与刷新只由 Codex 使用获准的浏览器工具完成。

ChatGPT 通过 Computer Use 直接观察、截图和操作 Chrome。唯一的浏览器协作模块 [tab_leases.mjs](scripts/parallel.md) 只做本地排队，既不接收画面，也不操作 Chrome。轮到自己后核对标签、焦点和落点，执行一次操作，复核结果并释放。排队时可整理本轮证据、检查[探索线索](scripts/README.md#本轮探索线索)。快速点击、持续加载和实时关卡按[特殊场景](scripts/parallel.md#特殊场景)核对样本是否有效。

同窗只有一个前台。多个实时关卡、整窗缩放、网络、音频和共享账号状态无法完全隔离，受影响的用例按实际情况分开验证或记录缺口。AI 操作浏览器仍属于软件辅助操作，仅用于获准范围。权限不明确时由人工操作、AI 分析已有的获准材料。缺少协调能力时不得并发输入。沿用七份记录、必检与拒审检查及修复包流程，不新增付费 API。

### 修复回归

```text
回归测试验收缺陷清单
游戏名称：<游戏名>
玩家入口：<玩家页链接，或写“已在 Chrome 打开”>
构建版本：<版本号>
```

首轮和回归均按运行分别归档到 `validation/<Prompt版本>/<游戏目录>/<运行编号>-<机器标识>/`。研发可从 `BugList.md` 按编号查阅 `Evidence/` 中的证据，QA 可从 `TestReport.md` 查看覆盖范围和待补验项。[执行说明](prompts/GameTestSession.md) · [交付模板](templates/)

两种指令都会在交付前自动生成并校验[研发修复包](prompts/ReviewPrompt.md#自动生成研发修复包)。报告和会话回复提供 ZIP 下载与离线 HTML 预览链接。回归包逐号列出结论、本轮截图和可用的首轮对照图，新增缺陷单列。无需增加输入项。Codex 在收尾时调用[通用 Python 打包脚本](scripts/README.md)，按原编号核对结果并回填报告。

### 测试用时

**首轮和专项回归默认不限时。** 仍只需提供三项输入。首轮同类关卡原则上抽测 2–3 关，按具体目标推进解锁。回归按首轮原 BUG 逐号验收，记录原路径、正常路径及相邻分支证据，回访暂时受阻的项目。实际用时含准备、等待、报告和打包复核。用户明确指定总时长时才设置截止时间。[计时与收尾规则](prompts/ReviewPrompt.md#测试时限)

首轮、回归和补测都按[最短有效观察时间](prompts/ReviewPrompt.md#最短有效观察时间)取证。秒级倒计时通常观察 5–10 秒，结果明确就继续。仍需等待的项目按[长时间等待决策](prompts/ReviewPrompt.md#长时间等待决策)安排。预计还需超过 3 分钟才可验证的项目，默认先做其他测试。收尾时回访已到期的项目，剩余缺口随报告交付。用户明确要求等待和必要的连续观察按原要求执行。

若上轮因旧版时限中断，可在原会话发送 `继续上次专项回归，沿用原运行目录，逐号补验未完成和可解除阻塞的 BUG，更新同一份研发修复包。` 核对同一游戏及构建后保留已验结果和原证据，旧版默认截止时间不再生效。

## 手动生成研发修复包

在原测试对话中直接发送以下任意一句。两条指令都会读取已有记录，没有包时创建，已有脚本包时重新生成并校验。

```text
生成研发修复包
```

```text
重新生成研发修复包
```

在新对话中，第二行可以填运行目录，也可以改为 `运行编号：<运行编号>`。

```text
生成研发修复包
运行目录：validation/<Prompt版本>/<游戏目录>/<运行编号>-<机器标识>/
```

也可以按以下三项查找。回归包将测试类型填为“回归测试”，构建版本填写本次回归的构建。

```text
重新生成研发修复包
游戏名称：<游戏名>
构建版本：<版本号>
测试类型：提审测试
```

无需打开 Chrome 或提供玩家入口。只打包已保存的测试结果，不重新测试。存在多个匹配时会请你指定运行编号或目录。完成后返回 ZIP 下载和离线 HTML 预览链接。原有手工包和其他轮次的交付物会保留。[独立打包流程](prompts/ReviewPrompt.md#手动生成研发修复包) · [终端命令与校验说明](scripts/README.md)

<a id="候选版如何定版"></a>

## 在日常测试中验证和改进

在原测试对话中发送一句话即可复盘。新对话可补一行 `样本编号：B` 或提供运行目录。人工二测已定稿时可附上记录，按[首轮质量对照标准](references/StageAcceptance.md#用日常测试改进首轮质量)复核漏测和误报。

```text
总结测试经验
```

这条指令会自动对照现行规范，将有实测依据的新方法补入[测试清单](references/GameTestingChecklist.md)、通用提示词或交付模板，并写入[变更记录](CHANGELOG.md)。已有覆盖、游戏特例和待核实事项记在本轮 `PromptValidation.md`。重复复盘同一批证据不会重复追加条目。复盘按[保护规则](prompts/ValidationSummarySession.md#团队必检项保护规则)在修改前后校验 T01–T15 和 H01–H13 原文，新方法在保护区外补充。下次在本机开测时即可使用更新后的规范。[单次复盘流程](prompts/ValidationSummarySession.md#单次复盘)

人工独立二测完成后，可将原始人工清单和研发反馈直接附在复盘消息中。Codex 按[首轮缺陷对照](references/StageAcceptance.md#首轮缺陷对照)匹配编号，记录同条件漏报主因和复验动作，区分已确认、待核与环境差异。结果保存在本轮 PromptValidation，未收齐时不推算整体检出率。用[版本比较方法](references/StageAcceptance.md#比较版本)验证效果。

在保存了多款游戏记录的电脑上，填写本次要比较的匿名编号。

```text
汇总测试经验
样本编号：B、C
```

默认只更新本地文件。需要将脱敏汇总发布到公开仓库时，按[汇总说明](prompts/ValidationSummarySession.md)追加推送指令。

## Prompt 版本与归档

[归档目录](prompts/archive/)只保留两份文件。固定基线为 `ReviewPrompt.V1.0.0.md`，最新版为 `ReviewPrompt.<当前版本>.md`，版本号取自 `prompts/ReviewPrompt.md` 文件头。

- **查阅旧版。** 按测试登记的版本号匹配。当前版本读主文件，V1.0.0 读基线。其余版本通过[变更记录](CHANGELOG.md)的固定提交链接查阅。离线时可用 `git log --all --diff-filter=AM -- prompts/archive/ReviewPrompt.<版本号>.md` 查找提交，再用 `git show <提交号>:prompts/archive/ReviewPrompt.<版本号>.md` 读取。核实正文版本后再使用。缺少历史时标明缺口。
- **更新最新版。** 升版前确认旧快照可从 Git 原样取回，并将指向它的文档链接改为对应提交的永久链接。若旧版仅在本机使用过，先将原文保存在对应的本地运行目录，历史复盘优先读取该副本。保留基线，按新版本号将更新后的主文件原样复制为新快照，核对内容一致后移除被替换的旧快照。确认目录仅有基线和最新版。单独调整测试清单、机制场景或模板时沿用原版本。

## 查阅资料和结果

| 用途 | 入口 |
|---|---|
| 核对官方条款与常见拒审原因 | [审核依据](references/FacebookReviewGuidelines.md) |
| 查找玩家页测试场景与团队历史检查项 | [测试清单](references/GameTestingChecklist.md) |
| 新游戏如何安排首次操作、关卡抽样和阻塞后的补测 | [新游戏首轮实测经验](references/GameTestingChecklist.md#新游戏首轮实测经验) |
| 查看匿名运行统计、人工反馈和待验证的规范改进 | [验证汇总](validation/ValidationSummary.md) |
| 查看规范基线和仓库变更 | [变更记录](CHANGELOG.md) |

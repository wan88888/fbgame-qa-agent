# Facebook Instant Games 提审前测试

当前版本 **V2.0.0**。输入仍为游戏名称、玩家入口和构建版本。首轮从第一局起根据实际玩法选择[探索场景](references/exploration/README.md)，在正常路径旁尝试临界状态和跨功能组合。例如在最后一次复活前先留住原局地标，广告返回后继续操作，再核对结算是否重复发奖。无需另加探索提示词。

**Codex 首轮测试 → 人工二测 → 研发修复 → 按原 Bug 编号回归 → 人工放行。** 新测试使用[当前 ReviewPrompt](prompts/ReviewPrompt.md)，历史报告按[登记版本查阅规范](#prompt-版本与归档)。各环节的职责和交付物见[阶段验收](references/StageAcceptance.md)。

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

在 TestCases 中按“现场”找到本局新推导的假设和对照，按“专项”找到按玩法选择的场景。TestReport 汇总证实或排除的风险和未验条件。Codex 使用[本地辅助脚本](scripts/README.md#开测登记)登记时间、复制模板和核对数量。保留七份记录、逐项取证以及原有的研发修复包流程。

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

三项输入不变。完整首轮最多 30 分钟，专项回归最多 15 分钟，最晚分别在第 25、10 分钟停止实测。总时长包含准备、等待、报告和打包复核。首轮同类关卡原则上抽测 2–3 关，优先已开放功能，额外解锁推关全轮累计最多 5 分钟。到时仍有缺口就交付阶段性结果，未经明确要求不延长。

需要深度测试时，可在原指令后追加一行，例如 `深度测试：总时长 45 分钟，重点验证广告复活和存档恢复`。未指定时长时沿用对应任务的默认上限。[计时与收尾规则](prompts/ReviewPrompt.md#测试时限)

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

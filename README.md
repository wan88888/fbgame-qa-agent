# Facebook Instant Games 提审前测试

**Codex 首轮测试 → 人工二测 → 研发修复 → 按原 Bug 编号回归 → 人工放行。** 新测试使用[当前 ReviewPrompt](prompts/ReviewPrompt.md)；历史报告按登记版本查[旧版归档](prompts/archive/)。各环节的职责和交付物见[阶段验收](references/StageAcceptance.md)。

## 开始一次测试

在本项目的 Codex 会话中复制对应提示词，填好三项后发送。

### 首轮测试

```text
对以下新游戏执行提审前测试
游戏名称：<游戏名>
玩家入口：<玩家页链接，或写“已在 Chrome 打开”>
构建版本：<版本号>
```

### 修复回归

```text
回归测试验收缺陷清单
游戏名称：<游戏名>
玩家入口：<玩家页链接，或写“已在 Chrome 打开”>
构建版本：<版本号>
```

首轮和回归均按运行分别归档到 `validation/<Prompt版本>/<游戏目录>/<运行编号>-<机器标识>/`。研发可从 `BugList.md` 按编号查阅 `Evidence/` 中的证据，QA 可从 `TestReport.md` 查看覆盖范围和待补验项。[执行说明](prompts/GameTestSession.md) · [交付模板](templates/)

两种指令都会在交付前自动生成并校验[研发修复包](prompts/ReviewPrompt.md#自动生成研发修复包)。报告和会话回复提供 ZIP 下载与离线 HTML 预览链接。回归包逐号列出结论、本轮截图和可用的首轮对照图，新增缺陷单列。无需增加输入项。Codex 在收尾时调用[通用 Python 打包脚本](scripts/README.md)，按原编号核对结果并回填报告。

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

这条指令会自动对照现行规范，将有实测依据的新方法补入[测试清单](references/GameTestingChecklist.md)、通用提示词或交付模板，并写入[变更记录](CHANGELOG.md)。已有覆盖、游戏特例和待核实事项记在本轮 `PromptValidation.md`。重复复盘同一批证据不会重复追加条目。下次在本机开测时即可使用更新后的规范。[单次复盘流程](prompts/ValidationSummarySession.md#单次复盘)

在保存了多款游戏记录的电脑上，填写本次要比较的匿名编号。

```text
汇总测试经验
样本编号：B、C
```

默认只更新本地文件。需要将脱敏汇总发布到公开仓库时，按[汇总说明](prompts/ValidationSummarySession.md)追加推送指令。

## 查阅资料和结果

| 用途 | 入口 |
|---|---|
| 核对官方条款与常见拒审原因 | [审核依据](references/FacebookReviewGuidelines.md) |
| 查找玩家页测试场景与团队历史检查项 | [测试清单](references/GameTestingChecklist.md) |
| 新游戏如何安排首次操作、关卡抽样和阻塞后的补测 | [新游戏首轮实测经验](references/GameTestingChecklist.md#新游戏首轮实测经验) |
| 查看匿名运行统计、人工反馈和待验证的规范改进 | [验证汇总](validation/ValidationSummary.md) |
| 查看规范基线和仓库变更 | [变更记录](CHANGELOG.md) |

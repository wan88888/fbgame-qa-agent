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

<a id="候选版如何定版"></a>

## 在日常测试中验证和改进

在原测试对话中发送一句话即可复盘。新对话可补一行 `样本编号：B` 或提供运行目录。人工二测已定稿时可附上记录，按[首轮质量对照标准](references/StageAcceptance.md#用日常测试改进首轮质量)复核漏测和误报。

```text
总结测试经验
```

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
| 查看匿名运行统计、人工反馈和待验证的规范改进 | [验证汇总](validation/ValidationSummary.md) |
| 查看规范基线和仓库变更 | [变更记录](CHANGELOG.md) |

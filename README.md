# Facebook Instant Games 提审前测试

本仓库共享 Facebook Instant Games 提审前测试规范、模板与脱敏验证汇总。每台测试机在本地保存游戏操作、缺陷和提审建议。新测试默认使用 [ReviewPrompt V1.1.0-rc.1 候选版](prompts/ReviewPrompt.V1.1.0-rc.1.md)。复核历史结果或显式指定旧版时使用 [V1.0.0 基线](prompts/ReviewPrompt.md)。

## 开始一次测试

在本项目的 Codex 会话中复制对应提示词，填好三项后发送。

### 首轮测试

```text
请按 prompts/GameTestSession.md 执行首轮完整测试。自动分配样本编号，从玩家视角自主探索所有可达功能和页面，走通核心流程并检查 UI。测完把缺陷清单和对应证据整理到同一个文件夹，给我文件夹路径，并列出受阻或未测项。

游戏名称：<填写>
玩家入口：<填写>
构建版本：<填写>
```

### 修复回归

```text
请按项目的专项回归规范，读取首轮文件夹中的 BugList.md，在修复版按原 BUG 编号逐项复测。每项标明“已验证修复／仍复现／本轮未复现／阻塞”。把回归结论和对应的新证据整理到一个新文件夹，保留首轮记录，并给我新文件夹路径。

首轮测试文件夹：<填写>
修复版玩家入口：<填写>
修复版构建版本：<填写>
```

### 测试执行与归档

1. Codex 按[单款游戏会话启动模板](prompts/GameTestSession.md)执行，自动识别机器标识，新建 `validation/<Prompt版本>/<游戏目录>/<运行编号>-<机器标识>/`，复制 [templates/](templates/) 中的七份测试文档，建立 `Evidence/`，并填写 [TestTask](templates/TestTask.md)。
2. 完整测试从游戏页面自主探索玩家可达的功能，尝试通过正常流程解锁入口，验证操作后的实际结果。例如，通关后要核对奖励到账并进入下一关。专项回归则从原缺陷的触发条件、最小复现步骤和受影响路径开始。
3. 在运行目录内关联功能、用例、审核项、缺陷和证据。记录实际构建、设备、模型、工具与平台环境，区分真实 Facebook、模拟环境和移动真机的结果。遇到阻塞时写明原因，继续验证其余路径。
4. 在 `TestReport.md` 汇总本轮范围、覆盖情况和提审建议。收到人工反馈后，补充误报、遗漏、需提示的步骤，在 `PromptValidation.md` 记录候选改进。

## 候选版如何定版

Codex 负责首轮玩家页 UI、开放功能和核心流程测试，人工 QA 负责次轮经验与体验测试并作最终放行判断。先用 G、H 的独立记录逐项对照，区分首轮漏测、误判、环境缺口和次轮体验发现。同一候选版的旧样本定向回归有据可查，且 G、H 各自通过 S1–S4 后，即可封装团队内部 Skill。封装后由另一位成员从 Skill 入口试跑一单，再评估平台试点。

两道验收的逐项标准、证据要求、当前进度和评审记录格式见[团队内部 Skill 与 Agent 平台阶段验收](references/StageAcceptance.md)。

## 在另一台机器上验证

克隆仓库或拉取最新提交后，选用本机的玩家游戏入口和机器标识，为每款游戏新建独立运行目录。原始报告、截图和日志保存在执行测试的机器上，Git 只同步 `validation/ValidationSummary.md` 中的脱敏结果。比较不同玩法时，沿用同一 Prompt 版本，分别记录发现的功能、实际执行的用例和人工对照后发现的遗漏。

各游戏会话结束后，在保存运行记录的机器上使用[多样本测试汇总模板](prompts/ValidationSummarySession.md)。只需填写样本编号（例如 B、C），汇总会话会核对各轮结果，将脱敏统计和下一版 ReviewPrompt 的候选建议写入 `validation/ValidationSummary.md`，并将该文件的更新提交到公开的 `origin/main`。其他机器在 `main` 分支执行 `git pull --ff-only origin main` 即可获取共享汇总。

## 查阅资料和结果

| 用途 | 入口 |
|---|---|
| 核对官方规则、内部场景和历史拒审原因 | [审核依据](references/FacebookReviewGuidelines.md) · [测试清单](references/GameTestingChecklist.md) · [拒审案例](references/RejectionCases.md) |
| 查看匿名运行统计、人工反馈和待验证的规范改进 | [验证汇总](validation/ValidationSummary.md) |
| 查看规范基线和仓库变更 | [变更记录](CHANGELOG.md) |

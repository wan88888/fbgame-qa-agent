# Facebook Instant Games 提审前测试

**玩家页测试 V3.4.0** · **FB-Prebuild V1.7** · [玩家页操作手册](docs/testing/README.md) · [研发自检与周报](docs/prebuild/README.md) · [仓库维护](docs/maintenance/README.md) · [变更记录](CHANGELOG.md)

## 开始一次测试

在本项目的 Codex 会话中发送下方内容，填好三项即可。首次使用可以先发送 **检查测试环境**。

### 首轮测试

```text
帮我测一下这个游戏
游戏名称：<游戏名>
玩家入口：<玩家页链接，或写“已在 Chrome 打开”>
构建版本：<版本号>
```

原指令 **对以下新游戏执行提审前测试** 继续有效。只提供三项也默认首轮。请勿预先打开多款游戏。[同一账号串行](#同一-facebook-账号串行测试)，默认不限时，购买与广告受[账号保护](scripts/parallel.md#广告内购和异常保护)约束。

## 常用指令

| 目标 | 直接发给 Codex | 说明 |
|---|---|---|
| 批量登记与跟进 | 登记本周测试任务 · 查看今日待办 · 下一款测哪个游戏 | [看板 V2.0 使用示例](scripts/Tasks.md#任务排期与提审跟踪) |
| 提审排期 | 查看本周测试计划 · 查看延期风险 · 查看待回归游戏 · 查看待提审游戏 | [提审状态与推荐规则](scripts/Tasks.md#任务排期与提审跟踪) |
| QA 周报 | 生成本周测试周报 | 分列目标提审计划和实际登记轮次 |
| 统筹多款游戏 | 查看测试看板 · 更新测试看板 | [筛选风险、补测和回归](scripts/Tasks.md#多游戏测试管理看板) |
| 检查环境、查看任务 | 检查测试环境 · 查看测试任务 · 测到哪了？ | [任务与进度](scripts/Tasks.md) |
| 继续同一轮 | 继续测 · 查看游戏状态 · 下一步测什么？ | [恢复与回访](scripts/Scheduling.md) |
| 验收修复 | 帮我验收修复结果 · 回归测试验收缺陷清单 | [同样提供三项输入](docs/testing/README.md#修复回归) |
| 查结果、重新交付 | 查看测试报告 · 生成研发修复包 | [只打包已有记录](docs/testing/README.md#手动生成研发修复包) |
| 评估与复盘 | 查看自我评估 · 总结测试经验 · 汇总测试经验 | [复盘与改进](docs/testing/README.md#在日常测试中验证和改进) |
| 研发检查游戏源码 | 按 FB-Prebuild/AGENTS.md 只自检 | [在游戏工程使用](docs/prebuild/README.md) |
| 同步工具 | 检查自检工具同步状态 · 同步研发仓库自检工具到本地 · 同步自检工具到研发仓库 | [本地同步范围](scripts/PrebuildSync.md) |
| 研发和 QA 联合复盘 | 生成质量闭环报告 · 查看质量闭环 | [同包配对、修复复验与高频缺口](scripts/Quality.md) |
| 汇总报告 | 汇总研发自检周报 | [提交目录与统计](docs/prebuild/README.md#研发自检周报) |
| 检查仓库 | 检查 QA 仓库健康状态 · 对 QA 仓库执行完整回归验证 | [只读检查与本地回归](docs/maintenance/README.md) |

## 详细指南

- <a id="查看任务与进度"></a>**查看任务与进度** · [查看任务、续测和只读进度](docs/testing/README.md#查看任务与进度)
- <a id="智能调度与异常恢复"></a>**智能调度与异常恢复** · [回访、停点及中断后恢复](docs/testing/README.md#智能调度与异常恢复)
- <a id="可视化测试报告"></a>**可视化测试报告** · [查看测试总览、地图和证据](docs/testing/README.md#可视化测试报告)
- <a id="测试范围与结果"></a>**测试范围与结果** · [核对必检项、测试范围及结果](docs/testing/README.md#测试范围与结果)
- <a id="修复回归"></a>**修复回归** · [按原 BUG 编号专项回归](docs/testing/README.md#修复回归)
- <a id="同一-facebook-账号串行测试"></a>**同一 Facebook 账号串行测试** · [排队、广告、内购与账号保护](docs/testing/README.md#同一-facebook-账号串行测试)
- <a id="测试用时"></a>**测试用时** · [时限、推关与观察时间](docs/testing/README.md#测试用时)
- <a id="手动生成研发修复包"></a>**手动生成研发修复包** · [只打包已有记录，不启动游戏](docs/testing/README.md#手动生成研发修复包)
- <a id="游戏状态与动态规划"></a>**游戏状态与动态规划** · [查看游戏状态和待补分支](docs/testing/README.md#游戏状态与动态规划)
- <a id="持续进化"></a>**持续进化** · [策略选择与回退](docs/testing/README.md#持续进化)
- <a id="首轮自我评估"></a>**首轮自我评估** · [对照独立二测与比较版本](docs/testing/README.md#首轮自我评估)
- <a id="自动复盘"></a>**自动复盘** · [交付后复盘](docs/testing/README.md#自动复盘)
- <a id="测试经验长期记忆"></a>**测试经验长期记忆** · [检索、验证和维护通用经验](docs/testing/README.md#测试经验长期记忆)
- <a id="研发打包前自检"></a>**研发打包前自检** · [自检、复验、分发和同步](docs/prebuild/README.md#研发打包前自检)
- <a id="研发自检周报"></a>**研发自检周报** · [提交目录、周次与去重](docs/prebuild/README.md#研发自检周报)
- <a id="玩家页如何借鉴研发自检"></a>**玩家页如何借鉴研发自检** · [两轮独立测试后的对照](docs/testing/README.md#玩家页如何借鉴研发自检)
<a id="候选版如何定版"></a>
- <a id="在日常测试中验证和改进"></a>**在日常测试中验证和改进** · [单次总结与多款游戏汇总](docs/testing/README.md#在日常测试中验证和改进)

## Prompt 版本与归档

[归档目录](prompts/archive/)只保留两份文件。固定基线为 `ReviewPrompt.V1.0.0.md`，最新版为 `ReviewPrompt.<当前版本>.md`，版本号取自 `prompts/ReviewPrompt.md` 文件头。

- **查阅旧版。** 按测试登记的版本号匹配。当前版本读主文件，V1.0.0 读基线。其余版本通过[变更记录](CHANGELOG.md)的固定提交链接查阅。离线时可用 `git log --all --diff-filter=AM -- prompts/archive/ReviewPrompt.<版本号>.md` 查找提交，再用 `git show <提交号>:prompts/archive/ReviewPrompt.<版本号>.md` 读取。核实正文版本后再使用。缺少历史时标明缺口。
- **更新最新版。** 升版前确认旧快照可从 Git 原样取回，并将指向它的文档链接改为对应提交的永久链接。若旧版仅在本机使用过，先将原文保存在对应的本地运行目录，历史复盘优先读取该副本。保留基线，按新版本号将更新后的主文件原样复制为新快照，核对内容一致后移除被替换的旧快照。确认目录仅有基线和最新版。单独调整测试清单、机制场景或模板时沿用原版本。

## 查阅资料和结果

| 用途 | 入口 |
|---|---|
| 核对官方条款与常见拒审原因 | [审核依据](references/policies/FacebookReviewGuidelines.md) |
| 查找玩家页测试场景与团队历史检查项 | [测试清单](references/GameTestingChecklist.md) |
| 新游戏如何安排首次操作、关卡抽样和阻塞后的补测 | [新游戏首轮实测经验](references/GameTestingChecklist.md#新游戏首轮实测经验) |
| 查看匿名运行统计、人工反馈和待验证的规范改进 | [验证汇总](validation/ValidationSummary.md) |
| 查找脚本实现、模板与测试位置 | [核心目录与兼容入口](docs/maintenance/README.md#核心目录与兼容入口) |
| 查看规范基线和仓库变更 | [变更记录](CHANGELOG.md) |

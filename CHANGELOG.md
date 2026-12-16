# 变更记录

## V1.1.0-rc.6 候选版（2026-12-16）

- 新增独立指令“生成研发修复包”和“重新生成研发修复包”。复用现有首轮或回归记录与通用脚本，支持原对话和按运行信息定位，保留测试时自动打包流程。[使用示例](README.md#手动生成研发修复包) · [上一版归档](https://github.com/wan88888/fbgame-qa-agent/blob/effcb7e6bc36c19943278992965eaa05f28bf946/prompts/archive/ReviewPrompt.V1.1.0-rc.5.md)

## V1.1.0-rc.5 候选版（2026-12-16）

- 完整提审和专项回归在交付前调用[通用脚本](scripts/README.md)，生成离线 HTML、按编号归档的截图和 ZIP，校验后回填报告。同步 AGENTS、执行入口、清单和相关模板。[上一版归档](https://github.com/wan88888/fbgame-qa-agent/blob/effcb7e6bc36c19943278992965eaa05f28bf946/prompts/archive/ReviewPrompt.V1.1.0-rc.4.md)

## V1.1.0-rc.4 候选版（2026-12-16）

- 将[自动生成研发修复包](https://github.com/wan88888/fbgame-qa-agent/blob/effcb7e6bc36c19943278992965eaa05f28bf946/prompts/archive/ReviewPrompt.V1.1.0-rc.4.md#自动生成研发修复包)纳入完整提审与专项回归的交付步骤。两类测试均生成本地离线 HTML 和 ZIP，回归包逐号展示本轮结论和截图，对照可用的首轮证据。
- 同步执行说明、测试清单、任务登记、用例、缺陷清单和报告模板。新增打包校验及链接回填，保留三项输入和七份记录。[上一版归档](https://github.com/wan88888/fbgame-qa-agent/blob/effcb7e6bc36c19943278992965eaa05f28bf946/prompts/archive/ReviewPrompt.V1.1.0-rc.3.md)

## V1.1.0-rc.3 候选版（2026-12-16）

- 明确完整提审的逐页 UI 与控件检查、开放功能、核心流程和主流程覆盖要求。发现阻塞后继续其他可达路径，按 §9 核对实测结果与剩余缺口。
- 增加[关卡抽样原则](https://github.com/wan88888/fbgame-qa-agent/blob/effcb7e6bc36c19943278992965eaa05f28bf946/prompts/archive/ReviewPrompt.V1.1.0-rc.3.md#关卡抽样原则)，按待测目标决定是否继续推进。同步执行说明、测试清单、功能清单和报告模板。[上一版归档](https://github.com/wan88888/fbgame-qa-agent/blob/effcb7e6bc36c19943278992965eaa05f28bf946/prompts/archive/ReviewPrompt.V1.1.0-rc.2.md)

## V1.1.0-rc.2 候选版（2026-12-11）

- 将样本 G（同关道具领取）与 H（同局复活）实测通过的三步检查纳入[规范 §5.4](https://github.com/wan88888/fbgame-qa-agent/blob/effcb7e6bc36c19943278992965eaa05f28bf946/prompts/archive/ReviewPrompt.V1.1.0-rc.2.md#可重复领取的激励广告)：最后一次成功、下一次受限、换关或新局后首次奖励实际生效。每关每个道具 3 次只作经验参考，不作通用 FAIL 判据。日常入口统一为 `prompts/ReviewPrompt.md`。

## V1.1.0-rc.1 候选版（2026-12-09）

- 根据三个匿名样本的反馈细化历史缺陷回归、加载采样、窗口恢复及平台证据范围；补入无输入对照和奖励临界用例。[候选规范](https://github.com/wan88888/fbgame-qa-agent/blob/effcb7e6bc36c19943278992965eaa05f28bf946/prompts/archive/ReviewPrompt.V1.1.0-rc.1.md)
- 单款测试入口默认使用候选版。七份模板按实际版本归档，支持同版盲测和事后人工对照。验证状态为待实测。[验证安排](README.md#候选版如何定版)

## 未发布

- 2026-12-16 调整 [Prompt 归档规则](README.md#prompt-版本与归档)，只保留 V1.0.0 基线和最新版快照。历史候选版可通过各版本引用的固定提交查阅。
- 2026-12-16 补充[测试清单](references/GameTestingChecklist.md)的抽取和广告检查。用恰够一次的虚拟币连点核对扣发，集齐后重进复查。模拟断网后若广告仍播放，复核正常回流和未触发的异常分支是否分别判定。
- 2026-12-16 起，[总结测试经验](prompts/ValidationSummarySession.md#单次复盘)会将有实测依据的通用经验去重、脱敏后直接更新到清单、规范或模板，并记录实际改动。复验时用同一批证据连续复盘两次，确认第二次没有重复条目或额外升版。
- 补充跨机器使用说明和脱敏验证汇总，分别列出首轮探索与专项回归的覆盖情况。[验证汇总](validation/ValidationSummary.md)
- 公开资料使用匿名示例。Git 忽略规则覆盖本地运行目录、证据和 macOS Finder 元数据。

## V1.0.0 基线（2026-12-07）

- 初始提交 `2c2a06f` 收录提审前测试规范、七份任务与报告模板，以及官方审核规则、内部检查项和拒审案例参考。[V1.0.0 归档](prompts/archive/ReviewPrompt.V1.0.0.md) · [模板](templates/) · [参考资料](references/)

# 变更记录

## V1.1.0-rc.8 候选版（2026-12-16）

- [规范 §6](prompts/ReviewPrompt.md#6-执行与取证)和[测试用例](templates/TestCases.md)分开记录输入、可见反馈及业务结果。复验时用单帧缺少短时提示、同笔奖励混有其他收支的场景，确认结论只覆盖可证实的结果。上一版 V1.1.0-rc.7 尚未提交，已在本地复盘来源目录留存原文并核对哈希。
- [首轮清单](references/GameTestingChecklist.md#新游戏首轮实测经验)补充权益切换、恢复购买、同币种抽奖、多条件领奖和配对。复验时对照购买前后可用入口、有效订单与本地权益，逐笔核对抽奖收支，比较差一项与全部达标后的领取状态，并分别验证重复选择和正常配对。
- [报告人工复核栏](templates/TestReport.md#人工复核)区分覆盖遗漏、判定缺证和环境限制。用跨设备反馈和同构建记录分别核对适用范围及人工编号，避免用其他构建的修复回填首轮。

## V1.1.0-rc.7 候选版（2026-12-16）

- 细化[测试规范 §2、§5.1](prompts/ReviewPrompt.md)的访问阻塞和加载取证。用仅能定位标签的记录复核阻塞分类与有效导航次数。对照加载进度切换到启动画面、重试后可见原局及首次操作反馈的时刻，核验超时和恢复各自的判定。[上一版归档](https://github.com/wan88888/fbgame-qa-agent/blob/c09283b54194f2e0c78c81cecc67a8053c4b7a03/prompts/archive/ReviewPrompt.V1.1.0-rc.6.md)
- 补充[可串在同一局的检查](references/GameTestingChecklist.md#可串在同一局的检查)。复验时对照横幅出现后的返回操作、合法与非法落点、预览和入账分数、换牌后的回合归属、牌池归零后的终局。另对照提示有无目标、库存转扣游戏币及一次超过累计目标时的实际收支。
- 补强[测试清单 §5.4 内购](references/GameTestingChecklist.md)。商品不可用时，从不同入口或稍后重进对照同一商品，分别核实报价、确认页与授权测试交易结果。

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

- 2026-12-17 补充[测试清单 H03](references/GameTestingChecklist.md#团队历史回归检查)和[评级检查](references/GameTestingChecklist.md#可串在同一局的检查)。复验同关不同入口时，在重玩前对照成绩、解锁提示和续玩关号。用无成绩、部分和满级样本核对同色图标，区分辨识问题和记分错误。
- 2026-12-17 在[同局检查](references/GameTestingChecklist.md#可串在同一局的检查)补充按钮偏移、暂存转移和体力补充。复验布局变化后的中心与安全留白点击，对账换目标时的暂存数量及扩容来源，比较零体力各开局入口与临近上限的补充量。
- 2026-12-16 补充[测试清单 §5.1、§5.2](references/GameTestingChecklist.md)和[局内对照](references/GameTestingChecklist.md#可串在同一局的检查)。复验时分记主页出现与手动续玩，比较取消和完成指南后的存档，用错局核对提示理由，并把结算值对到同组统计。带已有计数切回上限，比较领取前后与重玩时的周期进度。按最终退出时点筛选未完播样本，分记失败计数与实际复活次数。
- 2026-12-16 补充[测试清单 §5.2 和 §5.6](references/GameTestingChecklist.md)的跨局提示与多语言无障碍检查。复验时先在上一局触发反馈，再核对新局首次判定前、成功、失败和重开后的提示与计数。切换语言后对照图标按钮的名称和实际操作产生的状态文本。
- 2026-12-16 补充[激励广告退出提示与剩余次数文案检查](references/GameTestingChecklist.md#可串在同一局的检查)。复验时分别在结束卡和提前退出时对照宿主提示、游戏反馈与实收，继续观看后按最终退出计一次结果。沿同一局核对剩余 2 次、1 次的单位词形和耗尽后的实际页面。
- 2026-12-16 补充[关卡计数、提示线与相邻控件检查](references/GameTestingChecklist.md#可串在同一局的检查)。复验时在标示次数用尽后尝试合法操作，对照通关与评级；带提示分别走结算弹窗和重置回首页，核对库存及残线；点计数区并松开，检查相邻按钮尺寸和误触。
- 2026-12-16 补充[首轮检查](references/GameTestingChecklist.md#新游戏首轮实测经验)。复验一次性奖励时逐项核对解锁前提和库存。分别在广告完播与提前关闭后检查可见退出、到账和首次操作，单独核算倍率增量。用一步撤销、超时续玩和资源自然回满，分别复核步数与次数、重玩收支与完成数、计时读数与实际补发。
- 2026-12-16 调整 [Prompt 归档规则](README.md#prompt-版本与归档)，只保留 V1.0.0 基线和最新版快照。历史候选版可通过各版本引用的固定提交查阅。
- 2026-12-16 补充[测试清单](references/GameTestingChecklist.md)的抽取和广告检查。用恰够一次的虚拟币连点核对扣发，集齐后重进复查。模拟断网后若广告仍播放，复核正常回流和未触发的异常分支是否分别判定。
- 2026-12-16 起，[总结测试经验](prompts/ValidationSummarySession.md#单次复盘)会将有实测依据的通用经验去重、脱敏后直接更新到清单、规范或模板，并记录实际改动。复验时用同一批证据连续复盘两次，确认第二次没有重复条目或额外升版。
- 补充跨机器使用说明和脱敏验证汇总，分别列出首轮探索与专项回归的覆盖情况。[验证汇总](validation/ValidationSummary.md)
- 公开资料使用匿名示例。Git 忽略规则覆盖本地运行目录、证据和 macOS Finder 元数据。

## V1.0.0 基线（2026-12-07）

- 初始提交 `2c2a06f` 收录提审前测试规范、七份任务与报告模板，以及官方审核规则、内部检查项和拒审案例参考。[V1.0.0 归档](prompts/archive/ReviewPrompt.V1.0.0.md) · [模板](templates/) · [参考资料](references/)

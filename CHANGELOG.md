# 变更记录

## V3.4.0（2026-12-29）

- 2027-01-01 [自检记录](skills/fb-prebuild/FB-Prebuild/AGENTS.md#记录格式)区分实测异常、静态直接违规与待核线索。真机证据索引按本轮场景和设备核对，外部待验须有明确去向。[QA 新增缺陷](templates/testing/BugList.md)按判错依据、关联失败用例和有效复现次数校验，排查线索与验收目标分列。补充[历史误报正反例](tests/prebuild/test_prebuild_evidence.py)。

- 2026-12-31 [FB-Prebuild 移动端与跨页面回归](skills/fb-prebuild/FB-Prebuild/PrebuildChecklist.md#移动端与跨页面回归)按本作支持范围验手势，分开核对输入释放与惯性、首击恢复与后续操作。移动端实测记录独立校验，允许说明未做的额外操作，拦截与通过结论冲突的模拟、缺真机及异常描述。沿用 15 场景和 106 项。

- 2026-12-30 合并研发[游戏名称一致性专项](skills/fb-prebuild/FB-Prebuild/PrebuildChecklist.md#游戏名称一致性专项)与 QA 历史复验、误报撤销、只读报告和补丁校验修复。共享清单增加 name_audit.py，共 13 项。旧版名称表可供历史复验，新报告保留三个阶段的实读记录。

- 2026-12-30 [FB-Prebuild 历史复验](skills/fb-prebuild/FB-Prebuild/AGENTS.md#只自检时自动复验历史缺陷)按现行依据重填预期和原因，支持有人工确认依据且三项实测通过的误报撤销。撤销保留原编号，排除在缺陷与修复统计之外。只读新问题可省略补丁方案和拟改文件。修正“无填充”等有效补丁描述被拒绝的问题。[仓库同步](scripts/PrebuildSync.md)默认不生成分发包。

- 2026-12-30 [QA 自检入口](skills/fb-prebuild/SKILL.md)和[分发包补充规则](scripts/PrebuildStandalone.md)沿用研发云存档判据。T10 核对上传确认与双向冷启动读档，并发风险单列，末次额度互斥仅按项目明确要求验收。通过入口文本测试复核，现有 ZIP 未重打包。

- 2026-12-30 增加[研发自检与 QA 质量闭环](scripts/Quality.md)。在双方独立定稿后按同包证据复核漏检、修复效果、首包质量和重复主题。新增本机复核单与离线报告，保留原有看板、周报和交付流程。

- 2026-12-30 [多游戏测试管理看板 V2.0](scripts/Tasks.md#任务排期与提审跟踪) 增加批量登记、今日待办、延期风险、提审状态、本周测试摘要和变更历史。任务排期与实际轮次分开，保留原查询、单轮调度、测试交付和串行保护。

- 2026-12-30 增加[多游戏测试管理看板](scripts/Tasks.md#多游戏测试管理看板)。按登记日期、构建、报告进度和风险筛选多轮测试，区分新增缺陷与原问题回归结果。保留原任务查询和单轮交付命令。补充看板数据、归档保护、离线筛选与跨年周次回归测试。

- 2026-12-30 [核心目录模块化](docs/maintenance/README.md#核心目录与兼容入口)。按职责拆分 QA 实现、记录与报告模板、参考资料和自动化测试。保留原命令、历史归档、团队校验基准和研发共享目录。增加跨目录调用、测试发现与首轮和回归记录链接校验。

- 2026-12-30 [仓库维护](docs/maintenance/README.md)增加健康检查、完整本地回归与分组汇总。按玩家页测试、研发自检和仓库维护整理文档入口，补充本地文件忽略规则。保留现有工作流、模板、归档位置和版本。

- 2026-12-30 [FB-Prebuild V1.7](skills/fb-prebuild/SKILL.md) 与研发目录对齐。保留 QA 独立入口、原脚本命令、分发包格式和玩家页工作流，双向同步按同名相对路径比对。

- 2026-12-30 [FB-Prebuild V1.7 双向同步](scripts/PrebuildSync.md)统一 12 份共享源码，接入音频、资源引用、双向冷启动、iOS 触控和历史回归检查。QA 分发包保留末次额度并发检查。按文件摘要预览本地变化，双方冲突停止写入。

- 2026-12-30 同步[默认精简交付](scripts/README.md#默认精简交付)。已验证修复只保留结论和追溯信息，截图在 HTML 内去重。按缺陷选择必要输入、失败样本及成功对照。保留本地原始证据、旧版包校验和原测试判据。

- [智能调度与异常恢复](scripts/Scheduling.md)按当前游戏的机会、证据、触发条件和等待判据重算候选。重复路径提示核实。专项仅按首轮原编号调度。
- 本轮断点保存最近状态、刷新、用例和异常，续测核对一致性。离线总览增加测试时间线与恢复统计。沿用原七份记录、同账号串行和人工核实要求。
- [V3.3.0 规范快照](https://github.com/wan88888/fbgame-qa-agent/blob/522f45c4c9f246d4e5afefd7a7a1042b5ba7a13a/prompts/archive/ReviewPrompt.V3.3.0.md) 的 SHA-256 为 `a9e730bd37c666156c13b8c3f2271658b9c9065b9a06876db387b04f87a45471`。

## V3.3.0（2026-12-29）

- [可视化测试报告](scripts/Overview.md)随正常交付生成，支持按编号和状态检索、证据放大及打印。独立生成总览只读本轮相关记录，保留原七份记录及研发包。
- 首轮按 T01–T15、TC 和实见跳转展示覆盖与缺口。专项按原编号展示四类结果和两轮证据，新增单列。阶段性交付保留范围与限制。
- [V3.2.0 规范快照](https://github.com/wan88888/fbgame-qa-agent/blob/da6a9425e3c7f5ff616ebbdbe0c1784212f17bd2/prompts/archive/ReviewPrompt.V3.2.0.md) 的 SHA-256 为 `05b11e7d280a3ac46dd0a8fd2fe988773758ab3c220ae921e582d9ad2aeee105`。

## V3.2.0（2026-12-29）

- [易用性与任务管理](scripts/Tasks.md)支持常用自然说法、帮助菜单、独立环境自检和本地任务筛选。首页优先展示首轮、进度与续测入口。
- 进度卡分列首轮判定、功能路径和证据缺口。专项按原编号核对。遇阻提示影响和恢复条件，跨会话按登记唯一定位原轮。继续沿用三项输入、七份记录及原账号保护。
- [V3.1.0 规范快照](https://github.com/wan88888/fbgame-qa-agent/blob/baa194cb66da8a6ce3328b96b4bcfc0aa44edd4b/prompts/archive/ReviewPrompt.V3.1.0.md) 的 SHA-256 为 `73e9c230ea6dc8b718744b801410cfca31fc611b557f973f2033d5990203c96a`。

## V3.1.0（2026-12-29）

- [游戏状态与动态规划](scripts/GameState.md)复用首轮功能表和用例表，按实见页面、动作和条件整理路径。支持查看最近状态，导出 JSON 和 Mermaid。用相邻资源读数比对预期净变化，结果未知时停止输入。
- [探索与恢复](scripts/README.md#游戏状态与动态规划)按当前停点、解锁门槛和回访时间重算先后。相同条件有依据时复用，变更入口和前置时保留独立路径。续测核对原轮身份及两类刷新。专项仍按原编号，保留账号保护和七份记录。
- 用隔离样本验证断点恢复、身份冲突、缺读数、重复路径、异常收支、回访条件和复盘脱敏。已登记路径不能代替团队必检、实测证据或放行判断。
- [V3.0.0 规范快照](https://github.com/wan88888/fbgame-qa-agent/blob/f885275d025ccbfb35263fa8949631c52b1d09e2/prompts/archive/ReviewPrompt.V3.0.0.md) 的 SHA-256 为 `a2dafc402945e7d8c48d7d8386a576ab9d9e00c6ad0c6eb7b46963a0b5b6f2a5`。

## V3.0.0（2026-12-29）

- [首轮探索](scripts/Strategy.md#本轮如何规划)结合本轮功能、停点和证据缺口给出下一步。实测后沿用原表重算，已受阻的入口先核实恢复条件。专项回归保留原范围。
- 完整人工对照后，从有同类依据且尚未实测的场景遗漏提出[排序候选](scripts/Strategy.md#从复盘到试用)。明确试用后独立配对，核对同类漏测、提前命中、误报、严重漏报和受阻项。经验证并按用户指令采用或回退，仅影响本机新首轮。
- 隔离样本验证盲测、证据更正、同级排序、独立配对、试验退步、采用和回退。保留三项输入、七份记录、团队必检、账号保护和人工放行。实际改善须用独立游戏样本验证。
- [V2.6.0 规范快照](https://github.com/wan88888/fbgame-qa-agent/blob/be845fc9f9c7e4accf89d716eeda40e7cf5f34c3/prompts/archive/ReviewPrompt.V2.6.0.md) 的 SHA-256 为 `addc7c81c96b97485e126365d9c702fc38828ee1a69ad7a743b080fdbe66c7e3`。

## V2.6.0（2026-12-29）

- [首轮自我评估](scripts/README.md#首轮自我评估)随完整人工对照核算缺陷与功能漏测率、误报率和严重漏报数。反馈纠正后按原轮重算，部分对照和专项回归不混入。
- 增加只读的[多轮评估](scripts/review_evaluation.py)，按版本及可比条件统计检出率、用时、策略命中和同类重复漏测。核实配对后计算版本差值。保留盲测隔离、账号保护和人工放行。
- 用隔离记录验证分母、去重、零缺陷、反馈纠正、分组、配对、同类问题和脱敏。结果用于验证计算方法，实际版本差异仍需同条件独立样本。
- [V2.5.0 规范快照](https://github.com/wan88888/fbgame-qa-agent/blob/2f5b4fdc0cb8fb1eeccadf1f32b24f82771a57cf/prompts/archive/ReviewPrompt.V2.5.0.md) 的 SHA-256 为 `f0d4f928c765ae17ce19882cab0b757bbeb4c3b42c93249434e3af01bc2ae8dd`。

## V2.5.0（2026-12-29）

- 测试交付在修复包校验后[自动复盘](scripts/README.md#自动复盘)，将覆盖缺口、正常对照、关联经验和复验建议写入本轮 PromptValidation。阶段性不计入完整首轮，补测更新同一轮。专项回归按原编号分列未解决项。独立生成修复包保留原行为。
- 双方独立定稿后收到人工二测反馈，按同条件去重，记录漏报主因与下一步，重算本机经验统计。部分反馈不推算整体检出率。通用规则仍按[单次复盘](prompts/ValidationSummarySession.md#单次复盘)维护。
- 使用隔离样本验证自动交付、同轮补测、零新增、部分及完整反馈、人工纠正、专项回归、打包失败和手写记录保护。保留原账号保护、团队必检和人工放行要求。
- [V2.4.0 规范快照](https://github.com/wan88888/fbgame-qa-agent/blob/ab48254c11ceed99d3700a52b216f1b4b90468f9/prompts/archive/ReviewPrompt.V2.4.0.md) 的 SHA-256 为 `d594fd9e15d9836eaabcc383e9df0da340b6691d8c0e2dd39d41555af1daf230`。

## V2.4.0（2026-12-29）

- [长期记忆](scripts/ExperienceMemory.md)接入六类共 47 条通用方法。首次可安全停顿、机制变化和收尾时按本轮信号检索。只展示启用项，按机会和匹配程度排序。关联 EXP 编号沿用原 TC，不增加必检或测试输入。专项仅按原缺陷标题与模块检索。
- [复盘统计](scripts/ExperienceMemory.md#复盘统计)沿用人工缺陷对照结果，按本轮实测、确认命中、误报和待核编号分别计数。用隔离样本验证新增方法跨轮检索、盲测隔离、同轮纠正与多轮去重。保留原账号保护、独立打包和人工放行流程。
- [V2.3.3 规范快照](https://github.com/wan88888/fbgame-qa-agent/blob/b5649a0b89697f4efa4c66b44e6e6b9b32bc8c3a/prompts/archive/ReviewPrompt.V2.3.3.md) 的 SHA-256 为 `031f36f330741b48df66de641eaa5b461dd09a2bf0f8c8f26f4b9f377c2ad5f8`。

## V2.3.3（2026-12-29）

- [同账号单游戏串行](scripts/parallel.md)覆盖完整首轮、回归和补测。开页前排队，确认退出后交接。会话中断或超时保留占用，按原轮恢复。用三个本地进程验证整轮独占、顺序、取消和过期恢复。
- [账号保护](prompts/ReviewPrompt.md#账号级广告内购和异常保护)对主动广告、支付面板和测试订单分别计数。先登记后操作，非预期连续异常和未知结果暂停相关测试，明确账号限制停止实测。用模拟时钟和跨轮记录核对预算、人工复核与未决交易。保留原三项输入、团队必检、独立打包和研发自检流程。
- [V2.3.2 规范快照](https://github.com/wan88888/fbgame-qa-agent/blob/28cbe7af8c22eceb25d6f997bc31e85656e98f9a/prompts/archive/ReviewPrompt.V2.3.2.md) 的 SHA-256 为 `1ae01d9a90754cd6413fd9236580babfd30109f1a15050c44736f86fc59d66db`。

## V2.3.2（2026-12-19）

- 首轮、回归和补测增加[内购选品与插屏保护](prompts/ReviewPrompt.md#内购选品与插屏保护)。Remove Ads 及含去广告的订阅、礼包、试用、首购赠品不得购买或激活。保留 H12 单独核价和 H06 插屏实测要求。
- 获准的无真实扣款测试交易每轮仅选一款明确可复购、不影响广告的消耗品，最多确认一笔。核对商品附赠和全店首购规则，续测先查登记。用纯金币包、附免广告礼包、全店首购去广告、仅有订阅、续测已提交等场景复核。
- V2.3.1 尚未提交，原规范保存在本机 `validation/V2.3.1/ReviewPrompt.V2.3.1.md`，SHA-256 为 `7f67502e90b2383f7b9c305310e2ef24daaec4703ed155d5d8a7ad1c52b60e65`。

## V2.3.1（2026-12-19）

- 从研发通用 Checklist V1.3 提炼[玩家可见的场景](references/exploration/README.md#按玩家信号选场景)。按机制选读，优先复用同局、同条件的对照，D 编号仅用于追溯。首轮不看本游戏研发自检明细。
- 增加[页面切换与恢复](references/exploration/lifecycle.md)和[限次与冷却](references/exploration/limits.md)。检查旧状态影响新局、同一动作多次响应、跨入口差异和满额与冷却同时生效。保留 T01–T15、H01–H13 的独立判据及原放行要求。
- 区分可见错误、归因待核、外部证据缺失和体验建议。首轮与人工二测定稿后才做[研发与玩家页双向复盘](references/checklists/StageAcceptance.md#研发与玩家页双向复盘)，不混入人工对照统计。
- 沿用 Computer Use 直接操作、本地排队、等待及刷新规则、七份记录和原修复包流程。未新增浏览器自动化脚本或付费 API。
- [V2.3.0 规范快照](https://github.com/wan88888/fbgame-qa-agent/blob/a5ab32e21158d6b9777d3b80d59cb622798a8f4f/prompts/archive/ReviewPrompt.V2.3.0.md) 的 SHA-256 为 `9ac22c7495fad7f03f3844a98cbb67d1bca69c9b63cf7384fd0c53ac2c3c1a8e`。

## V2.3.0（2026-12-19）

- [测试入口](prompts/GameTestSession.md#执行要求)分开完整首轮和专项回归。共用登记、计时、取证与交付。三项输入、七份记录、T01–T15、H01–H13 和原修复包流程不变。
- [首轮探索](prompts/ReviewPrompt.md#首轮主动探索)从共用资源、进度和结算条件推导风险。按正常对照改变一个条件，追查跨入口差异、最终可用性及弹窗关闭后的操作。收尾从画面反查遗漏，从 PASS 反查证据。
- [专项回归](prompts/ReviewPrompt.md#专项回归验收)逐号核实故障触发、正常对照和相邻路径。增强[本地查漏](scripts/README.md#本轮探索线索)，提示 PASS 缺结果或证据、正常对照待核及修复结论关联的用例缺口。只读提示，不改判定。
- [同窗三会话](scripts/parallel.md#特殊场景)明确连续观察、快速点击、失焦和长等待的处理。沿用 Computer Use 直接操作和本地排队，无新增浏览器脚本或付费 API。保留默认不限时、等待与刷新规则。
- [V2.2.2 规范快照](https://github.com/wan88888/fbgame-qa-agent/blob/0fa11290a2ef8955cf09b63a42a5403d227d15cf/prompts/archive/ReviewPrompt.V2.2.2.md) 的 SHA-256 为 `335877509e3a95510577a5b6c55c6f809267ca65d74df874d4a19294a6c1468d`。

## V2.2.2（2026-12-18）

- 增加[最短有效观察时间](prompts/ReviewPrompt.md#最短有效观察时间)。秒级倒计时每个场景通常观察 5–10 秒，疑似停滞时延至总计 10–15 秒。按钮、广告后首击和奖励按实际结果及时结束观察。首轮与回归区分取证耗时和必要的时间触发条件。
- 首轮、专项回归和同轮补测继续默认不限总时间。新增[长时间等待决策](prompts/ReviewPrompt.md#长时间等待决策)，按 30 秒、90 秒和 3 分钟安排观察、穿插测试和回访。仅剩长等待时默认记录缺口并交付，保留用户明确要求和必要观察判据。
- 分开记录计时显示与到期发放。原缺陷涉及到期结果时，缺少有效样本仍记阻塞。同步更新执行说明、清单、用例和报告模板，团队必检项及放行要求不变。
- [V2.2.1 规范快照](https://github.com/wan88888/fbgame-qa-agent/blob/eab29a6488158088f94039c7ebb6ef5af46f921b/prompts/archive/ReviewPrompt.V2.2.1.md) 的 SHA-256 为 `529de1acec86c19f8fcea355fa92a099eb0aa57e852357f4fb8cb5ecf0ef4c10`。

## V2.2.1（2026-12-18）

- ChatGPT 通过 Computer Use 直接观察、取证和操作 Chrome。移除原会话和画面分析模块，仅保留 [tab_leases.mjs](scripts/tab_leases.mjs) 本地排队、标签与运行目录互斥和交接。三个会话按[同窗三标签](scripts/parallel.md)操作，不增加付费 API。
- [首轮和回归](prompts/ReviewPrompt.md#测试时限)默认不限时，取消额外解锁推关的默认时长上限，保留实际用时、用例观察判据、刷新次数及短时独占保护。用户明确设限时保留指定时长。
- 保留主动探索、T01–T15、H01–H13 和原研发修复包流程。回归时 [explore](scripts/README.md#本轮探索线索) 逐号列出漏项、重复、异常编号及待回访阻塞项，支持同轮续测。
- [V2.2.0 规范快照](https://github.com/wan88888/fbgame-qa-agent/blob/61c94bb35abb80ab22c9802af54b5196fea93a5b/prompts/archive/ReviewPrompt.V2.2.0.md) 的 SHA-256 为 `60ac63c8240c94c11455255f8dc05a1b3585a2ded099bc436c9f15812feb40e8`。

## V2.2.0（2026-12-17）

- 游戏决策和页面操作由 ChatGPT（Codex）通过获准的桌面工具完成。[会话模块](https://github.com/wan88888/fbgame-qa-agent/blob/61c94bb35abb80ab22c9802af54b5196fea93a5b/scripts/tab_session.mjs)只接收状态及局部画面数据，移除页面控制接口、浏览器句柄、后台输入和操作重放。局部画面分析按采样耗时调整建议帧数。
- [同窗三标签](scripts/parallel.md)共用项目下的本地登记表，前台按申请顺序轮换。核对切换前后的身份、焦点、位置和可见画面，核对结果与实际操作分开统计。升级前结束旧版会话。三进程模拟结果不能替代三个真实桌面会话验收。
- [主动探索](references/exploration/README.md#游戏状态图)复用功能和用例表，按状态变化选一次性机会、临界点和跨入口对照。[explore](scripts/README.md#本轮探索线索)只列当前轮次的缺口，专项回归不扩大范围。团队必检、历史拒审、刷新、时限及修复包流程不变，无新增付费 API。
- V2.1.1 未提交且无正式运行目录，原规范已在本机 `validation/V2.1.1/ReviewPrompt.V2.1.1.md` 留存，SHA-256 为 `a02c1f802966a001c6c83c49490a1e67a50f57da975c679ce792ea68ccafc1ce`。

## V2.1.1（2026-12-17）

- [前台交接](scripts/parallel.md#前台交接)只允许原有同伴在短时授权内接手。正常退出、超时、中断、原页被重新激活及地址改变分别验证。纯观察不再阻塞输入，普通点击合并相邻检查。
- 输入前核对兼容 Facebook 通知计数，拒绝未知焦点、遮挡、黑白屏及过期画面。按模拟页的通知、移动和黑屏开关验证，重定位后再输入。三个进程竞争与模拟测试不能替代三真实会话验证。
- [开测登记](scripts/README.md#开测登记)分别记录本地与桌面自检。按[降级规则](scripts/parallel.md#环境限制与降级)验证增强、单帧、只观察与阻塞，不改变测试时限、放行标准和原修复包流程。
- 上一版 V2.1.0 未提交且无正式运行目录，原文已在本机 `validation/V2.1.0/ReviewPrompt.V2.1.0.md` 留存，SHA-256 为 `b3ca2925fa6f0be06bc1cb610625d1ae2976851c5237d2e809478c17dcb7098f`。

## V2.1.0（2026-12-17）

- [同窗三标签协作](scripts/parallel.md)按标签和运行目录登记，区分并行观察、可逆单击与前台独占。验证三进程争用、过期恢复、焦点和布局变化、同标签重复绑定。沿用原三项输入和时限。[上一版 V2.0.0](https://github.com/wan88888/fbgame-qa-agent/blob/5e079fb674015b6a7a70d076791a187543e792df/prompts/archive/ReviewPrompt.V2.0.0.md)
- 标签操作结合短时采样、控件缓存复核和无进展提示。画面分析筛选变化前后帧，黑白屏、重复场景、静止及采样缺口均待复核。用本地三色页面验证截图归属、短暂黑屏、互斥与解除。真实平台三会话的并发效果仍待实测。
- 统计脚本汇总本轮并行采样、争用与中断，不改 TC、T、H 判定。复验时间、刷新、窗口、放行、原始证据和研发修复包流程。全部增强处理在本机完成。

## V2.0.0（2026-12-17）

- [首轮主动探索](prompts/ReviewPrompt.md#首轮主动探索)从第一局结合高影响风险做正常对照和现场变化。按[玩法与机制](references/exploration/README.md)选读，保留一次性机会。用末步达标、复活后再次失败和跨入口领奖检查是否记录对照、最终读数与缺证。保留时限、刷新、推关、T01–T15、H01–H13、放行和修复包流程。[上一版 rc.13](https://github.com/wan88888/fbgame-qa-agent/blob/b8b3aafe4bbcd19ebe897ea55c8169277a5cc207/prompts/archive/ReviewPrompt.V1.1.0-rc.13.md)
- [登记与计数](scripts/README.md#开测登记)复用最初读钟值、七份模板和首轮来源。[用例表](templates/testing/TestCases.md)改为每个判定一行，记录来源。用首轮、短时限、回归、缺行和重复编号复验，检查脚本不改原记录，首轮和回归包仍能生成。
- [人工缺陷对照](references/checklists/StageAcceptance.md#首轮缺陷对照)增加漏报归因、有效率、检出率与效率核算。用部分反馈、条件不同、零缺陷和多个编号同义的样本复验。实际提升幅度待独立对照。

## V1.1.0-rc.13 候选版（2026-12-17）

- 固定[团队提审前必检清单](references/GameTestingChecklist.md#团队提审前必检清单) T01–T15。完整首轮逐项取证，[检查表](templates/testing/ReviewChecklist.md)与[报告](templates/testing/TestReport.md)单列结果，按规范 §10 判定。历史 H 编号继续可查，相同场景共用 TC。复验时对照无排行榜、缺少 iOS 真机、已确认无广告领道具冷却三种情况，分别记录有据 N/A、BLOCKED、FAIL，检查阶段性报告也有 15 项。[上一版 rc.12](https://github.com/wan88888/fbgame-qa-agent/blob/19dbfdcc311150fa28ae6f761162f6a997768d2d/prompts/archive/ReviewPrompt.V1.1.0-rc.12.md)
- [复盘保护规则](prompts/ValidationSummarySession.md#团队必检项保护规则)要求总结、汇总及精简前后核对必检项。用已有经验和冲突案例复验，检查原文、编号、逐项记录和放行条件保持不变，新增方法只记录一次。

## V1.1.0-rc.12 候选版（2026-12-17）

- 新增[故障恢复性刷新](prompts/ReviewPrompt.md#故障恢复性刷新)。首次进入或持久化测试刷新后，加载进度持续为 0% 超过 30 秒且无法操作时，由 Codex 在原标签自动刷新，每轮最多一次。同步执行入口、检查清单、用例及报告模板。复验恰好 30 秒、进度已变化、首次加载直接恢复、测试刷新后恢复和再次卡住五种情况，核对触发条件、两类次数及停点。上一版 rc.11 未提交，已在本地复盘来源目录留存并核对原文。

## V1.1.0-rc.11 候选版（2026-12-17）

- [页面刷新规则](prompts/ReviewPrompt.md#页面刷新规则)改为首轮与回归默认零刷新，仅为存档、资源或权益持久化验证合并刷新一次。同步执行入口、测试清单及报告模板。复验无持久化需求时记录 0 次，多个保存目标共用 1 次，超时或广告遮挡时不补刷。上一版 rc.10 未提交，已在本地复盘来源目录留存并核对原文。

## V1.1.0-rc.10 候选版（2026-12-17）

- 新增[加载异常归因](prompts/ReviewPrompt.md#加载异常归因)，同步审核索引、[通用检查清单](references/GameTestingChecklist.md)、用例、报告与缺陷模板。用宿主 0% 后重试恢复、普通玩家持续无法进入、游戏初始化错误三种情形，分别复核计时、放行建议和是否新增游戏缺陷。检查零新增时报告及修复包仍说明待核风险。上一版 rc.9 未提交，原文已在本地复盘来源目录留存并核对哈希。
- 规范 §5.4、§5.8 补充广告会话和调试开关的对照条件。分别复核重启前后的广告退出、撤罩后首次操作，以及测试身份与普通玩家的入口可达性。

## V1.1.0-rc.9 候选版（2026-12-17）

- [测试时限](prompts/ReviewPrompt.md#测试时限)覆盖准备至打包复核。首轮 30 分钟、专项回归 15 分钟，最晚分别在第 25、10 分钟收尾。用户可指定深度测试总时长。[上一版归档](https://github.com/wan88888/fbgame-qa-agent/blob/271e3ab646b65b53870f65687621b8682a798c7f/prompts/archive/ReviewPrompt.V1.1.0-rc.8.md)
- [关卡抽样](prompts/ReviewPrompt.md#关卡抽样原则)优先已开放功能，同类原则上抽测 2–3 关，额外解锁推关合计最多 5 分钟。同步执行入口、清单和模板。复验长局、跨目标累计、回归未及验证及提前完成时的计时、判定和阶段性交付。

## V1.1.0-rc.8 候选版（2026-12-16）

- [规范 §6](prompts/ReviewPrompt.md#6-执行与取证)和[测试用例](templates/testing/TestCases.md)分开记录输入、可见反馈及业务结果。复验时用单帧缺少短时提示、同笔奖励混有其他收支的场景，确认结论只覆盖可证实的结果。上一版 V1.1.0-rc.7 尚未提交，已在本地复盘来源目录留存原文并核对哈希。
- [首轮清单](references/GameTestingChecklist.md#新游戏首轮实测经验)补充权益切换、恢复购买、同币种抽奖、多条件领奖和配对。复验时对照购买前后可用入口、有效订单与本地权益，逐笔核对抽奖收支，比较差一项与全部达标后的领取状态，并分别验证重复选择和正常配对。
- [报告人工复核栏](templates/testing/TestReport.md#人工复核)区分覆盖遗漏、判定缺证和环境限制。用跨设备反馈和同构建记录分别核对适用范围及人工编号，避免用其他构建的修复回填首轮。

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
- 单款测试入口默认使用候选版。七份模板按实际版本归档，支持同版盲测和事后人工对照。验证状态为待实测。[验证安排](https://github.com/wan88888/fbgame-qa-agent/blob/b8b3aafe4bbcd19ebe897ea55c8169277a5cc207/README.md#候选版如何定版)

## 未发布

- 2026-12-21 [FB-Prebuild V1.7](skills/fb-prebuild/FB-Prebuild/README.md#手动修复后怎么复验) 沿用“只自检”。自动关联同一游戏的未关闭问题，保留原编号和修前证据。按研发变更依据、原触发、正常对照与相邻路径的只读复验结果更新状态，再做完整自检。[周报](scripts/PrebuildWeekly.md) 兼容 V1.6，单列无法复验，缺证不销项。

- 2026-12-19 [FB-Prebuild V1.6 自动命名](skills/fb-prebuild/FB-Prebuild/README.md#每周交报告) 新增按游戏、构建、日期和本地轮次命名的 HTML 与 Markdown 提交文件。保留原始报告文件名，周报按内容去重，游戏包检查覆盖新文件名。

- 2026-12-19 修订 [FB-Prebuild V1.6](skills/fb-prebuild/FB-Prebuild/README.md) 试用包。交测结论核对候选 ZIP 实际 SHA-256，指定修复先核实原记录与未关闭编号且不允许整包放行。自检报告规范化日期，周报兼容旧中文日期。保留 106 个检查编号、原提示词和工具目录。

- 2026-12-19 新增[研发自检周报](scripts/PrebuildWeekly.md)。汇总 V1.6 报告的游戏耗时、问题明细、修复状态和跨游戏重复检查项，保留重复报告、缺计时和状态冲突的处理记录。独立生成本地 HTML 和 JSON，沿用原研发工具包。

- 2026-12-19 [研发自检 V1.6](skills/fb-prebuild/FB-Prebuild/PrebuildChecklist.md#实际耗时与范围) 改为默认只自检，研发可看报告后点名修复。报告按阶段记录自检、修复、复验和生成报告的实际用时，区分执行、暂停、未执行和未计时，保留原始计时记录及历史报告。

- 2026-12-19 [研发自检 V1.5](skills/fb-prebuild/FB-Prebuild/PrebuildChecklist.md#修复问题明细与影响范围) 固定分发目录 `FB-Prebuild/`，增加[三条短指令](skills/fb-prebuild/FB-Prebuild/README.md)、修复前后对照、直接与间接影响、回归风险和 QA 补验步骤。[报告工具](scripts/README.md#研发自检工具包与报告)从同一记录生成 Markdown 明细、QA 重点回归和离线 HTML。保留 106 个检查编号、首包判据和独立测试流程。

- 2026-12-19 [研发自检 V1.4](skills/fb-prebuild/FB-Prebuild/PrebuildChecklist.md#高频问题专项必检) 与[报告模板](skills/fb-prebuild/FB-Prebuild/PrebuildReport.template.md)新增 F01–F18 高频专项。F17 禁止包名及游戏名含半角和全角感叹号，F18 对照包名、启动页、加载页、首页等全部名称。复用 D02 证据，用同名含感叹号、大小写和空格差异验证两个独立判断。已有有效限次、频控、恢复购买和音乐暂停逻辑保留，建议值仅用于机制缺失时。同账号多端同步独立验收。全量查玩家可见版本号、游戏自绘 Toast 和含订阅项的页面。固定检查和放行要求不变。复用 D 步骤，分别核对跨端末次领取与超限、两轮插页、广告与暂停交错、商品不可售提示及恢复权益。复验专项逐号关联、例外记录与缺口交接。
- 2026-12-19 [研发自检 V1.3](skills/fb-prebuild/FB-Prebuild/PrebuildChecklist.md) 将首包检查提前到首次上传之前。新增工程识别、公共模块、Cocos Creator 专项、组合用例、修改边界、首包判定与每周效率复盘，修正研发清单 T15 的重复字样。保留原逐号记录和 QA 放行标准。[只读 ZIP 检查](scripts/README.md#首个游戏上传包检查)核验入口、配置、完整性和已测目录差异。用 `python3 -B tests/test_game_zip.py` 复验正常、错包和待核场景。实际节省工时、首包免返工率和源码修复效果待真实项目验证。
- 2026-12-19 [研发打包前自检清单 V1.2](skills/fb-prebuild/FB-Prebuild/PrebuildChecklist.md) 按 [Meta 发布清单](references/policies/FacebookReviewGuidelines.md#官方发布前检查表)逐项登记 L1–L6，补齐 30 项的阶段、责任方、AI 检查和人工证据。复验首次送审待审批、无内购、缺移动浏览器实测和发布包残留调试日志，核对状态归属及同构建证据复用。
- 2026-12-19 [研发打包前自检清单 V1.1](skills/fb-prebuild/FB-Prebuild/PrebuildChecklist.md) 与 [README 入口](README.md#研发打包前自检)。固定逐号登记 T01–T15、H01–H13，把人工 BugList 同类场景合入原 D01–D30。补充异常结算后奖杯、解锁承诺、平台弹窗、自动提示、资源和运营核验。复验无填充时引用同一份证据分别判定 T06、H07，核对 H06 的道具使用次数、广告展示频率与 T14、T15 独立记录。玩家端规范及放行要求不变，源码修复效果待项目试跑。
- 2026-12-17 补强[历史拒审检查](references/GameTestingChecklist.md#团队历史回归检查)。复验 H01 同名但含感叹号、H03 结算卡死后重启核对奖杯和成绩、H06 洗牌与提示限用及普通广告与插屏展示频率、H11 输入前的分享草稿来源。首轮按功能关联 H 编号，复用已有用例。
- 2026-12-17 将 H01–H13 纳入[复盘保护](prompts/ValidationSummarySession.md#团队必检项保护规则)。改前和交付前校验两组原文、编号与必检模板。用副本删掉 H06 的一个分支、弱化 H11 判据或新增保护区外的方法，确认[校验脚本](scripts/check_team_checks.py)能识别前两种改动并允许后一种。

- 2026-12-17 补充[测试清单 §5.2、§5.4、§5.6](references/GameTestingChecklist.md)和[同局检查](references/GameTestingChecklist.md#可串在同一局的检查)。复验时用宽字符昵称检查相邻按钮，用调整前后跨过原最佳值的成绩核对榜单。对只列权益的商品逐笔核对币数与同期成就。分别检查试用次数与局内重开次数，比较检查点前后失败入口和复活位置。

- 2026-12-17 补充[启动与加载](references/GameTestingChecklist.md)和[同局检查](references/GameTestingChecklist.md#可串在同一局的检查)。复验时分记标签选中与页面可见性，对照双方装扮和胜方形象、满级前后的升级建议及结算单位词形。静置得分核对事件归属，复活再结算核对最终余额。

- 2026-12-17 补充[测试清单 §5.2、§5.6](references/GameTestingChecklist.md)。重看教程后对照首页推荐关、实际续玩和原关记录。用破纪录后的一次较差成绩检查最佳值及提示。切换连写文字后重进页面，对照同一词的字形。
- 2026-12-17 补充[同局检查](references/GameTestingChecklist.md#可串在同一局的检查)。复验自动开奖时对照最终落点与到账，重试时用关卡累计奖励增量核对余额。手动存点先验证复位再撤销，限时复活分别核对超时、取消和续玩后的输入。

- 2026-12-17 补充[同局检查](references/GameTestingChecklist.md#可串在同一局的检查)的结算缺失计数与静音对照。复验时排除未到达终点的失败局，返回后先查进度和余额。静音先在同局重开设置，再复用已有重进样本核对开关值，单独确认实际声音。

- 2026-12-17 在[测试清单 §5.2](references/GameTestingChecklist.md)补充局内选关和分组计数。复验时对照取消、选回同关与切关后重进的提示和进度，用含未满组的结算分别核对完整组数与显示单位。
- 2026-12-17 在[可串在同一局的检查](references/GameTestingChecklist.md#可串在同一局的检查)补充免费试用，并扩展累计任务超额检查。复验时逐步对照试用、取消或无目标、正式使用后的库存与效果。末档转为循环奖励时，用稳定余量核算下一次达标的进度和实收。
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

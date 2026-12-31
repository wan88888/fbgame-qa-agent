# QA 仓库维护

[常用指令](../../README.md) · [测试与交付](../testing/README.md) · [研发工具与周报](../prebuild/README.md) · [Prompt 版本与归档](../../README.md#prompt-版本与归档)

在 QA 项目中发出指令，或在 QA 仓库根目录运行下表中的命令。两项均只使用本机资源，不启动或恢复玩家任务，不同步文件，不变更 Git 索引或发送报告。

| 直接发送 | 等效命令 | 使用时机 |
|---|---|---|
| 检查 QA 仓库健康状态 | `python3 -B scripts/qa_repo.py health` | 日常查看目录、版本、引用、同步和分发包，只输出终端摘要 |
| 对 QA 仓库执行完整回归验证 | `python3 -B scripts/qa_repo.py regression` | 修改规范、目录、脚本或准备发布后，执行健康检查和全套本地自动化测试，保存本次汇总 |

“检查测试环境”继续使用 [doctor](../../scripts/Tasks.md#指令分流)，只判断开测所需的本机环境。“回归测试验收缺陷清单”仍在指定游戏的玩家入口按原 BUG 编号执行。

## 核心目录与兼容入口

原有自然语言指令和命令行参数保持不变。以 `python3 -B scripts/review_run.py start …` 为例，命令从原位置进入，由 [测试模块](../../scripts/testing/review_run.py) 分发到 [登记](../../scripts/testing/registration.py) 和 [环境检查](../../scripts/testing/preflight.py)。修改业务逻辑时编辑下表中的实现。跨模块复用代码时直接导入对应模块。

| 工作内容 | 维护位置 |
|---|---|
| 开测、续测、任务、状态与进度 | [testing](../../scripts/testing/) 中的 [记录解析](../../scripts/testing/records.py) 和 [用例校验](../../scripts/testing/cases.py) 同时供报告使用 |
| 调度与恢复 | [scheduling](../../scripts/scheduling/)，账号与标签协调沿用 [tab_leases.mjs](../../scripts/tab_leases.mjs) |
| 经验、试验与回退 | [memory](../../scripts/memory/) 和 [通用场景](../../references/exploration/) |
| 任务排期与提审状态 | [计划与历史记录](../../scripts/scheduling/plans.py) 和 [操作说明](../../scripts/Tasks.md#任务排期与提审跟踪)。任务库仅在本机 `validation/.planning/`，请与本机归档一起保管，勿提交或外发 |
| 研发自检与 QA 质量闭环 | [入口和口径](../../scripts/Quality.md)、[研发报告解析](../../scripts/prebuild/quality_reports.py)、[复核单](../../scripts/reporting/quality_review.py)、[汇总](../../scripts/reporting/review_quality.py) 和 [离线页面](../../templates/reports/quality.html) |
| 多游戏测试管理看板 | [登记与报告统计](../../scripts/reporting/dashboard.py)、[离线页面](../../templates/reports/dashboard.html) 和 [统计口径](../../scripts/Tasks.md#多游戏测试管理看板) |
| 研发修复包、测试总览、复盘和评估 | [reporting](../../scripts/reporting/)，两种离线报告共用[截图校验](../../scripts/reporting/evidence.py) |
| 自检包、周报与同步基线 | [prebuild](../../scripts/prebuild/)，研发共享源码仍在 [skills/fb-prebuild](../../skills/fb-prebuild/) |
| 健康检查、回归与必检项保护 | [maintenance](../../scripts/maintenance/) |
| 归档与报告模板 | [七份记录](../../templates/testing/) 和 [五份 HTML](../../templates/reports/)，由 [paths.py](../../scripts/paths.py) 定位 |
| 测试依据 | [团队清单](../../references/GameTestingChecklist.md)、[阶段验收和盲测记录](../../references/checklists/)、[审核政策](../../references/policies/)、[拒审案例](../../references/rejection/) |
| 离线测试 | [tests](../../tests/) 下按 testing、reporting、prebuild、maintenance 分组。Node 测试入口保留在原位置，共用辅助文件在 [fixtures](../../tests/fixtures/) |

新轮次仍写入 `validation/<Prompt版本>/<游戏目录>/<运行编号>-<机器标识>/`。历史记录原地读取。已发布规范与受保护清单引用的 [ReviewChecklist](../../templates/ReviewChecklist.md)、[TestCases](../../templates/TestCases.md) 和 [审核规则](../../references/FacebookReviewGuidelines.md) 旧路径只负责导航，正文只维护一份。

## 健康检查的范围

- 检查核心目录、七份模板、Skill、主规范与归档、协调模块版本，以及 [T01–T15 和 H01–H13](../../scripts/check_team_checks.py) 和 [通用经验索引](../../scripts/ExperienceMemory.md)。
- 检查 Git 已跟踪及未忽略的当前 Markdown 文档中的本地路径、标题和显式锚点。跳过历史快照、运行资料、代码示例和外部网址。正文采用仓库现有的 Markdown 链接和 ATX 标题写法。
- 只读对比 [FB-Prebuild 共享文件与基线](../../scripts/PrebuildSync.md)。只检查两份本地工作区，不拉取 GitHub。仓库同步无需本地分发包。缺同级研发仓库或待同步时单独提醒，冲突或已有包损坏、内容与源码不一致时报告失败。
- 查看 Git 工作区变动数。未提交改动本身不判失败。按文件名检查误入 Git 的本地环境配置、私钥、报告与数据库风险，不读取凭据值。该项无法发现普通源文件里写死的密钥，提交前仍须复核实际差异。

## 完整回归与结果

在健康检查后执行开测环境检查、临时目录打包、Python 全量测试、Node 测试及 QA 侧音频专项。双向写入和失败回滚使用临时仓库，现有分发包只读。需要 Python 3.9+、支持内置 SQLite 的 Node 以及项目原有的图片解码环境。只对受信任的本地代码执行测试。

结果写入本机 `validation/maintenance/Regression-时间戳.md`，逐组列出状态、耗时和结果。测试组有交叉，不叠加为独立用例数。汇总不保存原始失败日志，请结合当次终端定位。失败返回非零退出码，提醒会保留在摘要中。修复后重跑，不复用旧报告。自动化验证不涵盖真实 Facebook 登录、广告、支付和真机操作。

## 常见处理

| 提示 | 处理 |
|---|---|
| 文档路径或章节失效 | 按文件和行号核对，保留历史引用及旧入口 |
| Prompt 快照不匹配 | 按[归档约定](../../README.md#prompt-版本与归档)核实版本，不改校验基准 |
| 工具包有差异 | 核对源码并清理已确认过期的分发包。仅明确需要时按[工具包说明](../../scripts/README.md#研发自检工具包与报告)单独打包 |
| 共享文件存在冲突 | 按[双向同步说明](../../scripts/PrebuildSync.md#变更和冲突)逐项确认，禁止直接覆盖 |
| 敏感路径 | 确认是否误跟踪或漏配忽略规则，先保全原文件。忽略规则不能撤销已提交的内容 |

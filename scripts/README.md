# 研发修复包

Codex 在完整提审和专项回归的交付前，从项目根目录执行一次。用户仍只提供游戏名称、玩家入口和本轮构建。生成过程在本地完成，脚本不自动监视目录、不上传文件。

```bash
python3 scripts/build_repair_pack.py "<本轮运行目录>"
```

需要 Python 3.9 或更高版本。有截图时优先用 Pillow 解码，也支持 ImageMagick 7 的 `magick` 或 macOS 自带的 `sips`。脚本与同目录的 `repair_pack.html` 一起使用，不需要额外服务。

## 记录格式

使用项目内的[任务登记](../templates/TestTask.md)、[缺陷清单](../templates/BugList.md)和[测试报告](../templates/TestReport.md)。三份记录使用同一游戏名和运行编号，保留表头、字段名和自动回填标记。表格一行一项，单元格内的竖线写成 `\|`。

1. **任务登记** 在“测试类型”填“完整提审”或“专项回归”。回归在“首轮目录”填原始运行目录的绝对路径或相对本轮目录的路径，同时填写首轮运行编号和原构建。首轮源目录只读。手动核验时可用 `--baseline "<首轮运行目录>"` 显式指定来源。
2. **缺陷清单** 新增项沿用 `## BUG-01 · 标题` 和字段表。无新增时删除示例项，单独写一行“本轮零新增”。专项回归在“历史缺陷回归”七列表内每个原编号一行，首列以原编号和原级别开头，结论只填“已验证修复”“仍复现”“本轮未复现”“阻塞”之一，依据列写验证范围、停点或下一步。新增编号不能与原编号重叠。
3. **截图** 在新增项的“关键截图”“其他证据与缺口”及回归表的“截图及说明”写本轮图片链接，如 `[点击继续后面板缺失](Evidence/after.png)`。逐项按重要性排列，首轮图由脚本按编号读取。只接收 Evidence 内的 PNG、JPEG、WebP 普通文件，文件名使用字母、数字、汉字、下划线、空格、点和短横线。同一编号同一轮内不要重名。真实缺图先补取，仍受限时写 `缺图：具体原因，替代证据为…，补验条件为…`。失效链接要修正，不能用旧截图替代新证据。
4. **测试报告** 按模板用 ` / ` 分隔元数据，日期填 `YYYY-MM-DD`。补测保留运行日期与构建。实测范围、环境、阶段及剩余限制使用可交付的描述。填写整包结论与 P0–P3 新增统计，回归另填四类结果与原缺陷总数，数字栏只填整数。
5. **敏感信息** 只链接适合给研发查看的截图。原图按字节复制，脚本不会遮盖图片内容或清除图片元数据。脚本仅对常见地址和令牌做文本过滤。输出前检查截图、说明、文件名、运行编号和日志摘录，避免写入个人信息或凭据。原始账号信息、原始日志、录屏和无关文件不应进入包内。

## 生成和复核

脚本在本轮目录暂存包，校验通过后写入包目录、同名 ZIP，并更新 TestReport 中两个标记之间的链接、统计与缺图信息。游戏名和构建中的路径特殊字符转换成短横线。首轮命名为 `<游戏目录>_Build-<构建>_<YYYYMMDD>`，回归命名为 `<游戏目录>_Regression_Build-<构建>_<YYYYMMDD>`。包内 `index.html` 可离线使用。回归截图分放在 `Evidence/<原编号>/Original/` 和 `Evidence/<原编号>/Regression/`。

退出码 0 后，Codex 解压核对图文、跳转、放大、打印及脱敏情况，填写报告中标记外的“交付复核”，然后交付本次 ZIP 与 HTML 链接。补测重跑同一命令并重新复核。校验失败时修正记录或环境后再跑。旧的手工包、已被修改或不成对的包不会被直接覆盖，应保留原件并处理同名冲突。使用旧版资料时先核对其字段与当前模板是否兼容，在副本上适配，保留首轮记录。

## 验证脚本

```bash
python3 -B -m unittest discover -s tests -v
```

## 开测登记

以下辅助命令由 Codex 在根目录执行，不新增用户输入。仅用于当前版新轮次。三项齐备时立即读取 `date +%s` 并保留原值，默认仅记录起点。只有用户明确指定总时长时才按 §1 计算停止实测与交付时刻。用该秒数替换下方占位符，禁止在准备结束后重新取起点。

```bash
python3 -B scripts/review_run.py start --start <最初的Unix秒> --game "<游戏名>" --build "<本次构建>"
```

- 完整首轮自动生成并查重匿名号，已有指定编号用 `--sample "<编号>"`。专项回归先唯一定位首轮，再在同一命令追加 `--baseline "<首轮目录>"`，自动核对并沿用首轮样本、运行编号和原构建。用户指定时长时另加 `--minutes <总分钟数>`。
- 命令按当前 Prompt 版本创建独立目录、七份记录和 Evidence，打印路径及计时。遇到已存在目录不会覆盖。入口由 Codex 在 TestTask 和 TestReport 补入脱敏描述，不传签名 URL。补齐环境、实际时刻和全部结果。按任务清理不适用模板和占位符。旧格式无法解析时沿用原登记和人工核对流程。补测、独立打包和复盘均不调用 start。

### 开测环境自动自检

V2.4.0 的 `start` 自动生成本轮 `preflight.json`。记录 Python、七份记录、Evidence 写入测试、截图解码工具、排队模块可读性和终端 Node 内置依赖。Node 只做本地内存数据库探测，最多等待一秒。自检计入实际用时，不安装软件、不联网、不修改浏览器或已有登记。缺少解码工具或证据目录不可写时核实受影响步骤，不得省略打包校验。

登记目录不等于开测许可。打开或绑定玩家页前按[串行说明](parallel.md)排队。终端与桌面环境可能不同，仍需实际核实标签身份、焦点和协调能力。协调器不可用时禁止进入游戏或发送输入，按安全降级保留停点和后续条件。

## 本轮探索线索

```bash
python3 -B scripts/review_run.py explore "<本轮运行目录>"
```

由 Codex 在首局可安全停顿时、新机制出现和收尾时调用。自动按玩家信号检索[测试经验](ExperienceMemory.md)，给出对照方法、核验重点、经验编号与来源。复用 FeatureList 的功能行与逐页表，在末列按当前情况写【一次性】【待复核】【可回访】【待解锁】或【受阻】，保留具体条件。条件满足后由 Codex 更新标记，优先利用就要消失的机会，再看关键异常和刚开放的路径。关联 TC 时写明编号，现场对照来自已有用例时在 TestCases 关联项中写其编号。

完整首轮的 `explore` 只查本轮 TestTask、FeatureList、TestCases 以及通用经验索引与对应场景，不读取其他轮次、研发报告、人工清单或经验统计。D 编号可附在关联项中，仍按唯一 TC 计数。现场用例缺少已通过的对照 TC 时，核实本行是否已有正常样本。失败用例可作异常对照，不能单独证明正常。对 PASS 行缺实际结果或证据的提示，回查原图及记录。

专项回归另按 TestTask 已登记的首轮目录核对游戏、运行编号与构建。对照首轮原 BUG 和本轮回归表，提示遗漏、重复、错号、待回访阻塞项和“已验证修复”关联的 TC 缺口。第二列列明本轮原路径、正常对照和相邻分支的 TC 编号。未通过的关联项可能是独立新问题，逐项核实影响。提示只读本地记录，不能证明覆盖完整、证据真实或代替交付校验。

## 经验维护

运行 `python3 -B scripts/review_memory.py check` 核对索引和通用场景。按[经验使用与维护](ExperienceMemory.md)检索脱敏信号。单次复盘使用 sync 同步指定完整首轮，stats 查看本机统计。两者都不参与盲测。

## 实测统计

```bash
python3 -B scripts/review_run.py summary "<本轮运行目录>"
```

按 [V2 用例表](../templates/TestCases.md) 填写，单行示例仅演示格式。

```text
| TC-08 | 现场 | F-03 T07 H03 TC-05 | 同任务首胜后重玩，环境同 TestTask | 从结算页重玩该关 | 说明为首胜加 20，怀疑重玩多发 | 余额 100→100，无其他收支，下一关可点 | PASS | [重玩后](Evidence/repeat.png)，基数见 TC-05 |
```

脚本只读统计 TC、来源、执行率、T 结果、未引用 H 和 Evidence 下的 PNG、JPEG、WebP 文件数。表后补充细节用段落，可用同一编号引用。其他截图格式另核。按阶段填写每个 T 的结果和证据或缺口，专项回归删除不涉及的 T 行。脚本核对格式与部分缺项，无法认定 H 分支覆盖、证据真实性、适用性和放行。由 Codex 对照实际结果完成报告，随后照常运行修复包命令。辅助脚本无法运行时人工核对，禁止省略打包和交付复核。

## 人工对照统计

```bash
python3 -B scripts/review_feedback.py "<首轮运行目录>"
```

仅在双方定稿后按[首轮质量对照](../references/StageAcceptance.md#首轮缺陷对照)填入 PromptValidation。支持当前版对照表和兼容的旧首轮记录。脚本不会读取外部人工清单或修改记录。只在本地核算，不对不完整反馈推算整体检出率。

## V2.4.0 同账号串行测试

[排队、账号保护和退出恢复](parallel.md)统一使用本地 `tab_leases.mjs`。每个会话在持久 Node 环境用 `queueGame` 排队，确认前一款游戏退出后再打开下一款。开测、补测和收尾用 `node scripts/tab_leases.mjs status "<本轮运行目录>"` 核对占用、等待数、保护状态和跨游戏额度。状态查询不授予名额，不接触浏览器。仅将计数和影响记入本轮报告，禁止附数据库或临时凭据。

新轮次不生成桌面采样日志。由 Codex 在报告记录排队、失焦和证据限制。`summary` 仍可读取旧版 `tab-events.jsonl`。协调表和自检记录不计入归档截图，也不进入研发修复包。原打包命令不变。

### 开发验证

使用支持内置 node:sqlite 的 Node 和现有 Python 环境。测试使用临时目录，三进程测试检查整轮独占、按序交接、异常暂停和失联恢复。真实桌面验收仅在获准环境按顺序检查游戏退出、焦点、操作结果和截图归属。

```bash
node --test tests/test_tabs.mjs tests/test_leases.mjs
python3 -B -m unittest discover -s tests -v
python3 scripts/check_team_checks.py
```

## 研发自检周报

`python3 scripts/build_prebuild_weekly.py validation/prebuild-weekly/inbox` 按报告日期汇总本周多款游戏，生成 `validation/prebuild-weekly/<年-周>/PrebuildWeekly.html` 和 `PrebuildWeekly.json`。见[输入格式、去重规则和异常处理](PrebuildWeekly.md)。此命令不执行研发自检或玩家页测试。

## 研发自检工具包与报告

维护者在本仓库根目录执行 `python3 scripts/build_prebuild_kit.py`，输出 `validation/prebuild-pilot/FB-Prebuild-V1.7.zip`。只分发固定目录 `FB-Prebuild/` 下的八个工具文件。版本号保留在外层 ZIP 及内部文档中，独立于玩家页测试规范版本。

每次打包只保留本次生成的最新版。脚本先在临时目录校验 ZIP 完整性、文件清单及内容与源码的一致性，通过后原子替换正式包，再清理 `validation/prebuild-pilot/` 及其子目录中的旧版自检工具包和重复副本。打包或校验失败时保留原包。清理跳过符号链接，保留周报工具、说明文档、测试记录和游戏修复包。

工程 AI 按[执行入口](../templates/prebuild/AGENTS.template.md)启动计时，每轮自动复制[记录模板](../templates/prebuild/PrebuildReport.template.md)，用一份 `PrebuildRecord.md` 生成三份报告。以下命令由工程 AI 在游戏源码根目录运行。

```bash
python3 FB-Prebuild/build_prebuild_report.py "本轮目录/PrebuildRecord.md" --start 只自检 --game "游戏正式名"
# 完成工程检查后、整理记录前切换阶段
python3 FB-Prebuild/build_prebuild_report.py "本轮目录/PrebuildRecord.md" --phase 生成报告
# 有候选包时核对已测文件摘要并生成报告。无包时写“未取得”并省略 --zip 参数
python3 FB-Prebuild/build_prebuild_report.py "本轮目录/PrebuildRecord.md" --zip "候选游戏.zip"
```

研发指令仍为 **按 FB-Prebuild/AGENTS.md 只自检**。工程 AI 启动时传入准确游戏名，标准 `FB-Prebuild-Reports/<游戏>/<构建>/<轮次>/` 路径可自动识别。按报告日期和结束时间逐号取最后的明确记录，优先保留 V1.6/V1.7 原轮次 Markdown。历史有冲突时核对后可用 `--source` 指定完整可信基线。只读复验耗时计入自检。只有变更有据、原触发与正常及相邻路径实测通过才能关闭。模拟样例须另加 `--demo` 并标明“模拟示例”。

默认只读。指定修复另起一轮，启动参数用 `--start 只修复 --source "原轮次/PrebuildRecord.md" --bugs BUG-001`，也支持原轮次的 `PrebuildReport.md`。核对未关闭编号后才启动。计时文件保存来源摘要、游戏、原构建和授权标题。指定修复和单独查包都不能放行整包。日期预填本机当天，按 YYYY-MM-DD 输出。计时记录 `PrebuildTiming.json` 保存阶段开始时刻（Unix 毫秒）、各阶段累计值、执行合计、暂停和总历时，未执行阶段为 null。成功封存后再渲染沿用原计时，无计时记录的报告明确显示未计时。脚本校验报告、授权来源、阶段和已测 ZIP 摘要，不限制外部工具写权限。

默认在 `FB-Prebuild-Reports/提交/` 自动输出一对 `游戏名_构建版本_YYYY-MM-DD_第01轮.html` 和同名 Markdown。按本地报告根目录、游戏、构建、日期编号，编号记录位于根目录的 `.rounds/`。同轮重复生成沿用已分配编号。若记录路径上没有 `FB-Prebuild-Reports`，仅在本轮目录内生成提交目录和编号记录。多轮共享编号请使用标准根目录。

保留同目录下的 `PrebuildReport.md`、`QARegression.md` 和内嵌样式与脚本的 `PrebuildReport.html`。生成器核对 106 个编号、必填项和部分交测矛盾。检查失败时退出码非零，查看提示、补证并重跑。旧输出不能当作本轮结果。脚本不修改项目源码，不验证实际修复效果。只有研发核对当前游戏包后才能手动上传对应游戏。

## 首个游戏上传包检查

研发首次上传 Facebook 测试版本前，可用 Python 3.9+ 在本地核对可信构建。工具不解压到磁盘、不联网、不执行包内代码，也不生成或上传游戏。可与[研发自检 V1.7](../references/PrebuildChecklist.md)一同复制到游戏项目的工具目录。

```bash
python3 scripts/check_game_zip.py "游戏名.zip" --tested-dir "已测发布目录" --game-name "游戏名"
```

F17 按团队要求检查 ZIP 文件名、静态 HTML 标题和指定名称中是否含 `!` 或 `！`。可选参数 `--game-name` 传正式游戏名，F18 逐字比对去掉扩展名的文件名和已有静态标题，差异需复核。未传时不做基准比对。构建后缀需核对命名依据。动态页面、启动图、加载图等素材及后台名称仍按 D02 验证。

传入的目录应只含已测的全部待发布文件，ZIP 自身及报告放在目录外。按路径和内容逐文件比对，目录项顺序和压缩时间不影响结果。省略 `--tested-dir` 时不比对目录。输出 JSON 中 `sha256` 用于确认拟上传的是同一文件，`compared` 仅在完成目录比对且无差异时为真。

按 [Meta 上传说明](https://developers.facebook.com/documentation/games/launch/upload-bundle)和[配置说明](https://developers.facebook.com/documentation/games/build/bundle-configuration)检查根目录入口、配置及导航字段。校验压缩包完整性，检查重复或异常路径。SDK 脚本、直接引用的本地脚本和样式、可疑混入文件仅做静态提示。入口和配置单文件超过 16 MiB 时转人工核对，这是工具解析上限。动态资源、调试行为与真实可玩性另验。

退出码 0 表示已做的静态检查未报异常，1 表示校验失败，2 表示有待复核提示或命令参数错误。遇到非零状态查看输出并解决或核实原因。此工具不对首包交测或提审自动放行。修复包脚本仅用于 QA 测试报告，勿将 QA 修复包或自检工具包上传为游戏。

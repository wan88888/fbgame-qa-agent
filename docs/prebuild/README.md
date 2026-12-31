# 研发自检与周报

[返回常用指令](../../README.md) · [工具使用](../../skills/fb-prebuild/FB-Prebuild/README.md) · [本地同步](../../scripts/PrebuildSync.md) · [周报统计](../../scripts/PrebuildWeekly.md)

## 研发打包前自检

[FB-Prebuild 工程自检](../../skills/fb-prebuild/SKILL.md) 和玩家页测试各用自己的入口。维护工具时在 [skills/fb-prebuild/](../../skills/fb-prebuild/) 修改共享文件。将游戏名、玩家入口、构建版本发给 Codex 仍按首轮玩家页测试处理，不触发工程自检。

维护自检工具时可直接说 **检查自检工具同步状态**、**同步研发仓库自检工具到本地** 或 **同步自检工具到研发仓库**。见[本地双向同步和冲突处理](../../scripts/PrebuildSync.md)。

默认通过仓库内的 FB-Prebuild 技能按[研发通用 Checklist V1.7](../../skills/fb-prebuild/FB-Prebuild/PrebuildChecklist.md)对指定游戏只自检。日常使用无需分发 ZIP。保留原 `FB-Prebuild-Reports/`。研发手动修复后重发同一指令，自动关联同名游戏的历史未关闭缺陷，按原编号只读复验并继续完整自检。指定修复与已有 ZIP 核对见[研发使用说明](../../skills/fb-prebuild/FB-Prebuild/README.md)。维护者可按[打包说明](../../scripts/README.md#研发自检工具包与报告)在本地生成分发包。

仅核名时可用[打包前名称预检](../../skills/fb-prebuild/FB-Prebuild/README.md#打包前单独核名)。完整自检在[游戏名称一致性专项](../../skills/fb-prebuild/FB-Prebuild/PrebuildChecklist.md#游戏名称一致性专项)按打包前、封包后、平台端逐图记录，沿用 D02、F17、F18。脚本比较实读文本，不能代替查看图片。

工程 AI 按[执行入口](../../skills/fb-prebuild/FB-Prebuild/AGENTS.md)填写一份[记录](../../skills/fb-prebuild/FB-Prebuild/PrebuildReport.template.md)，生成修复及影响明细、QA 重点回归清单、可搜索和打印的离线 HTML。工具包、报告和证据全部放在发布目录外。

优先核对 [F01–F18 高频专项](../../skills/fb-prebuild/FB-Prebuild/PrebuildChecklist.md#高频问题专项必检)，逐号记录已有实现和实测结果。有效限次和频控保留，确认缺失才给建议。同账号多端同步单独验收。包名和游戏名禁用感叹号，逐页对照名称及图内文字。研发完成工程识别、共用模块和适用的 Cocos Creator 专项检查，修复并复验后核对最终 ZIP。**暂缓交测**先修已知问题，**待研发核验**先补本地证据，**可交平台首测**由研发核对文件摘要后上传测试版本。T01–T15、H01–H13、D01–D30 和[官方发布核验](../../skills/fb-prebuild/FB-Prebuild/PrebuildChecklist.md#meta-官方发布前检查表)逐号保留结果。双方独立测试定稿后再对照明细。提审与上线仍由人工确认。

## 研发自检周报

每轮从 `FB-Prebuild-Reports/提交/` 收一份自动命名的 HTML 或 Markdown，含修复后的后续报告。兼容旧版固定文件名。放入 `validation/prebuild-weekly/inbox/` 后发送 **汇总研发自检周报**，也可附报告、目录或 ZIP 并指定周次。输出按游戏统计用时、问题、最新修复状态和跨游戏重复项的离线周报。详见[周报说明](../../scripts/PrebuildWeekly.md)。周报独立于玩家页测试流程。

## 哪些文件可以分发

| 场景 | 本机位置与操作 |
|---|---|
| 发给研发 | 默认执行“同步自检工具到研发仓库”。仅明确需要离线分发时生成 ZIP，解压到工程后发送 **按 FB-Prebuild/AGENTS.md 只自检** |
| 更新后的检查 | 先用“检查 QA 仓库健康状态”核对源码与同步状态。有离线包时另查内容一致性，不能从 ZIP 反向覆盖源码 |
| 收报告 | 取脱敏提交版，每轮一份。首轮与人工独立二测均定稿后再对照具体问题 |
| 查历史 | 本机旧清单、旧版试用说明和缺陷收集分析位于 `validation/prebuild-pilot/history/`。仅供内部追溯，不作为当前分发或验收依据 |

玩家页测试记录仍在 `validation/<Prompt版本>/<游戏目录>/<运行目录>/`，与工具包、研发报告和周报分开。

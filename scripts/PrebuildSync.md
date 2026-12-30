# FB-Prebuild 双向同步

在 QA 项目打开 Codex。研发仓库与本仓库同级，目录名为 `game-producer-agent`。只在两份本地工作区之间复制，独立于游戏测试、Git 提交、推送和 PR。

| 直接发给 Codex | 执行范围 |
|---|---|
| 检查自检工具同步状态 | 只读对比共享源码、上次对齐的 SHA-256 和本地仓库状态 |
| 同步研发仓库自检工具到本地 | 研发 → QA，保留 QA 独立要求，测试通过后更新 QA 分发 ZIP |
| 同步自检工具到研发仓库 | QA → 研发，只写入本地技能目录中的对应文件，并在 QA 记下新的共同摘要 |

## 初始基线

两边沿用 V1.7。首次以研发仓库 `b3000b652df48854cf44ccc7814d8d72195986c8` 的 `skills/fb-prebuild/` 对齐。QA 原始版本见本地历史 `007fb8f`。后续逐文件以 [基线摘要](prebuild_baseline.json) 判断变化，不能仅凭版本字符串、修改时间或提交先后来覆盖文件。摘要反映两边的本地副本，不代表远程已发布。

| 研发技能目录内的路径 | QA 源文件 | 分发 |
|---|---|---|
| `FB-Prebuild/AGENTS.md` | `templates/prebuild/AGENTS.template.md` | 加入 QA 独立补充后分发 |
| `FB-Prebuild/README.md`、`FB-Prebuild/PrebuildReport.template.md` | `templates/prebuild/` 同名文件 | 分发 |
| `FB-Prebuild/PrebuildChecklist.md` | `references/PrebuildChecklist.md` | 分发 |
| `FB-Prebuild/` 下的音频和 ZIP 检查、报告生成、复验脚本及 HTML 模板 | `scripts/` 同名文件 | 分发 |
| `FB-Prebuild/test_game_audio.py` | `templates/prebuild/test_game_audio.py` | 仅维护者测试 |
| `check_refs.py`、`regression.md` | `scripts/check_refs.py`、`references/PrebuildRegression.md` | 放在包内 FB-Prebuild 目录 |

共 12 份共享源码。研发的 `SKILL.md`、`agents/openai.yaml` 关联制作流程，仅归研发维护。QA 的 [独立包补充](../templates/prebuild/standalone.md)、周报、打包脚本、玩家页规范、项目 AGENTS.md 及 validation 记录均不外传。独立包中按原要求核对双端争用末次额度只成功一次，和 T10 上传后双向冷启动验收分别记录。打包会拼接入口，不从 ZIP 反向覆盖共享源码。

## 执行步骤

1. 先看两边的 `git status -sb` 和当前提交。状态检查只读。脚本检查同级研发仓库的 origin，不拉取 GitHub。报告准确标明本地版本。需要判断线上是否更新时，用 `gh api repos/Atlasv-gz-webgame/game-producer-agent/commits/main --jq .sha` 核对。若研发 main 落后，执行同步时先核对远端差异，仅在当前为干净的 main 且能安全快进时用 `git -C ../game-producer-agent -c credential.helper= -c 'credential.https://github.com.helper=!gh auth git-credential' pull --ff-only origin main` 更新。分叉、其他分支或有未保存工作时保留现场，列出差异。无法联网时明确仅对比了本地。
2. 执行 `python3 -B scripts/sync_prebuild.py status`。若只查状态到此结束。指定方向时将 status 换成 `from-dev` 或 `to-dev` 预览。逐一审阅改动和版本依赖，核对现有暂存和未提交工作、工具执行范围、T/H 原文、限次、真机和放行要求。用 `git diff --no-index -- "QA路径" "研发路径"` 读具体差异，返回 1 表示文件不同。运行 `python3 -B scripts/check_team_checks.py`。
3. 仅在明确指定方向时执行下列对应的一条命令。不能先后执行两条代替处理冲突。

```bash
python3 -B scripts/sync_prebuild.py from-dev --apply
python3 -B scripts/sync_prebuild.py to-dev --apply
```

4. 再运行 status、两边的 `git diff --check`、团队保护校验和 `python3 -B -m unittest discover -s tests -p 'test_*.py'`。涉及研发副本时，在其 `skills/fb-prebuild/FB-Prebuild/` 下执行 `python3 -B -m unittest test_game_audio`。先核对源码再运行。QA 工具更新后按[打包流程](README.md#研发自检工具包与报告)执行 `python3 -B scripts/build_prebuild_kit.py` 并核验产物。测试失败须说明已写入的内容，修正后复测，不把摘要对齐当作测试通过。交付列明方向、修改和保留文件、待核项、基线与测试结果。无单独授权不暂存、不提交、不推送、不开 PR。

## 变更和冲突

- 只有来源侧变动才复制。反向独有的变化留在原处并继续显示待同步。双方已手动合成相同内容时，方向命令只更新该项摘要。重复执行不会再次复制。
- 同一文件两边改成不同内容，整批停止。先展示双方差异和合并建议，不按时间或版本猜选。确认保留内容并使双方一致后，再用指定方向命令核对基线。
- 共享文件缺失、更名、符号链接、未映射新增文件或摘要清单不匹配时停止，检查依赖和文件归属。新增共享源码需同时审核映射、测试和分发范围，不能自动重置整份基线。禁止整目录替换、自动删除、强制切分支或覆盖用户改动。
- 每个文件写入前复读，写完复核后最后更新摘要。写入异常时尝试回滚本次写入，保留并发修改。异常中断后先查两边工作区及 status，再决定如何恢复。

# Facebook Instant Games 提审规则速查

**核对日期：2026-12-07。** 下列各项均于当日核对 Meta 官方正文。质量审核关注游戏本身，权限审核关注申请的数据访问及其用途。每轮测试按目标构建实际使用的功能选择条款，在运行目录的 `ReviewChecklist.md` 记录条款、当次查阅日期、观察结果及证据。

## 游戏质量审核

内部记录方法见[加载异常归因](../../prompts/ReviewPrompt.md#加载异常归因)。Q2 的玩家端风险与研发缺陷分级分别判断。Q5 的调试工具检查按规范 §5.8 核对实际送审身份。

下表对应官方质量标准表的七项，适用于提交质量审核的 Instant Games。末列为官方条目编号。测试时可将一项拆为多个用例。[Quality Guidelines][quality]

| 检查项 | 审核依据与核验方法 | 官方条目 |
|---|---|---|
| Q1 内容 | 游戏内容须符合 Meta 社群守则。对具体内容风险记录出现位置，并定位到适用的社群守则条款。 | [第 1 项][quality] · [社群守则](https://transparency.meta.com/policies/community-standards/) |
| Q2 核心玩法 | 检查能否启动、操作、推进和保存。官方将加载超过 30 秒、无法启动、控制失灵、存档失败及卡死等列为严重错误。记录设备、网络、缓存状态和实测时长。 | [第 2 项][quality] |
| Q3 交互透明 | 商业化入口须清晰，玩法不得误导。检查强制分享、非预期更新及未经玩家明确操作的上下文切换。 | [第 3 项][quality] |
| Q4 游戏推广 | 检查首页、结算页是否以推广其他游戏为主要目的。交叉推广应放在专设区域。 | [第 4 项][quality] |
| Q5 完成度 | 检查公开入口是否失效，玩家能否看到占位素材或使用开发调试工具。 | [第 5 项][quality] |
| Q6 英语支持 | 切到英语，从首次进入玩到结算，并打开设置、商店等可用界面，核对玩家可见文本是否完整支持英语。 | [第 6 项][quality] |
| Q7 展示一致性 | 将送审名称、图标与实际游戏逐项比对，记录具体差异。缺少送审素材时记录资料缺口。 | [第 7 项][quality] |

使用 AI 生成或修改内容的游戏还适用该页的 AI 游戏质量条款。核对生成内容的安全过滤措施及禁止内容范围，按实际功能取证。[AI-Games Quality Guidelines][quality]

**官方体验建议。** 同页的 “Other Quality Considerations” 建议在普通移动网络上争取首载低于 5 秒，并建议处理广告无填充、后台恢复和安全区域适配。首载 8 秒可以记录为性能改进项；仅凭该时长不足以判定违反 Q2。[加载与体验建议][quality]

## 开发者政策中的游戏条款

以下为政策要求。第 4 节先列 Facebook 游戏通用要求，再列 Instant Games 附加要求。表中保留适用范围，方便回查原文。[Developer Policies，第 4 节 Games][policy]

| 检查项 | 适用条件与核查内容 | 官方条款 |
|---|---|---|
| P1 内购 | 有内购时，核对交易使用 Meta 规定的 API，收费项目符合游戏内支付条款，游戏描述披露可选或必需的付费。仅在授权测试交易中验证。 | [Games，通用条款 a–c][policy] |
| P2 上架资料 | 核对游戏描述及分类是否反映当前构建，图标中是否含促销字样或模拟通知标记。更新已有游戏时复用原游戏条目。 | [Games，通用条款 d–f][policy] |
| P3 数据 | Instant Game 内不得向用户索取或收集个人或其他敏感数据，例如邮箱、电话和生日，也不得建立或扩充用户画像。检查表单、数据用途及可取得的证据；后台行为无法观察时记录待核实。 | [Games，Instant Games 附加条款 a–b][policy] |
| P4 广告与外链 | 游戏内广告仅使用 Games Ads API。检查第三方广告接入及指向游戏外内容的链接，记录触发入口、目标和实际行为。 | [Games，Instant Games 附加条款 d][policy] |
| P5 社交 | 上下文选择对话框应由玩家相关操作触发。游戏通过 Messenger 发出的更新不得用于推销商品、内购或其他游戏。 | [Games，Instant Games 附加条款 e–f][policy] |

## 权限审核与送审材料

| 检查项 | 适用条件与核查内容 | 官方来源 |
|---|---|---|
| A1 审核入口 | 从送审资料提供的入口和前置条件开始，复走审核人员能够使用的路径。整款游戏无法访问可导致整单被拒；仅某项权限无法验证时，影响可限于该申请项。 | [Instant Games App Review，Plan your submissions][app] |
| A2 申请用途 | 对每项申请写明当前构建中使用它的功能、必要性和逐步验证方法。隐私政策链接须可访问，说明对应数据的用途。 | [Instant Games App Review，准备材料与常见拒审原因][app] |
| A3 演示证据 | 逐项核对本次申请表的材料要求。游戏专页推荐截图或录屏，部分权限必需；通用 App Review 录屏指南要求演示本次申请的每项权限或功能。按实际审核流程提供可复走的演示。 | [游戏权限审核][app] · [通用录屏指南](https://developers.facebook.com/docs/app-review/submission-guide/screen-recordings) |

## Meta 公布的常见问题

核对日期：2026-12-07。下表按官方资料整理，供提审前复查。“核验动作”是团队可执行的检查方法；具体审核影响取决于问题涉及整个提交还是某项权限申请。

| 官方指出的问题 | 适用范围与影响 | 提审前核验动作 | 出处 |
|---|---|---|---|
| 审核人员无法进入应用 | 游戏或应用入口不可访问可导致整单被拒。 | 按送审说明从头进入目标构建，复核入口、账号条件和第一步可操作的画面。 | [通用常见问题][common] · [游戏审核][game] |
| 录屏缺少某项权限的实际使用 | 通用 App Review 中，缺失演示的权限或功能可能无法获批。 | 逐项对照申请表与录屏，从玩家操作一直核对到功能生效。 | [通用常见问题][common] · [录屏指南][recordings] |
| 提交仍在开发的版本 | 当应用明显未完成或仍在改动时，整次提交可能被拒。 | 按送审版本号复走主要入口，检查空页面、未完成按钮及占位内容。 | [通用常见问题][common] |
| 提前申请未来才使用的权限 | 当前构建中没有使用场景，审核人员无法验证申请的必要性。 | 为每项申请找出当前构建中的真实入口与结果，只保留已上线到该构建的用途。 | [通用常见问题][common] · [游戏审核][game] |
| Facebook Login 找不到或无法完成 | 适用于向玩家提供 Facebook Login 的应用，相关故障可导致整单被拒。 | 从未登录状态按说明走完整个登录和返回流程，核对可见入口及结果。 | [通用常见问题][common] |
| 提供虚假 Facebook 账号 | 将虚假账号的登录资料提交给审核人员会导致拒审。 | 核实送审材料使用的账号类型和授权。涉及游戏进度时另行说明测试前置条件。 | [通用常见问题][common] |
| 权限理由笼统，或审核员到不了功能入口 | 游戏权限审核可能无法确认该项权限的必要性或实际使用。 | 写清玩家为何需要该功能、入口和解锁条件。由另一名测试者按说明复走，必要时补充录屏或具有相应进度的授权测试账号。 | [游戏审核，Common Rejection Reasons][game] |
| 隐私政策无法打开，或未说明数据用途 | 审核员无法核实游戏对所申请权限涉及的数据如何处理。 | 打开送审的隐私政策链接，将实际申请项、数据用途与公开说明逐项比对。 | [游戏审核，Common Rejection Reasons][game] |
| 权限实际用途违反政策 | 即使功能可用，使用方式违规仍可导致权限申请被拒。 | 对照声明用途检查实际数据流向；对需后台佐证的处理行为请求相应证据。 | [游戏审核，Common Rejection Reasons][game] |

[common]: https://developers.facebook.com/docs/app-review/submission-guide/common-mistakes
[game]: https://developers.facebook.com/documentation/games/launch/reviews/app-review
[recordings]: https://developers.facebook.com/docs/app-review/submission-guide/screen-recordings

## 官方发布前检查表

2026-12-19 复核本节。[导图中的旧链接](https://developers.facebook.com/docs/games/build/instant-games/get-started/launch-checklist)跳转至 Instant Games 文档首页。以下按 [Game Launch 页的 Pre-Launch Checklist][launch] 归纳，逐条分工及证据要求见[研发清单中的 30 项发布核验](../../skills/fb-prebuild/FB-Prebuild/PrebuildChecklist.md#meta-官方发布前检查表)。提审前先核验配置、素材和构建，审核通过状态在正式上线前核对。首次送审时尚待审批属于流程状态，单凭这一点不能判定游戏测试失败。

| 编号 | 核对内容 | 证据或既有检查项 |
|---|---|---|
| L1 审批状态 | 上线前确认开发者账号已获 Approved Partner Program 接纳，所申请权限和游戏质量审核已通过；含内购时另查 IAP 审核状态。 | 记录目标应用后台各项状态及核对日期。 |
| L2 应用配置 | 打开隐私政策，核对内容与实际数据用途；验证数据删除回调或说明地址。对照游戏通信域名检查 App Domains，核对应用级图标及有人查收的联系邮箱。服务条款网址属官方建议。 | 对应 A2；记录后台配置及链接可用性。[Game Setup][setup] |
| L3 素材与元数据 | 核对游戏图标（800×800）、横版封面（1200×630）、方版封面（1080×1080）和真实玩法 MP4；检查展示名称、描述、分类及关键词。 | 对应 Q7、P2；逐项比对送审素材与目标构建。[Game Setup][setup] |
| L4 发布构建 | 确认 Web Hosting 中的待发布版本与实际测试版本一致，并已在测试环境分发、走通支持的平台。核对调试开关、测试捷径、调试日志及开发专用功能已清理或关闭。 | 对应 H01；记录托管版本号、测试入口及实测记录。[Upload Bundle](https://developers.facebook.com/documentation/games/launch/upload-bundle) |
| L5 平台实测 | 分别记录 iOS 和 Android 的 Facebook 客户端、桌面及移动浏览器结果；覆盖不同屏幕尺寸、慢网和网络中断、游戏内静音、已接入的社交功能，以及适用的广告和内购到账流程。 | 复用测试清单 §5.4–§5.7 的 TC 编号，列明设备与未覆盖平台。 |
| L6 业务与权利 | 按平台要求核对企业验证；含内购时检查税务和收款资料配置；确认美术、音乐、音效及授权 IP 的使用权。 | 由可查看后台或授权材料的人确认，记录状态和证据位置。 |

通用 QA 检查及其观察方法见 [游戏测试清单](../GameTestingChecklist.md)。判定某项违反平台政策时，关联适用条款与实测证据；关键标准无法核实时，按提示词第 10 节处理。[当前规范](../../prompts/ReviewPrompt.md) · [V1.0.0 基线](../../prompts/archive/ReviewPrompt.V1.0.0.md)

[quality]: https://developers.facebook.com/documentation/games/launch/reviews/quality-guidelines
[policy]: https://developers.facebook.com/devpolicy
[app]: https://developers.facebook.com/documentation/games/launch/reviews/app-review
[launch]: https://developers.facebook.com/documentation/games/launch/game-launch
[setup]: https://developers.facebook.com/documentation/games/launch/game-setup

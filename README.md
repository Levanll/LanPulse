<div align="center">

# LanPulse

**Windows 网络体检与一键修复 · Network diagnostics & one-click repair for Windows**

</div>

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python 3.12+](https://img.shields.io/badge/python-3.12+-blue.svg)](https://www.python.org/downloads/)
[![Release](https://img.shields.io/github/v/release/Levanll/LanPulse?style=flat-square&label=Release&color=success)](https://github.com/Levanll/LanPulse/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/Levanll/LanPulse/total?style=flat-square&label=downloads&logo=github)](https://github.com/Levanll/LanPulse/releases)
[![Stars](https://img.shields.io/github/stars/Levanll/LanPulse?style=flat-square&label=stars&logo=github)](https://github.com/Levanll/LanPulse)
[![CI](https://img.shields.io/github/actions/workflow/status/Levanll/LanPulse/ci.yml?branch=main&style=flat-square&label=CI)](https://github.com/Levanll/LanPulse/actions/workflows/ci.yml)
[![Platform](https://img.shields.io/badge/platform-Windows%2010%20%7C%2011-0078D6?style=flat-square&logo=windows)](https://www.microsoft.com/windows)
[![i18n](https://img.shields.io/badge/i18n-%E4%B8%AD%E6%96%87%20%7C%20English-00E5A0?style=flat-square)](#)

**[官方网站](https://levanll.github.io/LanPulse/)** ｜ [源码仓库](https://github.com/Levanll/LanPulse) ｜ [English](README_EN.md) ｜ **中文**

![LanPulse](docs/images/hero-banner-zh.png)

## 10 秒看懂

LanPulse 是一款 Windows 网络诊断与修复工具：打开后自动体检，14 个检测单元尽可能提供 0–100 健康分与问题摘要；部分或全部检测不可用时，明确显示覆盖不足或无法评分，不将它们视为健康。根据检测证据列出适用修复建议；15 个登记动作中，MTU 持久写入、两条完整协议栈重置、两条 WinINET 代理写入及一条 NetBIOS 写入和对应自动回滚暂不可用。对支持的修复，**系统修改需确认，执行前先备份，执行后显示校验结果**。

它和其它「一键修复网络」工具的区别只有三点：**它知道自己在地球上哪个位置**（中国大陆 / 港澳台 / 日韩 / 东南亚 / 南亚 / 澳洲 / 北美 / 欧洲 共 12 套探测与 DNS 推荐剖面，不会拿「百度能不能解析」去判欧洲网络）、**备份保留在本地**（支持恢复的配置可尝试从对应记录还原；旧 `.reg` 文件仅供核对，不自动导入）、**无遥测或云同步**（网络探测及版本查询另见隐私说明）。

**当前正式版 [v1.7.102](https://github.com/Levanll/LanPulse/releases/tag/v1.7.102)**：本版新增 DHCP／APIPA 地址获取异常的诊断导航入口，定位已有本机事件历史；前往不读取，另行点击读取才统计本机记录。近几版还加入私有 IPv4 路由临时对比、场景页布局及语言刷新、DoH、连接费用与流量限制等诊断索引及网络打印机、SMB／NTLM、TCP 临时端口分配（10055）、RDP 人工排查指引；这些入口不新增检测或修复，也不证明实际故障原因。

## 核心卖点

| | 卖点 | 具体是什么 | 为什么重要 |
|---|---|---|---|
| 🌍 | **跨区域自适应** | 内置 12 套剖面（中国大陆 / 香港 / 澳门 / 台湾 / 日本 / 韩国 / 新加坡 / 印度 / 澳洲 / 北美 / 欧洲 / 其他）：探测域名、ICMP/TCP 目标、MTU 探测地址、DNS 推荐方案、解析与延迟分级阈值全部按区域切换；自动识别（延迟锚点 → 时区 → 系统语言）后也可手动固定 | 网络工具最容易犯的错是「用本地的尺子量全世界的网络」。在法兰克福拿 `223.5.5.5` 当基准、拿 `www.baidu.com` 当解析样本，只会把正常网络判成故障 |
| 🛡️ | **先备份后修改** | 实际执行的修复动作统一走备份层；记录可取得的恢复所需状态（含 `was_dhcp` 这类模式标记），不是差异。仅有活动值、不能确认原持久策略的 MTU 记录、旧协议栈不完整快照、整项 WinINET 注册表快照及旧 NetBIOS 网卡注册表记录仅供核对，不支持自动恢复；任一必要备份项失败 → **整轮不执行任何修改** | 半套备份意味着一半配置无法恢复，比什么都不做更危险 |
| ↩️ | **可核对的回滚** | 备份是 `manifest.json` + 原始文件快照 + 旧 `reg export` 的 `.reg`（仅供核对，不自动导入） + 结构化 `state/*.json`；对支持恢复的项目按类型核验并尝试反序还原，不支持的记录不自动恢复 | 保留本地记录，必要时可人工核对支持恢复的配置 |
| 🧪 | **演练模式** | 「先演练」完整走一遍备份流程（建会话、逐项备份、落盘校验），但不调用任何 `apply()` | 第一次使用就能确认备份链路是通的，再决定要不要真的改 |
| 🔍 | **可审计** | 每次体检 / 修复 / 回滚 / 导出 / HOSTS 编辑都写一行 JSON 到 `audit.jsonl`，含时间、动作、目标、结果、备份会话 id | 「这软件到底对我电脑做了什么」有据可查，不用信任何承诺 |
| 📴 | **无遥测、无云同步** | 没有账号或主动上传报告的代码；诊断使用 ICMP／DNS／TCP 及相应网络探测，版本查询可选（默认关闭，GET 版本文件）。报告可能含本机网络信息 | 诊断和更新请求并非匿名网络通信；完整报告留在本机，公开反馈仅分享必要脱敏摘要 |
| 🌐 | **中英双语** | 运行时切换，切换后已打开的窗口立即重绘，无需重启；缺失文案显式渲染为 `⟦key⟧` 而不是静默回退 | 漏翻的地方一眼可见，不会伪装成正常的英文界面 |

## 快速开始

### 1. 下载

到 [Releases](https://github.com/Levanll/LanPulse/releases/latest) 下载其中一个：

| 产物 | 适用 |
|---|---|
| [`LanPulse-1.7.102-Setup.exe`](https://github.com/Levanll/LanPulse/releases/download/v1.7.102/LanPulse-1.7.102-Setup.exe) | 安装到本机，带开始菜单快捷方式 |
| [`LanPulse-1.7.102-win64-portable.zip`](https://github.com/Levanll/LanPulse/releases/download/v1.7.102/LanPulse-1.7.102-win64-portable.zip) | 绿色版，解压即用，无需安装 |

安装或解压前，从**同一版本的官方 Release** 下载 [`SHA256SUMS.txt`](https://github.com/Levanll/LanPulse/releases/download/v1.7.102/SHA256SUMS.txt)。在下载目录打开 PowerShell，运行 `Get-FileHash -Algorithm SHA256 -LiteralPath ".\文件名"`（把文件名替换为实际下载的 EXE 或 ZIP 名称），对照校验文件中同名条目。校验缺失或不匹配就不要使用。

> 当前构建没有代码签名，SmartScreen 可能提示无法识别此应用。校验值匹配只表示下载与发布页所列文件一致，不代表发布者身份已验证或文件一定安全。不要关闭或绕过 Windows 的安全保护；受单位管理的设备请遵循单位策略。

### 2. 打开就是结果

双击启动后自动体检，并显示可评估的健康分与问题清单；覆盖不足或无法评分时会明确提示。**不需要管理员权限也能体检**，需要提升权限的修复动作另行确认。

诊断详情中的“跳过与执行失败”组合显示两类已有结果，不改变报告、评分或修复建议。跳过可能有意，两类状态均不证明网络健康或故障。

### 3. 需要修的时候

点左下角 **以管理员身份重启** → 在系统弹窗里点「是」→ 进入 **一键修复** 页 → 建议先点 **先演练**。

### 4. 尝试还原支持的配置

**备份与回滚** 页 → 选中会话 → 对支持恢复的项目尝试还原。MTU 活动值、旧完整协议栈重置、旧整项 WinINET 及旧 NetBIOS 网卡注册表记录仅供核对，不自动还原。

### 系统要求

| 项目 | 要求 |
|---|---|
| 系统 | Windows 10 **1809+** / Windows 11 / Windows Server 2019+（内置自检的门槛为 build 10240） |
| 权限 | 体检：普通用户即可；修复：需管理员（UAC） |
| 运行时 | 无。安装包/绿色版自带 Python 运行时，不依赖 .NET 或 Node.js |

## 界面预览

> 历史界面示例，不代表 v1.7.102 所有页面的重新验收。

| 场景 · 按症状选择 | 总览 · 健康分与根因 |
|---|---|
| ![场景](docs/images/screenshot-scenario.png) | ![总览](docs/images/screenshot-dashboard.png) |
| *不要求懂技术名词，选「上网很慢」即可开始* | *根因卡片带置信度与证据链，直接给出该做什么* |

| DNS 优化 · 当前配置与方案 | HOSTS 管理 · 只读表格与风险标注 |
|---|---|
| ![DNS 优化](docs/images/screenshot-dns.png) | ![HOSTS 管理](docs/images/screenshot-hosts.png) |
| *当前 DNS 配置及静态目录标签（归属未核实），方案卡片带风险提示* | *默认只读；改文件需先进入「高级编辑」* |

| 一键修复 · 逐项勾选与演练 | 备份与回滚 · 会话与内容明细 |
|---|---|
| ![一键修复](docs/images/screenshot-repair.png) | ![备份与回滚](docs/images/screenshot-backup.png) |
| *每项显示 before → after，高危项默认不勾选* | *备份内容逐项可见，支持的项目可尝试还原* |

| 诊断详情 · 14 项全量与原始证据 | 报告与日志 · 三种格式 + 审计流水 |
|---|---|
| ![诊断详情](docs/images/screenshot-diagnose.png) | ![报告与日志](docs/images/screenshot-report.png) |
| *点任意一行展开指标、建议与 JSON 证据* | *HTML / JSON / TXT 与 audit.jsonl 流水* |

| 设置 · 语言与区域 | |
|---|---|
| ![设置](docs/images/screenshot-settings-zh.png) | |
| *中文 / English 实时切换，区域决定探测集与阈值* | |

## 能力一览

**14 项检测 · 7 个场景 · 9 条根因规则 · 15 个登记动作（MTU 持久写入、两条完整协议栈重置、两条 WinINET 代理写入及一条 NetBIOS 写入和对应自动回滚暂不可用）**

- **按症状入口**：选「上网很慢」而不是「测 DNS」，系统只跑相关检查
- **诊断显示筛选**：可按检测状态查看完整报告中的相关行，显示匹配数与总数，筛选不改变报告、评分或修复建议。 “跳过与执行失败”组合可一次查看两类已有结果，跳过可能是有意的，均不证明网络正常或故障。
- **根因分析**：把多个异常合成 1-3 条结论，带置信度、证据链与已排除项
- **三层深检**：网页分层计时（卡在哪一层）、DNS 篡改比对、下载时延迟评级
- **备份与核对**：支持的修复先备份，支持恢复的配置可尝试还原，不保证每项都可逆
- **跨区域**：12 套探测剖面，探测目标与阈值随区域变化
- **中英双语**：运行时切换，缺失文案显式可见而非静默回退
- **可审计**：audit.jsonl 记录每一次系统修改

## 为什么需要它

Windows 自带的「网络疑难解答」只会做通用步骤：重启网卡、清 ARP、重置 Winsock。它不会告诉你「你的 DNS 被改成了某个不存在的地址」「HOSTS 里有 37 条指向 `0.0.0.0` 的记录」「MTU 配了 1500 但链路只能过 1492」——而这些恰恰是「能上 QQ 打不开网页」的真实原因。

| 场景 | 系统自带工具 | 手动排障 | LanPulse |
|---|---|---|---|
| 找出问题在哪 | 跑完说「未发现问题」 | 逐条 `ipconfig / netsh` 看输出 | 14 项体检 + 根因分析，一句话结论 + 健康分 |
| DNS 是否异常 | 不检查 | 需要知道该测什么、怎么看延迟 | 实测解析样本耗时，单独观察配置地址及静态目录标签（不核实归属） |
| HOSTS 是否被劫持 | 不检查 | 手动翻 `C:\Windows\System32\drivers\etc\hosts` | 逐行解析并分级：正常 / 屏蔽 / 疑似劫持 |
| 改之前能否先看 | — | 靠自己记 | 每项 `before → after` 现读现取，可先演练 |
| 改坏了怎么办 | 系统还原点（若已开） | 凭记忆改回去 | 查看本地备份，对支持的项目尝试还原 |
| 到底改了什么 | 无 | 无 | `audit.jsonl` 逐条留痕 |
| 人在欧洲怎么办 | — | 自己查该测哪些目标 | 自动切到 `global` 剖面，用当地人该测的目标 |

## 核心特性

### 诊断 · 先按症状选场景

普通用户不知道"我该测哪一项"。所以入口不是检测清单，而是症状：

| 场景 | 适合 | 跑哪些检查 |
|---|---|---|
| ⏱ 上网很慢 | 网页加载慢、下载慢、视频缓冲久 | DNS 解析 / MTU / 连通性 / 协议栈 等 7 项 |
| ⚡ 经常断网 | 偶尔掉线、需重启路由器 | 网卡 / IP / 网关 / 代理 等 6 项 |
| 🌐 网页打不开 | 网站无法访问，但 QQ 能上 | 网页分层 / HOSTS / 代理 / 网关 等 7 项 |
| 🎮 游戏卡顿 | 网速够快但延迟高、会议卡 | 缓冲膨胀 / MTU / 网关 等 5 项 |
| 🛡 检查劫持 | 怀疑网站被篡改、跳广告 | HOSTS / DNS 篡改 / 防火墙 等 6 项 |
| ◉ Windows 显示未联网 | 网络图标异常、网页正常但部分应用离线 | Windows 连通状态（网卡）/ 连通性 / DNS / 代理 / 网关 等 6 项 |
| ◎ 完整体检 | 全部检查 | 14 项 |

场景**只决定跑哪些检查项，不改变任何一项的判定逻辑**——同一个检测项在任何场景下产出的数据完全一致。

经常掉线时，可以在场景页主动查看 Windows 最近 24 小时的 Wi-Fi 连接记录，按不足 15 分钟、15 分钟至不足 1 小时、1 至不足 6 小时、6–24 小时四个相对时段汇总连接成功、失败和断开记录。仅读取本机日志、最多统计 200 条匹配记录，跨网卡计数未关联本次掉线、唤醒、VPN 或当前网卡。主动断开也会计入，未读到匹配记录不能证明网络稳定。

Wi-Fi 选项消失时，可在场景页主动读取 WLAN 自动配置服务、直接依赖服务状态汇总及可见物理 WLAN 类型网卡的管理状态计数，并按观察结果获得人工排查提示。只读本机状态，不发起 Wi-Fi 扫描或联网探测，不启动服务、不修改设置、不保存结果；未识别到网卡不代表硬件不存在，管理状态 Up 不等于已连接。可参考[微软 Windows Wi-Fi 故障排查指南](https://support.microsoft.com/en-us/windows/experience/connectivity-networking/fix-wi-fi-connection-issues-in-windows)。

若无线网卡仍显示但没有 Wi-Fi 网络，或 Wi-Fi 控件消失，可打开其旁边的“找不到 Wi-Fi 网络？手动指引”。分别查看无线开关说明、Windows Wi-Fi 与飞行模式（可能记忆过去的 Wi-Fi 偏好），方便时比较另一设备的预期网络列表，并核对频段支持文档；受管理环境咨询管理员，不绕过或据此修改设置。此独立静态指引不是检测，不读取无线电状态、不扫描、联网、执行命令、修改系统或保存数据；网卡可见、服务运行或开关状态不能证明网络可见或可达。

若能看到以前用过的 Wi-Fi 却无法重连，可选择 **查看已保存的 Wi-Fi**。忘记个人网络前先确认已掌握所需的登录信息，受管理的网络先咨询 IT。忘记网络可能造成断网。另行明确点击按钮，仅请求 Windows 打开“管理已知网络”页面；若不可用，会提示手动设置路径。LanPulse 在此不读取或修改配置、不忘记或重连网络、不进行连通性检测。查找诊断的入口只定位该控件。参考 [Microsoft Windows 网络连接问题排查](https://support.microsoft.com/zh-cn/windows/experience/connectivity-networking/fix-wi-fi-connection-issues-in-windows)。

若能上网却找不到 NAS、打印机或共享文件夹，可在场景页主动读取 Windows 报告的本地网络配置文件类别。仅显示接口序号及公用、专用、域已验证或未知类别，保留多条记录并标明未显示或无法验证的数量；不扫描设备、不测试 SMB 或端口、不修改网络类别或安全设置。请先确认所需网络与设备权限；专用类别不是共享可用的证明，不受信任的网络不应为共享而降低防护。参考[微软 Windows 文件共享指南](https://support.microsoft.com/en-us/windows/experience/connectivity-networking/file-sharing-over-a-network-in-windows)。

SMB 共享访问被拒绝时（Windows 11 24H2 及后续版），配置的 SMB NTLM 阻止策略在 Kerberos 不可用时可能导致拒绝访问，例如部分 IP、工作组或 NAS 目标。原有 SMB 策略提示不读取 NTLM 策略或认定原因；请让 IT 或服务器管理员核对名称、身份验证及策略，不要为恢复共享而关闭 NTLM 阻止或添加例外。

若 Windows 显示未联网但浏览器或部分应用正常，可在场景页相邻的“NCSI 探测配置（只读）”直接点击读取，无需输入。仅独立显示本机三个固定 DWORD 配置项 EnableActiveProbing、NoActiveProbe、DisablePassivePolling 的确认 0/1 或缺失/其他/未确认/拒绝访问/不可用状态；不等于有效 GPO、默认值、策略优先级、实际 NCSI 探测、联网可达或故障原因。不能仅凭结果修改探测配置，受管理网络咨询管理员。实际 Windows 注册表读取兼容性未验证，不联网、DNS、改注册表或配置、自动修复，结果不写日志、设置、报告或导出。停止只丢弃结果；等待超时后工作者可能继续，主动再次读取可能显示忙。线程启动不确定时锁止本项读取至应用进程结束，清除不能解锁。参考[微软 NCSI 排查指南](https://learn.microsoft.com/en-us/troubleshoot/windows-server/networking/troubleshoot-ncsi-guidance)。

也可在场景页主动开始约一分钟的本地状态观察，每约 10 秒读取一次接口类型状态计数及 Windows 报告的连通状态，最多六次，可随时停止。观察不发起联网探测、不改变设置、不保存历史或影响评分；未观察到变化不代表网络稳定，Windows 报告状态也不是实测互联网可达性。

公共 Wi-Fi 已连接但登录页未出现时，可手动读取 Windows 的总体连通提示（Windows 10 2004 或更高版本）。仅显示系统报告的连通级别；受限访问可能需要网络登录，其他级别也不能排除登录门户。不新增联网探测、不打开网址、不修改设置或评分；确认官方网络后使用 Windows 提供的登录操作，或咨询运营方/IT。等待最多约 2 秒，停止或超时后底层本机读取可能仍在进行，期间不可重复发起。

只有某个网站打不开时，可在允许联网探测的前提下，从场景页主动检查一个完整 ASCII 主机名（国际化域名使用 Punycode）的 Windows 名称解析。仅显示地址类型、非全局地址提示或限时查询结果，不展示具体地址。系统可能使用 HOSTS、缓存或系统解析器，与浏览器安全 DNS 和代理路径可能不同。不连接目标网站、不修改设置、不保存或上传输入，也不影响报告和评分。超时不等于 DNS 故障，底层查询可能仍在进行。

Wi-Fi 消失且 WLAN 自动配置仍运行时，可另外主动检查 Windows 报告的当前存在的 Net 设备安装类问题码计数，包括 0/10/22/28/43、其他非零及未知。这不限 Wi-Fi，不识别具体设备；缺驱动设备可能位于“其他设备”。不联网、不调整驱动或启禁设备、不保存或导出结果。参考[微软设备管理器错误代码说明](https://support.microsoft.com/en-us/windows/hardware/drivers/error-codes-in-device-manager-in-windows)。

已知 NAS、打印机等私有 IPv4 设备不可访问时，可主动查看 Windows 针对单个规范 RFC1918 地址报告的接口索引、路由前缀长度和下一跳类别。仅读取本机路由选择，不发起 Ping、TCP 或 DNS 测试，不修改路由，不将输入结果保存至 LanPulse 报告或日志；Windows 命令审计可能记录输入。私有地址可能经 VPN 转发，读取结果不代表设备或服务可达、物理直连或后续流量实际路径。参考[微软 Find-NetRoute 文档](https://learn.microsoft.com/en-us/powershell/module/nettcpip/find-netroute)。

私有 IPv4 设备在获准的网络变化前后表现不同？在场景页原有私有 IPv4 路由选择中输入单个规范 RFC1918 地址，先手动读取并选择“保留对比基准”，在获准的变化后对同一地址再次手动读取。只比较 Windows 原有结果中的接口索引、前缀长度和下一跳类别，分别显示相同或不同。第二次读数必须有效；读取中、取消或无法评估时不显示旧对比。

基准仅在当前场景页内存中保留；编辑地址（即使改回）、离开页面或选择“清除对比基准”即清除，不写入报告、日志或持久存储。无新增提供程序、请求、探测、网络设置修改、修复或报告行为。接口索引可能复用，字段相同不证明实际路由相同，字段变化不证明 VPN、故障原因、可达性或网络恢复；不要仅据此修改网络设置。

场景页六个现有读取按钮仅在可用宽度不足时对较长英文标签执行原生换行，保留完整文字；现有中文标签保持原样，模块卡片按实际可用宽度切换单列或双列，保留原操作、键盘访问和文字；修复场景页未随主窗口语言切换而重新翻译的问题。

实际正式 Windows PR 与精确合并 main 的离屏 Qt 合成回归覆盖双语、1080／813 宽度、正常／放大字体、完整自然高度、水平零溢出、原有六按钮和卡片布局、键盘、临时基准所有权及语言刷新。两条正式 CI 均为 1468 主用例、248 子测试、零跳过、双语各 3187 键及全部 13 步通过；不代表真实 Windows 提供程序、所有 DPI／辅助技术组合、实际线路或网络恢复。

网络打印机找不到、显示脱机或打印队列卡住时，可在场景页私网 IPv4 路由工具下打开“打印机指引”，也可通过诊断索引搜索“打印机脱机”、打印队列、IPP 或 WSD。指引区分这些现象、共享主机与直连打印机的配置路径，并说明如何在 Windows 已有打印机设置中人工查看队列。LanPulse 不读取打印任务、不发起打印、设备发现或网络测试，不修改打印服务、驱动、端口、安全设置或修复计划。私网路由读取不是打印可达性或成功证明；受管理网络请咨询 IT。参考[微软打印机连接排查](https://support.microsoft.com/en-us/windows/hardware/printer/fix-printer-connection-and-printing-problems-in-windows)。

针对 VPN 已连接但多接口路径不符合预期，可在场景页独立显式选择 IPv4/IPv6 与当前接口索引，读取 Windows ActiveStore 默认 compartment 请求范围内的报告值：忽略默认路由、自动接口跃点数、接口跃点数。索引可能改变；各字段独立未确认，单条匹配与无、多条或失败分开。只读时点配置，不查询路由、不预测实际流量路径，也不证明已保存配置、VPN 泄漏、策略或网络可达。不修改设置、不联网、不保存至 LanPulse 报告/日志/导出（Windows 命令审计可能记录输入），受管理环境咨询管理员。参考[微软 Get-NetIPInterface 文档](https://learn.microsoft.com/en-us/powershell/module/nettcpip/get-netipinterface)。

针对 VPN 重连后内网计算机名访问异常，可在场景页独立显式输入当前接口索引，读取报告的连接地址注册设置及注册时使用连接后缀设置。索引可能改变或重用；两个字段独立显示已启用、已禁用或未确认。只读时点配置，不读取后缀正文，不发起 DNS 查询或动态注册，不证明实际 DNS 记录、更新成功、旧记录已移除、实际生效的组策略、VPN 防护或可达性。不修改设置、不联网、不保存至 LanPulse 报告/日志/导出（Windows 命令审计可能记录输入），受管理环境咨询 IT 核实预期设置及实际记录。参考[微软 Get-DnsClient 文档](https://learn.microsoft.com/en-us/powershell/module/dnsclient/get-dnsclient)。

场景页在窄窗口或字体放大时按可用宽度排列快捷跳转和部分操作按钮；空间不足时长标签完整断行，不改变原操作、键盘焦点或诊断结果。经过 Windows 离屏 Qt 双语合成字体压力测试，不代表所有实际 DPI、字体或辅助技术组合均已验证。

总览页按实际内容区与有效字体宽度调整健康分面板、状态／问题区和快捷入口；窄窗口时纵向排列，快捷卡片可从两列变为一列，垂直滚动可达，保留原操作及信号。Windows 离屏 Qt 双语合成正常／放大字体测试通过，不代表所有真实显示配置均已验证。

若仅想排查 HOSTS 中是否存在指定主机名，可在 HOSTS 页精确查找上次成功加载的已保存快照。支持 ASCII 主机名（含 Punycode 和单标签局域网主机名），显示匹配行号、地址类别和总数，不显示其他别名或具体 IP，不联网、不自动修改文件、设置或评分。不匹配不代表实际解析或连通正常；可能变化时先重新加载，未保存编辑不参与。批量清理与表格使用同一检测口径，但仅允许符合更严格条件的单域名整行；遇到候选行含其他别名、注释或格式不明确时拒绝整个操作。清理只从 HOSTS 页核对快照后单独确认，不在一键修复中批量选中；确认快照、完整备份与当前字节不一致均拒绝写入，执行后核对预期字节；这些校验只反映检查时的状态，不是原子比较替换，无法排除并发修改。

修复或设置变化后重新体检时，报告页在前后检测设置与权限一致的情况下显示逐项严重度变化及不可比较原因，包括缺失、失败、跳过、重复或无效结果。只比较固定检测项，不保存旧报告原始内容、不新增联网探测或导出字段；同一检测设置不代表同一网络或路径，也不证明修复有效。参考[微软无线疑难解答的基线排查方法](https://learn.microsoft.com/en-us/troubleshoot/windows-client/networking/wireless-network-connectivity-issues-troubleshooting)。

更换公共 IPv4 DNS 和恢复自动获取时，按备份网卡标识核对本机目标，严格读回配置来源和有序静态地址。无法确认时不报告校验成功，并保留原备份以供用户决定是否回滚；读回仅代表配置状态，不证明域名解析或互联网可达，网卡标识核对也不是原子操作，新增本机快照可能增加修复耗时。

IPv4 DNS 设置执行记录区分首个静态服务器、后续添加和自动获取阶段，保留未报告失败的命令返回数量及尚未进入的后续计划数量；部分返回不代表配置已生效，失败或超时也不代表配置未改变。原始设置命令输出或执行异常不进入这条正向动作记录；备份所需目标标识和地址等仍可能保留，不是匿名化。保留备份、原命令顺序/目标/校验，受管理网络更改前咨询 IT。不新增重试、补偿、探测或自动回滚；不能据此判断实际解析或互联网可达。

HOSTS 回滚后核对实际字节与备份，撤销新建文件时同时核对原路径缺失及归档；异常时明确记录失败、保留备份，不自动再次写入。路径和读回检查是时点观察，不是原子操作，也不保证之后的文件状态或网站可达。

DNS 回滚也核对备份清单中的模式与地址，严格定位同一历史 GUID 对应的当前网卡，并读回目标配置。合法旧备份无需旧别名或索引；无法确认时保留备份、不自动再次执行修改。此读取不验证网络可达，也不保证原子操作。

DNS 回滚时，若清单包含已保存状态副本的引用，先严格核对其 JSON 与内联配置一致，缺失或不一致时不执行自动恢复，保留原备份。不引用副本的合法旧格式仍可使用；一致性核对不是防篡改认证。

回滚确认窗口展示完整配置项列表，并提醒可能覆盖备份之后的手工修改。确认后的会话内容若发生变化，执行前重新核对并拒绝本次恢复；临时摘要不保存，不是防篡改认证，也不代替实际备份文件校验。

系统代理检测严格区分已报告静态端点映射一致、不同或不可比较，避免把相同 HTTP/HTTPS 映射因顺序或表达不同误判为异常。仅比较明确端点配置，不代表绕过列表、自动配置或实际代理路径相同；原有测量与修复门槛不变。

显式读取当前活动连接的代理配置时，复用原本的本机自动检测（WPAD）读取，同时观察 PAC 地址和代理服务器地址字段是否返回。不读取字段内容或地址，不联网或执行代理发现。已返回不证明值非空、有效、配置实际生效或应用路径；失败时保持未确认，不冒充未返回。当前进程用户和连接（LAN、拨号或 VPN）可能与其他应用不同，不据此诊断 WSL、浏览器或实际网络故障；原修复、评分和报告范围不变。

显式读取 IPv4 MTU 存储时，仅在前后两次唯一匹配同一可见、已连接物理网卡及两条严格匹配的 IPv4 存储记录时显示当前与持久存储报告值；否则保持未确认。顺序读取并非原子快照，不证明实际流量路径、VPN/WSL MTU、故障、显式持久覆盖或可恢复回滚基线。不主动探测或改变设置，MTU 持久写入和自动回滚仍暂停。

若需排查 Windows 本机一个已知 UDP 端口，显式读取独立 UDP 端点记录只读面板，按通配、回环、其他报告地址形式及未确认类别统计匿名返回记录；原 TCP Listen 面板不变。成功零记录与读取失败分开，不显示实际地址或进程身份。无主动绑定、联网探测或设置修改；记录不证明端口可用、绑定成功、实际归属、路由、防火墙、WSL/容器/NAT 或网络可达。

若某已知目标连接卡住或应用与代理表现不同，可在场景页“远端 TCP 状态（只读）”手工输入已知规范点分 IPv4 地址（首段 1–223，允许环回代理端点）与远端 TCP 端口 1–65535，显式读取本机连接表的精确匹配行。仅显示文档 12 种 TCP 状态与未确认计数（含零），不是独立连接或进程数。SYN_SENT 是时点建连状态而非超时/过滤证明，Established 不证明应用/TLS/互联网正常；无匹配不证明目标不可达。实际提供程序兼容性未验证，不发起连接/探测或 DNS/反向查询、不读取进程/本地端点、不关闭连接或修改路由/设置/防护、不自动修复。输入可能被 Windows 命令审计记录，应用不保存输入或结果；停止只丢弃本次结果。参考[微软 MSFT_NetTCPConnection](https://learn.microsoft.com/en-us/windows/win32/fwp/wmi/nettcpipprov/msft-nettcpconnection)。

多个目标的新建出站连接同时开始失败时，“远端 TCP 状态（只读）”含临时端口分配人工指引：10055（WSAENOBUFS）仅表示套接字缓冲区不足或队列已满；单个目标的大量 TIME_WAIT／CLOSE_WAIT 也不能证明端口耗尽。请咨询应用厂商或 IT，不要据此修改端口范围、注册表、计时器、终止进程或降低防护。

远程桌面（RDP）异常可在“查找诊断”搜索 RDP、Remote Desktop、3389 或远程桌面，进入原远端 TCP 面板。先区分无法连接、登录被拒绝、登录后卡死或掉线；请远端电脑所有者或 IT 核对主机唤醒、支持内置远程桌面主机、远程访问配置和账号授权。获准直连时核对实际端口（TCP 3389 仅为默认值）；网关、VPN、UDP、IPv6 或其他端口可能不同。反复卡死记录阶段与时间，对照客户端／主机 Windows 版本和微软官方版本运行状况。本机 IPv4 TCP 计数不证明认证、会话、实际可达或恢复；不读取 RDP 设置、会话、账号或日志。不据此向互联网暴露 RDP、关闭 NLA／防火墙、更改 UDP、绕过获准 VPN 或重置网络。

若 IPv4/IPv6 双栈应用与代理、VPN 表现不一致，可在场景页“前缀优先级（只读）”直接点击读取，无需输入地址。只比较本机 Windows 活动存储报告的 IPv4 映射前缀 `::ffff:0:0/96` 与 IPv6 默认前缀 `::/0` 的两个已确认优先级数值，不等同全局 IPv4/IPv6 偏好或实际连接路径；其他前缀、标签、地址选择、路由和应用行为可能不同。缺失/未确认不证明策略不存在或某地址族禁用，不据此判断可达性、VPN 泄漏、故障或修改配置。真实提供程序兼容性未验证，不联网、探测、查询 DNS 或修改任何设置；停止只丢弃本次结果。参考[微软 MSFT_NetPrefixPolicy](https://learn.microsoft.com/en-us/windows/win32/fwp/wmi/nettcpipprov/msft-netprefixpolicy)。

当应用出现本地绑定错误 10013、10048 或 10049，可打开独立的手动绑定错误与排除端口范围指引。只有明确选择地址族和协议才显示对应的两条固定只读参考命令，当前配置与已保存配置分开。LanPulse 仅显示，不执行、复制、解析或接收命令输出；排除范围不同于动态分配范围，错误或端点记录为空均不证明端口可用或归属。不据此删除排除、开放端口或降低防护，失败或未知时查阅应用文档或咨询有权限的管理员。原 TCP/UDP 面板和任务、报告不变。

浏览器能联网但部分应用或命令行不能时，可主动检查 HTTP_PROXY、HTTPS_PROXY、ALL_PROXY、NO_PROXY 在 LanPulse 当前进程、当前运行账户用户设置和系统设置的存在状态。不显示变量值、凭据或其他环境变量，不联网或修改配置；已保存设置可能与正在运行的进程不同，非空不代表有效或在用。参考[微软 PowerToys 环境变量](https://learn.microsoft.com/en-us/windows/powertoys/environment-variables)。

场景页顶部的三个症状快捷入口可以直接定位代理变量、已知私有 IPv4 路由或名称解析策略工具；仅导航，不自动执行检测或修改配置。

场景页另有“查找诊断”：本地搜索 27 项常用现有面板的双语固定标题、描述或症状别名，显式选择并前往才滚动/聚焦。搜索、Enter、取消均不执行检测或修复；不联网、不保存检索词，不改变忙时任务、已输入值或报告。窄窗口标题按实际宽度换行，详情可独立滚动；已通过实际 Windows 离屏 Qt 双语、放大字体和键盘验证，不代表所有 DPI 或辅助技术组合。

网页能打开但 Windows 更新、Microsoft Store 下载或 OneDrive 后台同步暂停？在场景页“查找诊断”搜索按流量计费、流量限制、后台同步、商店下载、系统更新或 OneDrive，选择“连接费用与流量限制”并前往，定位原有提示和“读取连接费用与用量限制提示”按钮。前往不读取、不执行、不抢占忙碌任务，也不修改原回执、输入或报告；只有另行明确点击原读取按钮，才只读 Windows 首选连接费用类别与独立限制标志。按流量计费可能影响后台操作，OneDrive 也可能因节电等其他原因暂停；读回不是实际应用路径、可用配额、账单、故障原因或联网成功证明。新增索引不改变原提供程序、网络探测、安全设置、修复、评分或报告。参考 [Microsoft 按流量计费连接](https://support.microsoft.com/en-us/windows/experience/connectivity-networking/metered-connections-in-windows)。

Windows 与浏览器 DNS 表现不同？在场景页“查找诊断”搜索 DoH、加密 DNS、安全 DNS 或浏览器 DNS，选择“Windows 加密 DNS（DoH）”并前往，定位原有本机 DoH 配置对照提示和读取按钮。前往不读取、不抢占忙碌任务，不修改原结果、输入或报告。只有另行明确点击原读取按钮，才对照 Windows 配置的 DNS 服务器地址条目与本机 DoH 目录，不发起 DNS 查询。结果不证明实际加密流量、浏览器／VPN 解析路径、可达性或故障原因；不据此关闭加密 DNS、修改浏览器策略或网络设置。参考 [Microsoft Get-DnsClientDohServerAddress](https://learn.microsoft.com/en-us/powershell/module/dnsclient/get-dnsclientdohserveraddress)。

场景页“查找诊断”新增第 27 个固定导航项“DHCP 客户端事件历史”。地址获取异常时可搜索 DHCP、APIPA、169.254、无法获取 IP 地址或无有效 IP 配置，定位原有提示和读取按钮；原 26 项相对顺序不变。 前往仅滚动和聚焦，不自动读取、不抢占任务，也不改变既有结果、输入或报告。只有另行明确点击“查看近期 DHCP 客户端事件”，才读取本机过去 24 小时 DHCP 客户端 Admin 日志的严重、错误和警告记录计数（最多 200 条符合条件的记录；无事件正文）。记录可能来自不同网卡，不能证明特定网卡、当前租约、续租失败、故障原因或网络恢复；无记录不表示网络正常。新增导航不改变原提供程序、探测、系统设置、修复、评分或报告。 参考 [Microsoft DHCP 客户端排查](https://learn.microsoft.com/en-gb/troubleshoot/windows-server/networking/troubleshoot-problems-dhcp-client)。

短主机名无法解析、完整域名可用时，可主动查看全局 DNS 后缀配置的两个报告字段与列表条目数量。仅显示状态和计数，不能证明应用实际采用的后缀或顺序，不检查连接专用后缀，不显示或保存后缀值，不发起 DNS 查询或修改设置。参考[微软 Get-DnsClientGlobalSetting](https://learn.microsoft.com/en-us/powershell/module/dnsclient/get-dnsclientglobalsetting)。

网页样本显示已有 TCP 成功建连所选择目标的地址族（IPv4、IPv6、IPv4 映射 IPv6 或未核实），新增地址族行不显示实际地址（原报告中的其他证据不因此匿名化），不验证另一地址族或应用/VPN 的实际路径。IPv4 映射 IPv6 不等于原生 IPv6 线路。参考 [RFC 8305](https://www.rfc-editor.org/rfc/rfc8305.html)。

网页样本增加首次解析出的 HTTP 状态码观察（如 401/403/407、5xx），仅用于区分收到的响应类型；不验证回应完整性、页面可用性或其他应用的访问路径，不修改原评分、代理认证或访问策略。参考 [RFC 9110](https://www.rfc-editor.org/rfc/rfc9110.html)。

网页分层计时是 LanPulse 自身样本请求，不代表浏览器路径。证书与慢 DNS/TLS 等异常并不独立确认根因，也不会据此自动推荐修改 DNS 或关闭防护。受管设备的证书、代理与安全策略应请 IT 核实。

当前选中的警告或严重网页分层计时结果若显示证书尚未生效或已过期，可明确点击 **核对 Windows 日期和时间** 请求打开 Windows 日期和时间设置。即使本机时间正确，证书链中的某张证书也可能无效；此次观察并不诊断时钟故障、浏览器路径或服务端故障。不要随意修改时间或绕过证书校验；受管理的设备请咨询 IT。LanPulse 在此不读取或修改日期时间设置、不发起同步或额外样本，也不改变报告或修复逻辑。仅有其他证书错误不会显示此控件；历史或隐藏结果不能启动它。参考 [Microsoft 证书有效期错误文档](https://learn.microsoft.com/en-us/windows/win32/com/com-error-codes-4)。

网络可用但 VPN 后部分名称无法解析时，可主动查看 Windows 当前有效名称解析策略（NRPT）的记录摘要。仅统计全名称“.”、其他名称空间文本及无法确认的记录，不显示名称或服务器地址，不发起解析或修改策略。有效策略可能合法存在或在 VPN 断开后保留，此摘要不是应用实际解析路径或故障原因的证明。参考[微软 Get-DnsClientNrptPolicy](https://learn.microsoft.com/en-us/powershell/module/dnsclient/get-dnsclientnrptpolicy)。

遇到 VPN 重连后部分名称解析异常时，可主动在场景页“精确 DNS 缓存条目（只读）”输入一个不带末尾点的精确 ASCII 点分域名（国际化域名使用已编码 Punycode），仅查看 Windows 本机匹配缓存行的 Success、NotExist、NoRecords 和未确认状态计数。不查询完整缓存、不回显域名、IP、TTL、记录或错误，不保存至报告/日志（Windows 命令审计可能记录输入）。未返回匹配行不等于 NXDOMAIN，状态不证明实际解析路径、缓存有效性或可达性；不新增 DNS 查询、自动清缓存或配置修改，受管理环境请咨询 IT。参考[微软 Get-DnsClientCache](https://learn.microsoft.com/en-us/powershell/module/dnsclient/get-dnsclientcache)。

遇到 DHCP/APIPA 或自动获取地址异常时，可主动在场景页“DHCP Client 服务（只读状态和配置启动模式）”查看 Windows 报告的本机 DHCP Client 服务当前状态和配置启动模式；不输入服务名、接口或地址，不自动读取。缺失、空值、错误类型或未知分别未确认，零匹配、多条与读取失败分开。运行中不证明 DHCP 客户端正常，配置模式不等于运行状态或故障原因；不判断 DHCP 服务器、租约、地址或互联网可达，不读取依赖或修改服务。丢弃读取不会停止服务；不发起 DHCP 流量、释放/续租、网络探测或自动修复，受管理设备请咨询 IT。参考[微软 DHCP 客户端故障排查](https://learn.microsoft.com/en-us/troubleshoot/windows-server/networking/troubleshoot-problems-dhcp-client)。

遇到指定私网主机的局域网连接异常时，可明确输入规范 RFC1918 私网 IPv4 地址及当前 Windows 接口索引，在场景页手动读取本机默认 compartment、ActiveStore 中匹配的 IPv4 邻居缓存状态。接口不自动选择、路由不自动关联；索引可能改变或被重用，请自行核实（参见微软 [Get-NetIPInterface](https://learn.microsoft.com/powershell/module/nettcpip/get-netipinterface)）；应用不执行该查询。零匹配、多项、不可读取、未确认、匹配但报告状态未知均分开；即使 Reachable 也不证明实际设备可达、MAC 正确、子网/广播、路由、来宾或 VPN 路径、故障或互联网可达。不读取链路层地址、不主动刷新 ARP、不发包、不清空缓存、不改设置、不作自动修复建议；丢弃结果不停止提供程序。应用不保存输入或缓存原始记录，Windows 命令审计可能记录所填地址与索引。参考[微软 Get-NetNeighbor](https://learn.microsoft.com/en-us/powershell/module/nettcpip/get-netneighbor?view=windowsserver2025-ps)。

遇到本机或 VPN/虚拟机宿主下载慢、上传相对正常时，可在场景页主动读取“接收段合并（RSC）”配置与报告运行状态。只统计 Windows 本机可见、支持 RSC 范围返回记录（不是独立网卡数量或所有网卡），IPv4 TCP 与 IPv6 TCP 分别展示配置启用是/否/未确认 × 报告运行是/否/未确认的全部九个组合；零、部分未确认及异常组合亦显示，不判断故障原因。实际客户端提供程序兼容性未验证；无匹配或不可读不证明不支持、未启用或故障。不显示网卡身份、原始记录或原因，不判断网速、CPU 瓶颈、实际流量卸载、VPN/来宾路径或当前所用网卡，不向系统发包、不修改设置、不自动启停卸载或推荐修复。参考[微软 Get-NetAdapterRsc](https://learn.microsoft.com/en-us/powershell/module/netadapter/get-netadapterrsc?view=windowsserver2025-ps)。

遇到 Wi-Fi 开关或网络不可见时，可在场景页手动输入已核实的当前 WLAN 接口 GUID（小写、非全零、无大括号或空格），再点“读取无线电状态”。若不确定，可自行用 Windows PowerShell 的 Get-NetAdapter | Select-Object Name,InterfaceGuid 核实目标；应用不执行该命令、不枚举或自动选择接口。仅显示 Windows 报告的硬件 × 软件开启/关闭/未确认九格及 PHY 记录数，不能证明飞行模式、物理开关、硬件损坏、实际流量或故障原因；实际 WLAN 提供程序兼容性未验证。不发包、扫描、查询当前连接、请求位置权限、切换无线电或修改设置，不自动修复。GUID 和原始输出不写入报告、设置、日志或导出，本机仍可能审计。停止只丢弃结果；超时或进程状态不确定时本次应用进程的无线电状态、PHY 能力及自动配置状态均禁止再次读取，清除不能解锁。参考[微软 WLAN_RADIO_STATE](https://learn.microsoft.com/en-us/windows/win32/api/wlanapi/ns-wlanapi-wlan_radio_state)。

若需区分无线标准相关的报告条目和当前无线电状态，可在相邻的“WLAN PHY 能力（只读）”面板手工输入已核实的当前规范 WLAN GUID，主动点击读取。仅显示 Windows 报告的固定 PHY 类型正计数、未确认类型正计数和总条目数，不是独立硬件数；HE 不区分 Wi-Fi 6/6E，EHT 不证明当前 Wi-Fi 7 连接，未报告某类型不证明硬件不支持。不能据此确定实际频段、6 GHz、监管许可、网络可见性或故障原因。实际提供程序兼容性未验证；无枚举、扫描、联网、连接、位置请求、设置写入或修复，身份和结果不保存。停止仅丢弃，任一不确定启动或排空使三种 WLAN 读取锁止至本次应用进程结束，清除不解锁。参考[微软 WlanGetInterfaceCapability](https://learn.microsoft.com/en-us/windows/win32/api/wlanapi/nf-wlanapi-wlangetinterfacecapability)。

场景页新增“WLAN 自动配置状态（只读）”，用于排查已知无线接口未按预期自动连接或重连。手动输入已核实的当前 WLAN 接口 GUID（规范小写、非全零、无大括号或空格），明确点击读取；只展示 Windows 报告的该接口自动配置开启、关闭或未确认。该标志不同于 WLAN 自动配置服务的运行状态，也不是已保存网络配置。关闭自动配置时 Windows 不会从该接口自动连接无线网络，但可能是有意设置或管理策略；单凭该标志不能诊断掉线原因、网络可见性、实际连接、可达性或自动重连是否成功。请核对预期接口及设置，受管理设备先咨询 IT；不自动更改配置或修复。固定本机 Native Wi-Fi 查询仅使用 WlanQueryInterface 的自动配置标志，成功的准确四字节 BOOL 才确认；不枚举接口、扫描、连接、探测网络、读取 SSID/BSSID、发起位置权限请求或修改设置。GUID 仅通过固定子进程 stdin 传递，身份和结果不保存到报告、设置、应用日志或导出；Windows 仍可能审计，不能保证系统不会提示权限。停止仅丢弃结果，不保证原生工作立即结束；与无线电状态和 PHY 能力共用串行读取及不确定启动/排空锁止，清除不解锁。参考[微软 WlanQueryInterface](https://learn.microsoft.com/en-us/windows/win32/api/wlanapi/nf-wlanapi-wlanqueryinterface)。

DHCP 续租后仅在原网卡唯一确认、原首个规范非链路本地单播 IPv4 被 Windows 报告为 Preferred 时通过地址层校验；不验证互联网连通性。备份记录原地址与网关，回滚不会自动恢复 DHCP 租约。

DHCP 续租执行记录保留所选网卡和释放/续租阶段返回码及必要的地址信息，不再复制 ipconfig 的原始控制台输出或命令/读回异常详情。等待超时或执行器报告无法执行不等于确认命令无效果；返回失败或服务状态也不定位故障。可核对预期连接，并按需在场景页选择“读取 DHCP 客户端”只读核对服务状态；更改设置前咨询 IT 或路由器管理员。不新增重试、补偿、探测或服务操作，原命令顺序、目标校验、备份与读回不变。目标别名、GUID、地址、备份等本机信息仍可能保留，记录并非匿名化。

遇到 IP 冲突、DHCP/APIPA 或单地址族异常时，可主动查看 Windows 报告的 IPv4/IPv6 当前单播地址状态计数及 Duplicate 记录接口索引。仅观察默认网络隔离区 ActiveStore，可能包含虚拟或环回接口；零记录或 Preferred 不代表无冲突或联网成功，不显示实际 IP 或设备名称、不自动禁用 DAD 或修复。另按 IPv4/IPv6 统计返回记录报告的 SkipAsSource 启用、禁用、未确认，与地址状态独立，不推断实际源地址、DNS 注册、路由或可达性；不新增查询或配置修改。参考[微软 Get-NetIPAddress](https://learn.microsoft.com/en-us/powershell/module/nettcpip/get-netipaddress)。

网卡与 IP 检测同时展示当前所选首个 IPv4 地址的 Windows 状态事实；仅在地址与接口索引严格匹配时采用报告状态。已知非 Preferred 不再仅依据地址格式显示正向判断，不改变主网卡选择、评分或修复建议。此状态不证明实际出站地址或网络可达。

IP 配置检测中性区分所选首个 IPv4 的 RFC1918 私有、RFC6598 共享、其他 IPv4（仍可能为特殊用途）和未确认地址空间；不凭此推断 NAT、运营商 CGNAT、公网端点、实际路径或外部可达。新观察不评分，原健康分和修复建议不变；历史原观察和兼容 private 布尔值不重分类。

DNS 服务器配置将非空 IPv4 地址数量和固定目录匹配作为中性事实；未匹配标签归属未确认。不凭数量或原固定“境外”列表给出扣分或删减建议，也不核实运营方、实际解析服务器、路径或性能。原独立配置异常及修复建议保持不变；历史原观察及证据不重解释。

### 根因分析 · 把多个异常合成一句人话

看到"网关异常 + DNS 慢 + MTU 不对"，普通用户并不知道该先修哪个、它们是不是同一个原因。

内置 **9 条规则**跨检测项聚合证据，输出 1-3 条结论：

```
Windows 防火墙处于关闭状态            [置信度 高]
  这是安全风险，不会导致当前无法上网
  → 建议重新启用防火墙
```

每条结论都带：

- **置信度**（高/中/低，不用百分比——避免给出经不起追问的精确数字）
- **证据链**：具体是哪几项数据触发了这条判断
- **已排除的可能**：例如链路和网关都正常时，才敢把 DNS 慢认定为根因
- **可直接执行的动作**：根因直接映射到修复按钮

未被任何规则覆盖的异常会**单独列出**，不强行归因。

### 检测 · 14 个独立单元

| 检测项 | 检查什么 |
|---|---|
| 网卡与链路状态 | 网卡启用/连接状态、链路速率、虚拟网卡识别；Windows 报告的连通状态（与实测分开） |
| IP 地址配置 | APIPA（`169.254.*`）、子网与网关是否同网段、静态/ DHCP |
| 默认网关与路由 | 默认路由是否存在、是否指向当前网卡、多网关优先级 |
| DNS 服务器配置 | 当前 DNS 列表、手动/自动来源、静态目录匹配（归属未确认） |
| 域名解析与响应速度 | 真实 DNS 查询计时（`dnsapi!DnsQuery_W`，绕过缓存） |
| HOSTS 文件 | 逐行解析并分级：正常 / 屏蔽 / 疑似劫持 |
| 系统代理设置 | WinINET 代理开关、数字回环端点 TCP 连接尝试、PAC 配置 |
| TCP/IP 协议栈参数 | 接收窗口自动调节级别、RSS 等关键参数 |
| MTU 与分片 | DF ping 二分实测路径 MTU，对比配置值 |
| Windows 防火墙 | 域/专用/公用三档开关状态 |
| 外网连通性与延迟 | ping + TCP 443 握手，按区域阈值分级 |
| **网页打开速度** | DNS / TCP / TLS / 首字节四段独立计时 + 证书检查 |
| **DNS 是否被篡改** | 按区域选取两个不同服务商，公网 CDN 地址差异不会触发劫持告警 |
| **下载时延迟** | 对比空闲与下载时的延迟，仅读取最多 24 MiB，负载样本不足时跳过评级 |

每个单元由 `run_check()` 统一包裹：计时 + 异常隔离。单个单元崩溃会转为 `SKIP` 并在报告里记录原始异常，**不会让整轮体检失败**。

### 修复 · 15 个登记动作（MTU 持久写入、两条完整协议栈重置、两条 WinINET 代理写入及一条 NetBIOS 写入暂停）

| 动作 ID | 做什么 | 风险 | 默认勾选 |
|---|---|---|---|
| `dns.flush_cache` | 清空 DNS 解析缓存 | 低 | ✅ |
| `dns.set_public` | 切换至公共 DNS 服务器（可指定方案） | 中 | ✅ |
| `dns.restore_dhcp` | DNS 恢复为自动获取 | 低 | ✅ |
| `hosts.clean_bad_lines` | 仅清理符合保守条件的单域名整行（需主动选择） | 中 | ⬜ |
| `hosts.restore_default` | HOSTS 恢复为系统默认模板 | **高** | ⬜ |
| `tcp.autotuning` | 恢复 TCP 接收窗口自动调节 | 中 | ✅ |
| `tcp.heuristics` | 关闭启发式窗口缩放限制（Win10 1803+ 已废弃，执行会被跳过） | 中 | ⬜ |
| `tcp.reset_stack` | 重置 TCP/IP 协议栈（登记项，当前暂停；旧回执的待重启标记保留） | **高** | 不可选，仅核对旧记录 |
| `proxy.reset` | 原为关闭 WinINET 手动代理并删除服务器地址（当前暂停写入） | 中 | 仅核对旧记录，不自动还原 |
| `proxy.restore_auto` | 原为仅关闭 WinINET 静态代理，保留地址、自动检测和 WinHTTP（当前暂停写入） | 低 | 仅核对旧记录，不自动还原 |
| `adapter.renew_dhcp` | DHCP 续租（**网络会中断，无法保证取回原 IP**） | **高** | ⬜ |
| `adapter.reset_stack` | 重置 Winsock 目录与 TCP/IP 协议栈（登记项，当前暂停；旧回执的待重启标记保留） | **高** | 不可选，仅核对旧记录 |
| `mtu.optimize` | 持久修改网卡 MTU（高级参数保留，当前暂停写入；需 `target_mtu`） | 中 | 仅记录，不自动还原 |
| `firewall.ensure_enabled` | 重新启用 Windows 防火墙 | 中 | ✅ |
| `netbios.disable_public` | 原为持久禁用 NetBIOS over TCP/IP（高级动作，当前暂停写入；可能影响旧式名称、共享及打印机） | 中 | 有效旧记录仅供核对，不自动还原 |

代理检测无法确认预期或受管控的代理路径，因此不自动推荐上述两项代理修复动作。现因旧整项注册表备份无法可靠还原仅被修改的值并确认同一用户，两项写入及自动回滚均暂不可用，原诊断和 Windows 设置导航不变。本机 TCP 连接尝试失败仅为警告，并不证明完全断网。如果有意使用个人代理/VPN 软件，请重新打开并重试；单位或学校网络请联系 IT。仅当确认是个人已弃用的手动代理时，才检查 Windows 手动代理设置；保留自动检测、PAC、VPN 和受管控设置。 对当前代理警告的诊断详情，可主动点击「打开 Windows 代理设置」来请求系统打开该页；LanPulse 不更改配置，也不保证设置页可用。

**高危动作默认不勾选**，这一点由单元测试锁定，不靠自觉。

**升级提示**：请保留原备份。旧注册表快照不再自动导入，包括带 SHA-256 的旧记录；未确认的旧通用注册表项拒绝自动恢复。旧清单无法区分动作时禁止单条猜测恢复。清空 DNS 缓存和 DHCP 续租无法重现原状态。两条完整 TCP/IP / Winsock 重置与自动回滚均暂停：旧注册表快照不足以确认重启前或重启后的完整原状态。旧记录保留供本机核对，历史还原时间不证明实际原状态恢复。两条 WinINET 代理写入及自动回滚也暂停：整项 HKCU Internet Settings 快照不能保证仅还原被改值、保留其他后续变化或核对同一用户。NetBIOS 高级写入及自动回滚也暂停：旧记录不能区分仅备份与实际写入、可靠绑定原状态或确认后续变化。有效旧记录仅供本机核对，未确认或冲突的记录失败，不证明实际原状态或恢复。手工备份不再创建这两项不完整协议栈快照、整项代理快照及 NetBIOS 网卡注册表记录。含未恢复项的会话不标记为全部恢复。清 DNS 缓存动作不读取或保存缓存条目，命令返回成功不代表缓存保持为空或网站恢复访问；旧缓存内容不能恢复。混合备份仅能尝试还原其他已记录、独立且受支持的设置；涉及 NetBIOS、经相同键或归属相连的冲突项不自动恢复。在 DNS 优化页可以独立手动确认清空整个 Windows DNS 客户端动态缓存，无需体检或更换 DNS 服务器，也不依赖网卡采集。不自动重新探测；需要重试时请返回 DNS 页。

网线与 Wi-Fi 并存时，网卡与 IP 配置检测会中性显示其他已连接、可辨识接口本次仅观察到 169.254/16 IPv4 地址的情况，并区分 IPv4 DHCP 已启用、禁用或未知，提供针对该接口的排查指引。不据此推断 DHCP 服务器故障、全机断网或 IPv6 不可用，不新增探测、评分变化或修复动作。

### 执行 · 严格顺序

```text
begin()           创建备份会话目录
  ↓
backup() × N      逐条备份；任一失败 → 立即中止，不执行任何 apply
  ↓
store.save()      备份清单落盘（供后续本机核对，并尝试还原支持恢复的项目）
  ↓
apply() × N       单条失败标记 FAILED，继续执行后续（动作彼此独立）
  ↓
verify() × N      读回校验，写入 ActionResult.verified
  ↓
报告 partial=True 若有失败，明确提示「建议回滚本次会话」
```

**为什么备份失败必须整轮中止**：半套备份意味着一半配置无法恢复。宁可让用户看到「因备份失败未做任何修改」。

**为什么 apply 失败要继续**：受支持的动作操作不同对象（如 DNS / TCP 参数 / HOSTS），一项失败不应牵连其它。

### 规划 · 不做一刀切

`RepairEngine.plan()` 在备份之前就做三件事：

1. **可用性探针**（`action.available()`）——本机不支持的动作直接剔除并写原因，不留到备份阶段才炸
2. **冲突剔除**——`dns.set_public` 与 `dns.restore_dhcp` 互斥，保留先出现者
3. **参数校验**——`mtu.optimize` 的 `target_mtu` 缺失或越界时**在规划阶段就抛 `ValueError`**，不钳位、不降级

第 3 条是有意为之：用猜的 MTU 改系统会造成 PMTU 黑洞（能解析但打不开网页），比不改更糟。 所选网卡配置和单目标 IPv4 DF 测试包大小是不同观测；差异只作提示，不证明网卡配置错误。诊断不再依据未绑定网卡的单目标样本推荐修改 MTU。原动作保留参数校验兼容，但当前暂停持久 MTU 写入及自动回滚：活动 MTU 记录不能确认原持久策略。旧记录仍可查看；混合备份中的其他可恢复项不受影响。

### 跨区域 · 十二套剖面

| 剖面 | 解析探测域名 | 连通性锚点 | DNS 推荐（按序） | 解析分级阈值 |
|---|---|---|---|---|
| `cn` 中国大陆 | baidu / qq / taobao / bilibili | 223.5.5.5 / 119.29.29.29 | 阿里+腾讯 → 114 → 境外公共 → DHCP | 60 / 150 / 400 ms |
| `hk` 中国香港 | google / cloudflare / yahoo.com.hk | 1.1.1.1 / 9.9.9.9 | Cloudflare+Google → 香港本地 → Quad9 → DHCP | 50 / 140 / 400 ms |
| `mo` 中国澳门 | google / cloudflare / gov.mo | 1.1.1.1 / 9.9.9.9 | Cloudflare+Google → 澳门本地(CTM/MTel) → Quad9 → DHCP | 55 / 150 / 420 ms |
| `tw` 中国台湾 | google / cloudflare / yahoo.com.tw / pchome | 1.1.1.1 / 168.95.1.1 | Cloudflare+Google → HiNet → Quad9 → DHCP | 50 / 140 / 400 ms |
| `jp` 日本 | google / cloudflare / yahoo.co.jp / rakuten | 1.1.1.1 / 202.12.27.33 | 日本本地 → Cloudflare+Google → Quad9 → DHCP | 50 / 140 / 400 ms |
| `kr` 韩国 | google / cloudflare / naver / daum | 1.1.1.1 / 168.126.63.1 | 韩国本地 → Cloudflare+Google → Quad9 → DHCP | 50 / 140 / 400 ms |
| `sg` 新加坡/东南亚 | google / cloudflare / straitstimes / shopee.sg | 1.1.1.1 / 165.21.83.88 | Cloudflare+Google → 新加坡本地 → Quad9 → DHCP | 60 / 160 / 450 ms |
| `in` 印度/南亚 | google / cloudflare / flipkart / rediff | 1.1.1.1 / 49.44.44.44 | Cloudflare+Google → 印度本地 → Quad9 → DHCP | 80 / 220 / 600 ms |
| `au` 澳大利亚/新西兰 | google / cloudflare / abc.net.au / gumtree | 1.1.1.1 / 139.130.4.5 | Cloudflare+Google → 澳洲本地 → Quad9 → DHCP | 80 / 200 / 550 ms |
| `na` 北美 | google / cloudflare / wikipedia / github | 1.1.1.1 / 8.8.8.8 | Cloudflare+Google → Quad9 → OpenDNS → 北美本地 → DHCP | 60 / 160 / 450 ms |
| `eu` 欧洲 | google / cloudflare / wikipedia / heise.de | 1.1.1.1 / 9.9.9.9 | 欧盟公共（GDPR） → Cloudflare+Google → Quad9 → DHCP | 60 / 170 / 450 ms |
| `other` 其他地区 | google / cloudflare / wikipedia / github | 1.1.1.1 / 9.9.9.9 | Cloudflare+Google → Quad9 → OpenDNS → DHCP | 90 / 230 / 600 ms |

`other` 承接所有识别不出的网络，阈值取最宽松一档——**识别不出的用户不应该被误报成故障**。

识别顺序（先强后弱，全部本地信号，**不请求任何地理 IP 数据库或定位 API**）：

1. **延迟打分**：测国内锚点与全球 anycast 锚点的 TCP 握手 RTT，差距超过 60 ms 才采信。这一步只能判定「在不在中国大陆」——东亚各区彼此只差十几毫秒，anycast 又处处就近，光靠延迟分不出具体国家
2. **时区**：读 `TimeZoneKeyName`（不用 `StandardName`——中文系统上它是 `@tzres.dll,-572` 这种不可匹配的资源串），可精确到国家
3. **系统语言**：`zh-CN → cn`、`zh-HK → hk`、`zh-MO → mo`、`zh-TW → tw`、`ja → jp`、`ko → kr`、`en-AU → au`、`en-GB → eu`、欧洲各语种 → `eu`，其余 → `other`

用户随时可在 **设置 → 区域** 固定剖面，检测立即跟随。**接口、阈值、判定逻辑是通用的，只有「往哪里打」是地域相关的**——全部收敛在 `core/region.py` 一个模块里。

> 已知局限：大陆、香港、澳门三地共用 `China Standard Time` 时区键，无法仅凭时区区分，港澳完全依赖系统地区码（`zh-HK` / `zh-MO`）判定。

### 安全 · 三道防线

```text
防线 1  权限层   不索要管理员权限也能体检；需提权的动作在 UI 上先拦截，避免「点了没反应」
   ↓
防线 2  事务层   所有修改前必须先备份，备份失败则整轮不执行
   ↓
防线 3  校验层   每条动作执行后立即读回验证；回滚前校验备份完整性
```

安全不能只写在文档里，必须让用户在操作时看见：

| 措施 | 位置 |
|---|---|
| 高危动作默认不勾选 | 一键修复页（`action_ids.py` 的 `default_selected`，单元测试锁定） |
| 每项显示 `before → after` | 修复页每行，来自 `preview()` 现读现取 |
| 执行前二次确认（清单 + 备份路径 + 高风险提示） | 修复页 `_confirm()` |
| 「先演练」：走完整备份流程但不动系统 | 修复页 `dry_run=True` |
| 逐条三阶段状态（备份 / 执行 / 校验） | 修复页实时刷新 |
| 操作审计流水可查看、可导出 | 报告与日志页 |
| 修改 HOSTS 需先进「高级编辑」并二次确认 | HOSTS 页 |

## 架构概览

```text
                        ┌──────────────────────────────┐
                        │        main.py 启动入口        │
                        │  单实例互斥 → 日志 → Qt → 窗口  │
                        └───────────────┬──────────────┘
                                        │
        ┌───────────────────────────────┼───────────────────────────────┐
        │                               │                               │
        ▼                               ▼                               ▼
┌───────────────┐             ┌──────────────────┐            ┌─────────────────┐
│  app/ui/      │  只读消费    │  core/           │  唯一写系统 │  app/report.py  │
│  7 页面+设置  │ ──────────▶ │  检测引擎        │ ─────────▶ │  HTML/JSON/TXT  │
│  自绘控件主题 │             │  修复引擎/备份层  │            │  app/logging_   │
└───────┬───────┘             └────────┬─────────┘            │  setup(审计)    │
        │                              │                       └─────────────────┘
        │  进度/结果（Qt 信号）          │
        └──────────────────────────────┘
                                       │
                          ┌────────────▼─────────────┐
                          │  Windows 原生能力          │
                          │  netsh / ipconfig / route │
                          │  reg / winreg / WMI-CIM   │
                          │  dnsapi!DnsQuery_W        │
                          └───────────────────────────┘
```

两条硬边界：

- **`core/**` 不 import 任何 Qt**。检测与修复引擎可脱离 UI 单独运行、单独测试（`tools/verify_repair.py` 就是这么用的）。
- **系统写入只有一条路**：所有修改经 `core/backup.py` 的 `BackupStore.capture*()` 记录后，才由 `core/repair/*_actions.py` 的 `apply()` 执行。没有例外。

## 项目结构

```text
LanPulse/
├── core/                  检测与修复引擎（无 UI 依赖）
│   ├── models.py          唯一契约：CheckResult / DiagnosticReport / ActionResult
│   ├── registry.py        检测单元注册与异常隔离
│   ├── checks/            14 个检测单元
│   ├── repair/            15 个登记动作（含暂停项） + 事务编排 + 回滚
│   ├── backup.py          备份/回滚中间层（唯一写系统入口）
│   ├── region.py          跨区域剖面与网络环境识别
│   ├── settings.py        设置持久化
│   └── i18n.py            运行时语言切换
├── app/
│   ├── ui/                主题、自绘控件、9 个页面
│   ├── report.py          HTML / JSON / TXT 报告导出
│   ├── sysutil.py         提权 / 单实例 / 环境自检
│   ├── i18n_zh.py / i18n_en.py
│   └── logging_setup.py   运行日志 + 审计流水
├── installer/             Inno Setup 脚本与许可证
├── scripts/               构建脚本
├── tests/                 单元测试
└── docs/                  设计与使用文档
```

几个值得注意的位置：

| 路径 | 说明 |
|---|---|
| `core/context.py` | 单次体检的只读快照：网卡、HOSTS 原文、命令输出全部惰性采集并缓存，避免 14 个单元各自 `PowerShell` 一遍 |
| `core/platform_win.py` | 所有 Windows 调用的唯一出口（命令执行、原子写入、网卡采集、版本判定） |
| `core/action_ids.py` | 15 个动作的元数据单一来源；检测只输出 id，UI 只按 id 查表，引擎只按 id 派发 |
| `core/repair/rollback.py` | 唯一回滚实现；暂停及未确认旧注册表项先阻断，其他支持项按 `kind` 分派并做必要权限预检 |
| `tools/verify_repair.py` | 修复引擎自测脚本：规划、参数校验、`dry_run` 执行、回滚，全程不修改系统 |

## 技术栈

| 维度 | 选择 | 理由 |
|---|---|---|
| 语言 | Python 3.12 | 系统调用用 `ctypes` / 标准库即可完成，无编译依赖，迭代快 |
| UI | PySide6 6.8（Qt 6, LGPL） | 自绘能力强（`QPainter` 画渐变弧与发光）、高 DPI 友好、商用授权清晰；比 Electron 小一个量级 |
| 打包 | PyInstaller 6.22，**单目录模式** | 单文件模式每次启动都要解压 Qt 运行时，冷启动 3-6 秒且杀软误报率高；单目录冷启动 < 1.5 秒 |
| 安装包 | Inno Setup 6 | 脚本简单、有官方简体中文语言文件、产物与绿色包都从同一份 spec 产出 |
| 系统调用 | `netsh` / `ipconfig` / `route` / `reg` / WMI-CIM / `winreg` / `dnsapi!DnsQuery_W` / `wininet` | 全部 Windows 原生，无第三方驱动或服务，兼容面最广 |
| 数据格式 | JSON（报告 / 备份清单）、旧 `.reg`（注册表历史记录，仅供核对）、HTML（可视化报告） | 无数据库，用户可用记事本查看；仅支持恢复的记录可用于尝试手工还原 |
| 测试 | pytest：逻辑、合成提供程序以及 Windows 离屏 Qt 双语界面回归 | CI 无需交互式窗口或管理员权限；不代表真实网络恢复或所有 DPI／辅助技术组合均已验证 |

**运行时依赖为零**：开发与打包只额外需要 `PySide6`、`PyInstaller`、`pytest` 三个包（见 [`requirements-dev.txt`](requirements-dev.txt)），程序本体只用标准库 + PySide6。

## 文档导航

| 文档 | 面向谁 | 内容 |
|---|---|---|
| [使用说明](docs/使用说明.md) | 普通用户 | 每页怎么用、怎么看结论、出问题怎么还原 |
| [设计方案](docs/设计方案.md) | 开发者 / 评审 | 技术选型理由、安全机制、13 个实测缺陷与修复、验证数据 |
| [闭环实测报告](docs/闭环实测报告.md) | 关心安全性的人 | 历史实测记录：12 项状态零差异，不代表当前暂停项或其他环境的实际恢复 |
| [CONTRIBUTING.md](CONTRIBUTING.md) | 贡献者 | 开发环境、跑测试、构建、代码规范、提交规范 |
| [SECURITY.md](SECURITY.md) | 安全研究者 | 漏洞报告渠道、响应时限、支持版本 |
| [CHANGELOG.md](CHANGELOG.md) | 所有人 | 版本变更记录（Keep a Changelog 格式） |

## 更新日志

完整版本历史见 **[CHANGELOG.md](CHANGELOG.md)**；每个版本的二进制与变更摘要见 **[Releases](https://github.com/Levanll/LanPulse/releases)**。

## 后续规划

### 已在路上

- [ ] **代码签名** —— 目前未签名，运行时可能出现 SmartScreen 提示；计划申请 OV/EV 证书后签名发布
- [ ] **管理员权限下的完整闭环验证** —— 现有测试覆盖纯逻辑与只读路径，「执行 → 回滚」的完整闭环仍以人工 `dry_run` 为主，需要在真实管理员环境补验
- [x] **区域剖面扩充** —— 已从 3 套粗粒度细分；v1.2.0 发布 11 套，澳门作为第 12 套补充于其后

### 考虑中

- [ ] 把检测与修复引擎做成可独立调用的 CLI（`core/` 已经没有 UI 依赖，主要是缺一个入口）
- [ ] 报告增加按问题类型折叠的「维修工单」视图
- [ ] 更多语言的文案表（`t()` 与语言包机制已就绪，只缺翻译）

### 明确不做

- ❌ 遥测、崩溃上报、使用统计
- ❌ 云端账号、配置同步
- ❌ 自动修改 VPN / 隧道网卡的 DNS 与 MTU（会破坏用户既有配置）
- ❌ 任何形式的「静默修复」——所有修改必须由用户勾选并确认

## 贡献与致谢

欢迎 Issue 与 PR。开始之前请读 [CONTRIBUTING.md](CONTRIBUTING.md)，其中有三条不能破的约定：

1. **不引入新的第三方运行时依赖**（PySide6 与标准库已经够用）
2. **所有面向用户的文案走 `t()`**，不硬编码中文或英文
3. **涉及系统修改的代码必须走 `core/backup.py`**，不允许绕过备份层直接写系统

### 缺陷报告

提交前请先看 [已有 Issues](https://github.com/Levanll/LanPulse/issues)。请填写 LanPulse 版本、Windows 版本和复现步骤。公开 Issue 中只需提供与问题相关、已脱敏的检测结果或日志片段。完整报告保存确认可仅本次省略原始证据，不改变全局设置；全局关闭时不能在本次包含。省略原始证据不等于匿名。公开反馈请优先使用应用内脱敏摘要，不要上传完整报告或完整日志。

### 致谢

- [PySide6 / Qt](https://www.qt.io/) —— 界面与自绘控件的底座
- [PyInstaller](https://pyinstaller.org/) —— 让 Python 程序能变成一个双击就开的 exe
- [Inno Setup](https://jrsoftware.org/isinfo.php) —— 安装包
- 所有报告过问题的用户 —— 本项目的 9 个实测缺陷里，有一半来自真实环境的反馈

### Star History

[![Star History Chart](https://api.star-history.com/svg?repos=Levanll/LanPulse&type=Date)](https://star-history.com/#Levanll/LanPulse&Date)

## 隐私速览

| 问题 | 答案 |
|---|---|
| 会上传数据吗？ | **不会。** 代码里没有任何上传逻辑，没有遥测、没有账号、没有云同步 |
| 会联网吗？ | 两种情况。**体检**：DNS 查询和 ICMP/TCP 探测，用于判定解析耗时与连通性。**检查更新**：只在首次询问后且你同意时启用，向官网 GET 一个版本号文件（`latest.json`）。两者均不携带账号、设备标识或使用统计；网络对端可能获知请求源 IP 与探测目标 |
| 检查更新会泄露什么？ | 请求本身只有固定的 `User-Agent: LanPulse/<版本号>`。服务器不可避免地会看到你的 IP（任何 HTTPS 请求都是如此），但这属于传输层事实，不是本程序收集的数据。默认关闭，设置里随时可关 |
| 报告会包含哪些设备和网络信息？ | 报告在本机生成，但可能包含主机名、IP 地址、网卡名称和网关等信息。**公开反馈时只粘贴相关的脱敏片段** |
| 数据存在哪？ | 全部在 `%LOCALAPPDATA%\LanPulse\`：`backups/`（备份）、`logs/app.log`（运行日志）、`logs/audit.jsonl`（操作审计）、`settings.json`（设置） |
| 怎么彻底删除？ | 删程序目录，再删 `%LOCALAPPDATA%\LanPulse\`。**删除前请确认不再需要回滚** |
| 可以关闭联网探测吗？ | 可以。**设置 → 检测策略 → 允许联网探测** 关掉后，所有需要外网的检测项跳过，只看本地配置 |

## 许可证

本项目基于 **[MIT License](LICENSE)** 发布，Copyright (c) 2026 LanPulse Contributors。

你可以自由使用、修改、分发、商用，包括闭源分发；保留版权声明与许可证文本即可。

> **关于修改系统配置。** MIT 许可证按「现状」提供软件，不附带任何担保。本工具的受支持修复会真实修改 Windows 的 DNS、HOSTS、部分 TCP/IP 参数与防火墙设置——**请务必在执行前确认备份目录可写**（环境自检会告诉你），并对自己的系统负责。

环境自检保留系统时间一栏，但将时钟准确性标为未验证：本机系统文件时间戳不是独立校时基准。此项不再读取文件时间、不判断时钟故障或校验成功，也不发起同步或修改设置。

---

<div align="center">

**[⬆ 回到顶部](#lanpulse)**　｜　[English](README_EN.md)　｜　[报告问题](https://github.com/Levanll/LanPulse/issues/new/choose)

</div>

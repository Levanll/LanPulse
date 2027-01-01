# 交接文档（HANDOFF）

> 面向：接手继续开发的新会话
> 2026-12-22 新路线（当前开发候选）：从实际用户网络故障和同类工具出发。微软 NCSI 文档说明系统报告的连接状态可能与实际连通性不同；新增 Windows 显示未联网场景，将本地系统状态与独立探测分开显示，不据此改变评分或自动修复。后续优先评估间歇断网时间线及用户指定目标的分层诊断。当前实际发布状态始终以 GitHub 最新正式版为准。
> 2026-12-22：v1.7.1 已发布，含只读本机近期 Wi-Fi 连接记录摘要。下一候选仅在用户手动请求且允许联网探测时，对单个完整 ASCII 主机名使用系统名称解析；不直接连接网站，不更改设置、不保存域名或地址、不改变报告或评分。系统解析可能使用 HOSTS 或缓存，浏览器安全 DNS/代理可能走不同路径；等待超时不证明 DNS 故障。合成测试验证限时等待、单个未结束系统请求、取消与迟到结果隔离，真实 Windows 系统解析行为未实测。
> 2026-12-24 候选：新增显式 Windows 首选连接费用策略及用量限制只读观察，针对网页能打开但后台同步/更新暂停或有限套餐误用。固定本机 Windows PowerShell 5.1 WinRT 投影（单进程5秒），只调用 NetworkInformation.GetInternetConnectionProfile 一次、适用 profile 的 GetConnectionCost 一次，不枚举/回退/调用 signal bars、GetDataPlanStatus 或任何使用历史。null profile 与无法确认独立；严格 NetworkCostType 实际 enum 类型相等且底层 Int32，仅0 Unknown/1 Unrestricted/2 Fixed/3 Variable，其他类型/未知值未确认不推断；后台限制、接近限额、超过限额、漫游四标志独立精确 bool，缺失/错误/非 bool 各为未确认而非否，即使类别不限量或未知也保留独立标志。不读/显示/保存数据套餐金额、配额、流量、账户、运营商、SSID、网卡或连接标识；严格闭合 JSON、重复键/超长/异常输出拒绝。显式读取/停止丢弃/清除与独立滚动详情，不更改现有时间线、修复前后对照、普通体检、启动或 Bufferbloat。仅 Windows 首选 profile 的时点提示，不代表实际应用/浏览器/VPN 路由、账单、剩余配额、实际流量、连通性或应用同步/更新暂停原因；未知或无 profile 不意味着不限量/未联网。核查预期连接按流量计费设置及应用自身设置，受管理环境咨询 IT，不据此修改限额或策略；有限套餐在可选耗流量检测（现有缓冲膨胀负载测试）前自行核实，不自动限制/改探测或评分。合成 PS enum 类型/独立标志、严格 JSON、双语 Qt 生命周期与窄窗测试，不读取实际 WinRT 提供程序或联网。依据：[GetInternetConnectionProfile](https://learn.microsoft.com/en-us/uwp/api/windows.networking.connectivity.networkinformation.getinternetconnectionprofile)、[GetConnectionCost](https://learn.microsoft.com/en-us/uwp/api/windows.networking.connectivity.connectionprofile.getconnectioncost)、[ConnectionCost](https://learn.microsoft.com/en-us/uwp/api/windows.networking.connectivity.connectioncost)、[NetworkCostType](https://learn.microsoft.com/en-us/uwp/api/windows.networking.connectivity.networkcosttype)、[Windows 按流量计费连接](https://support.microsoft.com/en-us/windows/experience/connectivity-networking/metered-connections-in-windows)。
> 2026-12-24 候选：新增显式读取 Windows 自动检测代理设置（WPAD 配置）的只读提示，针对浏览器与应用代理表现不同或系统代理提示。固定本机 WinHttpGetIEProxyConfigForCurrentUser 读取当前进程用户当前活动连接（LAN/拨号/VPN），不触发发现，不查询 DNS/DHCP，不下载/运行 PAC。单个 PowerShell 进程 5 秒时限；C# Winapi 精确入口、系统目录 DLL 搜索、顺序布局原始 Int32 BOOL + 三个 IntPtr，验证指针宽度 4/8 时大小16/32及偏移0/4/8/12或0/8/16/24，零初始化，仅原始成功1和标志0/1确认关闭/开启。绝不解引用、转换或输出字符串/指针/用户身份；finally 对不同非空指针各尝试一次 GlobalFree，即使 getter 失败或异常；重复指针、释放失败或其他异常均未确认，继续尝试其他不同指针、不重试。进程异常终止或超时不承诺 finally 已执行；Add-Type 可能产生仅含固定代码的临时编译文件，编译/受限模式失败未确认，不写入用户设置。严格闭合 JSON、拒绝重复键/超长或错误输出。显式读取按钮、停止丢弃/清除及只读滚动详情，不随普通体检或启动调用，不增加评分、修复、配置修改、联网或持久化。结果只是当时配置，不证明 WPAD 实际允许、尝试或成功、浏览器/应用实际代理、PAC 内容、VPN/策略或故障；以不同账户提升权限时可能与交互用户不同。核对预期账户与连接的 Windows 代理设置，受管理环境咨询 IT，不据此更改代理/PAC/VPN/策略。Windows CI 仅 PowerShell 语法及同程序集 C# 合成 delegate/假指针布局释放契约、严格封装与双语 Qt 生命周期/窄窗测试，不调用真实 getter 或 GlobalFree、不验证实际客户端配置。依据：[微软 getter](https://learn.microsoft.com/en-us/windows/win32/api/winhttp/nf-winhttp-winhttpgetieproxyconfigforcurrentuser)、[结构定义](https://learn.microsoft.com/en-us/windows/win32/api/winhttp/ns-winhttp-winhttp_current_user_ie_proxy_config)、[GlobalFree](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-globalfree)、[自动代理支持](https://learn.microsoft.com/en-us/windows/win32/winhttp/winhttp-autoproxy-support)。
> 2026-12-24 候选：收紧现有 DNS UDP 对照响应归属，针对错误问题、非对应 A 或不完整回应造成误判。仅接受原 IPv4 来源地址及端口53的完整二元组，原事务编号、标准响应、恰一个问题且名称（ASCII 大小写无关）、IN/A 类型与类匹配；原查询最多271字节；拒绝 TC、保留 Z 位、未请求 EDNS 的 OPT、名称越界或未确认压缩指针、完整接收缓冲区、任何声明 RR 框架不完整或额外尾部字节。仅匹配问题 owner 或 Answer 中单一无歧义 CNAME 链的 A 证据，排除其他 owner、Authority/Additional A、拒绝冲突/循环；未知类型 RDATA 仅校验声明帧边界，不做完整语义认证；不支持或不确定的压缩布局保守不采信，不声称 DNSSEC/身份认证、Windows 客户端路径或劫持结论。未确认报文不增加发送次数，在原 deadline 内继续接收；Windows recvfrom 的 WSAEMSGSIZE 等 OSError 仍按原异常路径退出，不能保证所有超长报文均继续接收。接收时与解析完成时均须在原预算内，RTT 仍为接收时间减开始时间，不含解析耗时，无 TCP fallback、重试、探测目标/期限、原比较门槛、评分规则、修复建议或证据结构变更；结果可能因不采信报文而变为现有未知；Bufferbloat 沿用同一 query_dns 仅在有效 A 时纳入 RTT，严格筛选可能减少有效样本，不修改评级阈值。合成包与 mock socket 验证，无真实发送或网络查询。依据：[RFC 5452](https://www.rfc-editor.org/rfc/rfc5452.html)、[RFC 1035](https://www.rfc-editor.org/rfc/rfc1035.html)、[RFC 2181](https://www.rfc-editor.org/rfc/rfc2181.html)、[Windows DNS 客户端故障排查](https://learn.microsoft.com/en-us/troubleshoot/windows-client/networking/troubleshoot-dns-client-resolution-issues)、[dnspython DNS Query Support](https://dnspython.readthedocs.io/en/latest/query.html)。
> 2026-12-24 候选：网页分层计时沿用原固定直连 HTTPS 样本，只在原证书校验异常捕获时从 Python SSLCertVerificationError.verify_code 严格整数映射闭合类别：尚未生效、已过期、自签名相关、签发者/证书路径失败、主机名不匹配、IP 地址不匹配、未知。每个样本仅在一致的校验失败记录中展示中性类别，无新增原始编号或证书字段；正常握手或通用 TLS 异常不展示。证书可能位于链中，时间类不证明本机时钟错误，名称/信任类不证明拦截或 DNS 劫持；不是浏览器信任路径结论。保留原错误、状态、时序、证书验证、评分、修复、报告原始证据、连接及请求行为，无新增联网、重试、降级或修改。合成 SSL 异常和 socket、严格类型/矛盾记录、双语报告及原结果对照测试；无真实网络验证。依据：[Python 3.12 SSL](https://docs.python.org/3.12/library/ssl.html#ssl.SSLCertVerificationError)、[OpenSSL 3.0 X509 错误常量](https://github.com/openssl/openssl/blob/openssl-3.0/include/openssl/x509_vfy.h.in)、[OpenSSL 错误语义](https://docs.openssl.org/3.0/man3/X509_STORE_CTX_get_error/)、[Windows 时间设置](https://support.microsoft.com/en-us/windows/experience/personalization/set-time-date-and-time-zone-settings-in-windows)。
> 2026-12-24 候选：新增显式本机 System 日志经典 Tcpip 来源事件 4199 的匿名地址冲突提示计数，针对间歇断网、地址冲突提示或 DHCP 获取异常。固定本地 EventLogQuery（严格来源及渠道大小写、Int32 事件 ID、DateTime 时间），读取开始时单一 UTC 过去 24 小时，0–不足1／1–不足6／6–24 小时（含24），拒绝未来、超范围、未指定或歧义/无效本地民用时间；逆日志顺序 BatchSize=1、前200条加验证哨兵、5秒时限，缺失/禁用/不可用/格式异常/空/超限区分。只读事件元数据，不读取正文、属性、事件记录 ID 或 IP/MAC/设备标识，不联网探测、写配置、自动评分或修复、不持久化。该狭义来源/事件匹配不证明当前存在重复地址、IP 协议族、网卡、掉线原因或可达性；DAD 与 ARP 探测交互也可能产生冲突提示，空结果不证明无冲突或所有客户端支持此来源。核对预期自动/手动 IP，必要时咨询路由器管理员或 IT 核对 DHCP 保留/排除范围，不关闭 DAD 或 IPv6、强制静态地址或重置网络。显式读取/停止丢弃/清除及独立只读滚动详情，合成 PowerShell parser/时间边界与记录、严格 JSON、双语 Qt 生命周期测试；未读取真实 Windows 日志，未验证各客户端兼容性。依据：[微软事件4199说明](https://learn.microsoft.com/en-us/troubleshoot/windows-server/networking/event-4199-windows-client-cannot-get-ip-address-dhcp-server)、[Windows Event Log 查询](https://learn.microsoft.com/en-us/windows/win32/wes/consuming-events)。
> 2026-12-23：手动静态 IPv4 DNS 与恢复自动获取、DNS 备份回滚的提示补充加密 DNS 边界。仅原 IPv4 来源、适用的顺序地址及已确认注册模式被备份/读回，DoH/DoT 模板、自动升级/回退及策略不在备份范围，回滚不确认此前加密设置恢复，读回不证明实际加密流量。更换地址可能影响可用加密方式，不推断特定 setter 必然修改加密配置；必须使用加密 DNS 时取消并核对预期连接/咨询 IT，不关闭加密或启用未加密回退。独立缓存清理不受此提示影响；无新增命令、查询、探测、备份字段、修复逻辑或评分。回滚窗口保留独立完整项目列表，并将完整警告放入独立有标题、可滚动的只读区，默认取消按钮不变，避免窄窗/大字体裁切。合成双语 Qt 确认及回滚窗口测试、较大字体滚动及旧计划测试，不执行真实设置或验证加密传输。依据：[netsh DNS 客户端](https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/netsh-dnsclient)、[DoH 客户端配置](https://learn.microsoft.com/en-us/windows-server/networking/dns/doh-client-support)。
> 2026-12-23：新增显式本机 DoH（DNS over HTTPS）目录与接口 DNS 配置关联摘要，用于 Windows 与浏览器 DNS 表现不同的排查。顺序非原子固定本机 Get-DnsClientDohServerAddress 前 256 条+超限哨兵、Get-DnsClientServerAddress 前 128 条+哨兵，共用一个 PowerShell 进程 5 秒时限；真实 MSFT_DNSClientDohServerAddress / MSFT_DNSClientServerAddress CIM 行、Root/StandardCimv2 命名空间，仅严格 String ServerAddress、Boolean AutoUpgrade/AllowFallbackToUdp 和 StringArray ServerAddresses，字段错误分别未知，超 16 项数组整条排除。字面严格四段规范 IPv4 或 ASCII 十六进制冒号 IPv6，TryParse 类型/字节，排除非规范、作用域标记、链路本地、映射、点分嵌入及不支持的地址形式；进程内去重和字节键从不序列化。目录地址记录无效、读取失败或超限时不继续读取接口配置，仅返回未确认状态，不把未读取结果当作零；目录重复键即使标志相同也不明确。有效配置出现次数/额外重复项/不同键和八种结果闭合；接口记录/数组超限、无效只代表已检查子集。 目录可能预置未用项、接口配置可能返回断开及虚拟接口，匹配并不确认当前连接使用该服务器；有目录重复时严格校验封装不允许将所有目录不同键计为唯一标志匹配。唯一匹配目录键的自动升级是才解释回退是/否/未知，自动升级否不解释回退，未知独立；目录无匹配不证明禁用 DoH 或明文、标志不证明实际解析器、流量、传输、应用/接口/浏览器/VPN/NRPT 路径或生效策略。另在 Windows 网络/以太网或 Wi-Fi 的 DNS 服务器分配和浏览器安全 DNS 核对预期连接；受管理电脑咨询 IT，不关闭加密 DNS 或启用未加密回退。显式读/停止/清除/只读弹窗，无目标地址/模板/网卡身份展示或持久化、无 DNS 查询、联网探测、写配置、评分或修复。合成真实类型 CIM、PowerShell parser、模拟完整固定命令、严格计数/JSON 和双语 Qt 窄窗生命周期测试，未查询真实提供程序，未验收客户端兼容性或实际 DNS 传输。依据：[Get-DnsClientDohServerAddress](https://learn.microsoft.com/en-us/powershell/module/dnsclient/get-dnsclientdohserveraddress)、[DoH 类、标志](https://github.com/MicrosoftDocs/windows-powershell-docs/blob/main/docset/winserver2025-ps/DnsClient/Set-DnsClientDohServerAddress.md)、[接口 DNS 类](https://learn.microsoft.com/en-us/windows/win32/fwp/wmi/dnsclientcimprov/msft-dnsclientserveraddress)、[DoH 客户端与策略](https://learn.microsoft.com/en-us/windows-server/networking/dns/doh-client-support)。
> 2026-12-23：新增本机物理有线网卡接收/发送链路速率只读摘要，针对有线速度偏慢。一次固定本机 Get-NetAdapter -Physical -ErrorAction Stop（5 秒时限），前 64 条记录加一条识别超限；真实 MSFT_NetAdapter / Root/StandardCimv2 CIM 行仅接受 HardwareInterface/Virtual 严格布尔、NdisPhysicalMedium UInt32=14（802.3），0/19/无映射介质未知，明确其他介质排除；MediaConnectState UInt32=1/2 分辨已连接/未连接，其他或错误未知。仅明确硬件非虚拟有线已连接的记录独立接收/发送 UInt64 正值且排除 MaxValue 未知哨兵，精确整数换算 Mbit/s，不猜双工或零速率；记录数闭合、匿名两速率配对和未知/无效/排除/超限，非唯一网卡数或同一网卡跨次匹配。仅驱动报告值，不代表实际吞吐量、网线质量、ISP 网速、当前应用路径、故障或互联网可达性；100 Mbit/s 或收发速率不同可能符合设备预期，另行在 Windows 以太网设置核实所需网卡；若低于预期，检查正常网线和支持该速率端口，受管理电脑咨询 IT，不强制速率/双工或修改电源配置。不显示或保存身份、地址、名称、不持久化、不探测/更改配置或评分/修复。显式启动停止清除及独立可滚动只读弹窗，合成真实类型 CIM 行、PowerShell parser、模拟固定命令、严格 JSON 和双语 Qt 生命周期/窄窗测试；不查询真实提供程序，未验证客户端兼容性。依据：[MSFT_NetAdapter](https://learn.microsoft.com/en-us/previous-versions/windows/desktop/legacy/hh968170%28v%3Dvs.85%29)、[Get-NetAdapter](https://learn.microsoft.com/en-us/powershell/module/netadapter/get-netadapter)、[NDIS 链路速率（ULONG64/-1 未知）](https://learn.microsoft.com/en-us/windows-hardware/drivers/ddi/ntddndis/ns-ntddndis-_ndis_link_speed)、[NDIS 端口状态](https://learn.microsoft.com/en-us/windows-hardware/drivers/ddi/ntddndis/ns-ntddndis-_ndis_port_state)。
> 2026-12-23：新增本机 Windows Firewall ActiveStore 配置文件只读策略摘要，用于本地允许规则似乎不生效或部分应用联网异常时核实三项配置。固定本机 Get-CimClass 单一真实 MSFT_NetFirewallProfile（Root/StandardCimv2）类；仅接受三个 UInt16 属性声明的精确 Values/ValueMap 三组字符串对应关系，规范十进制、去重、固定 True/False/NotConfigured 或 Allow/Block/NotConfigured 含义，不猜数字、不反射 Setter/COM。无法确认全部映射时不查询配置；其余固定 Get-NetFirewallProfile -PolicyStore ActiveStore 最多返回四条检查，超过三条拒绝接受；域/专用/公用名称严格验证，缺失/重复不接受配置值，类型/枚举无效字段独立未知，记录数量闭合。两个本机读取共享一个 PowerShell 进程 5 秒时限；只显示 AllowInboundRules、AllowLocalFirewallRules、DefaultOutboundAction 的固定枚举，不把未配置等同否或默认值，不确认实际活动网络、防火墙启用、具体规则、流量判定或可达性。受管理电脑咨询 IT，不关闭防火墙；不枚举规则/端口/地址/日志/网络标识，不持久化、不探测或更改设置、评分/修复。显式启动/停止/清除及只读滚动弹窗，合成任意数值元数据、真实类型 CIM 合成行及 PowerShell parser 验证，不查实际类或配置提供程序，不代表真实映射/客户端兼容性已验收。依据：[ActiveStore](https://learn.microsoft.com/en-us/powershell/module/netsecurity/get-netfirewallprofile)、[CIM 类](https://learn.microsoft.com/en-us/windows/win32/fwp/wmi/wfascimprov/msft-netfirewallprofile)、[Values/ValueMap](https://learn.microsoft.com/en-us/windows/win32/wmisdk/value-map)、[防火墙规则合并](https://learn.microsoft.com/windows/security/operating-system-security/network-security/windows-firewall/rules)。
> 2026-12-23：新增 IPv4/IPv6 本机可见协议绑定摘要，用户显式发起一次固定 Get-NetAdapterBinding（限定 ms_tcpip 和 ms_tcpip6，不包含隐藏绑定/网卡，5 秒时限）。在本机以类型严格的 MSFT_NetAdapterBindingSettingData / Root/StandardCimv2 CIM 行投影，仅接受固定 ComponentID 字符串及 Enabled 布尔值；检查最多前 256 条并用第 257 条判断超限，独立计 IPv4、IPv6 启用/禁用记录及无效记录，计数闭合；空、失败、格式异常、部分及超限区分。计数是返回的记录（含可能的可见虚拟网卡），不去重、不配对、不代表所有网卡或路径；缺少记录不证明禁用，启用不证明已分配地址、路由、全局 IPv6 配置、应用路径或可达性。建议不为排障禁用 IPv6，受管理电脑咨询 IT。不读出身份或地址、不访问远端、不评分或建议修复、不改绑定；使用显式启动/停止/清除的只读滚动弹窗。合成 CIM 对象、PowerShell parser、严格 JSON 及双语 Qt 生命周期/窄窗测试，不查询实际提供程序，客户端兼容性未实测。依据：[Get-NetAdapterBinding](https://learn.microsoft.com/en-us/powershell/module/netadapter/get-netadapterbinding)、[CIM 类](https://learn.microsoft.com/en-us/windows/win32/fwp/wmi/netadaptercimprov/msft-netadapterbindingsettingdata)、[IPv6 配置注意](https://learn.microsoft.com/troubleshoot/windows-server/networking/configure-ipv6-in-windows)。
> 历史记录（2026-12-23，当时行为，当前已暂停 NetBIOS 写入及自动回滚）：NetBIOS 历史动作 `netbios.disable_public` 仅保留为明确的高级兼容调用，移除所有自动建议、旧报告派生动作及默认/批量安全勾选；不添加新手动入口，仍保留已有动作 ID、注册表读写、备份及回滚。风险标记中等；IP 地址范围不是 Windows Public 网络分类。预览区分注册表未设置与 0、1、2，不能推断缺失值的实际模式；旧式名称解析、共享与打印机访问可能受影响，受管理网络先咨询 IT。当前主网卡可能不同于体检或预览；同一动作实例准备备份后，只允许在当前主网卡 GUID 与该备份的规范化 GUID 一致时写入，失配/缺失或已消费的备份拒绝写入。仅成功执行既有写入才记录此次 GUID；读回必须匹配该 GUID，缺失/失配、已跳过、失败及新尝试均不得复用旧的成功绑定。保留已有显式未准备备份的兼容调用；核对仅使用修复上下文的主网卡 GUID（清单可能来自缓存，不新增刷新）；非原子，也不绑定上次体检目标。读回只证明该 GUID 的注册表值，不证明运行时生效、免重启或可达性，不增提供程序查询、不改配置命令。合成旧报告/根因筛选、双语 Qt 计划与确认及注册表 Mock 测试，无实际系统读写。依据：[Windows 网络类别](https://learn.microsoft.com/en-us/troubleshoot/windows-client/networking/domain-joined-machines-cannot-detect-domain-profile)、[SMB 直连与 NetBIOS 兼容限制](https://learn.microsoft.com/en-us/troubleshoot/windows-server/networking/direct-hosting-of-smb-over-tcpip)。
> 2026-12-23：DHCP 续租与两条 TCP/IP / Winsock 重置动作增加独立恢复途径确认，受管理电脑先咨询 IT、保存工作并避免依赖将被中断的当前远程连接。只在用户已经选择上述动作后，于执行前统一弹窗强制勾选，与既有可选高风险确认独立；取消默认、Esc 安全，演练不更改设置。续租可能丢失原租约且地址层验证不证明联网；协议栈重置需要重启，重启前仅可尝试恢复备份的注册表参数，不是完整恢复保障。统一弹窗现为限宽限高初始尺寸、可滚动只读正文，全部动作/警告、两个确认框和按钮分离；确认框保留原生可访问控件，完整可点击说明另行自动换行，避免英文宽度溢出；不新增远程会话检测、联网探测或改变修复/回滚引擎及命令。合成 Qt 测试覆盖双语、全选、大段滚动、按键、独立勾选及取消，未执行真实修复。依据：[ipconfig](https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/ipconfig)、[TCP/IP 重置](https://learn.microsoft.com/troubleshoot/windows-server/networking/reset-tcp-ip-net-shell)、[Winsock 重置](https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/netsh-winsock)。
> 2026-12-23：新增 NAS/共享可见但访问拒绝时的本机 SMB 客户端配置摘要。仅用户显式读取一次 Get-SmbClientConfiguration（5 秒时限），限定单一 MSFT_SmbClientConfiguration CIM 对象、Root/Microsoft/Windows/Smb 命名空间，仅严格确认 RequireSecuritySignature 与 EnableInsecureGuestLogons 布尔属性，缺失/错误独立标未确认。签名要求或拒绝访客并非故障，允许访客也不证明共享可访问；核实目标设备固件、服务器端签名、认证账户及权限，受管理网络咨询 IT，不关闭签名、不启用不安全访客、不关闭防火墙。不枚举共享、会话、凭据或地址，不连接目标、不持久化、不改评分/修复/配置。详情为只读滚动弹窗；合成 CIM、语法和离屏 Qt 测试未查询真实提供程序。依据：[SMB 签名](https://learn.microsoft.com/en-us/windows-server/storage/file-server/smb-signing)、[不安全访客说明](https://learn.microsoft.com/en-us/troubleshoot/windows-server/networking/guest-access-in-smb2-is-disabled-by-default)、[Get-SmbClientConfiguration](https://learn.microsoft.com/en-us/powershell/module/smbshare/get-smbclientconfiguration?view=windowsserver2025-ps)、[CIM 类型](https://learn.microsoft.com/previous-versions/windows/desktop/smb/msft-smbclientconfiguration)。
> 2026-12-23：新增休眠前/唤醒后手动无探测对照，用户自己完成休眠与唤醒、分别主动采集。每次顺序复用现有接口/NCSI 基础汇总（不读取 WinRT 格数）及现存 Net 类设备代码，每项 5 秒时限；两次结果仅进程内存，字段独立比较，未知不可比较。停止丢弃本次结果，重新采集基线清除旧基线/对照（失败不恢复旧值），清除/退出丢弃结果。对照详情使用独立只读弹窗、按实际场景可见宽度限制新控件，窗口重开详情不触发任何采集。无实际睡眠检测、设备身份、位置/名称/地址、网络探测、自动修复、持久化或健康结论，不保证同一网卡或同一网络；字段非同时采集。仅合成数据与离屏 Qt 验证。
> 2026-12-23：在既有约一分钟本地连接状态观察中增加首选 Wi-Fi 信号格数。沿用显式启动/停止、最多六次采样及每次同一 PowerShell 进程 5 秒上限（任一读取超时可能导致整个样本不可用）；仅调用 Windows PowerShell 5.1 WinRT 首选连接、Wi-Fi 类型及 0–5 格数（或空）接口。区分没有首选连接、非 Wi-Fi、格数未返回及无法确认；独立显示每次读回，不比较不同首选连接的趋势。首选连接可能改变，不表示所有网卡或互联网可达性。无 SSID/BSSID、位置数据、额外联网探测、持久化或系统配置修改；不回退至其它 WLAN API。仅以合成测试验证，不代表实际 WinRT 提供程序、驱动或权限行为已验收。
> 2026-12-23：下一候选为约一分钟的本地连接状态观察。用户显式开始或停止；最多六次，每约十秒读取接口类型状态计数与 Windows 报告的连通状态，分别总结可用样本是否变化，无法读取或样本不足明确提示。无新增联网探测、不改变设置、评分、修复或报告、不保留接口标识与历史；未观察到变化不能证明互联网稳定。根代理与独立代理的本地合成时钟、Qt 任务与取消验证通过，尚无真实 Windows 接口状态采集验证。
> 2026-12-23 下一候选：代理检测仅在允许联网探测时尝试配置的有效数字回环 TCP 端点，连接失败或确认手动服务器为空仅为警告；不判定实际代理路径，不自动推荐任何代理修改。个人预期代理/VPN 软件可重新打开后重测，受管控网络由 IT 核实；仅检查已确认个人弃用的手动代理设置，保留自动/PAC/VPN/受管控配置。历史动作 ID 与执行、备份、回滚行为保持不变，预览和回执不再承诺直连。合成测试和离屏界面验证，不进行真实连接或注册表修改。
> 2026-12-23 代理修复候选：有效数字回环端点连接失败或确认的手动代理空地址仅为警告，不等于全部应用断网或代理已废弃；不解析可疑主机名、无自动推荐或默认勾选代理重置，根因与旧报告建议过滤一致。仅指导用户核实本人预期代理/VPN，单位/学校先联系 IT，若确认本人已弃用手动代理才检查 Windows 手动代理设置；保留 PAC/自动检测/WinHTTP。保留既有代理修复引擎及备份、写入、验证行为，不承诺浏览器直连。合成测试和 Qt UI 验证未执行真实端口或注册表修改。
> 2026-12-23：代理建议之后增加当前代理警告详情的明确按钮，只在当前有效、非历史、非失败的代理结果含排查建议时出现。用户点击才请求打开固定 Windows 代理设置页，不接受报告内 URI、不修改设置，也不保证系统设置页实际可打开；失败时提示手动路径和 IT。仅合成系统调用与 Qt 验证，未实际启动 Windows 设置。
> 参考：[微软 NCSI 指南](https://learn.microsoft.com/en-us/windows-server/networking/ncsi/ncsi-overview)、[Windows 无线网络报告](https://support.microsoft.com/en-us/windows/experience/connectivity-networking/analyze-the-wireless-network-report)、[WinMTR](https://github.com/WinMTR/WinMTR-Official)、[PingPlotter](https://www.pingplotter.com/desktop/)。
>
> 2026-12-13 复核。v1.4.0 是诊断准确度专项发布，包含报告/根因统一评分、区域感知负载源与安全加固。发布基线已从 v1.3.3 推进到 v1.4.0。
>
> 新备份记录动作归属。旧会话无法区分同类动作时不自动单条恢复；完整协议栈及 WinINET 旧注册表快照仅供核对，不自动导入。NetBIOS 旧网卡注册表记录仅供核对，不自动恢复。WinHTTP 保持原样，历史动作 ID `proxy.reset` 与 `proxy.restore_auto` 的写入及自动回滚暂停。DHCP 续租无法保证取回原租约。缺失 HOSTS 仅支持同卷重建与撤销，撤销时保留模板副本，文件有变化则拒绝。
>
> 运行时加固已在本地验证。清单请求拒绝跳转，下载页限定为本项目 releases/latest。扫描按检测项边界协作取消，已在执行的系统调用需等返回或超时。主线程接收报告后才更新应用状态。设置持久化失败保留原件，关闭联网选项遇到写入失败时仍在本次运行生效。
>
> 2026-12-13 实机复核：v1.4.0 诊断准确度与修复回滚已在本机（管理员 + 无 VPN 及带 VPN 单项）完成实机闭环复验。实机 14 项全检中 13 项产出实测结论（`mtu` 实测 `1492 == 1492`、`firewall` 准确检出全关、`bufferbloat` 因测速源不可达安全报 `skip`）；`8` 个可自动验证的修复动作（`dns.set_public` / `dns.flush_cache` / `proxy.reset` / `firewall.ensure_enabled` / `tcp.autotuning` / `netbios.disable_public` / `mtu.optimize` / `hosts.clean_bad_lines`）全部通过「构造→修复→校验→回滚→复原」零差异闭环。发布前仍请单独检查安装、卸载、UAC、旧备份迁移与高风险动作。
> v1.4.0 诊断专项（含 `hosts` 写入 `WinError 5` 读锁回退修复）：主网卡优先选择总跃点数最低的活动默认路由，同分优先物理网卡，且过滤 `0.0.0.0` on-link 路由；MTU 仅在 1280 至 1500 范围内收敛后报告，区分大包超时与无 ICMP；DNS 的公网结果不相交不单独触发告警，首选回环时跳过对照；负载测试合计最多读取 24 MiB，要求至少两个与下载重叠的时延样本；HOSTS 写入使用 `pw.write_hosts_file()`（先重试原子替换，被系统读锁 `WinError 5/32` 拦截时才对已存在常规非符号链接文件回退原地覆写）。
> v1.4.0 独立复审修复（9 项）：虚拟/隧道主网卡的动作在 `plan()` 阶段优雅跳过，不再因一项备份失败中止整批；默认路由采集排除 on-link `0.0.0.0`；DNS 报文解析校验响应标志并支持标签+压缩指针混合名称，UDP 只采信目标源地址且受总 deadline 约束；`dns_slow` 在链路 INFO/上游异常/缺测三档下给出不同置信度与动作，且不吞掉被屏蔽的解析结果；MTU 大包超时单独文案、netsh 解析支持 9014 巨帧；网页分层计时修掉 0ms 假失败、超预算仍发包、全站证书失败漏报与慢层文案/动作不一致；负载线程重连封顶 8 次并有备用 ping 目标；TCP 启发式指标不再写错对象、网关禁 ICMP 时丢包率中性；`/32` 点对点接口不再误报网关不同网段。
> 历史 v1.4.0 发布基线；当前线上版本以 [GitHub 最新正式版](https://github.com/Levanll/LanPulse/releases/latest) 为准。
> 最新提交：以 `git log -1` 为准（不在此写死哈希——写死的值每提交一次就落后，本文件已因此过时过两次）
> 仓库：https://github.com/Levanll/LanPulse
>
> **v1.4.0 已发布**：诊断准确度专项 + 缓冲膨胀多 CA 区域感知负载源与预算保护（见第七节）。
> 缓冲膨胀负载源按区域剖面选择（`core/checks/bufferbloat_check.py` 的 `_load_urls(profile)`）：`cn` 剖面用 `CN_LOAD_URLS`（华为云 / 清华 TUNA / 腾讯 dldir1 / Cloudflare），其它剖面用 `LOAD_URLS`（Cloudflare 优先）。全部候选必须是 `https://`，证书校验保持标准验证、不得关闭。单源起速等待 `READY_TIMEOUT = 3.5s`，整个负载阶段总预算 `TOTAL_LOAD_BUDGET = 14.0s`，跨源合计读取上限 24 MiB；全部源失败时返回 `Severity.SKIP`，`evidence` 同时带 `tried_urls` 与 `load_errors`。
> 工作目录：本地 LanPulse 仓库根目录（各开发环境自行选择路径）。

---

## 一、这是什么

**LanPulse（澜脉冲）** —— Windows 桌面网络诊断与一键修复工具。

面向普通用户，不是技术员工具。三条不可违背的硬约束：

- **先备份、后修改、可回滚**，禁止不可逆操作
- **系统级改动必须确认**，不静默执行
- **不收集、不上传任何用户网络隐私数据**，全本地运行

技术栈：Python 3.12 + PySide6 6.8 + PyInstaller 6.22（onedir）+ Inno Setup 6.7.3。

> 2026-12-23 HOSTS 清理安全候选：同一解析口径只负责显示/诊断；批量清理使用更保守的全有或全无计划，保持历史清理资格上限，拒绝多别名、行内注释和不明确格式。写入前复核已保存备份清单、快照及当前字节，执行后核验预期结果；不保证原子比较替换，也不改变恢复默认、手动编辑或回滚。旧报告/单独 DNS 结果不再提供清理建议，界面仅能通过 HOSTS 页核对已加载快照后单独确认。动作还验证与核对时字节一致；无核对摘要的旧程序化调用安全拒绝写入，清理不能和恢复默认混用。旧实机闭环脚本不适用于该动作的新核对要求，不应作为本版实机证据。此改动仅通过合成文件和界面测试，历史原生闭环结果不代表新实现通过实机验证。

> Wi-Fi 选项缺失专项只读候选：仅主动读取 Windows 本地 WLAN 服务状态、直接依赖状态汇总、可见物理 WLAN 类型网卡管理状态计数，单次 PowerShell 总超时约 5 秒。不联网、不扫描无线网络、不启动服务、不改设置、不保存结果；未知/无可见匹配不等于硬件缺失，Up 不证明已连接。测试使用模拟数据与界面，Windows 专属测试仅解析生产脚本并执行独立纯汇总函数的合成输入，不调用真实服务或网卡查询。

> 局域网共享排查候选：按需读取 Windows 报告的本地网络配置文件类别，严格验证接口序号及类别的 CIM 数值类型、保留同接口多条记录、限量显示并区分未验证/未知/未显示。仅观察上次读取，不推断当前主接口、设备存在、网络共享或端口可用，不扫描或连接设备、变更网络类别/安全配置。测试为模拟数据和界面，Windows 专属测试只解析实际脚本并执行纯投影器的客户端合成 CIM 对象，不调用真实网络配置文件提供程序。

> 私有 IPv4 专项路由选择候选：只接受主动输入的规范 RFC1918 单地址，固定本机 Find-NetRoute，复核同命名空间、IPv4、相同接口索引的源与路由 CIM 对象，核对规范前缀及目标匹配；结果只显示接口索引、前缀长度和下一跳类别，不发起 Ping/TCP/DNS、不修改路由、不保存到自身报告或日志（Windows 命令审计可能记录输入）。私有地址可走 VPN，结果不是可达性、物理直连或实际流量路径的证明。Windows 专属测试只解析生产脚本并执行纯合成 CIM 投影，不调用真实路由提供程序。

> 体检逐项严重度对比候选：仅在已有历史体检且新旧检测设置与权限匹配时，展示固定检测项前次与本次严重度、重复/缺失/失败/跳过/无效等不可比原因；未识别记录仅计数。不保留旧报告内容，不新增探测、评分、修复或导出字段，不证明修复有效。

> 网络设备问题码候选：独立主动本地读取 Windows 报告的当前存在的 Net 设备安装类记录，仅投影严格匹配 GUID/Present 的计数（代码 0/10/22/28/43、其他非零、未知），超过 256 条或范围不匹配则拒绝。不限无线网卡，缺驱动设备可能不在此类，代码 0 或零记录并非设备正常或缺失的证明；不查询真实设备用于验证，不修改驱动、设备或服务，不新增探测、评分、报告或审计。

> DNS 修复读回验收候选：静态模式须严格确认并按目标顺序读回全部 IPv4 DNS 地址；还原自动模式须明确读取 DHCP 来源，既不把空列表/错误当作成功，也不宣称网络已连通。同一动作实例保存备份目标标识，写前、读前和成功读后核对当前网卡标识，异常或歧义拒绝继续；这些是非原子时点核对，不排除并发变化。额外本机网卡快照可能增加修复耗时，但每次沿用现有超时限制；不自动轮询。旧备份格式/解析口径及既有写入命令不变，校验失败仍记录 FAILED、保留备份、不自动回滚；未执行真实改动或探测。

> HOSTS 回滚字节验收候选：沿用现有写入与重命名通道，恢复普通文件后逐字节读回；撤销创建后核对原路径缺失及归档原标识和字节。读前后统计直接父目录与叶文件状态，拒绝重解析点、非普通文件及多重硬链接；读回不一致明确失败、保留备份，不重复写入或补偿移动，不新增已还原标记。检查仅是时点核对，不保证原子性或排除祖先重定向/并发变化，未操作真实 HOSTS。

> DNS 回滚读回候选：严格核对已加载清单中的历史 GUID、模式及有序地址列表，唯一解析当前网卡标识，支持同 GUID 改名但不按旧别名定位；沿用现有 setter，复用静态有序/明确 DHCP 配置读回，失败保留备份且不自动重写或补偿。此项不新增独立状态文件与清单一致性验证，当前网卡核对非原子、快照可能增加耗时，不代表联网或解析可达。

> DNS 备份副本一致性候选：清单明确引用 state 文件时严格读取普通文件 JSON（拒绝重复键、非有限值），按类型及完整结构核对内联配置与副本；缺失或不一致拒绝该项自动恢复、保留原件，且不读取网卡或执行 setter。未引用副本的合法旧格式仍按内联清单处理，明确无第二份副本核验。此检查检测声明副本与清单分歧，并非防篡改或历史真实性认证；不修改备份格式或其他 kind。

> 回滚确认范围绑定候选：确认框可滚动显示会话全部配置项及完整时间/ID，默认取消并提示可能覆盖之后的手工修改；确认时对已加载语义会话（含全部有序项目及配置）生成瞬时摘要，弹窗选择和内容变化拒绝提交，执行线程单次重读并比对后才分派恢复，不一致整体拒绝且无写入。旧直接调用不传摘要仍兼容，摘要不保存/日志/上传、不替代副本与文件校验、不作为防篡改认证或原子保证；测试不执行真实恢复。

> 代理静态端点比较候选：修复 WinINET 与传统 WinHTTP 标准化不一致产生的误报，只比较可明确解析的单一无协议端点或 HTTP/HTTPS 映射，协议与端点均保留，映射顺序/大小写/合法 IPv6 等价规范化；不推断默认端口、混合/未知语法、实际代理路径。结果中性显示一致/不同/不可比，只有明确不同保留既有 INFO 提示；不改变真实探测失败告警、修复建议安全门槛或网络查询。合成验证无真实探测。

> 代理变量来源排查候选：仅显式读取四个固定代理环境变量在 LanPulse Python 进程、当前运行账户保存的用户设置和机器保存设置的存在状态（未设置、空值、非空、不可用），严格类型和只读固定注册表键，禁止展开/展示值、枚举其他变量、访问其他进程、联网探测、保存或配置修改。已保存变量不等于运行进程实际状态，非空不代表使用/有效；单一受限后台读取，界面等待有上限、关闭丢弃结果。测试为全合成注册表/进程与界面，不读取真实值。

> IP 地址状态专项候选：显式本机 ActiveStore/default compartment 单播记录读取，严格 CIM family/index/store/type/state 类型，仅统计 IPv4/IPv6 Invalid/Tentative/Duplicate/Deprecated/Preferred/unknown；重复记录仅显示最多16个已验证数字接口索引并注明省略，超过256条拒绝部分计数。非设备数量，不显示实际 IP/MAC/名称，不据此判断第二台设备或可达性；无新探测、配置修改、禁用 DAD、评分或修复推荐改动。验证只解析生产 PowerShell 并使用客户端合成 CIM，不调用真实提供程序。

> 现有网卡/IP 检测地址状态事实候选：沿用原 IPv4 网卡快照，额外选取 AddressState 并仅绑定原首个规范 IPv4 的唯一原始地址/接口序号记录；缺失、歧义、非规范或无效类型不猜测，仅展示未核实。Windows 明确非 Preferred 时，原先仅因地址格式而为正的指标改为中性，IP 摘要不声称配置健康；原地址列表、主网卡选择、路由、评分、建议、修复全部不变。合成数据无真实调用。

> VPN 后部分名称解析异常候选：显式读取本机 Get-DnsClientNrptPolicy -Effective 返回内容，仅验证 CIM DnsClientPolicyConfiguration 的 Namespace 文本并统计精确“.”、其他非空文本、无法确认记录；超过256条拒绝部分计数。策略可合法存在/持久保留，不能由计数确认应用实际使用的策略、VPN 残留或故障原因。不显示名称、DNS 服务器或策略明细，不发起 DNS 查询、不保存、不修改配置或评分。合成 PS 投影及界面测试，不调用真实提供程序。

> 场景页直达排查候选：固定在滚动区上方三个症状入口，引导至已有代理变量、已知私有 IPv4 路由、有效 NRPT 策略工具；仅滚动和转移焦点，不执行/取消任何检查或修改输入、结果、设置、评分。目标禁用时保持导航按钮焦点，仍显示相应提示。中英文最小窗口合成 QSS、键盘/鼠标、已有结果及信号零触发均测试。

> DHCP 续租地址层验收候选：沿用原网卡选择、备份及 release/renew 命令、超时、等待，不新增轮询/写入；仅独立校验一次，原记录 GUID 在当前读取唯一且原首个规范非链路本地单播 IPv4 的 Windows 地址状态为 Preferred 才通过。未知/暂定/重复/其他无效或歧义不确认验收，不等于联网失败或命令未执行。续租结果不宣称网络恢复；确认框、预览及续租会话（含混合动作）明确备份记录原地址、不能自动恢复租约。失败保留备份、无自动补偿；纯合成测试不实际操作 DHCP。

> 全局 DNS 后缀设置专项候选：显式读取本机 Get-DnsClientGlobalSetting，要求唯一正确 CIM 全局记录；仅报告 UseSuffixSearchList、AppendPrimarySuffixes 两个原始布尔字段与严格 StringArray 条目数量（无法确认/超限单列，超过256不显示部分）。不显示后缀、推算实际搜索顺序或宣称列表生效，不检查连接后缀、应用解析器或 NRPT，不发起名称查询、不修改设置、不保存/评分。仅合成 PowerShell 投影和界面测试。

> 网页样本分层建议安全边界候选：直接 socket/TLS 样本只描述自身目标的观察，不代表浏览器或其他应用路径；证书失败和慢 DNS/TLS/TCP/TTFB 不推断根因，不再从网页样本推荐任何自动修复，不关闭防护/校验，也不凭此切换公共 DNS。历史网页检查 action_ids 不进入聚合或根因建议；其它检测独立建议、人工选择和原测试目标/请求/预算/证书验证/指标/评分不变。合成测试覆盖中英文结论、历史 action 挡门、独立 DNS 建议及原测量，无真实网络调用。

> 网页样本首次 HTTP 状态码观察候选：沿用原单次接收、解析、样本分组、计时/请求/证书校验、原证据及严重程度/评分，不新增网络探测。每目标增加中性首次解析状态码事实，严格 100～599 整数且无矛盾错误（兼容既有 5xx 状态错误）；1xx/2xx/3xx/401/403/407/416/其他4xx/5xx及未知分类说明，完整响应、页面可用性、访问或代理路径均未验证。仅显示已有 Location 内容为未跟随观察。固定备注允许双语界面与 HTML/TXT 翻译，原始证据不变。合成测试，无真实 HTTP 查询或身份验证操作。

> 网页 TCP 目标地址族观察候选：仅从原成功 connect 已记录的 via 与有限非负 TCP 耗时派生 IPv4/IPv6/IPv4 映射 IPv6/未核实中性指标，不显示实际 IP 或 scope，不推定实际出口、其他地址族不可达、浏览器或 VPN 路径；后续 TLS/HTTP 失败仍保留 TCP 观察。原 socket/DNS/请求/证书验证/时序/证据/严重程度/评分及修复不变。合成 socket、回退顺序、证书失败及双语导出验证，不发起真实连接。

**规模**：14 项检测 / 7 个场景 / 9 条根因规则 / 15 个修复动作（登记项；MTU 持久写入、两条完整协议栈重置、两条 WinINET 代理修改及一条 NetBIOS 写入暂停） / 12 套区域剖面 / 9 个界面页面 / 3189 条双语文案（#434 正式 Windows PR 与精确合并 main 实际各 3189 键，独立 i18n 审计成功；#432 V7 正式 Windows PR 与精确合并 main 实际均为各 3187 键、独立 i18n 审计成功；历史 #432 V6 正式 Windows PR 一致性步骤已实际确认各 3187 键；该步骤随后因本文测试数过时失败，独立 i18n 审计尚未执行；DoH 诊断索引 #430 正式 Windows PR 与精确合并 main 实际各 3175 键、每语言新增 2 键；连接费用／流量限制诊断索引 #428 V2 正式 Windows PR 与精确合并 main 实际各 3173 键、各新增 2 键；网络打印机人工核对 #425 V3 正式 Windows PR 与精确合并 main 实际各 3171 键，每语言新增 9 键、原私网 IPv4 路由索引描述更新及 24 项导航不变；远程桌面人工核对 #423 V2 正式 Windows PR 与精确合并 main 实际各 3162 键，每语言新增 6 键、原远端 TCP 索引描述更新、24 项导航不变；v1.7.96 精确 main、Release 实际各 3156 键；TCP 临时端口分配人工核对 #418 正式 Windows PR 与精确合并 main 实际每种语言 3156 键，新增 3 键且原有远端 TCP 索引描述更新；已正式公开及部署 v1.7.95 main、Release 实际各 3156 键；前一 v1.7.94 main、Release 实际各 3153 键；SMB NTLM 阻止人工核对指引 #416 正式 Windows PR 与精确合并 main 实际各 3153 键；前一正式 v1.7.93、v1.7.92 实际各 3150、3147 键） / 27 项诊断导航（DHCP 客户端事件历史 #434，前 26 项相对顺序不变；DoH 诊断索引 #430）（连接费用／流量限制索引 #428 V2 正式 Windows PR 与精确合并 main 实际，原24项相对顺序保留） / 1468 项测试（#434 正式 Windows PR 与精确合并 main 实际 1468 主用例、248 子测试、零跳过及全部门禁；#432 V7 正式 Windows PR 与精确合并 main 实际 1468 主用例、248 子测试、零跳过及全部门禁；历史 #432 V6 正式 Windows PR 全量 pytest 实际通过 1468 主用例、248 子测试，后续一致性检查 HOLD；网络打印机人工核对 #425 V3 正式 Windows PR 与精确合并 main 实际 1464 主用例、248 子测试、双语各 3171 键、零跳过及既有全部门禁；远程桌面人工核对 #423 V2 正式 Windows PR 与精确合并 main 实际通过 1463 主用例、248 子测试、零跳过、双语各 3162 键及全部门禁；首次正式 PR 单长文案完整可视性断言失败的历史事实保留；仪表盘响应式布局 #421 V3 正式 Windows PR 与精确合并 main 实际通过 1463 主用例、248 子测试、零跳过、双语各 3156 键及全部门禁；首次正式 PR 全量 pytest 同数通过、一致性门禁仅因旧计数 1461 失败、后续门禁未运行的历史事实保留；TCP 临时端口分配人工核对 #418 正式 Windows PR 与精确合并 main 实际 1461 主用例、248 子测试、零跳过、3156 双语键及 24 项导航不变；SMB NTLM 阻止人工核对指引 #416 新增 1 项离屏 Qt 主用例，正式 Windows PR 与精确合并 main 实际 1460 主用例、248 子测试、零跳过、双语各 3153 键及全部门禁，24 项导航不变；有线默认端口未认证运行状态指示 #414 新增 1 主用例，正式 Windows PR 与精确合并 main 实际 1459 主用例、248 子测试、零跳过、双语各 3150 键及全部门禁，24 项导航不变；Windows 多连接管理人工指引 #412 新增 1 项离屏 Qt 主用例，正式 Windows PR 与精确合并 main 实际 1458 主用例、248 子测试、零跳过、双语各 3147 键及全部门禁，24 项导航不变；当前 IPv4 TCP 活动端口排除范围成员核对 #406 新增 24 双语键、66 主用例；正式 Windows PR 与精确合并主分支 CI 均实际通过 1457 主用例、248 子测试、零跳过、双语各 3143 键及全部门禁；既有 WSL2 主机与发行版边界人工核对指引 #404 每种语言新增 1 条文案、1 项离屏 Qt 主用例，不增加诊断导航；正式 Windows PR 与精确合并主分支 CI 均实际通过 1391 主用例、192 子测试、零跳过、双语各 3119 键及全部门禁。APIPA／无 IPv4 受管理网络 802.1X 人工核对文案 #402 仅新增 1 项离屏 Qt 主用例，不新增文案键或诊断导航；正式 Windows PR 与精确合并主分支 CI 均实际通过 1390 主用例、192 子测试、零跳过、双语各 3118 键及全部门禁。已保存 Wi-Fi 随机硬件地址人工核对指引 #400 新增每种语言 3 条文案、扩展既有测试，不增加测试用例数量或诊断导航；V2 正式 PR 实际 1 failed、1388 passed（英文放大字体 380×310 精确窗口断言失败），V3 缩短原有动作标签且原有精确窗口验收不变，正式 PR 与精确合并主分支 CI 均实际通过 1389 主用例、192 子测试、零跳过、双语各 3118 键及全部门禁。休眠后无此前基线的 Wi-Fi 历史导航 #397 正式 Windows PR CI 实际通过 1389 主用例、192 子测试、零跳过、双语各 3115 键，精确合并主分支实际 1 failed、1388 passed、192 子测试（既有 SMB 最小窗口可达性断言失败，原因未确定）；#398 仅测试诊断增量的正式 Windows PR 与精确合并主分支 CI 均实际通过 1389 主用例、192 子测试、零跳过、双语各 3115 键及全部门禁；#395 IPv4 DNS 配置执行阶段记录正式 Windows PR 与精确合并主分支 CI 均通过 1387 主用例、192 子测试、零跳过、双语各 3112 键及全部门禁；#393 WLAN AutoConfig V4 完整正式 Windows PR 与合并主分支均通过 1383 主用例、192 子测试、零跳过、双语各 3102 键及全部门禁；#391 V2 正式产品门禁已通过 1373 主用例、192 子测试、零跳过、双语各 3068 键及全部门禁。现行正式公开及部署版本 v1.7.101，精确元数据 main、Release 实际通过 1468 主用例、248 子测试、零跳过、双语各 3187 键及全部门禁，26 项诊断导航；前一 v1.7.100 实际 1464 主用例、248 子测试、双语各 3175 键；公开资产、公开校验清单原始字节、发布后 Pages 双语页／更新清单／CSS 已核验；v1.7.95 精确元数据 main、Release 实际通过 1461 主用例、248 子测试、零跳过、双语各 3156 键及全部门禁，同版本官网视觉 CSS 后续正式合并和 Pages 部署已核验。前一 v1.7.94 精确 main、Release 实际通过 1460 主用例、248 子测试、零跳过、双语各 3153 键及全部门禁；前一正式 v1.7.93／v1.7.92／v1.7.91／v1.7.90／v1.7.89 的同等门禁与发布证据在下文保留。移动热点主机纯文案 #410 扩展既有 1 项离屏 Qt 测试，不新增主／子测试或导航项，正式 Windows PR 与精确合并 main CI 均已实际通过 1457 主用例、248 子测试、零跳过、双语各 3144 键及全部门禁。正式 v1.7.88 main、Release 实际通过 1391 主用例、192 子测试、零跳过、双语各 3119 键及全部门禁的历史证据保留。#401 元数据首次正式 PR 1 failed、1388 passed 及 V3 仅测试就绪条件修正的历史事实保留，不确立此前失败原因。WSL2 指引 #404 已正式合并、发布；当前端口排除范围成员核对 #406 已合并并通过 PR 与正式主分支合成 CI；一次独立托管 Windows Server 2025 AMD64 本机 IPv4 TCP 活动端口排除范围原生查询及独立同快照核对已实际通过，独立打包模块验收亦实际通过，v1.7.89 已正式发版与部署；当前 WSL2 指引至 Windows 主机端口绑定人工核对的双语纯文案补充 #408 扩展既有两项测试，不新增键、主用例或诊断导航，正式 Windows PR 与精确合并主分支 CI 均已实际通过 1457 主用例、248 子测试、零跳过、双语各 3143 键及全部门禁；不声明真实 Wi-Fi 历史、其他提供程序、设置修改、WSL 连通性、网络验证或应用级匿名，也不声称此次单环境提供程序核对证明普遍支持）。

---

## 二、快速上手

```powershell
# 工作目录
# 请先切换到 LanPulse 仓库根目录

# 运行（开发模式）
$env:PYTHONPATH="."
.\.venv\Scripts\python.exe main.py

# 全量测试（#434 正式 Windows PR 与精确合并 main 实际 1468 主用例、248 子测试、零跳过、双语各 3189 键、全部门禁；#432 V7 正式 Windows PR 与精确合并 main 实际 1468 主用例、248 子测试、零跳过、双语各 3187 键、全部门禁；历史 #432 V6 正式 Windows PR 实际 1468 主用例、248 子测试、零跳过；后续一致性检查 HOLD，未完成全部门禁；网络打印机人工核对 #425 V3 正式 Windows PR 与精确合并 main 实际 1464 主用例、248 子测试、双语各 3171 键、零跳过；远程桌面人工核对 #423 V2 正式 Windows PR 与精确合并 main 实际 1463 主用例、248 子测试、双语各 3162 键、零跳过；仪表盘响应式布局 #421 V3 正式 Windows PR 与精确合并 main 实际 1463 主用例、248 子测试、双语各 3156 键、零跳过；TCP 临时端口分配人工核对 #418 正式 Windows PR 与精确合并 main 实际 1461 主用例、248 子测试、双语各 3156 键、零跳过；正式 v1.7.94 main、Release 实际 1460 主用例、248 子测试、零跳过；SMB NTLM 阻止人工核对指引 #416 正式 Windows PR 与精确合并 main 实际 1460 主用例、248 子测试、零跳过；有线默认端口未认证运行状态指示 #414 正式 Windows PR 与精确合并 main 实际 1459 主用例、248 子测试、零跳过；Windows 多连接管理人工指引 #412 正式 Windows PR 与精确合并 main 实际 1458 主用例、248 子测试、零跳过；正式 v1.7.89 main、Release 实际 1457 个主用例、248 子测试；当前 WSL2 纯文案补充 #408 扩展既有两项主用例，不增加测试计数，正式 Windows PR 与精确合并主分支 CI 均实际通过 1457 主用例、248 子测试；正式 v1.7.88 main、Release 实际 1391 个主用例；#400 V2、#401 首次正式 PR HOLD 历史事实保留）
.\.venv\Scripts\python.exe -m pytest tests -q

# 提交前必跑的四道门禁（全部必须 exit=0）
.\.venv\Scripts\python.exe tools\check_consistency.py    # 13 节交叉校验
.\.venv\Scripts\python.exe tools\audit_i18n.py
.\.venv\Scripts\python.exe tools\privacy_audit.py

# 站点自检（改了 site/ 或发版后必跑）
.\.venv\Scripts\python.exe tools\sync_site_assets.py   # 先同步截图
.\.venv\Scripts\python.exe tools\check_site.py

# 完整构建（PyInstaller + Inno Setup，产出 release\）
powershell -ExecutionPolicy Bypass -File scripts\build_installer.ps1 -Fresh
```

**v1.3.1 带走了两个只在源码里的修复**：`a38eaaa`（更新检查抢 runner，
导致体检结果丢失）与 `a3ff50b`（更新检查延后补做）。两者都不在 1.3.0
安装包里，1.3.1 起才真正消除——**v1.3.1 已于 2026-11-13 发布**。

**正式发版流程**：

1. 同步版本号、双语发布说明、官网链接与 `site/latest.json`，通过全量测试和门禁。
2. 确认审阅后的提交已合并至 main，并验证该提交的正式 CI 结果。
3. 使用仓库正式标签准备及 Release 工作流，核对标签与提交对应关系、三个公开产物及校验值。
4. Pages 会在部署前核查对应版本产物；若尚未发布，等待正式发布完成后再核验部署。
5. 部署成功后核对部署提交、双语下载链接及线上更新清单。

**环境事实**：

- 构建脚本会查找 Inno Setup，必要时将 `$env:INNO_SETUP_HOME` 设为本机安装位置。
- 任何打印非 ASCII 的脚本必须先调 `tools/_console.py` 的 `setup_console()`（CI runner 是 cp1252）
- `.ps1` 文件必须带 UTF-8 BOM，否则 PowerShell 5.1 按 GBK 解析中文而报错
- 本机是 Windows PowerShell **5.1**，没有 `pwsh`。`Get-Content -NoNewline`、`Join-String`、
  `ConvertTo-Json` 的中文编码等都和 pwsh 7 不同 —— 发 HTTP 请求时要手动
  `[System.Text.Encoding]::UTF8.GetBytes(...)`，否则中文描述会 400

---

## 三、架构

```
lanpulse/
├── main.py                    入口：单实例检查、提权检测、异常兜底
├── core/                      纯逻辑，不依赖 Qt
│   ├── branding.py            品牌/版本/窗口标题的唯一来源（改名只改这里）
│   ├── models.py              Severity / Metric / CheckResult / DiagnosticReport
│   ├── platform_win.py        netsh / ipconfig / reg / WMI 封装，控制台解码
│   ├── backup.py              BackupStore，所有写操作的唯一入口
│   ├── context.py             单次体检的只读快照（含区域识别缓存）
│   ├── registry.py            检测项注册与执行（run_check 统一包裹）
│   ├── scenarios.py           7 个场景定义
│   ├── rootcause.py           根因分析引擎（9 条规则）+ 健康分
│   ├── region.py              12 套区域探测剖面
│   ├── i18n.py / i18n_args.py 文案与占位符解析
│   ├── settings.py            设置持久化
│   ├── update.py              更新检测（可选、默认关闭、失败静默）
│   ├── action_ids.py          15 个动作的元数据（含 needs_restart）
│   ├── checks/                14 个检测单元（各自独立可测）
│   └── repair/                修复引擎 + 15 个原子动作 + 回滚分派
├── app/
│   ├── i18n_zh.py / i18n_en.py 2661 条文案，两语言 key 必须完全一致
│   ├── sysutil.py             提权 / 单实例 / 环境自检
│   ├── report.py              HTML / JSON / TXT 导出
│   └── ui/                    PySide6 界面（9 个页面）
├── tests/                     1468 项（#432 V7 正式 Windows PR 与精确合并 main 实际 1468 主用例、248 子测试、零跳过及全部门禁；历史 #432 V6 正式 Windows PR 全量 pytest 实际通过 1468 主用例、248 子测试，后续一致性检查 HOLD；网络打印机人工核对新增 1 项离屏 Qt 主用例，正式门禁待运行；仪表盘响应式布局 #421 新增 2 项离屏 Qt 主用例，正式 V3 PR 与精确合并 main 实际 1463 主用例；TCP 临时端口分配人工核对 #418 新增 1 项，正式 PR 与精确合并 main 实际 1461 主用例；正式 v1.7.94 main、Release 实际 1460 主用例；SMB NTLM 阻止人工核对指引 #416 新增 1 项，正式 PR 与精确合并 main 实际 1460 主用例；有线默认端口未认证运行状态指示 #414 新增 1 项，正式 PR 与精确合并 main 实际 1459 主用例；Windows 多连接管理人工指引 #412 新增 1 项，正式 PR 与精确合并 main 实际 1458 主用例；正式 v1.7.89 main、Release 实际 1457 主用例、248 子测试；WSL2 纯文案补充 #408 扩展既有两项，正式 Windows PR 与精确合并主分支 CI 均实际通过；正式 v1.7.88 实际 1391 主用例）
├── tools/                     开发与运维脚本（见第八节）
├── installer/                 Inno Setup 脚本与资源
├── site/                      落地页（GitHub Pages 的发布源，自包含）
└── docs/                      设计、使用、实测、对比分析
```

**四层数据流**：

```
checks（测量） → rootcause（解释） → repair（动作） → backup（兜底）
```

每层职责单一。检测项只负责产出 `CheckResult`，不判断根因；根因规则只读取
`CheckResult`，不发命令；修复动作只执行原子修改，备份由中间层强制拦截。

---

## 四、关键设计决策（改代码前必读）

### 1. 备份是唯一的写入口

`BackupStore.begin()` 必须先成功，否则整轮修复中止。这不是防御性代码，
是产品承诺的实现方式。

**不要**为了"让流程继续"而在备份失败时降级。

### 2. `CheckResult` 存 i18n key 而非文案

`summary_key` + `summary_args`，UI 层才调用 `t()` 渲染。原因是体检在后台线程执行，
用户可能在体检过程中切换语言；存渲染后文案会让结果冻结在旧语言。

**不要**在检测项里直接写死中文文案。

### 3. 场景只影响「跑哪些」，不影响「怎么判」

同一个检测项在任何场景下产出的数据必须完全一致。场景是过滤与排序，
不是不同的判定逻辑。

### 4. 根因规则必须显式写出「已排除的可能」

`RootCause.excluded` 不是装饰。例如 DNS 慢，只有在链路与网关都正常时才能给出
高置信度——否则 DNS 慢可能是结果而非原因。

**不要**因为"看起来像"就加规则。没有证据链的根因比没有根因更有害。

### 5. 测不准就报 SKIP，不要给虚假结论

判断标准：**这个结论如果错了，用户会不会做出错误决策？** 会，就宁可报 SKIP。

### 6. 品牌名、版本号、窗口标题只从 `core/branding.py` 读

`app/sysutil.py` 曾硬编码 `WINDOW_TITLE`（旧标语），而单实例检测正是按这个常量
找窗口——标题对不上就会静默多开。现已改为转发 branding，并在
`check_consistency.py` 里加了强制校验。

**不要**在别处重新定义 `WINDOW_TITLE` 或 `app.version` 这类文案。

### 7. 区域剖面：探测集与判定逻辑分离

判定阈值是通用的（延迟分档、丢包率），只有「往哪里打」是地域相关的，全部收敛
在 `core/region.py`。

**延迟打分只能判定「在不在中国大陆」**。东亚各区彼此只差十几毫秒，全球 anycast
又处处就近，光靠延迟分不出具体国家——具体区域靠时区键，最后兜底是系统语言。

### 8. 「不可完全回滚」的动作必须把边界摆到界面上

`tcp.reset_stack` / `adapter.reset_stack` 当前完整重置及自动回滚暂停；历史部分注册表导出在重启前后均不能证明恢复原状态。仅保留旧记录供核对与历史待重启复测语义。

这类边界写在代码注释里等于没写。`ActionMeta.needs_restart=True` 会让修复页显示
红色警告。新增同类动作时必须设这个标志。

---

### 9. 更新检测：默认关闭，只读版本号文件

这是唯一一个"用户能感知到软件在往外发东西"的功能，因此有三条硬约束：

**默认关闭 + 首次询问**。产品的对外承诺是零上传，开启联网查版本必须由用户
知情同意。问一次，选了就记住，不再重复骚扰（`update_prompt_seen`）。

**请求形态被测试锁死**。只有 `GET https://levanll.github.io/LanPulse/latest.json`，
请求头仅 `User-Agent: LanPulse/<版本号>` 与 `Accept`。不含账号、设备标识、
安装 ID、主机名、用户名。`TestUpdatePrivacyBoundary` 会断言这些字段不出现。

**失败必须静默**。这是网络诊断工具，它自己联网失败时弹错误框是荒谬的。
`check_for_update()` 不抛异常，超时/404/JSON 坏一律返回 `None`。

**不做自动升级**。只提示 + 打开浏览器。当前无代码签名，静默替换可执行文件
等于给用户装一个来路不明的程序。

另外两条连带约束：

- **必须复用 `allow_network_probe`**：用户关掉联网探测后，更新检查也得停。
  这是同一条隐私边界，不能因为是另一个功能就绕开。
- **`site/latest.json` 与 `branding.VERSION` 必须同步**：门禁第 [11] 节校验。
  发版时忘了更新清单，用户会永远收到指向旧版的"有新版本"提示，且不报错。

## 五、当前状态

### 已完成

| 项 | 状态 |
|---|---|
| 14 项检测 | 全部实现并实测 |
| 7 个场景 | 已接入 UI，场景过滤生效 |
| 根因引擎（10 规则） | 已实现，单元测试覆盖 |
| 15 个修复动作 | 已实现，**8 个**做过真实闭环 |
| 备份回滚 | 已实现，含 ADS 路径修复 |
| 跨区域自适应 | 12 套剖面，设置页显示识别依据 |
| 中英双语 | 2336 条，key 集合完全一致 |
| 报告导出 | HTML / JSON / TXT |
| CI + Release 工作流 | 四道门禁已强制，失败即阻断发布 |
| GitHub 发布 | v1.1.0 / v1.2.0 / v1.2.1 / v1.2.2 / v1.3.0 / v1.3.1 / v1.3.2 均已发布 |

### 仓库

- 地址：https://github.com/Levanll/LanPulse
- 分支：`main`（历史已重写为干净起点）
- [最新 Release](https://github.com/Levanll/LanPulse/releases/latest) 应含 3 个资产（Setup.exe / portable.zip / SHA256SUMS.txt）
- **v1.3.1 已发出的两个修复**：`a38eaaa`（更新检查抢 runner → 体检结果丢失）
  与 `a3ff50b`（更新检查延后补做）。1.3.0 安装包不含它们，装 1.3.0 的用户
  必须升级才会消除
- **v1.3.2 已发布（2026-11-21）**：修掉回滚链路上四处「什么都没恢复却上报
  成功」的缺陷 + 全部跳过仍标已还原 + 汇总丢失跳过项。门禁新增第 [11b] 节
  与语言包重复 key 检查，防止同类问题第三次出现
- 数据目录：`%LOCALAPPDATA%\LanPulse`
- Packages：**有意保持为空**（本项目为 Windows exe，GitHub Packages 的 registry 均不匹配）
- 落地页：https://levanll.github.io/LanPulse/ （源在 `site/`，双语互链）

### 核对本地与远端同步状态

```powershell
git fetch origin
git rev-list --count origin/main..HEAD   # 必须为 0
git ls-remote origin refs/heads/main     # 与本地 HEAD 一致
```

**以 `git ls-remote` 为准**，不要只看 `git rev-list`：本地 `origin/main` 跟踪引用可能过时，
造成"有待推送提交"的假象（曾因此误判过 3 个提交）。

### Release 说明：中英对照，源稿在仓库里

Release 正文采用「先中文 → `---` 分隔 → 再英文」，与仓库 About 的格式一致。

**源稿在 `docs/release-notes/`**，每个版本三份：

```
docs/release-notes/
├── v1.4.0.md           中文
├── v1.4.0.en.md        英文
└── v1.4.0.merged.md    合并稿（实际推送到 GitHub 的内容）
```

改发布说明**不要**去网页上直接编辑，改源稿再重推：

```powershell
# 改完 .md / .en.md 后
.\.venv\Scripts\python.exe tools\update_release_bodies.py merge   # 生成合并稿
.\.venv\Scripts\python.exe tools\update_release_bodies.py         # 推送到 GitHub
```

推完脚本会自动核对三个版本是否都含「中文 + 分隔符 + 英文」，并打印资产数量防止误改。

**只改 body，不动 tag / 资产 / 版本号**——发布说明的更新不需要发新版。

### 已知限制（诚实记录，不要当作已解决）

1. **语言切换不重译已生成的详情文案** —— 结论摘要会跟随，`detail` 字段不会。重新体检即可。
2. **区域自动识别是启发式的** —— 延迟只能排除「不在中国大陆」，具体区域靠时区 + 语言。
   大陆、香港、澳门共用 `China Standard Time`，港澳完全依赖系统地区码
   （`zh-HK` / `zh-MO`）。跨国专线、海外 VPS 可能判错，设置页可手动固定。
3. **闭环实测覆盖 8/15 个动作**（历史累计，MTU 及 WinINET 代理当前暂停真实写入） —— 已测：`dns.set_public`、`dns.flush_cache`、
   `proxy.reset`、`firewall.ensure_enabled`、`tcp.autotuning`、`hosts.clean_bad_lines`、
   `netbios.disable_public`、`mtu.optimize`。
   未测：`tcp.reset_stack`、`adapter.reset_stack`（需重启）、
   `adapter.renew_dhcp`（会断网）、`dns.restore_dhcp`、`hosts.restore_default`、
   `proxy.restore_auto`、`tcp.heuristics`。

   **这个数字有单一来源，不要手写**：`tools/check_consistency.py` 第 [9] 节从
   `tools/closed_loop_test.py` 的 `TEST_ACTIONS` 与 `tools/closed_loop_v12.py` 的
   `TARGETS` 反推覆盖集合，与本节的清单逐项比对。此前曾把 7 个实数写成 10 个，
   因为把 `dns.set_public` / `dns.flush_cache` 在"已测清单"和"另有 dns.* 两项"里
   各数了一次。**新增闭环动作时改的是脚本，不是这段文字。** MTU 原历史闭环记录仍保留；当前运行时跳过 MTU，不把它计入当次实测通过。
4. ~~**回滚失败路径未测试**~~ **已消除（2026-11-21）** —— 见第七节「回滚失败
   路径：未知备份类型曾被当成功」与 `tests/test_rollback_failure.py`。
   覆盖备份文件被删/被改坏、未知备份类型、部分项失败不中断、修好后重试成功、
   会话读不出来共 5 类；其中"未知类型被上报成功"是这次测出来的真缺陷。
4b. ~~**1.3.0 安装包不含 P1 修复**~~ **已在 v1.3.1 消除** —— 那两个修复
   （`a38eaaa` 抢 runner、`a3ff50b` 延后补做）都随 1.3.1 进包。仍装 1.3.0
   的用户会遭遇该缺陷，需升级到 1.3.1。
5. **无代码签名** —— SmartScreen 会提示"未知发布者"。
6. **VPN 网卡不参与优化决策** —— 刻意为之，避免破坏既有 VPN 配置。
7. **`privacy_audit.py` 阈值刻意宽松** —— 只在严重/高级别返回 1；当前的「中=2、低=75 上下」
   不阻断 CI。**不要把这个数字写死**：它随文档行数浮动，改一条路径就会 ±1
   （本次修掉 `update_release_bodies.py` 的硬编码路径后，低就从 76 掉到 75）。
   要看当前值直接跑脚本读末尾汇总行。

   这些命中多为正当数据（RFC 5737 测试地址、公共 DNS 的 IP、第三方翻译文件的
   维护者邮箱）。**收紧会制造误报，重演"门禁长期红灯被忽略"的老问题。**

---

## 六、测试与验证

### 三层验证

| 层级 | 命令 | 说明 |
|---|---|---|
| 单元 | `pytest tests -q` | 1468 项（#432 V7 正式 Windows PR 与精确合并 main 实际 1468 主用例、248 子测试、零跳过及全部门禁；历史 #432 V6 正式 Windows PR 实际 1468 主用例、248 子测试、零跳过，后续一致性检查 HOLD；网络打印机人工核对 #425 V3 正式 Windows PR 与精确合并 main 实际 1464 主用例、248 子测试、双语各 3171 键、零跳过；远程桌面人工核对 #423 V2 正式 Windows PR 与精确合并 main 实际 1463 主用例、248 子测试、零跳过、双语各 3162 键及全部门禁；仪表盘响应式布局 #421 V3 正式 Windows PR 与精确合并 main 实际 1463 主用例、248 子测试、零跳过、双语各 3156 键及全部门禁；TCP 临时端口分配人工核对 #418 正式 Windows PR 与精确合并 main 实际 1461 主用例、248 子测试、双语各 3156 键、零跳过；正式 v1.7.94 main、Release 实际 1460 主用例、248 子测试、零跳过、各 3153 键及全部门禁；SMB NTLM 阻止人工核对指引 #416 正式 Windows PR 与精确合并 main 实际 1460 主用例、248 子测试、零跳过、各 3153 键及全部门禁，24 项导航不变；有线默认端口未认证运行状态指示 #414 正式 Windows PR 与精确合并 main 实际 1459 主用例、248 子测试、零跳过、各 3150 键及全部门禁，24 项导航不变；Windows 多连接管理人工指引 #412 正式 Windows PR 与精确合并 main 实际 1458 主用例、248 子测试、零跳过、各 3147 键及全部门禁，24 项导航不变；正式 v1.7.90 main、Release 实际 1457 主用例、248 子测试、零跳过、双语各 3143 键；移动热点主机纯文案 #410 正式 PR 与精确合并 main CI 均实际通过 1457 主用例、248 子测试、零跳过、双语各 3144 键，扩展既有测试、24 项导航不变；正式 v1.7.89 同数门禁历史保留；WSL2 纯文案补充 #408 扩展既有两项，正式 Windows PR 与精确合并主分支 CI 均实际通过；端口排除范围成员核对 #406 新增 66 主用例；正式 Windows PR 与精确合并主分支 CI 均实际通过 1457 主用例、248 子测试、零跳过、双语各 3143 键及全部门禁；既有 WSL2 指引 #404 正式 PR 与精确合并主分支 CI 均实际通过 1391 主用例、192 子测试、零跳过、双语各 3119 键及全部门禁。APIPA 文案 #402 正式 PR 与精确合并主分支 CI 均实际通过 1390 主用例、192 子测试、零跳过、双语各 3118 键及全部门禁。#401 v1.7.86 元数据首次正式 PR 1 failed、1388 passed、192 子测试，既有 SMB 最小窗口可达性断言再次失败；V3 仅测试就绪条件修正后正式 PR、精确合并主分支及 Release 实际通过 1389 主用例、192 子测试、零跳过，双语各 3118 键及全部门禁。已保存 Wi-Fi MAC 指引 #400 V2 正式 PR 1 failed、1388 passed、192 子测试；V3 缩短原有动作标签并保留原有精确窗口验收，正式 PR 与精确合并主分支 CI 均实际通过 1389 主用例、192 子测试、零跳过及全部门禁；休眠后导航 #397 正式 PR 实际通过，但精确合并主分支 1 failed、1388 passed、192 子测试（既有 SMB 最小窗口可达性断言失败）；#398 仅测试诊断增量正式 PR 与精确合并主分支 CI 均实际通过 1389 主用例、192 子测试、零跳过、双语各 3115 键及全部门禁；#395 IPv4 DNS 配置执行阶段记录正式 Windows PR 与精确合并主分支 CI 均实际通过 1387 主用例、192 子测试、零跳过；#393 完整正式 Windows PR 与合并主分支均通过 1383 主用例、192 子测试、零跳过；v1.7.88 正式发布与发布后站点部署已核验，正式 main/Release 各 1391 主用例、192 子测试、零跳过及双语各 3119 键；不等于真实 DNS 配置、Wi-Fi 历史、提供程序、设置修改、WSL 连通性或网络验证） |
| 一致性 | `tools/check_consistency.py` | 13 节交叉校验：数量声明/版本/品牌/数据目录/截图/i18n/链接/站点/闭环覆盖/测试数量/更新清单/回滚状态上报/自身规模 |
| 站点 | `tools/check_site.py` | 资源可达 / 版本一致 / 双语互链 / 无越界引用 |
| 端到端 | 构建 → 安装 → 启动 → 卸载 | 手动，见下 |

### 端到端检查清单

```powershell
# 1. 构建
powershell -ExecutionPolicy Bypass -File scripts\build_installer.ps1 -Fresh

# 2. 静默安装到临时目录
$tmp = "$env:TEMP\lp_test"
Start-Process release\LanPulse-1.4.0-Setup.exe `
  -ArgumentList "/VERYSILENT","/SUPPRESSMSGBOXES","/NORESTART","/DIR=`"$tmp`"" -Wait

# 3. 启动，确认无崩溃、窗口标题为「LanPulse - 网络体检与一键修复」
$p = Start-Process "$tmp\LanPulse.exe" -PassThru
Start-Sleep 9; $p.Refresh(); $p.MainWindowTitle
Stop-Process -Id $p.Id -Force

# 4. 卸载
Start-Process "$tmp\unins000.exe" -ArgumentList "/VERYSILENT","/SUPPRESSMSGBOXES" -Wait
```

**验证要点**：数据目录应为 `%LOCALAPPDATA%\LanPulse`，且**不应**创建旧的 `NetPulse` 目录。<!-- brand-ok -->

### 闭环实测（会真实改系统，需管理员）

```powershell
# 当前脚本运行 4 个动作：firewall / tcp.autotuning /
#                   hosts.clean_bad_lines / netbios.disable_public
# 历史 proxy.reset 和 mtu.optimize 保留覆盖记录，但当前不运行
.\.venv\Scripts\python.exe tools\closed_loop_v12.py   # 需提权

# v1.1.0 的 DNS 类闭环（单独脚本，仍可用）
.\.venv\Scripts\python.exe tools\closed_loop_test.py
```

**它的判据与普通测试不同**，先看 `tools/closed_loop_v12.py` 顶部注释再改：

- 这四个动作**只在需要时才动手**，必须先构造故障态才能验证
- 动作的 `backup()` 在构造之后才跑，所以它备份的是「造出来的故障态」
- 因此正确判据是 `快照D（回滚后） == 快照B（构造态）`，而不是回到更早的原始态
- 脚本额外用 `快照E（复原后） == 快照A（原始态）` 保证不污染本机

### 截图生成

```powershell
.\.venv\Scripts\python.exe tools\regen_screenshots.py --lang zh
.\.venv\Scripts\python.exe tools\regen_screenshots.py --lang en
.\.venv\Scripts\python.exe tools\make_hero.py     # 首图
```

截图用合成数据（`EXAMPLE-PC` / `192.0.2.42`，RFC 5737 保留段），**不含任何本机信息**。

**两个坑**：

- **不要设 `QT_QPA_PLATFORM=offscreen`**。脚本自己会设 `windows`；强行覆盖会让英文字体
  渲染成方块（中文因有中文字体反而正常，容易误判为"没问题"）
- 脚本跑完不退出（Qt 事件循环残留），用 `Start-Process ... -PassThru` + `WaitForExit(超时)`
  再 `Stop-Process` 收尾；截图在此之前已完成

---

## 七、踩过的坑（不要重犯）

### ADS 备份损坏（最严重）

Windows 注册表项的 `key` 含 `:`（如 `reg:tcpip`），作为文件名会变成 NTFS 数据流，
创建出 0 字节的可见文件。结果：备份看起来成功，回滚 100% 失败。

**已在 `core/backup.py` 的 `safe_name()` 修复**。任何新的备份路径都必须走这个函数。

### 修复动作漏 import，只在真实执行时崩溃

`firewall_actions.py` 与 `netbios_actions.py` 都用了 `pw.now()` 却没 `from .. import
platform_win as pw`。单元测试不执行动作、`dry_run` 也不走 `apply()`，两者都覆盖不到——
直到真实提权闭环才炸出 `NameError`。`netbios.disable_public` 还是 UI 默认勾选项。

**已加 `tests/test_repair_contracts.py`**：用 AST 静态扫描「使用了但未导入的模块级别名」。
新增修复动作后这个测试会自动覆盖。

### 回滚失败路径：未知备份类型曾被当成功（2026-11-21）

三处独立缺陷叠在同一条链路上，都不报错，只让"回滚成功"变成谎话：

1. **`rollback_item()` 覆盖了 `_dispatch()` 的判定。** `_dispatch()` 对未知 kind
   明确写了 `ROLLBACK_FAILED` + "拒绝猜测恢复方式"，但 `rollback_item()` 之后只判了
   `SKIPPED`，于是未知类型被下面两行统一改写成 `ROLLED_BACK`、`verified=True`。
   实测表现：`ok_count=1`、`fail_count=0`、会话被 `mark_restored()` 标记为已还原，
   而实际什么都没恢复。**与 ADS 事故同形态：备份看着正常，回滚在"成功"假象下失效。
   教训：分派层有权判定结果时，聚合层必须尊重它已定的状态，不能只判自己想得到的那个。**

2. **失败项的 kind 只存在于 `message`，而汇总优先取 `error`。** 未知类型的
   `message`（"未知的备份类型「xxx」"）被 `error`（"类型不匹配"）盖掉后，
   用户看到提示也不知道到底哪种备份无法识别。两者都要输出。

3. **回滚对话框只报"成功 N 项"。** 失败项与跳过项的具体原因都不显示；
   非管理员整轮回滚时所有项被跳过，界面显示"回滚完成：成功 0 项"就结束了，
   看起来像什么都没发生。现在由 `RepairEngine.rollback_summary_lines()` 组装
   逐项原因（引擎层，可单测），UI 只负责展示。

4. **还有第四条，形态完全相同，出现在单条回滚通道上。** 制定 v1.3.2 计划时
   顺手验证发现：`rollback_items_of_kind()`（13 个动作单条回滚的唯一入口）把
   `SKIPPED` 和 `ROLLED_BACK` 一起计入 `applied`，然后无条件返回
   `ROLLED_BACK` + `verified=True`。于是"非管理员点单条回滚"（每项都因权限
   被跳过）和"`adapter.renew_dhcp` 等按设计不自动回滚"都显示「已恢复 N 项备份」。
   **同一个模式在同一个文件里出现了两次，只修一处就等于没修。**
5. **修复结果也有同源问题。** `_render_repair_report` 只拼"成功 N 项"，
   跳过项既不算失败也不显示；全部动作都 SKIPPED 时弹窗是「执行完成：成功 0 项」。

**共性结论（改聚合逻辑前必读）**：

> 凡是"遍历子结果并汇总成一个状态"的地方，都必须显式处理**全部**枚举值。
> 只判自己想要的那个分支，剩下的会被兜底逻辑吞成成功。
> 正确写法是先分派（`is` 精确比较），再按 fail > skip > ok 的优先级合成，
> **且 skip 不得计入 ok**。

6. **同一模式在制定 v1.3.2 之后又出现第三、第四次。** 代码审查指出：
   `RepairEngine.rollback()` 的收尾判定 `if elevated and fail_count == 0`
   没看 `skipped_count`，于是"全部按设计不自动回滚"（dhcp/winhttp）的会话
   仍被写入 `restored_at`，备份列表显示「（已还原）」而对话框写「未还原 1 项」；
   以及 `rollback_items_of_kind()` 的失败分支把 `skipped` 丢掉了。
   **教训：改完一处聚合逻辑后，必须把"这个判定有没有考虑全部枚举值"
   对同一文件里的每个聚合点再走一遍，不能只修被指出的那一处。**

**回归覆盖**：`tests/test_rollback_failure.py`（25 项）。验证过它真能抓到缺陷——
分别把整轮与单条两处修复回退，对应用例立刻变红。

**新增门禁（防止第三次）**：

- `check_consistency.py` 第 [11b] 节「回滚状态上报」：用假备份商店**实际跑**
  聚合逻辑，断言"全部跳过不得上报为已恢复"与"未知类型不得上报为已恢复"。
  这是含义层面的动态断言——静态扫描只能看出写了哪些 state 比较，判断不了
  那个比较的含义对不对。已实测回退修复后该节变红。
- `audit_i18n.py` 新增「语言包内重复 key」检查。dict 字面量里的重复键被
  Python 静默保留后者，运行时遍历 `CATALOG` 根本看不出来，只能 AST 读源码。
  已实测注入重复键后 exit=1 并指出行号。

**顺带修掉**：`msg.rollback_partial` 在中英语言包里各被定义两次，后者静默覆盖前者
（中文两个值不同，且实际生效的那个带了个无人传参的 `{n}`）。

### `localized_meta` 逐字段重建会静默丢字段

`app/ui/pages/repair.py` 的 `localized_meta()` 手工逐字段构造 `ActionMeta` 副本。
`ActionMeta` 每加一个字段，这里不同步就会静默丢失——表现为「警告中文有、英文没有」。

**加字段时必须同步这里**，`test_repair_contracts.py` 里有回归用例。

### push tag 会自动触发 Release，与本地发布互相打架（v1.2.2 撞上）

`release.yml` 原来的触发器是 `on: push: tags: v*`。发 v1.2.2 时本地
流程也在建 Release，推 tag 后 CI 同时启动——**两边都去创建 Release 并上传
同名资产**（`overwrite_files: true` 会让后跑的覆盖先跑的）。

当时的处置是人工 `cancel` 那次 run。它已经跑完四道门禁、正在编译安装包，
于是这个 commit 在仓库页面上挂了一个 **cancelled 的检查标记，显示为失败**。
看起来像构建坏了，实际是被人打断的。**这种"红叉"会误导下一个人排查半天。**

**已改成只保留 `workflow_dispatch`**。发布是低频且需要人判断的动作，不该
因为推了个 tag 就自动跑一遍完整构建 + 上传。连带的两个必改点：

- `actions/checkout` 必须显式 `ref: ${{ github.event.inputs.tag }}`。
  手动触发时 `github.ref` 是默认分支，不指明就会检出 main，产物与 tag 对不上。
- `tag_name` 去掉了 `|| github.ref_name` 兜底。手动触发时 `ref_name` 是
  `"main"`，兜底会在出错时静默建出一个名为 main 的 Release——比失败更糟。

**如果哪天又看到 commit 上有 cancelled/失败标记**，先看是不是 Release 工作流：
点进 Actions → 看是哪一步。门禁步骤若都是 success，那就是发布流程被打断，
不影响代码质量。

### Release 工作流把注释行当版本号

`installer/LanPulse.iss` 顶部有一条注释示例 `; #define MyAppVersion "1.0.0"`。
`release.yml` 原来用 `-match` 对整个文件做正则，匹配到的是**注释里那个 1.0.0**——
于是 v1.2.0 的绿色包叫 `LanPulse-1.0.0-...zip`、标题写成 `LanPulse 1.0.0`。
v1.1.0 也有同样缺陷，只是无人察觉。

**已改为逐行解析并跳过 `;` 开头的行**，与 `check_consistency.py` 保持一致。

### PowerShell 合并 run 块会吞掉失败

`release.yml` 曾把 `pytest` 与 `audit_i18n` 写在同一个 `run: |` 块里。PowerShell 遇到
外部命令非零退出**不会中断**，runner 只采信整块最后一条命令的退出码——pytest 挂了
也显示成功，坏代码直接发出去。

**已拆成独立 step**。写 workflow 时，多条命令要么各自一个 step，要么显式检查
`$LASTEXITCODE`。

### GitHub 仓库 description 拒绝控制字符

`PATCH /repos/{owner}/{repo}` 传含 `\n` 的 description 会返回 422
`description control characters are not allowed`。该字段是严格单行的。

双语只能单行并置（见 `tools/repo_about.py`）。另外 **topics 不能用 PATCH 更新**，
必须 `PUT /repos/{owner}/{repo}/topics`。

### README 页内锚点在改名后失效

两个 README 的「回到顶部」曾指向旧品牌的小写锚点。品牌检查匹配的是驼峰写法，
**抓不到全小写的锚点**。

**`check_consistency.py` 第 [7] 节现在会校验**：页内锚点对照实际标题、相对链接对照文件系统。

### 区域识别耗时被算进检测项预算

`ctx.profile` 首次访问会触发区域自动识别。在 8.8.8.8 / 9.9.9.9 不可达的网络上
（国内常态）它要跑 12 秒以上，而这段耗时曾被算进 connectivity 自己的 10 秒预算里，
导致真正的探测一个都没跑、结果报 SKIP。

**已修**：`started` 移到 `profile = ctx.profile` 之后。区域识别是共享的一次性准备，
不属于任何单个检测项的预算。`tests/test_checks.py` 有回归用例。

### `min()` 会完整消费生成器

区域识别原本写 `min(_rtt_ms(a) for a in _GLOBAL_ANCHORS)`——`min` 会遍历全部锚点，
即使第一个已经返回。在国内网络上等于白等两个超时（实测 +9.6 秒）。

**已改为 `_first_rtt_ms()`**：取到第一个可用值即停。整体 12.5s → 1.3s。

### PowerShell `Set-Content -Encoding utf8` 破坏中文

批量编辑中文文件时会写入 U+E0xx 私有区字符，不可逆。

**规则**：改文件用编辑工具，不要用 `Get-Content -Raw | Set-Content`。
（含 BOM 问题：`Set-Content -Encoding UTF8` 在 5.1 上会加 BOM，而仓库文件要求无 BOM。）

### `shiboken6` 不能加进 PyInstaller EXCLUDES

加了之后窗口版 exe 崩溃，只报 "Unhandled exception in script"，无堆栈。
**已在 `build.spec` 注释说明原因**。

### MTU 有两个，读写不能混用（v1.2.2 修正）

`AdapterInfo.mtu` 原先是 `Get-NetAdapter` 的 `MtuSize`（NDIS 链路层），
而 `netsh interface ipv4 set subinterface mtu=` 读写的是 `NlMtu`（IP 层）。
**在有封装的链路上两者不相等**（本机以太网 1500 vs 1492），后果是
verify 永久假失败、回滚把用户配置改成另一个值。

现在：`mtu` = `NlMtu`（**所有修复/检测/备份/回滚都用它**），
`link_mtu` = `MtuSize`（仅诊断展示）。
`tests/test_repair_contracts.py::TestMtuSemantics` 锁死这条。

**新增任何读 MTU 的代码，只能读 `.mtu`。** 本机这个差异是天然存在的，
不需要构造就能复现，改错了会立刻被闭环测试发现。

### 备份前必须刷新网卡缓存，否则备份的是"过去"（v1.2.2 修正）

`DiagnosticContext.adapters` 首次采集后永久缓存（为"一次体检内不重复
采集"设计）。但修复可能发生在体检几分钟之后，用户中途也可能手动改过配置。
用这份旧快照备份，回滚就会把系统恢复到**用户早已不处于的状态**，而报告
仍显示 `rolled_back=True`。

**已修**：`RepairEngine.execute()` 在建会话后、逐项 `backup()` 之前调用
`ctx.refresh_adapters()`。这条对所有动作生效。

**闭环脚本里也要刷**：构造出故障态之后必须 `ctx.refresh_adapters()`，
否则动作读到的还是构造前的值。`closed_loop_v12.py` 已加。

### 更新检查抢走体检的 runner，导致体检结果丢失（v1.3.0 发布后修正）

更新检查由启动后 **2.6 秒**的定时器触发，而默认开启的体检在 **420 毫秒**
就启动、要跑数秒网络探测——两者共用同一个 `TaskRunner`。2.6 秒时 runner
几乎必然还在忙。

`_run_update_check` 当时先改 `_pending_kind = "update"` 再调 `run()`，
而 `run()` 在忙时返回 False 且**根本不执行**。于是体检结束时
`_on_task_done` 把 `DiagnosticReport` 交给 `_on_update_found`：

- 读 `info.version` 抛 `AttributeError`；
- 连带跳过 `dashboard.set_busy(False)` 与 `state.set_report()`；
- **界面永久停在「正在体检…」，本次体检结果丢失**。

修复三处：

1. 改写 `_pending_kind` 之前先判 `self._runner.busy`，忙则直接返回
   （也不写 `last_update_check`，否则会被 24 小时节流挡掉下一次真正执行）
2. 检查 `run()` 返回值，未启动就把 `_pending_kind` 复位
3. `_on_update_found` 加类型守卫，分派错时记 warning 而不是在 UI 线程抛异常

`TestUpdateCheckDoesNotStealRunner` 三条用例锁住这个时序。

**教训**：多个功能共用一个串行 runner 时，"改写当前任务标识"与"提交任务"
必须是同一个原子判断。分开写就会出现"标识改了、任务没提交"的脏状态。

### 文档里的"零上传"表述与更新检测冲突（v1.3.0 前修正）

加了更新检测后，原来的说法"代码里没有任何上传逻辑 / 网络请求只有 ICMP 与
DNS"就变成**不准确**了——多了一条可选的 HTTPS GET。措辞必须同步改成
"对外请求有两类：检测探测 + 可选的版本号查询"，并写清楚它不带什么。

**这不是文字游戏**：这个产品的卖点就是"说什么就是什么"。留着一句不准确的
表述，等于把前面所有承诺的可信度一起打折。

改动点：`README.md`（特性表 + FAQ 两条）、`README_EN.md`、
`SECURITY.md` 第 3 节、`docs/设计方案.md` 抬头。

### 测试断言会命中注释里的文字（第三次踩）

写 `TestUpdatePrivacyBoundary` 时断言"源码里不得出现 hostname/username/guid"，
结果函数 docstring 里正写着"**不要**加主机名/用户名/GUID"——断言命中的是
这句说明本身，测试红。

这与门禁里"注释被当成一节"是同一类错误。**凡是拿源码文本做断言的检查，
先剥掉注释与 docstring**。本仓库已出现三次，值得记一笔。

### 编辑工具会把整份文件转成 CRLF，污染 diff

仓库基线全是 LF（`.py` / `.md` / `.iss` / `.ps1` 一律）。用部分编辑工具
（含 IDE、某些 `read-modify-write` 脚本）改文件时，工具可能按 Windows 默认
把**整份文件**重写成 CRLF。后果不是功能坏了，而是 `git diff` 显示 800+ 行
变更，真实改动被淹没，评审时根本看不出改了什么。

本仓库没有 `.gitattributes` 兜底，也没有开 `core.autocrlf`，所以这件事
完全靠改完自查。

**判据**（改完立刻查，别等提交后才发现）：

```bash
git diff --stat          # 行数应与你实际改的行数同量级
file tools/xxx.py        # 出现 "CRLF line terminators" 就是中招了
```

**修复**（转回 LF，不碰内容）：

```python
import pathlib
p = pathlib.Path("tools/xxx.py")
p.write_bytes(p.read_bytes().replace(b"\r\n", b"\n"))
```

转完 `git diff --stat` 应立刻回落到真实改动量。**提交前必看这一行**。

### `netsh` 参数非法时返回 0

不能只看退出码判断成功，还要检查输出文本。

### `tcp.heuristics` 在 Win10 1803+ 已移除

检测项会 `available()` 探测并跳过，不产生误报建议。动作仍保留用于兼容旧系统。

### CI 的 cp1252 编码

GitHub Actions Windows runner 默认 cp1252。打印中文的脚本必须 `setup_console()`。

### 发布认证安全边界

通过已授权的 GitHub 会话及仓库正式工作流操作。公开文档不记录任何个人开发目录、
认证文件位置或认证操作细节。凭据不得保存到项目、远程 URL、命令历史、日志或公开材料；
发现可能的泄露应及时在服务端撤销，经授权的管理员按官方安全流程处理。

### Release 说明改双语时，中文稿的结构不统一

v1.1.0 的中文稿直接从「首个公开版本。」开头，缺 `## 本次更新` 标题——因为它是
从旧 CHANGELOG 抽出来的，而 v1.2.0 / v1.2.1 是后写的、有标题。

合并中英时如果不统一标题层级，渲染出来中文段没有小标题、英文段有，看起来像漏了内容。

**`update_release_bodies.py merge` 不做结构校验**（它只负责拼接），改稿时自己保证
两版的 `#` 标题数量一致。核对方法：

```powershell
.\.venv\Scripts\python.exe -c "import pathlib; [print(t, sum(1 for l in (pathlib.Path(f'docs/release-notes/{t}.md').read_text(encoding='utf-8')).splitlines() if l.startswith('#')), sum(1 for l in (pathlib.Path(f'docs/release-notes/{t}.en.md').read_text(encoding='utf-8')).splitlines() if l.startswith('#'))) for t in ('v1.1.0','v1.2.0','v1.2.1','v1.2.2','v1.3.0')]"
```

### Release body 里的「1.0.0」不一定是描述错误

v1.2.0 的正文含 `1.0.0`，那是它自己的一条修复记录（「发布流程把版本号解析成了 1.0.0」），
不是旧版本内容。搜索旧版本痕迹时会误报，需看上下文再判断。

### 落地页截图放大被裁切（连踩三次）

给「界面」板块做「横向滑动画廊 + 悬停放大」时，放大后的图一直被上下切掉。三次尝试：

| 尝试 | 写法 | 结果 |
|---|---|---|
| 1 | `.shots { overflow: hidden }` | 全裁，放大溢出部分完全不可见 |
| 2 | `.shots { overflow-x: clip; overflow-y: visible }` | **仍裁**。CSS 规范规定 overflow 两个方向若一个非 visible，另一个的 `visible` 会被计算成 `auto` |
| 3 | 去掉 overflow，改用 `mask-image` 做两侧渐隐 | **仍裁**。`mask-image` 同样建立裁剪/合成上下文 |

**最终解法**：`.shots` 上**什么裁剪属性都不设**，横向溢出的裁剪交给
`html { overflow-x: hidden }`（页面层），两侧渐隐效果**取消**。

**验证方法**（不能只看 CSS 计算值，那会骗人）：

```js
// 用 elementFromPoint 检查溢出区域的命中元素
const b = figure.getBoundingClientRect();
document.elementFromPoint(cx, b.top + 15)   // 必须命中 IMG，不是 DIV.wrap
```

命中 `IMG`/`FIGCAPTION` 才算真的可见；命中背景元素说明仍被裁剪。

**另注**：改完 CSS 后浏览器可能用缓存样式，测试时要给 stylesheet 加时间戳
（`link.href = ... + '?v=' + Date.now()`）强制重载，否则会测到旧规则、误以为没生效。

---

## 八、开发约定

### 新增检测项

1. 在 `core/checks/` 建文件，实现 `check_id` / `title` / `category` / `run(ctx)`
2. `title` 与 `category` 存 i18n key，不存文案
3. 在 `core/registry.py` 的 `load_checks()` 注册
4. 若某场景需要它，加入 `core/scenarios.py`
5. 补 `app/i18n_zh.py` 与 `app/i18n_en.py`（key 必须两边都加）
6. 跑 `check_consistency.py`（会检查场景引用的 check_id 是否存在）

**注意预算的记账口径**：检测项自己的计时器不能把共享准备（区域识别、网卡采集）
算进去。参见第七节。

### 新增修复动作

1. 在 `core/repair/` 实现，登记到 `core/action_ids.py`
2. **确认模块顶部导入了 `platform_win as pw`**（`test_repair_contracts.py` 会查）
3. 动作必须先调 `BackupStore` 备份，再执行
4. 执行后要读回校验，不能假设命令成功
5. 实现回滚逻辑到 `core/repair/rollback.py` 的 `_dispatch`
6. 补 `action.<id>.title` 与 `.description` 文案
7. 若需重启才能生效，设 `needs_restart=True` 并在描述里写明回滚边界
8. 同步 `localized_meta()`（它逐字段重建元数据，会丢新字段）

#### 历史协议栈重置的待重启回执（#287；现在仅供历史解释）

`tcp.reset_stack` 与 `adapter.reset_stack` 在两条原命令返回成功、原有 show
读取命令返回成功后保留 `ActionState.APPLIED`，但 `verified=None`，仅表示已下发、
效果待重启复测。命令、读取失败或异常仍按原失败路径；不新增探测、不自动重启、
不改变备份、回滚、命令顺序或超时。其他动作的语义不变。旧 `RepairReport.ok_count`
仍为 APPLIED 数量（历史体检作废仍使用该口径）；`pending_restart_count`、
`completed_count` 与 `verified_count` 为运行时派生属性，不增加持久化字段。
混合结果汇总单列待重启项；待重启且无失败使用中立的审计状态（None），存在失败仍为失败。回执仅承认重置前备份的注册表参数，不建议无证据重装安全软件、不保证恢复实际状态。恢复联网需用户在合适时机
自行重启并复测体检或受影响应用，不能据此证明修复因果。实际 Windows reset 未调用，
仅合成命令、备份与 UI 回归测试。

注：#287 首次正式 Windows CI 的 pytest 实际结果为 1086 passed + 192 subtests；原静态计数器把间接参数列表后的函数正文误算。将相同参数组合改为显式列表且未改变断言或门禁算法后，#287 修正 PR 的完整正式 CI（51409926434）及合并主分支 d66b6079 的完整正式 CI（51410372374）均通过：1086 passed + 192 subtests，静态主用例计数 1086，两语言各 2202 个键。子测试不计入静态主用例数量；v1.7.34 仅以发布流程进一步验证版本元数据及产物，未执行真实重置或重启。

### 网络发现服务状态观察（#289）

资源管理器「网络」设备列表缺失与已知 SMB 共享访问不同。按需本机读取固定 fdPHost / FDResPub 两项服务状态，仅接受唯一真实 ServiceController 实例、精确服务名及 ServiceControllerStatus 枚举（1–7），独立未知；两次固定 Get-Service 读取共享同一 5 秒 PowerShell 时限，每项仅检查最多 2 个返回对象（不保证底层枚举量/原子性）。输出仅两项闭合状态，超时或无效输出不得推断服务缺失。停止/过渡未必故障，运行不证明发现、共享访问或故障原因。仅在预期可信网络核对设置，受管理电脑咨询 IT；不启停服务、不更改启动方式、不关闭防火墙、不启用 SMB1/不安全访客。无设备/邻居/共享枚举、发现请求、主动探测、自动建议、评分、报告或持久化。引用：https://support.microsoft.com/en-us/windows/experience/connectivity-networking/file-sharing-over-a-network-in-windows 、https://learn.microsoft.com/en-us/troubleshoot/windows-client/networking/cannot-turn-on-network-discovery 、https://learn.microsoft.com/en-us/dotnet/api/system.serviceprocess.servicecontrollerstatus?view=netframework-4.8.1 、https://learn.microsoft.com/powershell/module/microsoft.powershell.management/get-service?view=powershell-5.1 。合成枚举、拒绝伪造对象、真实 PowerShell 解析器（不执行服务查询）、共享时限与双语 Qt 所有权/最小窗口回归；不声称已测试实际服务提供程序。#289 正式 Windows PR CI（51416134554）通过 1093 passed + 192 subtests、静态用例 1093、双语各 2225 个键；发布前仍须通过合并主分支与版本发布门禁。

### 全局 IPv6 注册表配置观察

针对网卡 IPv6 绑定仍显示启用、但 WSL/VPN/个别应用网络异常的情形，独立按需观察
HKLM SYSTEM CurrentControlSet Services Tcpip6 Parameters 下固定 DisabledComponents。
仅本机 KEY_QUERY_VALUE 打开并一次 QueryValueEx，严格 REG_DWORD/int（拒绝布尔/子类/超范围），
查值缺失且成功关闭句柄才表示未显式配置，打开失败/权限/异常为无法确认。
仅解释微软文档六个精确示例值；其他掩码与超出文档范围均中性不解释，不返回或显示原始数值。
异常原生类型可能在 QueryValueEx 类型核对前被分配，不能宣称底层内存/调用时间有界。
单槽保留至实际读取及关闭结束，界面等待两秒，超时不强制中断；明确读取/停止丢弃/清除，
所有权与旧结果隔离。当前配置不等于已生效的前缀策略、网卡绑定、IPv6 连通性、WSL/VPN/应用路径或故障原因；
值缺失不证明实际默认，广泛禁用仍可能有内部环回。受管理电脑咨询 IT/应用支持，
不据此编辑注册表、启停/解绑 IPv6 或改变策略。无新探测、系统修改、修复建议、评分、报告、日志或持久化。
依据：[Microsoft KB929852](https://learn.microsoft.com/en-us/troubleshoot/windows-server/networking/configure-ipv6-in-windows)、
[WSL 排障](https://learn.microsoft.com/en-us/windows/wsl/troubleshooting)、
[WOW64 共享注册表](https://learn.microsoft.com/en-us/windows/win32/winprog64/shared-registry-keys)；
合成 256 掩码、类型/异常/关闭、单槽迟到结果与双语 Qt 所有权/窄窗回归；未读取实际 Windows 注册表。正式 Windows PR CI（51421991185）通过 1102 passed + 192 subtests、双语各 2250 个键；发布前仍须通过合并主分支与版本发布门禁。

### HKCU 代理修复的本机范围保护（#293）

仅针对现有 `proxy.reset` 和 `proxy.restore_auto`。按计算机范围的代理与当前用户 HKCU 配置不同；
固定本机 HKLM Software Policies Microsoft Windows CurrentVersion Internet Settings 之
ProxySettingsPerUser，KEY_QUERY_VALUE 单值读取，仅严格 REG_DWORD/int 的 0（计算机）或 1（用户）有效；
键/值确认缺失各自区分，其他值（含 2）、权限/类型/关闭/超时/异常为无法确认。
不显示原始策略值，不读取实际 HKLM 代理/PAC/其他用户，不修改策略或扩大写入范围。
单槽保留至实际读取及关闭，等待两秒，异常原生类型可能在类型检查前分配，不能保证底层调用时间有界。
计算机或无法确认范围阻止预览读取 HKCU、规划及实际写入；每次执行绑定初始精确的允许类别，
读取 HKCU 后立即重新检查，首次写前范围漂移则跳过；已开始写后、第二次删除前、读回前后及通知前后发现漂移，
停止后续操作并明确失败、可能已部分修改，不自动回滚或继续通知；引擎已有备份不做改动，直接调用不保证存在备份。独立校验也重新检查绑定类别，
不能重复使用此前回执，不保证原子性或应用代理路径；值缺失不代表所有策略均不存在。
手工备份及回滚现有实现不变；失败时先核对当前范围、逐项错误及备份，受管理电脑咨询 IT，再决定是否明确回滚，
不保证恢复实际代理路径或原状。其他代理检测、探测、建议、评分、配置流程不变。
依据：[Teams Rooms](https://learn.microsoft.com/en-us/microsoftteams/rooms/rooms-prep)、
[NetworkProxy CSP](https://learn.microsoft.com/en-us/windows/client-management/mdm/networkproxy-csp)、
[Delivery Optimization](https://learn.microsoft.com/en-us/windows/deployment/do/delivery-optimization-proxy)。
仅合成范围读取、时限/异常、规划/预览/写入边界、回执/混合汇总及双语回归；未执行真实注册表查询或修改。#293 正式 Windows PR CI（51428813915）通过 1112 passed + 192 subtests、双语各 2259 个键；发布前仍须通过合并主分支及版本发布门禁。

### 新增区域剖面

1. 在 `core/region.py` 加常量 + 加进 `ALL_REGIONS`（顺序即设置页下拉顺序）
2. 加 `PROFILES` 条目：解析域名、ping/TCP 目标、MTU 目标、DNS 方案、阈值
3. 补时区映射（`_WIN_TZ_HINTS` / `_TZ_HINTS`）与语言映射（`_locale_region`）
4. 本地 DNS 地址要进 `DNS_VENDOR_KEYS`，否则界面显示「自定义/运营商」
5. 补 i18n：`region.<key>`、`dns.vendor.<x>`、`dns.plan.<x>.name/tag/desc`
6. 加测试：剖面完整性、地址段合法性、归属识别、时区别名

**不要**把新区域并入相邻区域凑数。澳门曾被并入香港，导致当地用户拿到不适用的
探测目标。

### 新增 i18n 文案

两语言必须同时加，且占位符集合一致。`audit_i18n.py` 会检查。

**缺失 key 时 `t()` 返回 `⟦key⟧`** —— 这是刻意的可见失败，不要改成静默回退。

### 修改落地页

站点在 `site/`，是 GitHub Pages 的**发布源**，因此必须自包含：

- 图片不能引用 `../docs/images/`（站点根就是 `site/`，上级目录不存在）
- 截图改动后跑 `tools/sync_site_assets.py` 同步到 `site/assets/`
- **发版后必须同步改页面里的版本号**：下载链接用
  `/releases/download/v<版本>/LanPulse-<版本>-Setup.exe`，必须同步修改标签和文件名。`check_site.py` 会拦截不一致。
- `site/latest.json` 的版本与页面同步，但 `url` 保持 `/releases/latest`，兼容现有客户端。

预览：直接浏览器打开 `site/index.html` 即可，无需构建步骤。

**「界面」板块是横向滚动画廊**，不是网格。要点：

- 轨道里是**两份完全相同的 figure**（第二份 `aria-hidden`），CSS 平移 `-50%` 后
  首尾正好衔接，循环无跳变。改截图时必须**同时改两份**，否则循环处会跳
- 鼠标进入轨道即 `animation-play-state: paused`；悬停单张 `transform: scale(1.5)`
- **`.shots` 上不能设 `overflow`，也不能设 `mask-image`** —— 两者都会建立裁剪
  上下文，放大后的图会被切掉。横向溢出的裁剪由 `html { overflow-x: hidden }`
  承担。这是踩过三次的坑，详见第七节

### 修改发布说明（Release body）

1. 改 `docs/release-notes/<tag>.md`（中文）与 `<tag>.en.md`（英文）
2. **两版的 `#` 标题层级数量必须一致**，否则渲染后中英结构不齐
3. 跑 `tools/update_release_bodies.py merge` 生成合并稿
4. 跑 `tools/update_release_bodies.py` 推送

不改 tag、不动资产、不升版本号。

不要把 `**完整说明见 [CHANGELOG.md](...)**` 这类链接行删掉——它是通往完整变更记录的入口。

**tag 注释打错了不要自己动手改。** v1.3.2 的 tag 注释里混进了一个外文单词
（"回滚** цепи** 上"，应为「链路上」），已推到远端。修正需要 `git tag -f` +
强推覆盖一个**已发布**的 tag，属于改写远端历史；影响范围仅限于 `git show v1.3.2`
看到的注释文本，不影响代码、Release body 或任何资产，因此当时选择不修。
要修的话走「删远端 tag → 重打 → 强推」并由人工确认，不要顺手带过。

### 提交前必跑

```powershell
.\.venv\Scripts\python.exe -m pytest tests -q
.\.venv\Scripts\python.exe tools\check_consistency.py
.\.venv\Scripts\python.exe tools\audit_i18n.py
.\.venv\Scripts\python.exe tools\privacy_audit.py
```

四道门禁现在都由 CI 强制执行（`ci.yml` 与 `release.yml`），本地跑是为了早发现。

---

## 九、可选的下一步

按价值排序：

| 优先级 | 事项 | 说明 |
|---|---|---|
| 高 | 补测 `mtu.optimize` | 需构造安全 MTU 值（如 1400），不能依赖自然触发——实测值等于当前值时动作会 SKIP |
| 高 | 补测 `adapter.renew_dhcp` | 会断网 3–10 秒，脚本里要明确提示并排到最后单独跑 |
| ~~高~~ 已完成 | ~~回滚失败路径测试~~ | 已消除，见第七节与 `tests/test_rollback_failure.py` |
| 中 | 补测 `dns.restore_dhcp` / `hosts.restore_default` | 独立评估安全边界后再验证；`proxy.restore_auto` 暂停，先完成同用户及精确回滚设计 |
| 中 | 语言切换重译 detail | 需把 detail 也改成 key + args |
| 中 | IPv6 完整诊断 | 目前只采集不诊断 |
| 中 | 代码签名 | SignPath Foundation 对 OSS 免费。可先在 `build.spec` / `LanPulse.iss` 预留签名钩子 |
| 低 | WiFi 信号与信道分析 | 需 `netsh wlan`，部分网卡不可用 |
| 低 | 打包为 MSIX | 走 Microsoft Store 可消除 SmartScreen 警告 |

**不建议做**：

- 盯障模式 / 抓包取证 —— 需 Npcap 驱动与管理员权限，与最小权限原则冲突
- 异常自动上报 —— 违反"零上传"承诺
- 强制填充 GitHub Packages —— 本项目形态不匹配

---

## 十、参考

- 设计与取舍：[docs/设计方案.md](docs/设计方案.md)
- 使用说明：[docs/使用说明.md](docs/使用说明.md)
- 闭环实测记录：[docs/闭环实测报告.md](docs/闭环实测报告.md)
- 与同类项目对比：[docs/对比分析与借鉴决策.md](docs/对比分析与借鉴决策.md)
- 变更历史：[CHANGELOG.md](CHANGELOG.md)
- 各版本发布说明源稿：[docs/release-notes/](docs/release-notes/)

**发布相关脚本**：

- `tools/check_consistency.py` —— 13 节交叉校验，改文档/版本后必跑
- `tools/repo_about.py` + `tools/apply_repo_about.py` —— 生成并应用双语 About 与 topics
- `tools/update_release_bodies.py` —— 发布说明中英合并与推送（`merge` 子命令只生成不推送）
- `tools/publish_github.py` / `tools/final_publish.py` —— 版本号均从 branding 读（切勿改回硬编码）

**发布认证**：使用受授权的服务会话及正式工作流；不在公开文档列出个人环境或认证方式细节。

参考项目（借鉴设计思路，未复制代码）：https://github.com/silentcrow09/netpulse

### 防火墙修复与显式还原证据（#295）
修复阶段采用独立严格的完整三配置文件状态解析：固定原有 show allprofiles 命令、精确中英标题与状态行、拒绝重复、歧义、错误及不完整输出；不改变既有诊断/评分或开启方向。显式还原要求原有 firewall:profiles 完整 ON/OFF 快照，先确认当前三项可读，再沿既有命令次序执行，最后同一命令精确读回三项；任一失败、无法确认或不匹配均不认定成功、不自动重试或补偿。备份弹窗仍由原指纹绑定，独立可滚动警告显示备份中记录为 OFF 的固定配置文件及可能降低保护，默认取消；不增加禁用动作。失败回执提示先核对当前状态及备份、受管理设备咨询 IT。仅命令点时读回，不证明有效规则、实际流量或后续策略；既有备份后漂移及命令间竞态并未消除。新增 10 项合成测试、11 个双语键；未执行真实防火墙查询或修改。#295 正式 Windows PR CI（51434647890）通过 1122 passed + 192 subtests、双语各 2270 个键；发布前仍须通过合并主分支及版本发布门禁。

### SMB 访客登录拒绝的手动事件指引及窄窗换行（#297）
现有双语 `smb_policy.hint` 补充手动事件查看器路径（应用程序和服务日志 > Microsoft > Windows > SMBClient > Security）及事件 31017。仅表示记录了访客登录被拒，须核对故障时间及目标；0x80070035 或事件编号本身不能认定本次共享访问失败原因，日志缺失、无法读取或无关均不能排除。优先使用身份验证 SMB2/3 和支持签名的服务器，受管理环境咨询 IT/管理员，不启用不安全访客或 SMB1、不关闭签名、加密、防火墙。LanPulse 不读该日志；既有本机 SMB 签名/访客配置读取、所有权、取消、诊断/评分/修复不变，无新增事件查询、共享连接、主动探测、写入或持久化。V1 正式 Windows PR CI（51547330632）发现最小窗口中文标签在实际宽520时高度88不足所需133；V2 缩短双语文字，并仅对该纯文本标签使用归属自身的单次 Qt 定时器，按实际宽度计算所需最小换行高度，响应文字、宽度、显示、字体和样式变化，不硬编码高度或改全局布局。严格验证两语空闲及状态生命周期、模拟读取/取消、最小窗口、宽度/字体往返、完整上下边缘可见、真实所需高度和人为滚动溢出，不降低旧断言。#297 V2 正式 Windows PR CI（51548419773）通过 1122 passed + 192 subtests、双语各 2270 个键（统计均不变）；未读取真实 SMB 事件或提供程序、联网或修改设置，不声称各 Windows 提供程序兼容性或实际故障已确认。发布前仍须通过合并主分支及版本发布门禁。依据：[SMB 共享访问排查](https://learn.microsoft.com/en-us/troubleshoot/windows-client/networking/access-denied-access-smb-file-share)、[访客登录审计](https://learn.microsoft.com/en-us/windows-server/storage/file-server/enable-insecure-guest-logons-smb2-and-smb3#audit-insecure-guest-logons)、[SMB 签名](https://learn.microsoft.com/en-us/windows-server/storage/file-server/smb-signing)。

### 本机单一 TCP 端口监听范围观察（#299）
针对本机 Windows 服务通过 localhost 可访问但其他设备无法访问的排查，只在用户主动输入单个规范 ASCII 十进制端口（1–65535、无前导零/空格/范围）并启动后，一次固定本机 Get-CimInstance 查询 MSFT_NetTCPConnection（root/StandardCimv2，LocalPort 等于输入、State=2 即 Listen，5 秒时限），只检查 LocalAddress/LocalPort/State。前 128 个匹配记录加超限哨兵，超过上限仅返回超限状态，不显示部分计数；真实 CIM 类型、类/命名空间、UInt16 端口及 UInt8 状态不符则整体无法确认。仅按严格地址字面和类型统计 IPv4/IPv6 通配、回环、特定地址形式及未确认记录，不显示地址、进程身份、远端目标或原始输出；映射、带作用域、组播、非规范或不支持的形式未确认。成功空记录与失败、格式错误、超限区别展示；计数是记录而非唯一套接字或进程、零记录不证明端口空闲或服务不存在、IPv6 通配不证明支持 IPv4。结果仅是一次本机 Windows 记录快照，不证明应用响应、服务身份、防火墙放行、实际可达性、WSL/容器/NAT/转发或其他环境。核对预期应用文档与使用权限，受管理电脑咨询 IT/管理员，不仅凭本结果扩大绑定范围、开放端口或降低防护。无主动连接、扫描、DNS、进程查询、配置修改、自动评分、修复、报告或持久化；Windows 命令审计可能记录输入的端口。显式读取、取消/丢弃、清除、独立只读详情及输入变更失效（含 A→B→A），保持单槽直到回调；双语纯文本标签按实际宽度计算最小换行高度。新增 5 个静态主用例、26 个双语键，合成 CIM 投影及精确 shadow wrapper 验证、严格 JSON、真实 Qt 粘贴/取消/弹窗失效、最小窗口/滚动/字体/各状态显示测试；没有实际 Windows 提供程序读取、网络连接或系统修改，不声称提供程序兼容性或故障已确认。#299 V4 正式 Windows PR CI（51555377193，草稿头 2241b2e2）pytest 实际 1127 passed + 192 subtests、零跳过，用时 60.86 秒；双语各 2296 个键的一致性检查通过，整次 CI 仍因第 10 节 HANDOFF 旧测试数 1122 与实际 1127 不一致而未通过。V5 仅校正文档现行计数及验证范围；正式 Windows PR CI（51556330251，草稿头 ea5e11fa）及合并主分支 CI（51556784150，主分支 cd38376b）均完整通过，实际 1127 passed + 192 subtests、零跳过，双语各 2296 个键，一致性、语言审计、隐私审计、落地页和源码编译均通过。发布前仍须通过版本发布门禁。依据：[微软 TCP/IP 排查](https://learn.microsoft.com/en-us/troubleshoot/windows-server/networking/troubleshoot-tcp-ip-communication-guidance)、[CIM 类及状态](https://learn.microsoft.com/en-us/windows/win32/fwp/wmi/nettcpipprov/msft-nettcpconnection)、[Get-CimInstance](https://learn.microsoft.com/en-us/powershell/module/cimcmdlets/get-ciminstance?view=powershell-5.1)、[TCPView](https://learn.microsoft.com/en-us/sysinternals/downloads/tcpview)、[双栈套接字](https://learn.microsoft.com/en-us/windows/win32/winsock/dual-stack-sockets)、[WSL 网络](https://learn.microsoft.com/en-us/windows/wsl/networking)。

### 默认网关相对 metric 不再误扣分（#301）
固定原有 `route print -4` 解析与候选网关 minimum/stable tie 顺序，不改 IPv6 只读观察、adapter fallback、证据结构/原始报告和探测开关、目标、命令参数、超时。移除旧 `>=100` 独立 INFO（单项原扣 4 分）、红色指标和高跃点建议，`metric.active_gateway.ok` 全部中性；保留显示的 metric/接口及多候选说明，单候选与仅网卡上报网关均不宣称实际出口已验证。Metric 是相对选路偏好而非测得的链路质量或故障证明；不建议仅据此降低 metric、断开 VPN 或修改路由。现有 RTT 10/100 边界、真实丢包、ICMP 无响应、缺失/直连/无法确认路由分级、评分算法、根因与修复均不改变；DNS 上游 INFO/OK 判定和多候选限制、公 DNS 禁止自动建议不变。保存的旧 INFO 结果经真实 JSON 模型往返仍为 96 分，旧指标与建议保持，摘要键可按当前语言重新翻译；不迁移或重新评估历史评分。#301 正式 Windows PR CI（51561956290）与合并主分支 CI（51562409439）均通过 1127 passed + 192 subtests、双语各 2296 个键，新增测试使用合成路由表/探测回执及历史结果；既有 Windows CI 只读路线/接口状态回归仍保留，未新增系统查询、主动网络探测、配置写入或动作。发布前仍须完成版本发布门禁。依据：[Microsoft IPv4 Automatic Metric](https://learn.microsoft.com/en-us/troubleshoot/windows-server/networking/automatic-metric-for-ipv4-routes)、[Microsoft interface preference](https://learn.microsoft.com/en-us/windows-server/networking/technologies/network-subsystem/net-sub-interface-metric)、[Microsoft MIB_IPFORWARD_ROW2](https://learn.microsoft.com/en-us/windows/win32/api/netioapi/ns-netioapi-mib_ipforward_row2)。

### DNS IPv4 抽样解析范围与记录方式（#303）
保留既有 DnsQuery_W 请求 A 记录及 DNS_QUERY_BYPASS_CACHE 标志、每样本 getaddrinfo AF_INET 回退路径、探测开关/目标/参数、时限预算、延迟阈值、原始证据、评分分级、根因规则与修复动作。新指标 `metric.resolve_methods` 汇总各已记录方式标签：全 DnsQuery、全 getaddrinfo、混合或未知，固定键且中性，不展示未知原始标签的新增文案、不证明查询完成、实际网络交换或所有底层调用；预算不足仍由已有标记区分。旧 `metric.resolve_via` 明确为旧报告首个记录标签，旧值/备注/状态及证据不重写，固定已认识值及新汇总值/备注在 Qt 与 HTML/纯文本中按当前语言渲染；JSON 原字段不改变。只抽样 IPv4 地址解析，不代表浏览器/安全 DNS/缓存/代理/IPv6/其他 DNS 记录类型或网站可达和加载速度；DnsQuery 的标志仅针对 Windows 解析器缓存，不声明整个链路无缓存，getaddrinfo 可能使用缓存。混合公网与标记地址仍触发既有检测，文案准确表示至少一个标记地址而非所有返回地址无效；DNS 慢解析和独立 A 记录对照根因仅改说明，不证明劫持或应用实际故障。新增 4 个测试及 4 个双语键，覆盖合成单一/混合/未知方式、预算限制、正常/慢/很慢/失败阈值、混合地址检测、历史 JSON 与双语固定值/名称/备注展示，未增加实际 Windows 提供程序调用、联网探测、写入或修复。#303 首次正式 PR CI（51567682902）有两处测试夹具断言失败（缺少独立 A 对照根因前置 HOSTS 结果及中文标题子串重合）；V4 仅补齐测试前置与精确 HTML 标题断言，正式 PR CI（51568594692）及合并主分支 CI（51569037814）完整通过 1131 passed + 192 subtests，零跳过，双语各 2300 个键，既有 Windows 路由和接口状态只读回归仍保留。发布前仍须完成版本发布门禁。依据：[Microsoft DNS constants](https://learn.microsoft.com/en-us/windows/win32/dns/dns-constants)、[Edge DoH mode](https://learn.microsoft.com/en-us/deployedge/microsoft-edge-browser-policies/dnsoverhttpsmode)、[Edge DNS record types](https://learn.microsoft.com/en-us/deployedge/microsoft-edge-browser-policies/additionaldnsquerytypesenabled)、[DNSDataView](https://www.nirsoft.net/utils/dns_records_viewer.html)；真实公开问题仅作不同查询方式的场景参考：[Xray #7630](https://github.com/XTLS/Xray-core/issues/7630)、[Tailscale #19040](https://github.com/tailscale/tailscale/issues/19040)。

### TCP 全局参数观察范围和 RSS 未确认状态（#305）
固定既有三条 `netsh int tcp show global`、`netsh int ip show global`、`netsh int tcp show heuristics` 的读取顺序、参数、20 秒时限和解析/原始证据，不新增查询或网络探测。normal 为报告的 Windows 默认自动调节值；experimental 作为测试或特殊场景设置单独中性记录，不独立触发 INFO、扣分或修复建议，不以其证明速度或健康。未知自动调节原 INFO 且无动作不变；明确 disabled/restricted/highlyrestricted 原 WARN 和 `tcp.autotuning` 建议不变，文案只说明可能限制高延迟链路接收吞吐，受管理设备先咨询 IT，不保证提速。RSS 仅对现行字段的明确 enabled/disabled（边缘空白及大小写归一）作状态判断；缺失仍未读取，default 或其他非空未识别值均中性，不再单独导致红色指标、INFO（原单项扣 4 分）或关闭提示。明确 disabled 仍保留旧 INFO 及提示，但取消固定千兆带宽上限的说法；RSS 启用且受支持时可分布收包处理，实际影响取决于硬件、驱动及负载。摘要键及说明不将全局配置等同于网卡、应用、实际连接、持久化配置、吞吐或协议栈健康；既有 WSH 行为与修复链、其他分级、原始证据及历史评分动作不变，旧摘要键可按现语言重新渲染。新增两个主测试、三个双语键，合成双语状态矩阵、准确的三次命令及证据/评分/动作核对、旧 INFO 96 分和 WARN 82 分真实 JSON 模型往返；不执行真实 TCP 参数读取、网络探测或修复。#305 正式 Windows PR CI（51573321332）和合并主分支 CI（51573799111）均完整通过 1133 passed + 192 subtests、零跳过，双语各 2303 个键、项目一致性及相关门禁通过；既有只读 Windows 路由与接口状态回归保留。发布前仍须完成版本发布门禁。依据：[Microsoft netsh TCP settings](https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/netsh-interface)、[TCP/IP performance guidance](https://learn.microsoft.com/en-us/troubleshoot/windows-server/networking/overview-of-tcpip-performance)、[NIC performance tuning](https://learn.microsoft.com/en-us/windows-server/networking/technologies/network-subsystem/net-sub-performance-tuning-nics)；公开案例仅作场景参考：[Xray #7253](https://github.com/XTLS/Xray-core/issues/7253)、[Windows 上传速度用户问题](https://learn.microsoft.com/en-us/answers/questions/5938862/upload-speed-throttling-issue-on-windows-10-11-int)。

### TCP 接收窗口自动调节修复备份与读回验收加固（#307）
仅针对现有 `tcp.autotuning`，不修改诊断分级、动作 ID、用户既有确认、WSH 或其他修复。固定原有 `netsh int tcp show global` 及 25 秒时限，严格识别唯一已知中英文接收窗口级别行及五个受支持的 ASCII 值 disabled/highlyrestricted/restricted/normal/experimental（仅大小写与边缘水平空白归一）。重复或竞争/异常字段、控制字符、孤立 CR、明确策略相关文本及读取失败拒绝自动确认；不回显新读取错误的原始输出，不据提示缺失推断无策略，受管理设备请咨询 IT，不绕过管理策略。备份记录报告的活动值和确切来源；新 schema 在实际状态文件核验并明确动作归属保存前不具备还原资格，捕获/保存失败清理手工会话中的不完整项，残留未确认归属的新快照仍拒绝还原。旧备份保留确切 source/level 与合法空或正确动作归属的兼容，仅接受唯一会话 key 或 owner、匹配的归属/安全路径、限量常规非链接状态文件及无重复字段的 UTF-8 JSON 内容与清单一致。准备实例保留会话/文件/级别及 SHA256 指纹，写入前重新加载清单并核对实际备份文件、唯一归属、写前活动值与备份值；消费一次资格，直接未准备 apply 拒绝写入，漂移/不一致停止此动作。沿用既有 setter 请求 normal，随后仅本次成功命令回执允许一次独立精确读回；前缀匹配不算成功。整轮、单项和直接还原共享上述唯一归属和实际文件核对、明确支持原值及活动值预读取，沿用原 setter 后独立精确读回；单项按 key 或 owner 捕获冲突项，不使错配/重复/未完成快照成为合法还原。失败不确认 verified、保留备份、不自动重试或补偿；其他项目原有独立恢复行为不变。读回只证明读取时报告的活动全局参数，不证明持久化、生效策略、实际连接、重启后的状态、吞吐或联网恢复；操作非原子、不保证完整恢复。新增 8 个主测试、11 个双语键，涵盖已知值与异常输出、真实临时备份文件、备份失败/消费与漂移、重复/错配/损坏/不完整快照、策略、直接/单项/整轮还原以及保留 DNS 混合故障测试；新测试未执行真实 Windows TCP 读取、配置写入或网络探测。历史实机闭环脚本及结果不代表该新验收链经过实机验证；不重新运行实机脚本。#307 正式 Windows PR CI（51581193202）及合并主分支 CI（51581676459）均完整通过 1141 passed + 192 subtests、零跳过、双语各 2314 个键及一致性等门禁；既有 Windows 只读路线/接口状态回归仍保留。发布前仍须完成版本发布门禁。依据：[Microsoft netsh TCP settings](https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/netsh-interface)、[Microsoft Get-NetTCPSetting](https://learn.microsoft.com/en-us/powershell/module/nettcpip/get-nettcpsetting?view=windowsserver2025-ps)、[TCP Optimizer backup and default distinction](https://speedguide.net/faq/13.-how-do-i-revert-my-settings-to-a-previous-state-47)；公开案例仅作场景参考：[Xray #7253](https://github.com/XTLS/Xray-core/issues/7253)、[Windows 上传速度问题](https://learn.microsoft.com/en-us/answers/questions/5938862/upload-speed-throttling-issue-on-windows-10-11-int)、[Windows autotuning 策略提示](https://learn.microsoft.com/en-us/answers/questions/2196975/windows-auto-tuning-level-issue)。

### 短时下载负载 DNS 响应时间样本解释边界（#309）
澄清现有短时下载负载延迟检查：比较下载前与下载字节计数在采样窗口（IPv4 UDP A 查询及其后短暂间隔）增加时的 DNS 响应时间样本均值。下载前可能有其他后台流量；窗口内字节增量不证明 DNS 与下载数据包同时传输。原探测、下载源、流量与时间预算、A–F 阈值、诊断严重级别、健康分和原始证据字段均不变；下载前指标不再无条件标为正常。A/B 级仅说明此次样本均值增量较小，不能排除上传、其他负载或路径中的问题；D/F 级显示此次样本增量较大，但不定位排队位置，也不证明路由器缓冲膨胀。此检查不测上传负载、链路容量、链路跑满或游戏、浏览器、其他应用的往返延迟。DNS 服务端处理也会影响响应。根因提示置信度改为中，不再声称已排除其他原因；仅在独立测试确认您管理的路由器存在排队时考虑其文档支持的 SQM / QoS，不新增修复动作。本次新增双语摘要、详情和建议，并限定报告翻译的指标与备注键组合；保留历史结果原文、数值、严重级别、评分及旧备注。新增验证使用模拟下载和 DNS 样本及内存历史 JSON、报告渲染，不执行真实网络探测、原生网络设置读取或配置写入，不证明性能提升。当时 v1.7.45（#309）的正式 Windows PR CI 与主分支 CI 均通过 1144 个测试用例及 192 个子测试、零跳过，中英文各 2324 个键；既有只读 Windows 路由和接口状态回归仍保留。 现有 `_sample_rtts` 在调用 IPv4 UDP A 查询前读取下载字节计数，在查询返回及 80 ms 间隔后核对增量，采样窗口内增加而非 DNS 响应与下载包同时传输。前后样本仍采用同一 DNS 目标；不证明它和 HTTPS 下载源共用路径，保留原下载源选择及下载前、下载负载窗口样本数、非负平均差值、A–F 边界及原证据字段；不增加探测、网络流量或系统操作。下载前指标为中性，其余指标状态/诊断级别/分数和动作保持不变；D/F 根因置信度改为中，清除未证实的排除项。不新增生效或性能改善承诺。新增 3 个模拟测试及 10 个双语键，覆盖阈值、高下载前基线、跳过、旧新 JSON、UI 翻译辅助、HTML 与纯文本的正常记录备注显示，以及异常历史备注的 HTML 局部安全回退；未声称异常名称或普通文本渲染器整体可处理畸形历史输入。#309 正式 Windows PR CI（51587148656）及合并主分支 CI（51587596694）均通过 1144 passed + 192 subtests、零跳过、双语各 2324 键及一致性等门禁。发布前仍须完成版本发布门禁。依据：[Microsoft DNS latency](https://learn.microsoft.com/en-us/microsoft-365/enterprise/microsoft-365-network-connectivity-principles)、[Microsoft protocol-specific latency](https://learn.microsoft.com/en-us/troubleshoot/azure/virtual-network/virtual-network-test-latency)、[Microsoft DNS queries and lookups](https://learn.microsoft.com/en-us/windows-server/networking/dns/queries-lookups)、[Waveform upload/download distinction](https://www.waveform.com/tools/bufferbloat)；公开案例仅作场景参考：[下载与上传响应差异](https://www.reddit.com/r/techsupport/comments/1uvzmn8)、[有线连接及 QoS 后仍有上传延迟](https://www.reddit.com/r/HomeNetworking/comments/1xjxizb/fixing_bufferbloat_without_qos/)。

### IPv4 DHCP 续租目标身份与模式核对（#311）
加强现有 IPv4 DHCP 续租目标核对：仅在已明确启用 IPv4 DHCP、已有 DHCP 地址来源证据、且采集快照中 GUID、接口索引及原样别名唯一匹配的当前合格网卡上制定计划。目标仅在内存绑定；备份前刷新快照，释放前再次核对，释放后及续租前再次核对原目标与明确启用的模式（此时地址来源证据可以消失）。不能唯一确认则停止对应操作，不会改用另一块网卡或自动重试。若释放后目标、身份、模式或连接状态不再符合要求，停止续租，网络可能仍然不可用。核对仅代表当时观测，并非原子操作。备份仍记录原地址与网关，不能自动恢复 DHCP 租约；最终仅核对原 GUID 的唯一可信记录、明确启用的 IPv4 DHCP 模式与非 APIPA 的有效 Preferred IPv4，不验证互联网可达，不保证恢复原地址或租约。 释放命令返回非零时，只有随后核对仍通过才按原有策略尝试续租。IP 与网卡检查只在各自采集范围确认目标资格时提供续租建议；历史记录缺少这项明确资格证据或两项检查不一致时不再汇总续租建议，已有历史数据不重写。未增加修复动作或改变现有 release/renew 命令、超时和回滚范围。新增验证使用模拟适配器采集、命令、备份、历史 JSON 和界面确认，不实际释放或续租、修改网络设置或验证租约恢复；既有只读 Windows 路由与接口状态回归仍保留。 当时 v1.7.46（#311）的正式 Windows PR CI 与主分支 CI 均通过 1150 个测试用例及 192 个子测试、零跳过，中英文各 2329 个键。 计划目标采用规范 GUID、接口索引和原样别名三元组，仅在内存保留，不改变已有备份内容。采集原始身份无效或重复时禁止把规范化结果当作唯一可信记录；两个诊断检查各自形成嵌套资格布尔证据，普通适配器序列化结构不变。历史资格缺失不再产生续租汇总建议，不重写历史。测试覆盖计划未绑定或刷新漂移、释放前与释放后身份冲突、地址来源消失但模式仍明确启用、最终同 GUID 的原始身份无效或重复、未确认为明确模式或 Preferred、模拟采集到诊断 JSON 与根因汇总、双语确认及原有混合动作和备份/回滚收据。#311 首次正式 CI（51593935923）在新增资格证据与原 Windows 网络状态测试字典预期不符时失败；V3（51594639557）1150 passed + 192 subtests，文档计数检查因历史数字表述失败。V4 正式 Windows PR CI（51595708852/job159471768290）1150 passed + 192 subtests、零跳过、各 2329 个双语键及所有门禁通过。合并主分支 CI（51596299663/job159473747668）亦通过全部门禁。版本发布门禁仍须独立确认。 未进行实际 DHCP 释放、续租或互联网连通性/租约恢复验证，不声称原子性或生效持久性。

### MTU 持久写入与自动恢复暂停（#313）
实际用户报告存在小包可通、部分 TLS 或应用流量失败的路径 MTU 场景，但它们不能证明被选中的本地接口应当修改：[Amnezia #2832](https://github.com/amnezia-vpn/amnezia-client/issues/2832)、[Microsoft WSL #41790](https://github.com/microsoft/WSL/issues/41790)。Microsoft [Get-NetIPInterface](https://learn.microsoft.com/en-us/powershell/module/nettcpip/get-netipinterface#-policystore) 默认读取 ActiveStore，与 PersistentStore 不同；[netsh](https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/netsh-interface) 的 persistent 设置跨重启保留，接口索引也可能变化（[Microsoft 接口索引说明](https://learn.microsoft.com/en-us/windows-hardware/drivers/network/mapping-a-net-luid-value-to-an-interface-index)）。[Wireshark MTU](https://wiki.wireshark.org/MTU) 区分路径 MTU 与本地接口 MTU。旧备份记录活动 MTU，但不能据此安全恢复原持久策略；原高级动作和底层持久写入入口暂停，不自动推荐，直接构造旧计划也在创建会话前中止。保留高级参数校验与有效物理网卡手工活动 MTU 记录，旧/新记录可查看，合法记录在全部或单项回滚均标记跳过（verified=False），不下发写入，不误标已恢复；畸形身份/数值或不匹配备份类型/归属失败。原真实闭环工具保留历史覆盖记录但暂停实际 MTU 构造与恢复，不新增系统操作。备份详情明确标注 MTU 仅记录；仅含 MTU 的会话禁用自动回滚，混合会话仍允许其余项目，确认时明确 MTU 不恢复；保留历史还原标记但不将其解释为持久策略证据。新增 8 个测试及 7 个双语键；既有 MTU 路径样本、评分、证据、探测预算、VPN 判定和其他修复保持不变，不声称持久策略、网络连通性或性能已恢复。未来需要独立的只读持久/活动策略证据设计及实际提供程序验收，再考虑恢复写入。 #313 正式 Windows PR CI（51602362003/job159494005613，58.28 秒）和合并主分支 CI（51603091147/job159496443420，74.40 秒）均通过 1158 passed + 192 subtests、零跳过、各 2336 个双语键及所有门禁；一致性报告明确为历史闭环脚本覆盖 8/15，不是当前实际写入验证。版本发布门禁仍须独立确认。

### 防火墙配置文件诊断证据的完整性核对（#315）
Windows 的应用/发现故障可能和特定配置文件及规则相关，而不是全局 ON/OFF 状态：[CrossPaste #4401](https://github.com/CrossPaste/crosspaste-desktop/issues/4401)、[xtool #346](https://github.com/xtool-org/xtool/issues/346)、[Claude Code #22052](https://github.com/anthropics/claude-code/issues/22052) 为用户场景参考，不证明 LanPulse 或 Windows 防火墙导致这些故障。Microsoft [netsh advfirewall](https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/netsh-advfirewall) 将状态、规则及默认策略区分；[Windows Firewall](https://learn.microsoft.com/en-us/windows/security/operating-system-security/network-security/windows-firewall) 说明三类配置文件应用场景，[WFAS 故障排查](https://learn.microsoft.com/en-us/troubleshoot/windows-server/networking/troubleshoot-windows-firewall-with-advanced-security-guidance) 提供更深入规则诊断。本次仍使用同一条现有 allprofiles 命令、相同参数和超时，无新增原生命令或网络探测。仅精确唯一配置文件标题及单条受支持的 State 行可作为单项观察；重复标题或开关行（即使相同）不可确认该项，未知或畸形标题、无所属 State、错误或异常控制字符不产生部分观测；诊断语法比既有修复解析器更窄，仅接受已知 Settings/Logging 内部标题及信息行、分隔线和最终成功标记，不把未知标题后的开关归给上一配置文件。完整三项状态须同时符合既有严格修复解析器；新完整证据字段仅在此条件下记录。根因和汇总建议必须有唯一检查、明确完整且一致的三个 OFF 状态、成功返回码与相应建议，旧报告缺少完整证据或其它检查夹带旧动作时不再汇总防火墙建议；保留无关建议与历史记录，不更改此前存储分数、严重级别或记录。合法完整/部分状态原判定级别不变，畸形或重复状态不再误报全开/全关。文字只解释检测时 Windows 报告的配置文件状态及安全风险，不证明有效规则、流量过滤、应用或互联网可达，不排除其它网络故障原因。既有防火墙修复与回滚严格读回实现、命令及备份保持不变；无新增修复动作。新增 7 个合成测试，调整既有两处严格预期，不增加双语键，覆盖完整/部分/重复/畸形/历史 JSON、冲突/重复检查、其他建议保留、双语文案。未读真实系统配置或执行网络操作、不证明本机策略生效。 #315 正式 Windows PR CI（51609687427/job159518606385，71.01 秒）和合并主分支 CI（51610214428/job159520340459，74.69 秒）均通过 1165 passed + 192 subtests、零跳过、各 2336 个双语键及所有门禁；一致性报告的 8/15 为历史闭环脚本覆盖，不是当前实际系统修改验证。版本发布门禁仍须独立确认。

### 休眠后网络异常：网卡电源管理配置观察（#317）
用户场景参考：[Microsoft Q&A 5900237](https://learn.microsoft.com/en-gb/answers/questions/5900237/internet-becomes-unstable-after-booting-from-sleep)、[4374974](https://learn.microsoft.com/en-us/answers/questions/4374974/windows-11-network-lan-and-wifi-gone-after-sleep)、[Intel AX201 讨论](https://community.intel.com/t5/Wireless/Wi-Fi-disconnects-in-Windows-11-Pro-when-the-Lenovo-ideapad-goes/m-p/1683982/highlight/true)，并非故障原因或流行程度证明。现有休眠前后比较仅含接口/Windows 连接状态与设备代码；新增独立按需观察，参考 [Microsoft 网卡电源管理类](https://learn.microsoft.com/en-us/windows/win32/fwp/wmi/netadaptercimprov/msft-netadapterpowermanagementsettingdata)、[Get-NetAdapterPowerManagement](https://learn.microsoft.com/powershell/module/netadapter/get-netadapterpowermanagement)、[新式待机网络电源管理](https://learn.microsoft.com/en-us/windows-hardware/design/device-experiences/networking-power-management-for-modern-standby-platforms) 和 [Windows 获取帮助/设备管理器指南](https://support.microsoft.com/en-us/windows/experience/connectivity-networking/fix-wi-fi-connection-issues-in-windows)。仅明确点击时向本机固定 CIM 类请求三个属性，使用一个 5 秒限时 PowerShell 进程；最多向投影脚本传入 257 条返回记录（超过 256 条即拒绝全部计数），不保证提供程序内部枚举上限，权限/不支持/超时均不可用，不自动提权或回退。仅类型正确的 UInt32 配置值可解释；提供程序可能为每条记录返回三个属性，投影脚本仅在上级 AllowComputerToTurnOffDevice 明确为 Enabled 时才访问和解释已返回的子属性（SelectiveSuspend 0/1/2、DeviceSleepOnDisconnect 0/1/2/3，Inactive 独立）；其他已确认上级状态的子项按文档未定义，上级未确认时也不解释子项，均不发布原始值。类型/范围异常未确认，错误类记录无效。匿名聚合计数不是唯一网卡或 Wi-Fi/当前连接；不显示/持久化名称、标识或原始输出。仅观察检测时返回的设置，不证明实际电源状态、是否休眠、断网原因或提供程序兼容性；不因结果建议关闭电源管理，不更改设置、评分、自动建议、历史、现有休眠比较或探测。场景页休眠比较旁独立读取、停止丢弃、详情及清除，复用单任务所有权和关窗保护。新增 7 个测试、21 个双语键，覆盖严格计数/JSON、合成 CIM 投影及完整命令影子（无真实提供程序调用）、进程错误/超时、双语详情、任务拒绝/取消/陈旧所有者、实际最小窗口布局及关闭，不代表真实网卡或复现实际休眠故障。 #317 V2/V3 实际正式 CI 各有 1 个界面几何失败（51615794493/job159539041462：完整角点定位；51616710563/job159542130737：实际高度 32 不足所需 58）；V3 纠正测试滚动定位，V4 对新面板的两处标签复用实际宽度的测量式换行高度，不改其他面板。V4 正式 Windows PR CI（51617514214/job159544851129，74.43 秒）及合并主分支 CI（51618032580/job159546589925，76.04 秒）均通过 1172 passed + 192 subtests、零跳过、各 2357 个双语键及所有门禁；一致性报告 8/15 为历史闭环工具覆盖，不是实际系统修改验证。版本发布门禁仍须独立确认。



### 完整 TCP/IP / Winsock 重置及自动回滚暂停（#319）
实际用户场景：[Microsoft WSL #12353](https://github.com/microsoft/WSL/issues/12353)、[Amnezia #3277](https://github.com/amnezia-vpn/amnezia-client/issues/3277)、[DefGuard #824](https://github.com/DefGuard/client/discussions/824) 报告通用重置对具体网络故障未必有效，并非故障成因或流行程度证明。Microsoft [TCP/IP 重置](https://learn.microsoft.com/en-us/troubleshoot/windows-server/networking/reset-tcp-ip-net-shell) 文档涉及 Tcpip 与 DHCP 参数，示例还含 NetBT、新增和删除状态；[Winsock 重置](https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/netsh-winsock) 会移除自定义 LSP；[reg import](https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/reg-import) 复制导出的注册表项，不等于恢复完整前态。旧两条动作仅导出 Tcpip/WinSock2 参数，不足以证明重启前或后恢复完整协议栈。本次保留原 ID、风险、历史待重启标记与回执解释，停止两条完整重置、自动备份、校验调用及自动回滚；显式高级条目保持可见但不可勾选，修复页说明暂停原因，旧建议不进入当前计划、直接构造旧计划在建会话前中止。手工备份省略两项不完整协议栈导出并明确记载，其他独立配置仍按原流程备份。旧/新型匹配记录按键、动作归属及预期 hive 元数据识别，仅供本机核对，自动恢复跳过且 verified=False；同时保守识别 ControlSetNNN、长 hive 名、HKLM:、Registry::HKEY_LOCAL_MACHINE 及 Registry\Machine 有限前缀、祖先/子路径与 DHCP/NetBT 等竞争范围，不因其它备份类型标签绕开，冲突/畸形记录失败且 verified=False；不读取或导入旧文件，不新建或执行任何原生命令，仅供核对的全量及单项会话无需采集提权状态。仅含 MTU/协议栈核对项的会话不能自动恢复，混合会话仍可独立尝试其余支持项且不得标为全部恢复；已有历史还原标记在列表与详情明确标注为历史记录及未验证原状态，保持原时间戳，不作为恢复成功证明。保留历史 #287 待重启语义并转为合成回执回归，不再执行暂停动作；新增 5 个测试及 7 个双语键，覆盖直接入口/伪造计划、旧回执、全量与单项回滚、竞争元数据、手工备份省略、无关建议与 UI 混合确认。未进行真实重置、导入、恢复或重启，不证明互联网恢复。#319 V3 正式 Windows CI（51624925913/job159569737928）因既有 17 个用例仍期待暂停动作可选、执行或旧文案而失败；V5 仅修正三个测试文件，保留真实支持动作备份失败的中止断言、旧暂停动作前置拦截、独立支持动作的确认/滚动验收以及双语承诺。V5 正式 Windows PR CI（51626460587/job159574823901，76.97 秒）及合并主分支 CI（51626950458/job159576490751，51.65 秒）均通过 1177 passed + 192 subtests、零跳过、各 2364 个双语键及所有门禁；一致性报告 8/15 为历史闭环工具覆盖，不是本版本实际系统操作。v1.7.50 独立发布元数据同步双语 README/Pages 登记可用性、动作表、概览及 FAQ，移除旧重启前回滚保证，发布门禁仍须独立确认。


### IPv6 默认路由的链路本地下一跳邻居缓存观察（#321）
实际用户场景：[SagerNet/sing-box #4560](https://github.com/SagerNet/sing-box/issues/4560) 报告 Windows VPN 严格路由后 IPv6 默认网关邻居缓存为 Incomplete（个案，不证明故障成因或流行程度）。现有 gateway 检测仅记录 IPv6 默认路由候选，ip_address_states 观察本机地址状态而非下一跳缓存。参考 Microsoft [Get-NetRoute](https://learn.microsoft.com/en-us/powershell/module/nettcpip/get-netroute)、[Get-NetNeighbor](https://learn.microsoft.com/en-us/powershell/module/nettcpip/get-netneighbor)、[MSFT_NetRoute](https://learn.microsoft.com/en-us/windows/win32/fwp/wmi/nettcpipprov/msft-netroute)、[MSFT_NetNeighbor](https://learn.microsoft.com/en-us/windows/win32/fwp/wmi/nettcpipprov/msft-netneighbor)。场景页仅用户明确点击，使用单一本机 5 秒限时 PowerShell 进程：默认网络隔离区 Get-NetRoute 精确 IPv6、::/0、ActiveStore；收到最多两条记录，不保证提供程序内部枚举上限。仅唯一严格类型、命名空间、AddressFamily UInt16=23、Store UInt8=1、InterfaceIndex UInt32>0、精确默认前缀及可解析的未带范围标识链路本地下一跳记录，才调用固定 Get-NetNeighbor（同一网络隔离区、IPv6、ActiveStore、相同索引及经过解析的下一跳地址）；也最多接收两条。多条（包括重复）、未返回、直连或超出范围不选择，不检查其他目标，不回退。匹配记录严格核对类/命名空间、两者地址字节、索引、地址族及存储；仅严格 UInt8 State 0–6 映射七种缓存状态，未知/畸形无解释；成功但未返回与命令错误区分，命令错误（含未匹配异常）一律不可用。只向 Python 输出闭合状态枚举，无地址、MAC、接口标识或原始输出；命令可能返回附加属性，投影不访问 MAC/别名。两次读取非原子、不证明实际流量路径或当前网卡。Stale 可为正常；Reachable 仅近期可达记录；Permanent 静态配置，未返回/其它状态也不证明断网或故障原因。没有主动探测、远端查询、清空缓存、系统设置修改、自动建议/修复、评分或报告持久化。取消并丢弃结果、陈旧所有者保护、明确详情/清除、双语响应式标签布局。新增 7 个测试及 25 个双语键，合成 CIM 类型/匹配与 PowerShell 语法/完整影子命令、闭合 Python 枚举及异常、双语界面和真实最小窗口离屏布局、任务取消/拒绝/关窗；未运行真实提供程序，不证明兼容性、实际邻居读回或网络恢复。#321 V1 正式 Windows PR CI（51631969007/job159593237264，80.37 秒）及合并主分支 CI（51632529189/job159595096606，57.08 秒）均通过 1184 passed + 192 subtests、零跳过、各 2389 个双语键及所有门禁；一致性报告 8/15 为历史闭环工具覆盖，不是本版本实际系统操作。版本发布门禁仍须独立确认。


### DNS Client 服务状态与配置启动模式观察（#323）
实际用户场景：[Mandiant FLARE-VM #659](https://github.com/mandiant/flare-vm/issues/659) 报告 Windows 11 上禁用 DNS Client 后 nslookup 仍能解析但应用异常，[Tailscale #21001](https://github.com/tailscale/tailscale/issues/21001) 报告系统解析路径卡顿而直接 nslookup 快，[OpenVPN #1024](https://github.com/OpenVPN/openvpn/issues/1024) 报告 VPN 中类似解析路径差异；个案不证明成因或流行程度。已有 A 样本、DNS 策略/后缀、OS 名称查询及独立 DNS 缓存清理，不等于服务状态与启动模式。参考 Microsoft [Win32_Service](https://learn.microsoft.com/en-us/windows/win32/cimwin32prov/win32-service)、[Windows DNS 客户端解析故障](https://learn.microsoft.com/en-us/troubleshoot/windows-client/networking/troubleshoot-dns-client-resolution-issues)、[DNS 客户端缓存支持策略](https://learn.microsoft.com/en-us/troubleshoot/windows-client/networking/support-policy-for-dns-client-side-caching)、[Windows 系统服务说明](https://learn.microsoft.com/en-us/windows/iot/iot-enterprise/optimize/services)。场景页 DNS 详情旁仅明确点击后使用一个 5 秒限时本机 PowerShell 进程，固定 Get-CimInstance root/cimv2 Win32_Service，过滤 Name='Dnscache'，只请求 Name/State/StartMode，最多接收两条返回记录，不保证提供程序内部枚举上限。仅唯一严格 CIM 类、命名空间及实际 String Name（按固定名称序数忽略大小写）相符时解释两个独立字段：State String 文档七种服务状态及未知，StartMode String Auto/Manual/Disabled，Boot/System 仅驱动服务有效故不解释；缺失/错误类型/未知值仅该字段为未确认，零条/多条不可用，身份不符不接受任何字段。命令错误含无权限及超时不可用，闭合状态与模式枚举，不输出原始字段或其他服务、PID、路径、账户、依赖项。配置启动模式不是延迟/触发启动，运行中不证明解析正常，停止也不意味着全部解析失败；禁用可能影响依赖该服务的组件。无主动 DNS 查询、缓存读取或清理、系统设置/服务启停、提权、自动建议/修复、评分或报告持久化，不证明服务响应速度、实际应用/VPN 解析路径、故障原因或互联网可达性。可在 Windows 服务管理器核对，受管理网络咨询 IT；不要仅依据此结果改变服务或启动策略。支持明确读取、停止丢弃、陈旧所有者保护、双语详情/清除及测量换行布局。新增 7 个测试及 29 个双语键，覆盖合成 CIM 独立字段/身份、完整命令影子和 PowerShell 语法、闭合 Python 模型、双语离屏 Qt、任务拒绝/取消/关窗、真实最小窗口几何及无探测/清缓存调用；未查询真实 Windows 服务提供程序，不证明提供程序兼容性或实际 DNS 恢复。#323 V1 正式 Windows PR CI（51636291521/job159607706871，86.88 秒）及合并主分支 CI（51636752629/job159609238802，89.19 秒）均通过 1191 passed + 192 subtests、零跳过、各 2418 个双语键及所有门禁；一致性报告 8/15 为历史闭环工具覆盖，不是本版本实际系统操作。#324 首次发布元数据正式 CI（51637698831/job159612378576）在既有 `test_connection_cost.py` 的纯合成枚举投影测试中触发 15 秒 PowerShell 进程超时（rc=-1；1190 passed、1 failed、192 subtests，97.94 秒），后续门禁未运行；日志不能确定超时发生于编译还是其他执行步骤。未重跑原提交。独立 #325 仅将测试的 C# Add-Type 编译依赖改为内存 Reflection.Emit 真枚举，维持原 15 秒限时、实际包装器及原全部断言，新增枚举身份、基础类型与值往返核对；没有产品行为或测试数改变。#325 正式 Windows PR CI（51638712177/job159615759637，57.34 秒）与合并主分支 CI（51639231682/job159617523593，83.07 秒）均通过 1191 passed + 192 subtests、零跳过、各 2418 个双语键及全部门禁。这证明新测试实际通过，不证明原超时的确切原因。发布元数据在新主分支重新审核，原 #324 不作为发布依据。版本发布门禁仍须独立确认。


### 备份会话编号碰撞保护（独立 #328 已合并）
#327 V3 正式 Windows CI（51646577687/job159641889217，83.27 秒）实际为 1194 passed、1 failed、192 subtests；后续门禁未运行。仅失败于既有 `test_tcp_autotuning_rollback_rejects_malformed_ownership_and_unconfirmed_restore` 的隔离临时目录：`BackupStore.begin` 独占 mkdir 遇到已存在的同秒六位十六进制候选目录（WinError 183）。该矩阵快速创建多份真实临时会话，未模拟 UUID；短 UUID 前缀碰撞是合理可能，但日志不能确定既存目录的产生原因。现有行为安全中止，不是实际用户数据丢失或错误回滚证据；未重跑原提交。独立候选保持原时间戳及六位十六进制编号格式、原 `_manifest` 每候选路径校验及独占 mkdir；只在该 mkdir 抛出 FileExistsError 时生成新候选，最多 8 次（含首次），全部碰撞原异常上抛。其他异常、路径校验失败及后续子目录创建/会话元数据失败均不重试，不重用、覆盖或删除既有目录。备份清单、快照、排序/历史读取、回滚及确认绑定均不变；无新系统操作或凭据。新增 4 个完全隔离测试，覆盖真实临时目录碰撞/双会话完整性/加载指纹、8 次耗尽及原目录不变、非碰撞与校验异常不重试、独占创建后失败不重试或删除；既有 TCP 回滚矩阵不改。未访问真实用户备份或系统配置，仍待正式 Windows CI。

#328 正式 Windows PR CI（51648194946/job159647311368，59.22 秒）与合并主分支 CI（51648690159/job159648987169，63.39 秒）各 1195 passed + 192 subtests、零跳过、各 2418 个双语键及全部门禁通过；主分支 0c31c7d590a731b23147fb5b609bad496b59af3d，原备份/还原测试仍保留。此结果证明隔离碰撞保护与原测试通过，不证明 #327 原碰撞的具体来源，也未访问真实用户备份。

### 完整报告仅本次省略原始证据（#329 已合并）
已有完整报告导出确认提醒主机名/网络配置、同步备份目录及公开反馈使用脱敏摘要；默认 `report_include_evidence=True`，之前只能通过全局设置决定是否包含原始证据。本次在原确认弹窗中，开启时提供明确的包含/不包含原始证据两个保存选项，关闭时仅可不包含保存；本次省略不改变设置，其他字段仍可能含设备或网络信息，不是脱敏或匿名报告；取消默认及 Esc、关窗均不保存，既有历史报告与 JSON 不标注历史限制、公开反馈摘要与复制路径保留。参考 Microsoft [Windows 对话框](https://learn.microsoft.com/windows/apps/design/controls/dialogs-and-flyouts/dialogs)、[命令设计](https://learn.microsoft.com/en-us/windows/apps/design/basics/commanding-basics)、[隐私控制](https://learn.microsoft.com/windows/privacy/windows-privacy-compliance-guide) 与 [GitHub 诊断附件脱敏](https://docs.github.com/en/enterprise-server%403.20/support/learning-about-github-support/github-partner-support)。捕获与确认后、主窗口单次消费后分别严格核对原报告对象、历史标记确为 bool 且相同、同一且类型确为 Settings 的设置对象、Settings.get 原始 bool 值（拒绝其他类型及子类，不调用其 get）；真正缺省键仅按既有 Settings.get 默认值，明确畸形值拒绝、不经 get_bool 强制转换、不迁移。独立操作所有者贯穿整个同步确认、发射与主窗口嵌套保存结果或错误弹窗，只有明确按钮选择后的同一闭合请求才可消费，错误/伪造/重放不清除真正挂起项；消费仅清挂起请求，操作所有者在外层 finally 释放，取消/变更/重入/异常不发生无授权导出。全局关闭绝不能被本次决定扩大为包含；任何变更拒绝本次、重新确认。不包含时复用现有结果 evidence={} 克隆，原报告、结果和证据字典不变。HTML/JSON/TXT 原格式、历史语义、导出、审计、打开位置及公开反馈功能不变，不新增导出字段、自动上传、网络请求或设置写入。本次新增 4 个测试及 2 个双语键，扩展既有全格式实际渲染和隐私/键盘/历史回归，覆盖闭合请求、原始设置/历史畸形、身份变更、模态与消费后重入、错误令牌与异常清理、实际双语 Qt 选择、完整历史 JSON 长警示的文字换行及实际高度、控件几何及无自动剪贴板/网络/设置副作用；没有真实用户报告或外部共享。

#327 V2 正式 Windows CI（51645225469/job159637397126，88.03 秒）实际为 1193 passed、2 failed、192 subtests，后续门禁未运行；既有双语确认测试未提供真实 Settings 导致无弹窗，实际新弹窗测试发现按钮宽 326 小于 sizeHint 宽 363（日志未确定是哪种语言或按钮）。未重跑原提交。V3 仅适配既有双语确认及同一测试中后续真实导出审计夹具到严格单次请求，保持原隐私精确文字、语言、取消/报告变化与导出审计断言；按钮文字在两种语言缩短并保持明确保存时含/不含原始证据，原警示完整文字、字体、按钮宽度和可见边界断言不变，新增固定枚举及像素诊断。Qt 6.12.1 QMessageBoxPrivate::updateSize 对普通屏幕有最多 1000 像素宽度限制，因此不强设超限固定宽度；实际正式门禁仍须验证缩短后的文字能完整显示。无新系统、网络或导出行为变更。

#327 V3 实际正式 CI（51646577687/job159641889217，83.27 秒）中先前双语夹具与实际按钮几何错误未再出现；但整体仅 1194 passed、1 failed、192 subtests，唯一失败为上节隔离备份目录碰撞，后续门禁未运行，未重跑原提交。#328 独立修正并通过正式 PR/主分支门禁后，本候选在新主分支仅复用 #327 V3 已审核的七个非 HANDOFF 文件原始 blob（未改变文案、夹具或产品逻辑），合并真实历史与当前预计测试计数；整体首次正式 CI 仍须独立验证，前序局部测试通过不构成本候选合并/发布依据。

#329 最终正式 Windows PR CI（51649489618/job159651601183，82.97 秒）及合并主分支 CI（51650007889/job159653367108，62.12 秒）均通过 1199 passed + 192 subtests、零跳过、各 2420 个双语键及全部门禁，主分支精确 0b8722baa1cbc45e1c729f871690f19d3b61714a。#327 已关闭且未合并，保留原分支及失败证据；#328 独立备份碰撞修正与 #329 在合并产品中通过完整正式测试。此验证只证明合成报告、隔离临时备份和双语界面等正式门禁通过，不是实际用户文件、配置修改或真实修复/回滚证据。v1.7.53 发布元数据候选同时记录两项改进，正式发布、资产校验及 Pages 部署仍须另行验证。


### 诊断详情检测状态显示筛选（#331 已合并）
Wireshark 用户报告 [筛选范围/保留规则不一致且难判断](https://gitlab.com/wireshark/wireshark/-/issues/19054)、[无法取消 Expert Info 筛选](https://gitlab.com/wireshark/wireshark/-/issues/18461) 与 [错误提示随筛选不一致](https://gitlab.com/wireshark/wireshark/-/issues/18312)；这些是其他工具的实际反馈，不是 LanPulse 用户反馈或普遍性结论。借鉴 [Wireshark 显示筛选不改原内容](https://www.wireshark.org/docs/wsug_html_chunked/ChWorkDisplayFilterSection.html)、Microsoft [事件查看器筛选](https://learn.microsoft.com/en-us/powershell/scripting/samples/creating-get-winevent-queries-with-filterhashtable) 及 [组合框](https://learn.microsoft.com/en-us/windows/apps/design/controls/combo-box)、[键盘可访问性](https://learn.microsoft.com/en-gb/windows/apps/design/accessibility/keyboard-accessibility)；使用既有 Qt QTableWidget 原始行的 setRowHidden，不改报告列表或状态。诊断详情新增可见下拉筛选（全部默认、警告及严重快捷、六种原状态）；失败优先于底层严重性，警告及严重不纳入失败/跳过，独立选项可查看失败或跳过。完整汇总与历史标识保留，显示匹配数量/完整总数与仅筛选此列表提示；零匹配不是健康或无故障，明确可切换全部。仅接纳与实际 state.report 同一对象的报告变更事件；陈旧事件不覆盖当前有效视图及其筛选/选择，无有效当前视图时清空且不接纳陈旧对象。新报告重置全部，双语重译或同报告历史标记变化保留当前筛选及仍可见的原行，隐藏/失效选择清空详情、选择及当前行，不自动改选；未知选择回到全部。所选行须属于当前同一报告及结果列表、与已渲染引用相同、原行数据确为 int 且可见并匹配筛选；既有打开 Windows 代理设置的显式点击/同报告/历史/状态/建议约束完整保留。报告数据、分数、原排序、证据、导出、根因/建议/修复历史不变，无新增探测、系统命令、设置写入或剪贴板行为。新增 3 个合成测试及 7 个双语键，覆盖完整状态及失败优先、双语实际 Qt 键盘/指针选择、完整计数、放大字体及页面宿主 1080×700 布局、零匹配、历史/新报告/陈旧事件不覆盖有效当前视图及陈旧/隐藏或错误行、原报告完整性；不执行实际 Windows 代理设置启动。仍须正式 Windows CI。


#331 V2 首次正式 Windows CI（51654336833/job159667860948，84.96 秒）实际 1199 passed、3 failed、192 subtests，后续门禁未运行：实际组合框弹出后立即模拟第二次鼠标点击，仍停在 attention；错误来源行数据由 int 写入相等字符串后选择仍存在；既有主窗口可访问性夹具的独立诊断页 state.report=None，直接传入另一个报告后汇总为空。Qt 6.12.1 源码中弹出组合框鼠标释放受 doubleClickInterval 计时保护，QTableWidgetItem::setData 在 QVariant 值比较相等时可直接返回；这为前两种夹具问题提供机制上的解释，日志未证明具体原因。V3 仅测试：等待有界实际 Qt 双击间隔再按原严格鼠标目标/indexAt/选中验证，先将行数据置 None 并核对实际错误字符串或 bool 类型，再保留原拒绝/清选择及无启动断言；既有独立夹具在构造前设置同一实际合成 report，原汇总/语言/可访问性断言不改。没有产品、测试数量、原错误结果或实际系统操作改变；未重跑原提交，仍待正式门禁。


#331 V3 正式 Windows PR CI（51655190243/job159670703327，59.70 秒）及合并主分支 CI（51655732219/job159672511292，90.36 秒）均通过 1202 passed + 192 subtests、零跳过、各 2427 个双语键及全部门禁；精确主分支 1107f2fb6c7e9965b274204e2e3d140b34406a50。V3 测试修正通过，不证明先前日志未能确定的具体机制；仅合成报告与实际离屏界面验证，不代表新增实际网络诊断或 Windows 设置启动。v1.7.54 正式发布、资产校验与 Pages 部署仍须独立验证。


### WLAN 记录近期时间段细分（#333 已合并）
Microsoft [Wi-Fi 故障排查](https://learn.microsoft.com/en-us/troubleshoot/windows-client/networking/wireless-network-connectivity-issues-troubleshooting) 建议重置前记录故障时间，其 [无线网络报告](https://support.microsoft.com/en-us/windows/experience/connectivity-networking/analyze-the-wireless-network-report) 提供会话时间线但包含设备和网络等标识。实际用户 [Tailscale #21842](https://github.com/tailscale/tailscale/issues/21842) 和 [Amnezia #3008](https://github.com/amnezia-vpn/amnezia-client/issues/3008) 报告唤醒后连接异常，不证明 WLAN 为故障原因。复用现有显式本机 WLAN 历史读取，只把原最近 1 小时的聚合拆为不足 15 分钟与 15 分钟至不足 1 小时，原 1 至不足 6 小时及 6–24 小时不变。纯数值分类拒绝非有限值及原越界，四段边界 0≤age<0.25、0.25≤age<1、1≤age<6、6≤age≤24（小时）。同一固定 UTC 读取时刻、事件通道/提供程序、8001/8002/8003 ID、最多 200 条匹配记录及一次前瞻、5 秒超时、禁用/缺失/不可用处理及闭合匿名计数规则不变；仅严格四行结果有效，不接纳旧三行/额外行或字段。未增加日志读取、事件时间/网卡/SSID 等标识输出或原始内容、主动探测、评分/建议/修复、设置写入、报告/导出或持久化。各网卡记录计数不关联特定掉线、唤醒、VPN 或当前网卡；0 仅为该段未读到匹配记录，日志可能不完整，超过 200 时较旧记录未纳入，不证明稳定或故障因果。扩展既有合成四行闭合、真实 PowerShell 语法及独立纯数值边界测试（含 NaN、正负无穷）、按钮/任务归属/错误状态回归并新增 1 个双语实际离屏文字与页面宿主 1080×700、生产 QSS、放大实际控件字体及 WLAN 与相邻 DHCP 控件完整边界/不相交/滚动可达测试，新增 1 个双语键；不读取真实 WLAN 事件、不证明实际提供程序兼容性或诊断结果。仍须正式 Windows CI。


#333 V2 首次正式 Windows CI（51759394374/job160010803938，82.66 秒）实际 1202 passed、1 failed、192 subtests，后续门禁未运行；首个正常字体中文 1440×900 合成结果的四行完整文字及提示已匹配，结果标签可见、宽度在视口内，但实际高度 29 小于同宽 heightForWidth=88，后续控件几何未到达。该日志未确定单纯追加事件循环能否解决。V3 仅将 WLAN 结果 QLabel 替换为现有 `_SmbHintLabel`（SMB 与电源配置共用，实际宽度测量、所属零延时计时器，非固定高度）；保留纯文本、换行、现有按需读取及所有原约束。测试最多 10 次事件处理、每次 2 毫秒短等候，要求两次连续实际几何、宽度及 HFW 稳定且真实高度足够，保留全部原滚动、边界及同面板控件无相交断言；新增长到短/读取中、隐藏再显示及双向缩放的实际最小高度与当前 HFW 相等检查，不强制测试尺寸或布局。没有其他面板、读取、业务、翻译或计数改动；未重跑原提交，仍待正式 Windows 门禁。


#333 V3 正式 Windows CI（51760213447/job160013419221，82.18 秒）实际 1202 passed、1 failed、192 subtests，后续门禁未运行；正常/窄窗口长文字与相邻控件几何已通过，长到短读取中状态最小高度仍为 111，严格缩小断言 111 < 111 失败。Qt 6.12.1 [QLabel 源码](https://github.com/qt/qtbase/blob/v6.12.1/src/widgets/widgets/qlabel.cpp) 的 heightForWidth 经 sizeForWidth 扩展到 minimumSize，原共用标签测量因此可能受自身上次最小高度钳制。V4 仅 WLAN 结果专用子类复用原延迟计时器，在宽度/文本/字体样式变化后、且最小高度仍为自身所设时，同步清除自身旧最小高度、以同一换行标志使 Qt 缓存的 sizeHint/minimumSizeHint 失效、测自然 HFW、设置有效高度（无效恢复旧值），不中途处理事件；同输入签名不重复重置。测试用同有效字体、样式、纯文本、换行、边距和边框属性的独立普通无最小高度 QLabel，在实际宽度测自然 HFW，不修改实际控件最小值；保留原严格缩小，并在宽度及字体完全相同的实际长→短过程中核对实际分配高度也缩小；布局稳定、滚动、邻近控件及双向缩放断言。其他 SMB/电源标签、业务及日志读取不变；未重跑原提交，仍待正式门禁。


#333 V4 正式 Windows PR CI（51761123460/job160016341444，75.69 秒）及合并主分支 CI（51761487838/job160017507737，92.99 秒）均通过 1203 passed + 192 subtests、零跳过、各 2428 个双语键及全部门禁；精确主分支 b8a3da81a9f57ab03567035231ae1a17c6a1bea9。严格自然 HFW、实际高度缩小和原完整几何测试通过，不证明实际 Windows WLAN 提供程序兼容性或网络故障归属；未读取真实用户日志。v1.7.55 正式发布、资产和 Pages 部署仍须独立验证。


### IPv4 地址空间中性观察（#335 已合并）
用户 [Tailscale #17687](https://github.com/tailscale/tailscale/issues/17687)、[mihomo #239](https://github.com/mihomo-party-org/clash-party/issues/239) 及 [Microsoft Q&A 4020774](https://learn.microsoft.com/en-us/answers/questions/4020774/how-do-i-configure-microsoft-wifi-direct-virtual-a) 涉及 Windows VPN/访问/端口困惑；是其他项目或公开用户个案，不证明 LanPulse 缺陷、运营商 CGNAT 或具体故障原因。参考 [RFC6598](https://www.rfc-editor.org/rfc/rfc6598.html)、[IANA IPv4 特殊地址空间](https://www.iana.org/assignments/iana-ipv4-special-registry)、[Tailscale 地址重叠文档](https://tailscale.com/docs/reference/troubleshooting/network-configuration/cgnat-conflicts)、[Microsoft 远程访问说明](https://learn.microsoft.com/en-us/windows-server/remote/remote-desktop-services/clients/remote-desktop-allow-outside-access)。原 IP 检测的地址类型指标将 RFC1918 与 RFC6598 合并并称 NAT，其他地址（甚至特殊地址及畸形）称直接公网，且评为符合预期，超出本机地址证据。仅将现有该指标用严格纯字符串 IPv4 解析分类为固定 RFC1918 私有、RFC6598 共享、其他 IPv4（非上述两个固定范围，仍可能为特殊用途）、未确认，均 `ok=None` 中性；不借用版本相关 is_global/is_private 推断，不认定 NAT、运营商 CGNAT、实际流量路径、端口映射、外部可达或公网端点。主网卡选择、原地址/前缀/网关/状态、无 IP/APIPA 分支、严重性/健康分、原始证据（历史兼容 is_private 及 private bool 仍合并范围）、根因、建议/修复动作均不改，不新增探测/系统修改或数据。新指标使用固定中英文值/备注键，UI/HTML/TXT 仅针对该指标的闭合键显示语言，JSON 保持原字段结构（新观察值/备注为固定键）；历史已存原观察、分数及证据不重解释，不把旧 private bool 当 RFC1918。新增 3 个测试及 8 个双语键，覆盖精确范围边界/畸形/其他特殊地址、合成现有检测与旧指标基准的其余字段/分数/根因/动作一致、原无 IP/APIPA 安全资格、实际双语离屏详情和中性行、HTML/TXT/JSON 实际合成导出往返、历史原值及其他动态键不误译。未读取真实网卡、运营商或远程端点，不证明 NAT 或实际连通性；仍须正式 Windows CI。


#335 V1 正式 Windows PR CI（51765153029/job160029249477，89.41 秒）及合并主分支 CI（51765572307/job160030583990，67.38 秒）均通过 1206 passed + 192 subtests、零跳过、各 2436 个双语键及全部门禁；精确主分支 49a3d8afdab93cf75758d19b5734a5307d4fcef1。严格合成 IP 范围和原检测评分/动作一致性、双语实际离屏详情及合成 all-format 导出与历史兼容测试通过。未执行新增实际网络或本机读取，不验证真实网卡/NAT/端口映射/外部可达；v1.7.56 正式发布、资产与 Pages 部署仍须独立验证。


### DNS 配置数量及静态目录中性观察（#337 已合并）
[Microsoft DNS 客户端超时](https://learn.microsoft.com/en-us/troubleshoot/windows-server/networking/dns-client-resolution-timeouts) 与 [Windows 客户端故障排查](https://learn.microsoft.com/en-us/troubleshoot/windows-client/networking/troubleshoot-dns-client-resolution-issues) 区分多个配置地址提供冗余及前序服务器无响应时的等待；[VPN 名称解析](https://learn.microsoft.com/en-us/windows/security/operating-system-security/network-security/vpn/vpn-name-resolution) 涉及 NRPT/多接口路径。公开用户 [WSL #14170](https://github.com/microsoft/WSL/issues/14170)、[OpenVPN #473](https://github.com/OpenVPN/openvpn/issues/473)、[TrustTunnel #41](https://github.com/TrustTunnel/TrustTunnelClient/issues/41) 提供其他项目 DNS 多接口/配置与实际解析差异的案例，不证明 LanPulse 因果或故障。删除原配置数量超过 4 或仅固定“境外”集合即可产生 INFO、负向指标及特定数量/地域建议的启发式；非空 IPv4 数量中性，原双族确认空值仍为负向且保留 CRITICAL/独立动作，空或未知、IPv6、无主网卡、无效地址及回环 TCP 分支保持原样。不再显示地域 DNS 路线指标。新观察中的 IPv4 地址标签仅匹配原固定地址目录，不猜测路由器/运营商/实际归属，未匹配明确归属未确认；标签指标中性、新事实汇总键（原历史键及文案保留），DNS 专页的新报告使用同一目录并显示限制。配置数量和目录标签不证明实际运营方、解析服务器、路径、性能；无新增探测、系统操作、数据或动作。保持原配置读取/顺序/CIM与netsh来源、证据旧键与值（旧归属类别仅为兼容）、其他严重性/修复/根因规则。仅取消原独立数量或地域 INFO 的分值罚减；若已有独立 INFO/WARN/CRITICAL，仍保留最高结果；历史已存观察、严重性、分数和证据不重新解释，旧 DNS 专页显示保持原语义。新增 3 个测试、18 个双语键，覆盖完整范围/配置来源/精确目录、旧启发式分数差与独立动作、无主网卡/空/未知/虚拟/无效/回环模拟、实际双语诊断详情及 DNS 专页、HTML/TXT/JSON 合成导出和历史原值及键、未改原报告。原公共 DNS 建议安全测试同步保留无效地址/WARN/动作及禁止公共替换断言。没有实际 DNS 查询、网卡读取或修复，仍须正式 Windows CI。


#337 V1 正式 Windows PR CI（51769388647/job160042863694，79.13 秒）及合并主分支 CI（51769820652/job160044233741，96.38 秒）均通过 1209 passed + 192 subtests、零跳过、各 2454 个双语键及全部门禁；精确主分支 a6fea53308e2298876f66da957bcc03402fb7de7。合成配置数量/来源/独立严重性优化、Static catalog/证据兼容、各语言新观察的真实离屏诊断详情和 DNS 专页及合成全格式导出测试通过；不表示同一已存动态目录值或备注必定随语言切换重译。未增加实际 DNS 或系统读取、修改或修复；未验证实际解析、运营方或性能。v1.7.57 正式发布、资产与 Pages 部署仍须独立验证。


### WinINET 代理写入及旧整项注册表回滚暂停（#339 已合并）
公开 Windows 用户代理问题 [Codex #69450](https://github.com/openai/codex/issues/69450)、[#49626](https://github.com/openai/codex/issues/49626)、[#50994](https://github.com/openai/codex/issues/50994) 与 [Hiddify #1432](https://github.com/hiddify/hiddify-app/issues/1432) 说明代理配置/应用路径存在差异，个案不证明 LanPulse 故障或因果。参考 Microsoft [reg export](https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/reg-export)、[reg import](https://learn.microsoft.com/en-gb/windows-server/administration/windows-commands/reg-import)、[HKCU 预定义键](https://learn.microsoft.com/en-us/windows/desktop/SysInfo/predefined-keys)、[WinINet](https://learn.microsoft.com/en-us/windows/win32/wininet/enabling-internet-functionality)。原两动作只修改 ProxyEnable 或同时删除 ProxyServer，却备份并自动导入整个 HKCU Internet Settings；不保证移除原不存在的值、保留其余后续变化或同一用户身份；原命令返回和非严格类型读回不证明恢复。暂停两个原动作 ID 的前进写入/备份/验证/自动回滚，显式高级条目保留不可选，旧计划或含暂停项目的混合计划在建会话前中止，直接入口同样阻断；手工备份省略整项代理导出。原历史回执文件保留供本机核对，精确旧类型/键/归属/路径元数据仅标记跳过且 verified=False（未读取文件或验证完整性），畸形/冲突失败；有界识别 HKCU/HKEY_CURRENT_USER 及 PowerShell、Computer 前缀、HKU/HKEY_USERS SID 形状或原生 Registry/User SID 路径的祖先/子项，不推断实际用户。与 MTU/协议栈等竞争标签优先拒绝；单项及整轮恢复均不导入，旧通用导入入口失效，不新增原生命令、文件读取或提权查询。混合回滚继续其他受支持独立项，任一未恢复不能标记全部恢复；旧时间戳明确历史记录而非恢复证明。保留现有诊断/范围观察及 Windows 代理设置显式导航；受管理电脑咨询 IT，不要求导入旧注册表文件。旧实机脚本的 8/15 历史覆盖原样保留，当前脚本不运行暂停的 MTU/WinINET，不构造或还原它们。新增 7 个测试及 9 个双语键，旧暂停动作期望调整为阻断；原独立支持动作真实备份失败中止从旧代理导出切换至真实 NetBIOS 状态备份失败；原合成注册表快照范围/摘要验证仍独立保留，原运行路径及历史证据不作当前成功声明。合成入口/竞争回执/混合及双语离屏界面和确认测试，不执行真实代理/系统变更、不验证实际恢复、兼容性或网络。未来另行设计同用户、明确类型、存在/缺失、精确已变值、时点漂移和恢复读回；未授权新增提供程序或回滚。仍须正式 CI。

独立源审 V2：未识别的旧 registry 类型及大小写/空格变体不属于已确认代理/协议栈记录，也不再经旧 HKCU 提权例外或权限跳过路径；在提权、读取快照及分派前明确 ROLLBACK_FAILED/verified=False。通用分类仅为禁止自动恢复，不推断用户或合法恢复范围；单项/全量及混合、UI 禁用/历史时间与警告分别核对。无原生操作，新增两个测试和三个双语键如上合计；V1 未进入正式 CI。

V2 首次正式 Windows CI（51775304753/job160061942027，90.81 秒）实际 1208 passed、8 failed、192 subtests，后续门禁未运行。新增代理暂停与未确认注册表用例通过；旧 DNS 确认单项 registry 现按设计不再进入弹窗（1 失败），旧包含代理及协议栈的确认只期望协议栈警告（4 失败），旧大字体正向确认列表仍含暂停代理而进入拒绝消息框（2 失败），既有混合回滚测试要求独立协议栈提示行但当时冲突归为代理失败、协议栈跳过仅在逐项文本中显示（1 失败）。V3 混合暂停提交在同一拒绝消息中完整包含两项原有说明（单类不变；引擎建会话前拒绝、直接 UI 不调执行），混合结果只要含协议栈条目即附独立核对说明，其他逐项错误/未恢复及不可重试语义不变。旧 DNS 非 DNS 正向弹窗改用独立支持的 TCP 记录并另验旧 registry 不弹窗；旧混合确认严格核对实际拒绝消息，再另提交仍受支持的列表，保留原长正文、DHCP、高风险、可访问性、实际放大字体/几何/滚动、默认取消/键盘/确认断言。未减少测试、不改变暂停动作/其他修复写入或验证原生行为，未重跑原提交，仍须正式门禁。

V3 正式 Windows CI（51776373145/job160065360446，83.94 秒）实际 1215 passed、1 failed、192 subtests，后续门禁未运行；原 8 个失败已全部通过。新增严格代理暂停行描述实际几何测试 line289 发现可见标签宽 1010、实际高度 40 小于同宽 heightForWidth=54；日志未标明具体语言/字体/动作，不将其猜作某一行。V4 仅两个暂停代理动作的描述标签采用专用测量子类，复用已有 WLAN 测量机制：所属零延时计时器对宽度、文本和字体/样式变化合并调度，仅清除自身上次高度并同步使 Qt 缓存失效、测实际宽度自然高度、恢复/设置正值，再次相同输入不反复调整，其他活动动作及描述原文不变。独立普通 QLabel 测量当前样式/字体/内容而不修改实际标签，有界 10 次事件处理需两次连续稳定且实际高度足够，保留原严格几何及可见性，新增同标签双向宽度与短/长内容实际高度自然值核对。未执行真实修复或系统操作，未重跑原提交，测试/文案键数量不变，仍须正式 Windows CI。


#339 V4 正式 Windows PR CI（51777308544/job160068335883，91.46 秒）及合并主分支 CI（51777720940/job160069680829，91.74 秒）均通过 1216 passed + 192 subtests、零跳过、各 2463 个双语键、历史覆盖 8/15 与全部门禁；精确主分支 766b29a8eea7c515e91093c02e105cec6c7ebd9f。原 V2/V3 失败保留，未重复提交相同代码。合成入口、旧及混合回执、双语离屏暂停动作/历史混合备份确认、独立自然 HFW/实际高度缩小和其他受支持动作回归通过。没有实际 WinINET 写入、注册表导入、同一用户身份查询或恢复，未验证系统或网络恢复。v1.7.58 正式发布、资产及 Pages 部署仍须独立验证。


### NetBIOS 持久写入及旧自动回滚暂停（#341 已合并）
用户 [Windows 11 共享名称与 IP 差异](https://learn.microsoft.com/en-in/answers/questions/5736988/windows-11-share-not-taking-computer-name)、[旧 CNC 文件共享](https://learn.microsoft.com/en-us/answers/questions/2186811/cannot-access-cnc-machine-network-file-share-after) 为他人使用案例，不证明 NetBIOS 或 LanPulse 因果。Microsoft [SetTcpipNetbios](https://learn.microsoft.com/en-us/windows/win32/cimwin32prov/settcpipnetbios-method-in-class-win32-networkadapterconfiguration) 区分 DHCP/启用/禁用配置并指出可能需重启；[直接 SMB](https://learn.microsoft.com/troubleshoot/windows-server/networking/direct-hosting-of-smb-over-tcpip) 说明现代与旧式兼容；[RegCreateKeyEx](https://learn.microsoft.com/en-us/windows/desktop/api/winreg/nf-winreg-regcreatekeyexa) 可创建缺失键，[RegDeleteValue](https://learn.microsoft.com/en-us/windows/win32/api/winreg/nf-winreg-regdeletevaluew) 仅删除命名值。原动作仅匹配已准备 GUID 而未匹配原值、仍允许未准备直接写入、读回不能确认实际生效；缺失键与值合并为 None，CreateKeyEx 可创建缺失路径。更关键的是旧修复、演练、手工、部分备份及跳过动作拥有同一内联记录结构，旧记录不能证明实际写入；即使当前为 2 也不能证明由该动作设置。直接/计划（含已剔除暂停 ID）/混合在建会话前拒绝，显式行保留但禁选，旧自动建议继续排除；预览仅显示暂停，备份/apply 拒绝，verify=False，去掉实际注册表读写和闭环构造/恢复函数，手工备份省略该项并说明。保留旧记录供本机核对，精确 kind/key/owner、非零规范 GUID、精确 bool 存在及 0/1/2 int 或 None 的闭合旧 payload 仅跳过 verified=False，不读取文件或确认实际写入、键/值缺失或恢复。有限大小写/空格及命名别名的类型/键/归属及明确 NetBT 注册表路径范围（有限 HKLM、PowerShell、原生别名与组件祖先/后代）只用于保守拒绝；路径单独命中与已有协议栈/代理重叠保留旧失败理由；冲突或同一会话任何竞争 NetBIOS 项及经相同非空键或归属递推相连的项均失败 False，每个记录位置和每个键/归属组最多扩展一次；单项无匹配亦失败 False，只有唯一精确旧元数据可跳过。不把空键/归属或普通 DNS/其他历史字段当标记。单项/全量、同会话竞争活动项与 UI 同一分类；其他确实独立支持项可继续，不得标记全部恢复。仅暂停项不调用提权、文件读取或提供程序；旧时间戳明确为历史记录，混合确认数量仅表示不可自动恢复，未确认或冲突记录会失败。既有诊断/代理导航及其他动作不改。历史 8/15 实机覆盖保留，当前 v12 脚本不构造/写入/恢复 NetBIOS、MTU、WinINET，仅保留三个未暂停动作；不声称重新实测。旧 NetBIOS 测试按新不可用语义保持参数和无写入、历史精确记录及新尝试边界；旧独立备份失败正向路径改为实际防火墙状态备份接收合成资料后捕获失败。新增 4 个测试及 6 个双语键，覆盖闭合元数据、冲突/重复、全量/单项/演练/混合/手工、无原生调用及实际双语离屏禁选/旧混合确认/独立自然 HFW、同宽长短和缩放恢复；仍待正式 Windows CI，无实际注册表读取、修改、恢复或策略/网络生效证明。未来另行设计精确类型/键值缺失区别、同目标和原值时点核对、已完成写入耐久回执及严格恢复读回，不授权新增原生操作。


#341 V3 首次正式 Windows PR CI（51781999062/job160083354653，94.57 秒）及合并主分支 CI（51782474237/job160084857748，91.76 秒）均通过 1220 passed + 192 subtests、零跳过、各 2469 个双语键、历史覆盖 8/15 与全部门禁；精确主分支 07a41bf0bdf11d309b1d08278a813a2d3b118c57。V1/V2 为源审阶段候选未推送；V3 完整执行一次，包含合成旧记录/无匹配失败/有限路径和冲突递推、演练/手工及直接/完整拒绝、混合独立项、双语离屏实际禁选及无效混合确认与独立自然 HFW 几何、原独立动作回归；未执行实际 NetBIOS 注册表读取、修改、恢复或新增原生查询，未证明实际写入、目标归属、原状态恢复、实际配置生效或网络。v1.7.59 正式发布、资产及 Pages 部署仍须独立验证。


### 当前活动连接代理字段返回状态（#343 已合并）
公开 [Hiddify #2306](https://github.com/hiddify/hiddify-app/issues/2306) 报告关闭系统后留存代理配置，[WSL #41505](https://github.com/microsoft/WSL/issues/41505) 报告 Windows 代理关闭后已有进程环境不刷新；其他项目个案，不证明 LanPulse 缺陷、实际故障因果或可由单一设置修复。Microsoft [WinHttpGetIEProxyConfigForCurrentUser](https://learn.microsoft.com/en-us/windows/win32/api/winhttp/nf-winhttp-winhttpgetieproxyconfigforcurrentuser) 明确返回当前活动连接（LAN/拨号/VPN），[结构定义](https://learn.microsoft.com/en-us/windows/win32/api/winhttp/ns-winhttp-winhttp_current_user_ie_proxy_config) 区分自动检测、自动配置脚本 URL、代理服务器字符串及例外列表指针；不能把与旧扁平注册表代理观察的差异直接诊断为故障或推断浏览器、WSL、VPN 实际代理路径。复用原显式 WPAD 配置读取，同一固定一次 getter、System32 Winapi 原 ABI/零初始化/严格原始成功 1 与 BOOL 0/1，原一次 PowerShell 进程 5 秒时限、256 字符及不合并 stderr 不变。仅以 IntPtr.Zero 比较原本已返回的 PAC/代理两个字段指针是否非空，不解引用或输出内容、地址或数字指针，不输出例外字段；原例外和其他不同非空指针仍按既有顺序各释放一次，重复/失败/异常均使整个状态未确认并继续释放其余不同指针，不重试。C# 闭合代码 0 未确认、1..8 为三项位，严格 int32 的 PowerShell 纯投影，Python 精确三字段闭合八组合/全未确认、重复键/畸形/额外/缺失/混合未知拒绝，原单字段临时输出不再接受（无历史迁移）。保留原所有者及显式按钮/停止丢弃/清除/自动检测摘要和只读滚动详情，新增两行字段已返回/未返回的中性明确事实；非空指针不证明值非空、有效、实际启用或应用路径，失败不冒充未返回。当前进程用户可能不同于交互用户，不推断同人、连接使用、实际政策、WPAD 成功或网络故障，也不要求更改 PAC/代理/VPN 或策略；原 Windows 设置导航、IT 建议及代理等暂停边界保留。没有新增原生提供程序读取、代理请求、实际探测或系统修改，无新增评分/动作/配置、报告、HTML/TXT/JSON、历史或持久化。扩展原严格合成 C# 八组合及例外/重复/释放失败、Python 封装和实际双语离屏全部组合、放大字体滚动详情/界面所有权、重入与失效、原报告三格式渲染等值；新增 1 个实际 Windows PowerShell 纯投影测试及 4 个双语键，未调用真实 getter/GlobalFree，不证明实际代理配置或应用路径。旧 WinINET 写入仍暂停；[Microsoft Internet Options](https://learn.microsoft.com/en-us/windows/win32/wininet/setting-and-retrieving-internet-options) 不建议用注册表函数修改默认选项，未来另行论证受支持的 per-connection flags API、精确本人和可恢复耐久回执；当前未授权该接口或写入。仍须正式 Windows CI。

独立源审 V2 仅扩展原实际主窗口 1080×700 生命周期测试：保留横向溢出压力与原可见 x 边界，按正常与确实放大的有效 QSS 字体、两种语言核对全部六个控制的完整两角，改为按真实控件中心及边界滚动可达，最多十次普通事件处理要求两个连续稳定有效样本。提示与状态用独立普通无最小高度 QLabel 匹配当前有效字体/样式、边框/边距/换行测自然 HFW，严格实际分配高度 ≥ 自身 HFW ≥ 独立自然值，检查不可用及畸形的变更状态再还原真实合成已开启样本。恢复原样式并核对原字体高度，不强制真实控件尺寸、不改产品、无原生操作；测试/文案数不变，仍待正式门禁。

独立源审 V3 仅调整尚未推送的验证顺序：实际 1080×700 原内容最小宽度先运行完整双语正常/放大字体、所有六控件及不可用/畸形/恢复状态的自然高度和两角滚动检查；随后单独加原横向溢出压力并重做同一严格检查，再恢复最小宽度并核对原值。稳定样本必须连续两次均有效，任一无效样本清除记忆。保留原全部断言，无产品、测试数量或原生操作改变，仍待正式 CI。


V3 首次正式 Windows PR CI（51786835356/job160098810439，72.37 秒，精确合成 c187acf48b38ede21c3b5aa927d5f766046544f8）实际 1220 passed、1 failed、192 subtests；后续门禁未运行。实际 #343 主窗口 1080×700 中文正常字体、自然内容宽度、WPAD 提示 index0，宽 260、实际高度 32、自身及独立自然 HFW 均 58，视口 813×565、两角 (23,533) 至 (282,564) 均在视口，属于真实分配高度不足而非滚动定位；其他测试通过，未重跑原提交。V4 仅将 WPAD 提示与状态两个现有 QLabel 实例改用已通过 #333 的拥有最小高度、实际宽度测量并释放自身旧最小高度的既有 _WlanHistoryResultLabel；不改该类实现或其他面板/标签、内容/任务/业务、原调用/回收及计数。保留所有 V3 自然/溢出与实际字体及滚动两角约束；严格要求自身最小高度等于独立自然 HFW 且实际分配高度足够，增加同控件长→短→原文、实际分配随自然高度缩小、两语言都观察实际缩小、状态隐藏再显示与恢复字体后自然测量，未强制真实尺寸。无实际原生读取或修改，仍待正式 CI。


#343 V4 正式 Windows PR CI（51787548299/job160101084212，93.81 秒）及合并主分支 CI（51787940450/job160102339126，100.13 秒）均通过 1221 passed + 192 subtests、零跳过、各 2473 个双语键、历史覆盖 8/15 与全部门禁；精确主分支 5b45823370c780f12189925c0af55be44fb464bf。V1/V2 为源审未推送阶段；V3 实际几何失败保留，V4 严格自然/溢出、双语实际字体/HFW、实际缩小和隐藏重显均通过。合成 C# 结构及释放、实际纯 PowerShell 投影和 Qt 所有权/报告渲染相同测试未调用真实 WinHTTP getter 或 GlobalFree，不证明实际配置、代理路径或网络恢复。v1.7.60 后续正式发布 51790200441/job160109550619 及自动 Pages 51790634233 均通过，三个资产与 SHA256SUMS 及双语站点独立核实。

## 后续工程：IPv4 MTU 活动/持久存储的显式本机观测（#345 已合并）

新增独立场景页读取：单次有界本机 PowerShell 客户端等待（10 秒），固定模块限定的 Get-NetAdapter（含隐藏记录）与 Get-NetIPInterface（默认隔离区、IPv4、ActiveStore/PersistentStore）读取，不联网、不发送探测包、不写设置。每次网卡返回记录最多接受 256 条，存储各要求唯一一条；限制客户端返回记录和等待，不保证提供程序内部枚举终止。严格检查 CIM 类、属性类型与实际值，前后两次须唯一确认同一可见、已连接硬件非虚拟网卡的 GUID、索引和名称，存储记录须同索引、逐字相同别名、同隔离区、IPv4 和正确存储枚举。重复、未知资格、格式错误、缺失或身份变化均不发布数值对。仅显示两条返回 NlMtu 值或固定未确认状态，不传出/显示身份、原始异常或地址；非原子快照，不能排除两次读取之间变化。不证明主网卡、流量实际路径、VPN/WSL MTU、路径 MTU、故障、显式持久覆盖或可恢复回滚基线。既有 MTU 诊断、探测策略、评分、报告、导出及暂停的 MTU 持久修改/回滚均不变。

候选新增 7 个测试：闭合 Python 结果、固定包装与隐私、实际 PowerShell 合成 CIM 数据和纯注入委托（不执行生产模块限定读取器）、双语展示与严格 Qt 实际最小窗口/字体/滚动/自然 HFW、所有权/停止/过期请求、原报告序列化与 HTML/TXT 相同。首次正式 Windows CI 及合并主分支 CI 已通过见下文；未调用真实提供程序或进行真实网络/系统验证。

V2 源审补充：开始读取期间界面渲染可能同步触发其他任务或关闭。Main 在提交任务前重新核实原待处理任务/所有权、工作器空闲、界面所有权及未关闭；失去资格只清理本次精确界面所有权，不覆盖新任务。合成重入测试及原 7 个新增测试数量不变；malformed 仅本地生成的未确认状态，不是生产投影协议状态。

#345 V2 第一次正式 Windows PR CI（51792151379/job160115761302，75.37 秒）与合并主分支 CI（51792473521/job160116834646，112.71 秒）均通过 1228 passed + 192 subtests、零跳过、178 warnings、各 2493 个双语键、历史覆盖 8/15 及全部门禁。实际 PR 合成提交 b300935254f4cd9cacbd8d38b367381efbb2aec0，精确主分支 0114e727ac6de946401ce2a92e8bcca7d196facd。V1 为源审阶段未推送，V2 包含任务重入及严格协议修正。实际 PowerShell 合成 CIM、纯注入委托、双语离屏真实窗口与滚动、报告三格式一致通过，未执行生产模块限定提供程序读取，不证明实际配置、路径、持久覆盖、恢复或提供程序兼容性。v1.7.61 正式发布、资产和 Pages 部署仍需独立验证。

## 后续工程：本机 UDP 端点独立显式只读观测（#347 已合并）

公开 [NetBird #5488](https://github.com/netbirdio/netbird/issues/5488)、[FlyEnv #438](https://github.com/flyenv/flyenv/issues/438)、[WSL #10842](https://github.com/microsoft/WSL/issues/10842) 均为其他项目的网络或端口使用排查个案，不证明 LanPulse 故障、发生频率、端口归属或某项设置是原因。依据 [Microsoft MSFT_NetUDPEndpoint](https://learn.microsoft.com/en-us/windows/win32/fwp/wmi/nettcpipprov/msft-netudpendpoint)、[Get-NetUDPEndpoint](https://learn.microsoft.com/en-us/powershell/module/nettcpip/get-netudpendpoint) 及 [TCPView](https://learn.microsoft.com/en-us/sysinternals/downloads/tcpview) 的协议区分，新增场景页相邻独立 UDP 面板，TCP 查询及既有输入、所有权、源码与测试不变。

仅主动输入一个规范 ASCII 十进制端口（1–65535，无前导零、空格或范围）并主动点击读取后，固定本机模块限定 `CimCmdlets\Get-CimInstance` 查询 root/StandardCimv2 中的 MSFT_NetUDPEndpoint，LocalPort 等于输入，明确请求且只访问 LocalAddress/LocalPort 和 CIM 类型、类及命名空间。UInt16 与实际盒装类型及端口必须精确相符，地址属性必须为 CIM String 及实际字符串；错行或缺失/错误类型整体未确认。客户端等待 5 秒，最多接受 128 条返回记录并使用第 129 条作为超限哨兵；不保证提供程序自身工作时限或枚举上限。严格地址形式仅聚合 IPv4/IPv6 通配、回环、其他报告地址形式及未确认七组匿名计数；映射、兼容、带作用域、组播及非法形式未确认，不输出实际地址、进程身份、额外 CIM 属性或异常原文。严格闭合 JSON，零记录不同于不可用、超限或畸形；记录数不是唯一套接字/进程数，不去重。仅当前 Windows UDP 返回记录，不证明 TCP Listen、端口可用、绑定成功、套接字共享、服务身份、应用响应、接口/路由、防火墙、网络可达、WSL/容器/NAT 或转发条件；不据此开放端口或降低保护。无主动绑定、连接、发包、提权、回退、重试、配置修改、评分、动作、报告、历史、保存或上传，Windows 命令审计可能记录端口。

UDP 与原 TCP 保持独立端口/结果/详情；共享运行槽仅由明确所有权占用，开始渲染后重新核实界面及工作器/待处理任务/关闭状态/端口有效性，丢弃失效所有权，不覆盖同步重入新任务。A→B→A 输入失效、详情立即关闭、停止保留槽直到回调。新增 8 个静态主用例及两语言各 26 个键：计划通过纯 Python 严格协议和封装、Windows PowerShell 仅语法/AST 及合成 CIM 纯注入委托、真实离屏 Qt 键盘/粘贴/关闭/重入/自然与溢出滚动/实际放大字体及独立 QLabel HFW、TCP 独立性、报告 JSON/HTML/TXT 相同来验证。本次正式 Windows PR CI 与合并主分支 CI 已通过见下文；未运行 Windows 真实提供程序、网络或系统操作。v1.7.61 已正式发布且发布产物与 Pages 已独立核实；历史正式 CI 实际为 1228 passed + 192 subtests、各 2493 个双语键（见上文）。本次静态主用例 1236、子测试 192、各 2519 个双语键已由正式 CI 验证；不声明提供程序兼容或真实 UDP 端口状态。

#347 V1 第一次正式 Windows PR CI（51796741288/job160130390986，112.05 秒）与合并主分支 CI（51797200655/job160131854526，128.84 秒）均通过 1236 passed + 192 subtests、零跳过、187 warnings、各 2519 个双语键、历史覆盖 8/15 及全部门禁。实际 PR 合成提交 90c170c26b539ef721451bc706648cc26ad3e771，精确主分支 7d660ab63aa9dbad5a37e8f94ed0ed2842136578，二者树 afe24020275937766b829571dee77c561d86cfde。合成 CIM、实际 PowerShell 纯注入委托及语法/AST、双语离屏真实 Qt 几何/重入/取消/端口失效、TCP 独立性及报告 JSON/HTML/TXT 相同回归通过；未执行生产模块限定提供程序、真实 UDP 查询、网络或系统操作，不证明真实端口状态、实际绑定、提供程序兼容性或连通性。v1.7.62 正式发布、资产与 Pages 部署仍须独立验证。

v1.7.62 后续正式发布 51800047214 与自动 Pages 51800442482 已通过，三个标准产物及 SHA256SUMS、两语言站点和版本清单均已独立核实，当前公开版本以正式 Release 为准。

## 后续工程：绑定错误与排除端口范围手动参考指引（#349 已合并）

公开 [LocalSend #2884](https://github.com/localsend/localsend/issues/2884)、[WSL #40169](https://github.com/microsoft/WSL/issues/40169)、[Multipass #4694](https://github.com/canonical/multipass/issues/4694) 报告 Windows 上应用启动/本地绑定失败，包括错误 10013 与普通监听查询无结果但使用端口落入报告排除范围的个案，不证明 LanPulse 缺陷、发生频率、端口归属或具体故障原因。[Microsoft Windows Sockets Error Codes](https://learn.microsoft.com/en-us/windows/win32/winsock/windows-sockets-error-codes-2) 区分 10013 权限或排他地址使用、10048 地址正在使用或相关套接字尚关闭、10049 当前上下文请求地址无效；错误本身不能证明存在排除范围。Microsoft [netsh interface](https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/netsh-interface) 记录 IPv4/IPv6、TCP/UDP 与 active/persistent 的只读 show excludedportrange 命令；不承诺其输出格式可跨语言严格解析，因此不新增提供程序或解析器。

场景页相邻独立按钮打开本机手动参考弹窗，两个选择器（应用请求地址族、协议）初始及重新打开均确实未选择，任一未选、无效或索引与值不匹配时不显示命令；仅合法组合显示闭合固定八条字面量中的两条（当前配置/已保存配置），不插值、不实际执行、不启动终端、不解析/收集/粘贴输出、不提供复制或提权、绕过、修改/删除或开放端口的建议。不读取或推断原 TCP/UDP 输入、端口、结果、任务或网络，不占共享工作槽、不取消原任务，报告/评分/动作/导出/历史均不变。明确排除范围与动态端口分配范围不同，保存配置不必然当前生效，用户仅可本机核对已知端口与范围边界；失败、权限不足、未知输出不算结果，查阅应用文档或咨询有权限的管理员。无论端点为空、端口出现在范围内或未出现，均不证明可用、归属、绑定成功、放行或可达，不改变原保护边界。双语纯文本（不提供复制/粘贴控件）、独立普通 QLabel 真实自然高度、防止弹窗重入、正常及实际放大字体和滚动边界，命令仅在弹窗中手动选择显示。

新增 4 个静态主用例及两语言各 18 个键；计划验证固定字面量与精确无效选择、真实 Qt 模态/键盘/语言切换/重开、独立普通 QLabel 自然高度/大小字体/实际最小窗口自然布置及溢出滚动、忙碌任务与 TCP/UDP 输入/结果及报告 JSON/HTML/TXT 不变。V1 源审阶段尚未运行测试、真实网络/系统操作或命令；后续实际结果见下文。历史正式 CI 实际为 1236 passed + 192 subtests、各 2519 个双语键；V1 静态主用例 1240、预期 192 个子测试及各 2537 个双语键；V1 首次 CI 失败、V2 修正和实际验证见下文，不声明实际端口/配置/网络状态。

#349 V1 第一次正式 Windows PR CI（51801939642/job160146919172，123.46 秒，实际合成提交 0bc32e8a0b90610ce3686075bf2c750daf8cd011、树 f67fb3accae75b313811a8bc099134f8936a4d88）未通过：1239 passed、1 failed、192 subtests、193 warnings；后续一致性等门禁未执行。唯一失败 test_actual_main_bilingual_natural_overflow_and_dialog_geometry 在英文放大有效字体的实际 420×300 弹窗中，一个控件实际宽 371 小于视口宽 387，但实际高 257 大于视口高 233；日志未包含具体控件名称或自然 HFW，未判定是文字换行过长或其他分配原因。另三个新增用例通过（固定字面量、显式选择/键盘/重入/无效选择/重开、工作槽/TCP/UDP/报告独立性）；不以这些通过代替几何验收，未重跑原提交。

V2 仅把弹窗八组较长指引拆成更短独立纯文本双语标签，保留原说明的完整含义、所有错误代码、边界和失败提示；两个选择器及八条固定命令、任务/数据生命周期不变，没有执行或解析命令和输出。拆分是针对实际垂直高度超限的源代码修正假设，不能从原日志确定哪一标签或提前断言修正通过；不缩小弹窗/字体、放松几何或改变其他面板布局。全部新标签加入原实际 420×300 弹窗及两种语言/正常和确实放大字体的完整两角可达和独立自然 HFW 测量，保留原 1080×700 自然宽度先于溢出压力、长短缩小、字体恢复、全部四种组合及无效选择等断言。失败信息增加语言、字体尺寸模式、语义标签/控件 ID、实际宽高、视口宽高、独立自然 HFW、自身 HFW、最小高度、滚动两角；不强制控件尺寸。V2 新增 10 个双语键（合计 2547），静态主用例仍为 1240、子测试 192；正式 Windows CI 已通过见下文。无实际命令、提供程序、网络或系统操作，原失败证据保留。

#349 V2 第一次修正后正式 Windows PR CI（51803168703/job160150855375，101.28 秒）及合并主分支 CI（51803586442/job160152203742，112.91 秒）均通过 1240 passed + 192 subtests、零跳过、193 warnings、各 2547 个双语键、历史覆盖 8/15 及全部门禁。实际 PR 合成提交 afd85226fdf4c701d10e730438760db69fc04865，精确主分支 e8d535fb581655c96b0b40919ac6a43c73142b81，二者树 a305ad976d2e3544084065dd2708e0f0bdfcd795。V1 英文放大字体控件超高失败保留且未重跑；V2 在原 420×300 弹窗、实际正常/放大双语字体、完整滚动两角与独立自然 HFW 严格约束下通过，固定字面量、显式选择、键盘/无效选择/重入/重开、真实离屏运行槽及 TCP/UDP/报告三格式独立回归通过。没有执行参考命令、系统提供程序、网络或配置操作，不验证实际排除范围、真实端口、绑定或网络恢复。v1.7.63 正式发布、资产与 Pages 部署仍须独立验证。




### 2026-12-26 Wi-Fi 网络不可见手动指引（#351 已合并）

当前候选从 v1.7.63 精确发布主分支 608c84b269540e68f7f9141b2a9429306220b99f 增加独立手动静态指引入口，不把网卡可见、WlanSvc、历史记录或飞行模式判定为无线电状态或根因。指南分别提示查看设备厂商无线开关说明、Windows Wi-Fi 控件与飞行模式（Windows 可能保留先前 Wi-Fi 偏好）、在方便时查看另一设备的预期网络列表、核对频段支持，受管理或控件不可用时咨询管理员；不要求切换、连接陌生网络、修改驱动/路由器/策略或重置。双语纯文本、显式手动打开、键盘/关闭与重开、无任何系统读取、扫描、命令、设置更改、输出、诊断、动作、报告或评分；保持原 Wi-Fi 可用性及历史功能独立。

原生 WLAN ABI 独立 QA 首次 run 51808509702/job160167839773 在固定 SDK 与编译器文件路径及摘要记录后超时取消，未有编译、实际 include、COFF 或清理证据，不据此声称原生兼容性；本候选完全无原生新调用。历史正式 Windows PR 与主 CI 1240 passed + 192 subtests、各 2547 双语键。V2 新增 3 个静态主用例及各 21 双语键，预期 1243 主用例、192 子测试、各 2568 双语键；首次正式 CI 结果见下文。参考 [Windows Wi-Fi 排查](https://support.microsoft.com/en-us/windows/experience/connectivity-networking/fix-wi-fi-connection-issues-in-windows)、[Windows 飞行模式设置](https://support.microsoft.com/en-us/windows/experience/connectivity-networking/essential-network-settings-and-tasks-in-windows)、[Wi-Fi 管理策略](https://learn.microsoft.com/en-us/windows/client-management/mdm/policy-csp-wifi)。

#351 V2 首次正式 Windows PR CI（51810410871/job160173880460，实际合成提交 68c2dec683a4990b383cb7e4bc6e72facc4b3811、树 de3ee1927fc1101164e874a6b9d0b0d6cac03da6）失败：1241 passed、2 failed、192 subtests passed、199 warnings、146.35 秒，后续一致性等门禁未执行。键盘实际入口测试在打开前 app.focusWidget() 为 None 失败，不能据此认定产品键盘故障；英文有效放大字体高度 22 的 420×300 弹窗 compare_limit 控件尺寸超限，原错误列表截断具体尺寸，不能提前确定根因。静态边界测试通过，不替代两项失败。V3 保留原句含义，将 compare_limit 分为不连接陌生网络与比较范围限制两个标签；正常 Qt 窗口激活后限时核实实际活动窗口及焦点，显式模态返回时恢复可见可用入口焦点，真实键盘开关/重新打开，不用点击作为后备。模态失败完整重新抛出，保留所有实际字体/尺寸、独立 HFW、双角/状态不变检查。V3 新增 1 双语键（当前各 2569），预计 1243 主用例、192 子测试，尚未执行修正后正式 CI；不宣称实际 WLAN/系统状态。

#351 V3 第一次修正后正式 Windows CI（51811518435/job160177399750，实际合成提交 6c950f1e2fbe4326b8d9b0b1ef3dca63a280f211、树 025629e4fcd795b834a24177924c6f4265aa50f8）仍未通过：1241 passed、2 failed、192 subtests passed、200 warnings、105.31 秒、退出 1。实际键盘打开、模态中忙碌/双语/报告等检查及键盘关闭完成，关闭后 offscreen 活动窗口和实际焦点均 None，入口可见、可用，未完成重开验收，不认定真实桌面焦点故障。英文有效放大字体高 22 的 420×300 弹窗 band 控件为 371×308、视口 387×228；未通过完整可达验收，后续门禁未执行。
V4 批量拆分剩余较长双语语义，每个英文正文标签最多 60 字符，保持无线控制、飞行模式、其他设备范围、频段文档、禁止仅因此修改、管理限制及后续帮助全部含义。保留原实际字体、独立 HFW、完整两角、窗口大小、状态/报告等测试。依据 [Qt QWidget.focusWidget](https://doc.qt.io/qt-6/qwidget.html#focusWidget) 区分窗口内记忆焦点与 [QApplication.activeWindow/focusWidget](https://doc.qt.io/qt-6/qapplication.html#activeWindow) 实际活动窗口；关闭后先验证父窗记忆焦点为入口且无其他活动窗口或模态，仅当 offscreen 没有活动窗口时由测试重新激活父窗（不设置入口焦点），再严格验证实际焦点，不以此声称原生桌面系统自动返回焦点。产品不抢占系统前台，仍在入口可见及可用时明确恢复本窗焦点。尺寸失败直接打印完整语义/实际宽高/视口/自然 HFW/自身 HFW/最小高度。V4 新增 14 双语键，预计各 2583、1243 主用例和 192 子测试；尚未运行正式 CI。


#351 V4 首次修正后正式 Windows PR CI（51812391118/job160180188026，实际合成提交 1335b1ef524aecf73e79fe93c269430740c73de1，143.17 秒）及合并主分支 CI（51812961625/job160182005885，实际主分支 6ea138f1f77f6f604248b8c3ce96c4cf86bd2aa4，139.00 秒），精确树 1028de83b2c26873542c88b79c90c7149a76a923，均通过 1243 passed + 192 subtests、零跳过、203 warnings、各 2583 个双语键、历史覆盖 8/15 及全部门禁。实际离屏正常/放大双语字体、33 个正文短标签的独立自然 HFW、570×460 与 420×300 弹窗完整滚动两角与按钮文本宽度、1080×700 主窗原尺寸、键盘开关重开、无模态时已记忆焦点及测试重新激活后实际焦点、忙碌任务/TCP/UDP/报告三格式不变均通过。原 V2/V3 失败已保留，没有重复运行旧提交。只核实离屏 Qt 与合成状态，不证明原生桌面系统自动焦点归还、实际 WLAN/无线电或网络状态，无实际系统或网络操作。v1.7.63 正式发布 51805778804 与自动 Pages 51806243949、站点/清单和三项标准产物及 SHA256SUMS 已由发布门禁独立核实。v1.7.64 当前仅准备版本元数据，正式发布、资产与 Pages 部署仍待单独核验。


### 2026-12-26 单个 IP 接口路由偏好配置只读观察（#353 已合并）

针对 VPN 显示已连接、但多网卡环境流量路径不符合预期的公开个案（[AmneziaVPN #3143](https://github.com/amnezia-vpn/amnezia-client/issues/3143)、[#3534](https://github.com/amnezia-vpn/amnezia-client/issues/3534)、[Microsoft Q&A 2195783](https://learn.microsoft.com/en-us/answers/questions/2195783/windows-11-24h2-having-issue-when-ethernet-and-wif)），不据此断言普遍性或根因，不建议其改动/禁用防护办法。新增独立场景页按钮，初始地址族未选、接口索引为空；必须显式合法 IPv4/IPv6 与规范当前索引（ASCII 十进制 1–4294967294），索引可重用、并非永久设备标识。不自动填充、选主接口或扫描。固定本机 NetTCPIP\\Get-NetIPInterface -InterfaceIndex + -AddressFamily + -PolicyStore ActiveStore，只请求默认 compartment（不查询全部 compartment），客户端最多保留两条，5 秒进程等待上限不保证系统提供程序停止。零返回与两条/多条及失败分开。严格 CIM 类/命名空间与实际类型、精确匹配 UInt32 索引/UInt16 家族 2 或 23、UInt8 Store=1、非零 UInt32 CompartmentId（仅健全性，不据此证明实际 compartment）；一条匹配时独立报告 IgnoreDefaultRoutes 与 AutomaticMetric UInt8 0/1，其他未知；InterfaceMetric UInt32 0..4294967295 或未确认，不推定 0/max 含义。无路由查询、相加或选择/有效路径推断，不读取输出接口别名、地址、GUID、compartment、策略或原始标识/错误。严格封闭 JSON，重复键/额外输出/错误及异常不泄露原始脚本或索引。仅 ActiveStore 时点值，不能证明实际流量路径、策略、防护、已保存配置、VPN 泄漏或故障；不修改跃点数/路由/设置，不降低 VPN 或其他保护。受管理设备咨询管理员；不占用无关工作槽，不进入报告/评分/动作/导出或保存。停止/输入编辑使当前结果失效，A→B→A 黏性丢弃，所有权及共享运行槽复核，等原任务结束后才释放。依据 [Get-NetIPInterface](https://learn.microsoft.com/en-us/powershell/module/nettcpip/get-netipinterface)、[MSFT_NetIPInterface](https://learn.microsoft.com/en-us/windows/win32/fwp/wmi/nettcpipprov/msft-netipinterface)、[Get-NetRoute](https://learn.microsoft.com/en-us/powershell/module/nettcpip/get-netroute)。

v1.7.64 精确发布 94c27b1f7d95b41e8e6f2beb7375acabdfd93b02/tree ba75845c77e9a95c57e454c9789194a69923c5a5，正式 Release 51815138968、postrelease Pages 51815755084 及实际 HTTP、三项标准资产和 SHA256SUMS 已核实，用户已收到通知。既有正式 CI 实际 1243 主用例及 192 子测试、零跳过、各 2583 双语键。V1 新增 6 个静态主用例与两语言各 37 个键，V2 增加 1 个重入回归主用例，源候选当时预计 1250 主用例、192 子测试、各 2620；当时未执行正式测试。强制合成 PowerShell 类型/范围/错误测试（不执行生产委托）、Python 严格封装与 helper 错误隔离、实际 Qt 入口/双语/正常与放大字体/自然 HFW/完整滚动可达/所有权/输入双 ABA/取消排空/模态重入/TCP/UDP/原 LAN route/报告三格式不变；不验证实际系统提供程序或路由状态。

V1 源审发现重译地址族模型期间的宽泛信号抑制可能遗漏同步回调引起的索引或地址族 A→B→A 编辑。V2 固定 IPv4/IPv6 条目只建一次，重译只更新初始未选行的显示标签，仅豁免精确自身 display/edit role、合法模型该行的更新事件；不抑制真实索引文本/选中项或其他模型变化，模型内容严格核对、异常条目拒绝，不自动修复到有效选择。界面实际同步 model.dataChanged 回调测试覆盖完成的结果或仍占用的任务中的两种编辑及 A→B→A，所有权与丢弃保持，普通纯语言更新保存原选择/结果，异常条目修复也不恢复旧结果。仍无真实提供程序请求；当时 V2 为源候选、正式 CI 未运行。

#353 V2 首次正式 Windows PR CI（51818050836/job160198275400，实际合成提交 4e699abb6335005b2474b3f0504a1bbbbdd2a71e，168.34 秒）与合并主分支 CI（51818609117/job160200049815，实际主分支 6e226f6e4c896199abbf2587a6017bdd4e638ce9，139.68 秒），精确树 b895375e60b4b8d3d1e9fee146c7dc960e78f930，均通过 1250 主用例、224 warnings、192 子测试、零跳过、两语言各 2620 键及全部门禁；历史覆盖 8/15 非本次实机验证。七个新增测试覆盖 Python 严格输入/闭合封装错误边界、实际 Windows PowerShell 合成记录/返回标识/标志与跃点数（不执行生产委托）、实际离屏 Qt 双语重译同步回调与输入双 ABA、任务停止排空及所有权、模态重入、正常/放大字体自然高度与滚动可达和报告隔离。无真实系统提供程序查询、真实路由或网络操作；不证明实际路径、VPN 防护、配置或网络可达。v1.7.65 当时仅准备版本元数据，正式发布、资产及 Pages 部署仍需单独核验。

### 2026-12-26 单个接口 DNS 注册设置只读观察（#355 已合并）

公开个案 [NetBird #6414](https://github.com/netbirdio/netbird/discussions/6414) 与 [#987](https://github.com/netbirdio/netbird/issues/987) 描述 VPN 接口动态注册地址以及重新连接后的配置变化与内网名称访问异常；仅作痛点案例，不证明普遍性、当前版本缺陷、因果或应修改设置。依据 [Get-DnsClient](https://learn.microsoft.com/en-us/powershell/module/dnsclient/get-dnsclient)、[MSFT_DNSClient](https://learn.microsoft.com/en-us/windows/win32/fwp/wmi/dnsclientcimprov/msft-dnsclient)、[DNS 动态更新排查](https://learn.microsoft.com/en-us/troubleshoot/windows-client/networking/troubleshooting-dns-dynamic-update-issues) 与 [既有记录可能保留](https://learn.microsoft.com/en-us/troubleshoot/windows-client/networking/clear-register-addresses-not-remove-dns-records)；不同于全局 DNS 后缀、NRPT、DoH 或实际解析路径。独立入口，单个显式当前 ASCII 规范索引（1–4294967294），初始为空、不猜测/不列举接口、不选择地址族；索引可能重用。固定本机 DnsClient\\Get-DnsClient -InterfaceIndex 单值，无远程、回退或自动重试。5 秒进程等待上限及最多保留 2 条；成功无返回、返回多条、异常分开；只评估唯一真正 MSFT_DNSClient/root/StandardCimv2 且 UInt32 索引严格匹配的 CIM 行，类型错误不确认。独立精确 Boolean RegisterThisConnectionsAddress 与 UseSuffixWhenRegistering，真/假/未确认各自保留，不由前者推断后者有效。提供程序可能内部返回额外属性，但只访问并投影规定字段，不读取后缀正文、主机名、地址、别名、GUID、其他数据，不输出索引、原始行、原始错误；严格闭合 JSON，无日志、报告、导出或保存（Windows 命令审计可能记录输入）。不发起 DNS 查询或注册、不修改设置，无有效组策略、实际注册、记录/既有记录删除、更新成功、VPN 防护、查询路径、可达或故障推论；受管理环境请 IT 核实预期注册及实际记录，不建议修改或降低防护。

输入修改即使 A→B→A 也使结果失效，停止只丢弃，任务排空前保留所有权；输入/重译/渲染同步回调均不压制输入事件，过期渲染不会覆盖新结果状态，模态及主窗重入复核自身所有权。新增 7 个静态主用例和两语言各 35 个键，源候选当时预计 1257 主用例、192 子测试及各 2655；当时未运行正式 CI。必须通过实际 Windows PowerShell 合成 CIM 类型/返回身份/布尔字段及严格 Python 封装，实际 Qt 入口/键盘/双语/正常与放大字体/独立自然 HFW/完整滚动可达/取消排空/输入 ABA 与重译、渲染回调/模态重入、TCP/UDP/LAN route/接口路由偏好及报告三格式不变；禁止在验收中调用真实提供程序。v1.7.65 元数据主分支 53e455467ae1fde003178fc736a134471a62e6df，正式 CI 51820256955/job160205317610 通过 1250+192、零跳过、各 2620；发布工作流 51821064141/job160207895917 通过且三项标准产物已发布，Pages 与实际站点由发布门禁独立核实。当时候选没有正式运行结果或发布。

#355 V2 第一次正式 Windows PR CI（51822949790/job160213900621，实际合成提交 aa31690ab37d5595fef1c1ad86a4b17b63791a06，165.33 秒）与合并主分支 CI（51823656237/job160216169045，实际主分支 4684a6f2e90f3e856c514c6c564001afeeaf04a2，172.62 秒），精确树 1dbe65a2d3a39960016887c5ec4b06ddd4d4d68e，均通过 1257 主用例、245 warnings、192 子测试、零跳过、两语言各 2655 键及全部门禁；历史覆盖 8/15 非本次实机验证。V2 仅修改合成测试，真实 Windows PowerShell 独立证实两个 Boolean 字段实际真、假、空值（属性存在且 Boolean 类型、值为 null）、缺失、错误 String/UInt32 类型再投影，未执行生产委托；严格身份与封闭结果及实际 Qt 入口、双语、正常/放大字体、独立自然 HFW/完整滚动、停止排空、输入 ABA、重译/渲染同步回调、模态及其他任务/报告隔离均通过。没有调用真实 DNS 客户端提供程序、查询或注册 DNS、修改系统或执行真实网络操作。v1.7.65 已独立核实正式 Release 51821064141/job160207895917、release id 497553291、三项标准资产与 SHA256SUMS，postrelease Pages 51821635954（构建 160209703483、部署 160209792982）及实际双语页面和清单，用户已收到通知。v1.7.66 当前仅准备版本元数据，正式发布、资产与 Pages 部署仍需单独核验。

### 2026-12-27 场景页响应式布局（#358 已合并，v1.7.67 已发布）

基线公开 v1.7.66 主分支 `3efe1be4987dab634ef592ba86f096b3bbaa4f43`。#357 源候选地址 SkipAsSource 计数与 #358 独立，首次 Windows CI 51828332108/job160231065342 发现英语页面请求 810×640 实际 945×640，仍暂缓，未纳入本次。#358 V3 首次 51834335731/job160250193582 在既有放大字体恢复比较测试出现横向滚动 243；独立诊断 51986649707/job160735131046 三个精确 checkout、128 个数值样本，英语请求 813×700、1.4 倍样式字体视口 804、内层 1047、横向滚动 243，1.6 倍内层 1137、横向滚动 333，休眠比较前后均见；网络配置文件行最小 993/1083，加面板 42 与内边距 12 正好对应 1047/1137。路由、门户、本地观察、网卡计数及长标签是后续绑定；未把旧版导航造成的请求尺寸被动增大当作真正适配。诊断不是产品验收，无真实提供程序或网络操作。

#358 源码修复保留原跳转及网卡计数按钮、四条额外已测水平行按实际宽度纵排，英文长标签只断行不改动作含义；网卡计数和 Wi-Fi 手册入口在实际单行自然尺寸超出可用宽度时用原生 Qt 两行选项，原始文本、可访问名称、正常尺寸外观、信号/焦点/对话框不变。V4 正式 CI 51988654373/job160741519986 原有恢复几何测试通过，但新测试误把复合卡片首选宽度当最小宽度，且手册全局断行触发原自然宽度回归，2 失败；V5 恢复全局手册文字、仅在场景本地适配并按实际复合卡片子控件验证，不移除旧测试或放宽横向滚动门禁。V5 正式 Windows PR CI 51990079969/job160746072410，实际 checkout `a8ca2b9437b77b115af99ff17628f2befb5890c2`、树 `35cc2ff6feb8d0457897281a6a6cd7b70ab3bbbf`，1262 passed+192 subtests、零跳过、两语言各 2655 键及全部门禁通过。合并主分支 `1044fa6bc4f0830f540a10521e7e0c203ec6c9be`，同树、唯一父 `3efe1be4987dab634ef592ba86f096b3bbaa4f43`，postmerge Windows CI 51991733331/job160751320560 第一次运行，实际 checkout 同一主分支提交，1262 passed、257 warnings、192 subtests、零跳过，307.12 秒，两语言各 2655 键及一致性、站点、隐私和语法门禁通过；v1.7.67 当时仅准备版本元数据，正式发布、标准资产与 Pages 状态已在下节独立核验。

新增一个主测试覆盖 813×700 双语 1.4/1.6 样式字体、比较前后实际尺寸和无横向滚动、四行自然尺寸及纵排、全部可见原生按钮真实样式文本尺寸、复合卡片完整图标/标题/说明/计数/箭头与可达性；原测试覆盖导航键盘焦点、正常/放大字体循环、动作信号和报告隔离。实际 Windows 离屏合成字体测试不等于所有系统 DPI 或辅助技术实机验证，无网络检测、系统提供程序读取、修复动作、评分、任务或报告/导出改动，无真实系统写入、网络操作或提供程序验证；历史覆盖 8/15 不是本次验证。

### 2026-12-27 IP 地址状态观察增加 SkipAsSource 标志计数（#360 已合并）

公开个案 [OpenTelemetry Collector #15938](https://github.com/open-telemetry/opentelemetry-collector/issues/15938) 描述有意分隔的管理网络和应用出站 10065 异常，[Windows VPN 次要地址排查案例](https://www.aggia.co.uk/windows-vpn-not-connecting-the-hidden-secondary-ip-address-problem/) 及 [Ohai #1430](https://github.com/chef/ohai/issues/1430) 说明不应由排序/多个地址推断实际源地址；仅作痛点线索，不证明因果、普遍性或应修改配置。依据 [MSFT_NetIPAddress](https://learn.microsoft.com/en-us/windows/win32/fwp/wmi/nettcpipprov/msft-netipaddress)、[Get-NetIPAddress](https://learn.microsoft.com/en-us/powershell/module/nettcpip/get-netipaddress) 与 [netsh interface](https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/netsh-interface)，仅增强既有场景页显式地址状态观察。同一固定本机 Get-NetIPAddress -PolicyStore ActiveStore -Type Unicast、默认 compartment 请求、5 秒进程等待及 257 条哨兵/256 条上限不变，无新增或过滤查询、重试、回退。严格既有成员身份及范围；每条接受记录独立读取 SkipAsSource 的实际 CIM Boolean 与 CLR bool 值，真、假、空值/缺失/错误类型分别归启用、禁用、未确认计数，按 IPv4/IPv6 分开；与 AddressState、原重复地址接口索引、DNS 注册配置独立不关联；不是唯一地址或接口计数。每族三个精确整数计数和等于原 total，合计仍不超过 256；旧/缺字段、类型错误、和不一致、额外字段拒绝，零记录中计数均为零，超过上限仍不显示部分。保留原地址状态、重复索引去重及 16 条上限语义。局部严格 JSON 单对象、重复键及非有限值拒绝、4096 字符上限、泛化错误；不更改公共 helper。提供程序可能内部返回额外字段，只访问规定的既有成员/状态及新标志，不读取 IP 地址或别名，不增加索引或原始输出，不保存/报告/导出，不发起 DNS 查询/动态注册/实际网络探测/写入，不改变动作、评分、修复。Windows 文档区分自动源地址选择与显式指定；禁用不证明首选、可用、选中的真实源地址，计数不证明 DNS 记录、路由、防护、可达或故障原因，受管理网络咨询 IT，不据此修改设置。

保留原显式入口和共享 runner 生命周期、文本及重复索引原有行，复用现有自然高度测量方式使该结果按实际受限宽度完整滚动，普通语种切换重译不发起查询。旧 #357 V2 原正式 Windows CI 51828332108/job160231065342（旧 head `a19996432a3ae3fa30021fc77f61d63c4f93db98`）1258 passed、192 子测试、1 失败，原实际 Qt 地址状态放大字体测试请求英语 810×640 时页面实际 945×640（旧导航最小宽度）；不据此批准或宣称产品通过。#358 V5 后续独立完成场景页响应式修复，正式 PR 与主分支 1262+192、零跳过、各 2655，保留原测试。v1.7.67 版本元数据主分支 `eac8303bfad39196abe08c88e89b3bd417b2a8d3`，精确树 `60ec1432ff0b04511a7cd19fe87ef818466f8109`，正式 CI 51994342603/job160759619016 成功，Release 51995452420/job160763156878 成功，正式公开 release id 498771659、三项标准资产；postrelease Pages 和实际双语站点及清单已由发布门禁独立核实，用户已收到通知。

本次重基仅将旧 #357 V2 已审核的核心和测试逐字保持，六个中英文新增键保持，原 IP 地址状态结果标签的自然高度及面板约束两处与 #358 已发布布局合并；不更改 #358 响应式/自适应按钮、其他已有翻译、旧测试、版本元数据及发布。既有六个主测试保留原约束，原新增严格 wire/错误隔离与实际 Qt 双语正常/放大字体 810×640、570×460 及实际主窗 1080×700 的独立自然 HFW、完整首尾边缘分别滚动可达及报告三格式不变测试保持原始逐字版本；共新增 2 主用例和 6 个双语键，预计 1264 主用例、192 子测试、各 2661。原 #357 失败的尺寸断言和 #358 V5 的恢复前后 813×700 双语 1.4/1.6 倍样式字体全部按钮/卡片可达及无横向滚动门禁均不得放宽；必须独立通过正式 Windows CI。真实 Windows PowerShell 合成 CIM Boolean 真/假/存在的 null、缺失、错误类型独立见证后投影，256/257 与现有范围回归；不执行真实提供程序。该重基源候选当时未运行正式 CI、未合并、未发布；旧 #357 仍暂缓。无真实网络操作、系统写入或提供程序验证，历史 8/15 动作覆盖非本次验证。

#360 重基 V1 首次正式 Windows CI 51997175779/job160768659222（head `c54387129d0a622ba67a774cd29f43f4fb1e2109`）1263 passed、260 warnings、192 子测试、1 失败。原 #357 独立页面 810×640/570×460 及结果几何已推进至真实主窗 1080×700 的英语放大字体按钮断言：实际宽 759、原完整文字自然宽 736、sizeHint/minimumSizeHint 均 774，差 15 像素；既有 #358 回归无其他失败。不能以按钮文字自然宽恰可容纳代替原生控件自然尺寸和滚动可达，也不通过强制最大宽度、裁剪、缩小字号或放宽测试解决。V2 仅把英语同一操作入口文案 “Check IP address states” 精简为 “IP address states”，完整保留被检查对象 IP address states（按钮角色及同一引导语仍明确检查 Windows 报告的 IP 地址状态），不修改中文、翻译 key、其他文案、按钮属性、面板宽度、动作信号、按钮生命周期、核心/范围/安全、报告或源测试。尚未以实际字体证明新自然宽足够，必须再次通过原真机环境离屏主窗完整原生自然宽/高度/滚动断言、双语正常/放大/恢复字体、原独立页面尺寸及全部 #358 回归，1264+192/各 2661 键零跳过；V2 源候选当时尚未正式运行、未合并或发布。无真实网络操作或提供程序执行，旧 #357 HOLD。

#360 V2 正式 Windows PR CI 51998727527/job160773660034 第一次运行成功，实际 checkout `46bfadc6141bffe4f6d331aad002e20889c9dab5`，精确树 `b64f563835067fb02ea39fd9ad9e95644af33494`，父提交 `eac8303bfad39196abe08c88e89b3bd417b2a8d3` 与 `185c9bbd06854de2acda31f0ae99245e997e6cdd`，1264 passed、260 warnings、192 subtests、零跳过，307.93 秒，两语言各 2661 键及一致性、站点、隐私、语法全部门禁通过。原 #357 及 #360 V1 的几何失败在保留原断言下通过：双语独立 810×640、570×460，主窗 1080×700 放大字体的完整原生尺寸和滚动、严格结果自然高度、报告隔离，以及 #358 原有响应式回归；实际 Windows PowerShell 合成 CIM 类型、范围及 256/257 边界与严格 Python wire 均通过，未执行真实提供程序。合并主分支 `04298ffac7aee57088717b7eb6a70a6d873a043e`，同树、唯一父 `eac8303bfad39196abe08c88e89b3bd417b2a8d3`，postmerge 正式 Windows CI 51999534109/job160776246499 第一次运行成功，实际 checkout 同一主分支提交，1264 passed、260 warnings、192 subtests、零跳过，270.46 秒，两语言各 2661 键及全部门禁通过；v1.7.68 当前仅准备版本元数据，正式发布、标准资产与 Pages 状态仍须独立核验。旧 #357 不单独合并。无真实系统或网络操作、实际配置或提供程序验证；历史覆盖 8/15 不是本次验证。

### 2026-12-27 精确 DNS 缓存条目状态观察（#362 V2 源候选，未合并）

公开实际痛点线索：[NetBird #5579](https://github.com/netbirdio/netbird/issues/5579) 重连后的旧 DNS， [Tailscale #21001](https://github.com/tailscale/tailscale/issues/21001) 解析路径差异及 [#19049](https://github.com/tailscale/tailscale/issues/19049) 断电后 DNS 异常；个案不证明该问题发生率、根因、清缓存有效或本产品造成。微软 [DNS Client troubleshooting](https://learn.microsoft.com/windows-server/networking/dns/troubleshoot/troubleshoot-dns-client) 区分本机缓存与新响应；[ipconfig](https://learn.microsoft.com/en-gb/windows-server/administration/windows-commands/ipconfig) 的完整缓存显示可能暴露其他域名。不增加全缓存枚举、主动 DNS 查询、复用数据包捕获或自动修复。依据 [Get-DnsClientCache](https://learn.microsoft.com/en-us/powershell/module/dnsclient/get-dnsclientcache) 的本机默认与 Entry 参数不接受通配符、[MSFT_DNSClientCache](https://learn.microsoft.com/en-us/windows/win32/fwp/wmi/dnsclientcimprov/msft-dnsclientcache) 的提供程序类型和状态枚举。只允许显式输入一个点分 ASCII 域名（大小写按 ASCII 规范化、接受已编码 Punycode，不猜测 IDNA、无末尾点、单标签、数值/IP、URL、空白或通配符）。Python 与 PowerShell 双重完整校验，固定本机 DnsClient\\Get-DnsClientCache -Entry 参数及 5 秒进程等待，65 条哨兵/64 条接受上限；上限不证明提供程序内部枚举成本或进程捕获字节有界。严格匹配实际 CIM 类/命名空间、String Entry 与不区分 ASCII 大小写精确名称；任何错误身份全量拒绝，显式 null 输入集合或 null 行拒绝，零行与不可用/超过上限独立。仅独立投影实际 CIM UInt32/CLR uint32 Status 0 Success、9003 NotExist、9701 NoRecords，其他值/空值/缺失/错误类型为未确认；计数和等于返回行数（非不同记录数），不访问 Name/Data/TTL/Type/Section 等，也不返回输入、名称、IP、记录、原始状态值或错误。封闭 JSON 单对象、重复键/非有限数/超出 512 字符解析接受上限拒绝；上限在捕获后，非子进程输出内存上限。通用 helper 原样保留，超时/异常原始 helper 文字仅在功能边界内部，UI 只接收固定状态计数。

场景页独立入口与同 runner 显式读取/停止丢弃/清除及滚动详情；输入不预填、不自动查询、不持久化，清除移除本机 UI 内存字段及结果，禁用输入撤销历史；仅完整有效粘贴才接受，非法粘贴全量清除而非截断接受。结果不回显输入；操作前可见 Windows 命令审计可能记录输入。所有任务 owner、输入 ABA、重译/渲染同步回调、模态及停止排空使用既有审查模式，结果不串到其他任务/报告/设置/日志/导出、不修改评分、修复、DNS/cache 或任何系统设置；无重试、回退、全缓存检查。没有匹配行不是 NXDOMAIN 或整个缓存为空；报告状态不证明真实解析/有效或陈旧缓存、浏览器/VPN/路径、可达性或故障原因；不据此清缓存或改配置，受管理环境咨询 IT。没有真实提供程序、网络、写入或 Windows UI 实机 DPI 验证。

基线公开 v1.7.68 exact main `5c6e51810af9ac592b8b5a5e70e076de02c6b396`、树 `85d550f74e42f8dbc75ab1d7c043109247f1f80f`，正式 Windows postmerge 52001490413/job160782547382 成功 1264 主用例、192 子测试、零跳过、双语各 2661。正式 release build 52002532870/job160785923058、release id 498822409 与三项标准资产及 SHA256SUMS、postrelease Pages 52003438974/job160788809539（构建）/160788926859（部署）及实际双语站点/更新清单由发布门禁独立核实，用户已收到通知。#362 V1 仅核心及四主测试，head `9651eb23ce92b2a0456f86f7733fc7b8b578ff25`、正式 Windows PR 52004493325/job160792202031 第一次运行实际 checkout `ce52330dd55f49f9ef49436b763bbff8342ddc04`、精确树 `694af01f0f00705c43ef38beb8149771f2960874`、父提交为上述 main + V1 head。实际 Run tests 步骤通过 1268 passed、260 warnings、192 subtests、零跳过，273.46 秒：真实 PowerShell AST 与分离的合成 MMI/注入读取器、纯 Python wire/错误及边界模拟，未执行真实生产委托。但是整次 CI 失败：一致性步骤发现 HANDOFF 当前主用例声明仍 1264 != 实际静态 1268；其他该步骤检查含双语各 2661 成功，后续 i18n 审计、隐私审计、站点、字节编译均未执行。V1 不予整体批准、未合并或发布。

V2 扩展已通过 V1 测试步骤的独立核心为可用 UI，同时修正当前 HANDOFF 静态数量，新增真实 helper 在假 subprocess.TimeoutExpired 下的原始错误遮蔽、显式 null 集合/行拒绝、非 Windows 仅原生 PowerShell 合成测试允许跳过（正式 Windows 必须有 PowerShell且零跳过），其余既有四用例均保留。新增五个 Qt 主测试：真实 MainWindow 英中正常/放大字体 1080×700 和人工溢出下原生按钮真实尺寸、独立自然 HFW、完整滚动及 570×460/420×300 模态详情；直接非法/合法完整粘贴及长名边界；实际 runner admission/输入 ABA、停止排空、关闭；重译与渲染同步回调、跨任务/报告三格式/注册、路由等隔离及本机测试目录无输入持久化；独立场景页 813×700 英中 1.0/1.4/1.6 倍样式字体读取前后无横向滚动和完整控制可达，810×700/570×700 正常字体、旧 #358/#360 全部回归。所有提供程序/网络读取严格模拟或禁止；这些是 Qt 离屏样式与合成数据，不等同于实际 Windows DPI/提供程序或网络修复验收。预计总计 1273 主用例、192 子测试、双语各 2691 键、零跳过，必须正式 Windows CI 全部门禁成功；V2 当时源码候选尚未跑正式 CI、未合并、未发布，无版号、动作或元数据改变，历史覆盖 8/15 非本次验证。

#362 V2 第一次正式 Windows PR CI 52005642780/job160795866063，head `5ae4902dcfe1afd9e022b5466e306daf837a0423`，实际 checkout `ccaf028ddc89ec42086b8abe6a478425d68d4432`，精确树 `b47ff47fc8706b5461beca7021603e627a836149`，父提交 `5c6e51810af9ac592b8b5a5e70e076de02c6b396` 与上述 V2 head。实际 1272 passed、1 failed、281 warnings、192 subtests、零跳过，226.90 秒；唯一失败既有 `tests/test_scenario_responsive_rows.py::test_scaled_scenario_action_labels_before_and_after_resume` 第 383 行 `row.spacing()`，NoneType AttributeError。新增 DNS 缓存的四核心用例及五 Qt 用例均通过（全部收集总数及唯一失败名确认）；正式一致性、i18n、隐私、站点及编译门禁未执行，整次 CI 失败，不合并。旧用例实际第一次英语、1.4 倍场景的恢复前调用已通过 813×700 的即时尺寸、横向滚动 0、settle 后横向滚动 0，后续查找失败，不能宣称原全局几何或恢复后测试通过。源码对照：V2 新 DNS 面板紧随 DNS 注册面板且位于原 network-profiles 面板之前，原固定总布局索引 4/8/11 不变，原 profiles 索引 22 移到 23，原 wired 面板进入索引 22；旧测试把新索引 22 的错误面板 body 第 1 项作为 profiles 响应式行，得到 None。系已新增功能使旧绝对位置定位失效的证据，不是裁剪/原生尺寸失败的证据。

V3 仅更新上述既有几何测试及本交接文档，不更改生产代码、核心、UI、新测试、翻译、版本/发布或现有几何断言。四个原测试动作组仍为 observation、portal、LAN route、profiles 的同一确切现有按钮及原 body 行位置 1/1/6/1；用首个已知按钮的直接 parentWidget 定位面板，严格验证直接属于同一 scroll inner、在 inner 布局中唯一、四面板互异且仍按原相对顺序、组内所有按钮同一 parent、真实 body 与面板布局相同、原行是确切 _ResponsiveButtonRow，原 spacing=12、原 _fit 对应的按钮顺序/自然尺寸/纵排/高度/可达及其余断言全部逐字保留。额外验证 DNS 缓存面板同一 scroll inner 内直系唯一且紧随注册面板，其四个各不相同的原生按钮按原创建顺序属于该 body，并均出现在既有全部可见原生按钮筛选中、执行完全相同的自然尺寸、样式文本矩形、滚动可达与无横向滚动门禁；恢复前后均执行。保持 V2 已运行新增测试、原 813×700 即时/settle 无横向滚动、原四响应式行、所有原生按钮/复合卡片、导航键盘与恢复前后测试，不删减或改宽度/字号/相对布局，只精准定位对应对象，不因增加面板要求额外稳定绝对索引。V3 当时仍仅源码候选，预计 1273 主用例、192 子测试、各 2691 键、零跳过，必须正式 Windows CI 全部门禁通过，不合并/发布。无真实系统、网络、提供程序执行。

#362 V3 第一次正式 Windows PR CI 52006662885/job160799122199，head `183bfc1fb623378a43c5b804d799493eb741f140`，实际 checkout `f9b9a10d2a983cebabb0d98af6b934f43930579e`，精确树 `20bdf89c787ed178e9fb321d9cb528675bbd31e1`，父提交 `5c6e51810af9ac592b8b5a5e70e076de02c6b396` 与上述 V3 head。实际 Run tests 通过 1273 passed、281 warnings、192 subtests、零跳过，306.08 秒；保留既有 #358 响应式四行、全部原生按钮与卡片恢复前后几何，及新 DNS 缓存全部合成/Qt 用例，本次原 #358 用例通过；一致性全部通过，两语言各 2691 键。整次 CI 仍失败：后续 `tools/audit_i18n.py` 把 `t("dns_cache.count_" + name, value=count)` 的动态拼接前缀 `dns_cache.count_` 当作完整翻译键，英中各报缺失同一个前缀；真实四个完整状态计数键均存在。本次隐私审计、站点及字节编译门禁未执行，不能视为全部通过、未合并或发布。

V4 仅将已验证的四个计数输出改为四个明确的完整翻译键：`dns_cache.count_success`、`dns_cache.count_not_exist`、`dns_cache.count_no_records`、`dns_cache.count_unknown`，严格对应既有 `_KEYS` 顺序和已验证固定四整数 tuple 索引 0/1/2/3。保持输出顺序、文案、变量、计数、总数、状态/无效结果/限制、owner、UI、翻译目录、审计工具及全部既有测试完全不变；不添加伪前缀键、不放宽审计门禁。仅 core 显示行及本交接文档变化。V4 当时为未执行正式 CI 的源码候选，预计 1273 主用例、192 子测试、各 2691 键、零跳过，全部 Windows 正式门禁必须成功方可独立审核合并。无真实 Windows 提供程序、网络、系统写入或版本发布。

### 2026-12-27 精确 DNS 缓存条目状态观察（#363 V4 已合并，v1.7.69 元数据候选）

#362 的 V4 精确分支 ref 已更新至 `ec4dc94f1d907095f2f9cb1fa6928f9967c1a102`，树 `6e88d5ab2411b1fb9eae0756e93480d0d621c1c8`，唯一父 `183bfc1fb623378a43c5b804d799493eb741f140`；旧 PR API 仍显示 V3 head，限时观察未出现该 PR 的 V4 workflow。未重复更新、重跑或合并旧 #362；新建同一精确已审核提交的新分支及隔离草稿 #363，不改变任何源码。#363 第一次正式 Windows PR CI 52008447572/job160804907166 成功，实际 checkout `4c5ad27f83420d018d9cb6c45213d449c397d3ad`、精确树 `6e88d5ab2411b1fb9eae0756e93480d0d621c1c8`、父提交 `5c6e51810af9ac592b8b5a5e70e076de02c6b396` 和 `ec4dc94f1d907095f2f9cb1fa6928f9967c1a102`，1273 passed、281 warnings、192 subtests、零跳过，296.16 秒，两语言各 2691 键，一致性、i18n 无缺失/重复、隐私、站点、字节编译全部通过。保留 V3 精确语义定位后的原 #358 既有几何门禁、全部新增 DNS 缓存 AST/分离合成 CIM/模拟读取器、严格 wire、模拟进程超时、实际 Qt 离屏输入/任务/跨任务/报告/双语及正常/放大字体可达性；V4 四明确计数键通过审计，无虚假键或门禁变化。

#363 squash 合并主分支 `2621fe17e642cdc2567abc46c4b02fd3d8bd050f`，同精确树，唯一父 `5c6e51810af9ac592b8b5a5e70e076de02c6b396`。第一次 postmerge Windows CI 52009220629/job160807393984 成功，实际 checkout 同一主分支提交，1273 passed、281 warnings、192 subtests、零跳过，314.87 秒，两语言各 2691 键，全部一致性、i18n、隐私、站点及字节编译门禁成功。新功能为显式本机单个精确 ASCII 点分域名的匹配缓存在 Windows 报告的状态行计数，不发起新的 DNS 查询、网络探测、全缓存查询或自动清缓存，不返回、保存、导出任何原始名称、IP、TTL、记录或错误；Windows 命令审计可能记录输入。状态不是新 DNS 响应，零匹配不证明 NXDOMAIN，不能证明实际缓存有效/过期、解析器、浏览器/VPN 路径、网络可达或原因。真实 DNS 提供程序、网络、系统写入均未执行，不是原生缓存验证或所有 DPI 验证。v1.7.69 仅准备标准 12 路径版本元数据，旧更新清单结构不变；正式发布、资产、SHA256SUMS 与 Pages 部署仍须独立核验，不得将候选元数据当作已公开发布。原公开 v1.7.68 仍为最后核实正式版。旧 #362 不合并。历史 8/15 动作覆盖非本次验证。

### 2026-12-27 DHCP Client 服务状态与配置启动模式观察（仅核心候选）

公开痛点个案 [Microsoft Q&A：No DHCP server was found](https://learn.microsoft.com/en-us/answers/questions/3848282/no-dhcp-server-was-found-the-dhcp-server-isnt-resp) 与 [Windows 11 Ethernet DHCP case](https://learn.microsoft.com/en-us/answers/questions/3857937/no-dhcp-server-was-found-ethernet-windows-11-pc) 是地址配置/短时恢复的症状线索，不证明故障原因、发生率或服务重启有效。微软 [DHCP client troubleshooting](https://learn.microsoft.com/en-us/troubleshoot/windows-server/networking/troubleshoot-problems-dhcp-client)（适用于受支持 Windows Server）将本机 DHCP Client 服务运行状态列为排查之一；[Win32_Service](https://learn.microsoft.com/en-us/windows/win32/cimwin32prov/win32-service) 明确内部服务名 Dhcp 区别于显示名称、State 与 StartMode 为字符串；[Get-CimInstance](https://learn.microsoft.com/en-us/powershell/module/cimcmdlets/get-ciminstance) 默认本机 WMI COM（无 ComputerName/CimSession），[Service Trigger Events](https://learn.microsoft.com/en-us/windows/win32/services/service-trigger-events) 说明触发启动因素；不从配置模式推断服务一定已启动或停止原因。既有 DHCP 历史事件、续租地址状态校验、IP 状态/配置、DNS Client 服务 Dnscache 和其他服务面板并非该服务的即时状态/配置模式观察；无重复查询或改动既有功能。

候选仅固定模块限定本机 CimCmdlets\\Get-CimInstance -Namespace root/cimv2 -ClassName Win32_Service -Filter Name='Dhcp' -Property Name,State,StartMode，5 秒进程等待。第二行作为多记录哨兵，任何多条无部分结果，不推断内部提供程序枚举成本或超时后停止。零行、多个、未确认身份/结果、读取不可用独立，不证明服务不存在或故障。仅接受返回唯一实际 CIM 实例、严格 String 类/命名空间、Name 实际 CIM String/CLR string，ASCII 精确 Dhcp（仅大小写不敏感）；无显示名称、进程、账号、依赖、路径、系统名、网卡、地址或租约信息读取/回传。独立投影实际 CIM String/CLR string State 的 Stopped/Start Pending/Stop Pending/Running/Continue Pending/Pause Pending/Paused/未确认，StartMode 的 Auto/Manual/Disabled/未确认，空值/缺失/错误类型/非规范/未知值均未确认，Boot/System 是驱动服务模式不作解释。一字段不影响另一，不判断启动有无延迟、触发/依赖、策略、实际运行原因或功能健康。严格封闭 JSON、重复键/非有限数/错误类型/额外字段/捕获后 256 字符解析接受上限、通用泛化错误；原始命令及输出不越过功能边界，无持久化、报告或评分，无用户输入、自动启动/停止/重启/更改配置、DHCP 请求、发现服务器、续租、网络探测或系统写入。服务 Running 不证明 DHCP 服务器可达、租约有效、地址、路由或 Internet；Manual/Disabled/Stopped 不证明故障，受管理环境请 IT 核实预期配置，不改变服务或防护。

基线 v1.7.69 精确 main `060eb373445f8b7101276ab5d618133f7a42a6a2`、树 `f2fe3a3cd16dfc76665095ec3cfeb28616212942`。#364 元数据正式 PR 52010452926/job160811334687 与合并主分支 52011290953/job160814062425 均成功 1273 主用例、192 子测试、零跳过、各 2691 键及一致性/i18n/隐私/站点/字节编译门禁；正式 release 52012368652/job160817505196 成功，实际 checkout/tag 同基线，1273 主用例、192 子测试、零跳过、全部门禁及三项标准资产；公开稳定 release id 498891902，Setup 948787143、portable 948787145、SHA256SUMS 948787147，独立按 API 资产 SHA 大写双空格 ASCII/CRLF 重构 195 字节清单 SHA c4e4bccb84e572562468dc413d008f7ba8b1b712402b80fdcd031ff3ec3f4246 与已发布清单摘要一致。postrelease Pages workflow 52013284362 的构建 160820404567 与部署 160820493168 成功，均实际 checkout 同基线，artifact 17937196804 与部署目标精确一致，部署报告成功；实际网站核验另由发布流程完成，不等于本候选功能发布。

仅新增核心/schema 与四个合成主用例，无场景 UI/翻译/任务或生产集成；候选不作为可用产品功能合并。测试：纯 Python 所有严格合法枚举/独立字段/闭合结果和反例；模拟固定 helper 调用、所有错误、owner 与不泄露；实际通用 helper 在假 subprocess.TimeoutExpired 下的遮蔽；Windows 实际 PowerShell AST 只解析固定模块限定命令参数及第二行哨兵、分离 MMI CIM 值和假读取器（合成枚举、独立存在的 null/缺失/错误类型、类/命名空间/精确服务名、空/多条/无效/错误及调用次数）。生产提供程序委托未包含在执行 fixture，禁止真实 WMI/服务查询或网络操作。仅非 Windows 原生合成项可跳过；正式 Windows 必须有 PowerShell且零跳过。更新当前 HANDOFF 静态预计总数 1277 主用例、192 子测试、各 2691 键；当前未执行正式 CI，须独立审核及全门禁，不能宣称真实服务状态、提供程序兼容性或可用产品入口。历史 8/15 动作覆盖非本次验证。

V1 源码独立审核未执行实际测试或远程，核心范围/固定本机参数/状态与配置独立/隐私和原生合成计划获审核通过；另一个独立审核提出对象适配/扩展成员遮蔽的窄 HOLD。V2 仅强化原有严格 CLR/CIM 身份和原生成员读取，依据 [Windows PowerShell 5.1 PSBase 对象视图](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.core/about/about_intrinsic_members?view=powershell-5.1)：先验证实际 CimInstance 且 PSBase.GetType() 恰为 CimInstance，使用 PSBase.CimSystemProperties、其原始 ClassName/Namespace 和 PSBase.CimInstanceProperties，CimProperty 实际 CLR 类型可赋值给 CimProperty 基类、原始 CimType String 与原始 Value 的实际 CLR String 类型核对；不用适配/扩展的同名伪元数据或属性值，不读取其他真实成员。规范化命名空间仅对已经核实的原始字符串执行。其余固定本机模块限定命令/参数/哨兵/错误隔离、状态与模式枚举、闭合 wire、无写入/网络/持久化/推断等与 V1 不变。

原四主用例数量不变，原生合成 fixture 的真实类型见证改用 PSBase；在分离的 MMI 对象中添加与 CimInstanceProperties、CimSystemProperties、GetType 同名的实际 CIM 字符串字段，见证字段存在，正例仍投影真实基对象字段，错误服务名/错误类和命名空间仍拒绝。另构造拥有真实有效样貌的属性集合/元数据伪 PSCustomObject，并插入 CimInstance 的 ETS 类型名称，证明类型名不能替代 CLR 身份。对于普通适配访问器是否暴露同名碰撞，仅报告固定 EXPOSED 或 BASE_PRECEDENCE（取决于实际 Windows PowerShell MMI adapter），两者均必须通过同一原基对象正负投影断言；不能把 BASE_PRECEDENCE 声称为已观察到遮蔽。所有分离合成字段、确切原生类型及假读取器，生产模块限定委托未包含在执行 fixture，不执行任何真实提供程序。当前仍源码候选，独立复核与正式 Windows 1277 主用例、192 子测试、各 2691 键、零跳过及全门禁待核实，不合并或发布核心孤立候选。

#365 V2 第一次 formal Windows PR 52014443361/job160824109675 失败，head `86b58194d6c1ad6f8d7a3752244a3e36a683323f`，实际 checkout `9e99c3ee12d24f700d06b98071175d7b6c564b54`，精确树 `702566a99cf8e2a2d7bdc2d6b7fd7a91cdd7c52d`，父提交 `060eb373445f8b7101276ab5d618133f7a42a6a2` 与 V2 head。实际 1276 passed、1 failed、281 warnings、192 subtests、零跳过，312.36 秒；唯一失败是 `tests/test_dhcp_client_service.py::test_windows_synthetic_projection_and_exact_command_ast` 的分离 MMI fixture 首个组合 Base identity witness（已完成此前 PowerShell AST，未到后续投影/碰撞标记）。不推断实际提供程序失败或兼容性；一致性、i18n、隐私、站点、字节编译未执行，整次 HOLD，未合并。

一次独立隔离诊断 run52015632029/job160827903475，实际 checkout `99de8fb0a427b9f38b3a3b40e3eadd35a63d9d01`，精确树 `140f74e0efaba92841de29ff34ce5c4933a87ddd`，唯一父 V2 head，严格原产品核心/测试和两条诊断新增路径不变见证通过，诊断-only 工作流成功。复制原 V2 detached New-Row 仅一组合成行，实际 48 条固定标记名称/顺序与预期完全一致：44 probes 38 TRUE、6 FALSE、0 ERROR。六个 FALSE 为 ROW_PSBASE_GETTYPE、SYSTEM_PSBASE_CLASS_STRING、SYSTEM_PSBASE_NS_STRING、STRING_LITERAL_PSBASE_GETTYPE、NAME_PSBASE_PROPERTY_CLR_TYPE、NAME_PSBASE_VALUE_CLR_STRING；实际 CimInstance sealed、row -is CimInstance、直接和 BaseObject/CLR type、PSBase 原始元数据/集合/属性/CimType/值访问及 PSBase.Replace 全为 TRUE，诊断反射 getter 也均 TRUE。由此定位组合 witness 失败为 PSBase.GetType() 比较得到对象视图而非真实预期 CLR 类型，非原始成员不存在；诊断仅分离 MMI，不证明真实 WMI 兼容或产品通过，没有 WMI/服务/网络查询。诊断分支不合并，不在生产使用反射。

V3 窄修正：保持 V2 PSBase 的原始元数据、属性集合、CimProperty 原始 CimType/Value 和原始命名空间字符串 Replace 读取、固定精确本机命令及参数，不从适配成员取身份/字段。以实际 PowerShell -is/-isnot 区分封闭 CLR CimInstance 和 String（sealed CLR 类型，拒绝伪 ETS 名称），CimProperty 实际 CLR 可赋值类型仍严格要求；移除仅已被实际诊断证明失败的 PSBase.GetType 比较，不用反射、字符串强制转换或非标准回退。合成测试原四主用例继续保留原生 PowerShell AST、原真实类型/属性和值见证改为 -is 与实际枚举类型/值、sealed 类型见证、V2 分离 MMI 同名字段碰撞正负、伪 PSCustomObject/ETS 类型名反例和固定适配暴露标记（EXPOSED/BASE_PRECEDENCE，仅在实际暴露时宣称），生产委托始终未包含在执行 fixture。其余字段/范围/错误/隐私/无写入/无网络等原样保持，无新测试数、翻译、UI 或功能集成，正式 Windows 1277 主用例、192 子测试、各 2691 键、零跳过和全门禁待独立复核、运行；V3 当时尚未测试，不合并孤立核心或发布。

#365 V3 第一次 formal Windows PR 52016351197/job160830186628 成功，head `30619ca13e4cadf7b0d1f5a04cb2c7a59b70486e`，实际 checkout `1cda12080703d4a7a6ec8eb445eb90e8c6243863`，精确树 `e0663abd3e4d43de6dda8b6fa4374c1315daef96`，父提交 `060eb373445f8b7101276ab5d618133f7a42a6a2` 与 V3 head。1277 passed、281 warnings、192 subtests、零跳过，317.50 秒，各语言 2691 键及一致性、i18n、隐私、站点、字节编译全部成功。实际 PowerShell AST 与分离合成 MMI fixture 正反例、封闭 CLR 类型/原始成员/枚举值、碰撞字段和伪 ETS 类型、含有固定允许值的适配暴露标记和合成投影 PASS 标记的断言均通过；pytest -q 未单独输出 EXPOSED 或 BASE_PRECEDENCE 的实际值，不声称实际观察到普通 accessor 遮蔽。生产提供程序委托未包含在执行 fixture，未执行真实服务查询、网络或系统写入；核心仍暂不单独合并，不是可用产品入口或实际提供程序兼容性证明。

V4 界面集成在上述精确 V3 head 上，仅增加固定结果的本地化显示与独立场景页“DHCP Client 服务（只读状态和配置启动模式）”面板，位于现有 DNS Client 服务面板之后；保留 V3 原始 PowerShell 投影、模块限定命令、固定范围、CLR 类型、wire、helper/错误边界和四合成主测试，既有核心读取代码从 _PROJECT_PS 起原样，仅导入 i18n 与追加状态/详情格式函数。无用户输入、无自动读取（启动、切换场景或语言均不发起），只有用户显式读取按钮；显示固定当前服务状态和配置启动模式独立报告值，零行/多行/不可用/未确认结果独立，观测部分或全部未确认与确切已知独立，不显示原始服务、账号、依赖、路径、进程、网卡、IP、租约或错误，不保存到设置、日志、报告或导出，不增加评分、修复动作或自动修复建议。固定明确“丢弃读取/Discard read”按钮（丢弃不是停止服务），等待原本地读取排空，清除、关闭及晚发结果以 owner 身份和有效性隔离；共享 runner 保留 busy/其他任务，重译/渲染同步回调、模态和 stale owner 均不重新发起或覆盖结果。不启动、停止、重启或修改任何服务或设置，不发起 DHCP 流量、释放/续租或网络探测。运行中不证明功能健康，已停止/禁用不证明故障，配置模式独立于运行状态，不读取延迟/触发启动、依赖或实际策略，不推断服务不存在（零行）、服务器、租约、地址、路由或互联网，受管理设备咨询 IT 核实预期配置。

新增 37 个双语键、五个 Qt 主测试：真实 MainWindow 1080×700 双语正常/放大字体及人工溢出下原生按钮真实自然尺寸、独立自然 HFW 与完整滚动、570×460/420×300 模态详情及所有显示状态值/配置组合；实际共享 runner 显式键盘读取、禁止重复、清除和丢弃排空、旧 owner/错误 owner、关闭；模态同步 reentry 保留 DNS 缓存、DNS 注册、本机监听、报告三格式和设置审计；重译/渲染同步回调及读取开始前失效；独立 813×700 双语 1.0/1.4/1.6 倍样式字体即时无横向滚动、810×700/570×700 及新控制完整文本和滚动可达。原 #358 所有原生按钮/卡片、恢复前后门禁逐字保留，额外明确验证新增 DHCP 面板在同一 scroll surface 直系唯一、紧随现有 DNS Client 面板，其四个原生按钮顺序与同一全局自然尺寸/文本矩形/滚动门禁实际包含关系。所有提供程序和网络调用模拟或禁止；这些是离屏 Qt 合成样式/数据，不等同于实际系统 DPI、真实服务或网络验证。当时预计 1282 主用例、192 子测试、各 2728 键、零跳过，正式 Windows 全门禁及独立审核待完成，未修改版本/发布、未合并或部署。本地核心孤立版本不得单独合并。历史动作覆盖 8/15 非本次验证。

### 2026-12-27 DHCP Client 服务只读观察（#365 V4 完整集成已合并，v1.7.70 元数据候选）

#365 V4 完整 UI 集成第一次 formal Windows PR 52017688202/job160834467139 成功，head `165b30bfce249fad74f6feb5105bb32626d7bd62`，实际 checkout `75ae95f717e855c1317d131fd0ad5096867a98e5`，精确树 `4320e6cd867cb34c0e9c6808b5bed6021251a973`，父提交 `060eb373445f8b7101276ab5d618133f7a42a6a2` 与上述 V4 head。1282 passed、302 warnings、192 subtests、零跳过，346.37 秒，两语言各 2728 键，一致性、i18n 无缺失/重复、隐私、站点及字节编译全部通过。原 V3 四核心合成/模拟用例保持，分离 MMI 原始 CLR/属性/类型/名称、适配碰撞与伪 ETS negatives 及允许标记断言通过；pytest -q 未显示实际 EXPOSED/BASE_PRECEDENCE 分支，不宣称已观察普通适配 accessor 遮蔽。新增五实际 Qt 主用例、双语正常/放大字体、固定现场控件尺寸及全部四原生按钮被原 #358 全局几何门禁明确覆盖、恢复前后回归、显式读取/丢弃排空、旧 owner/其他任务/设置/三种报告隔离均通过。没有执行真实服务提供程序或任何 DHCP 事务，合成/离屏测试不证明真实提供程序兼容性、服务健康、租约或网络现实状态及所有系统 DPI。

#365 仅完整 UI 集成 V4 squash 合并主分支 `acd6cf8a394fdae6d59165f015ba484dcf9fef3d`，同精确树，唯一父 `060eb373445f8b7101276ab5d618133f7a42a6a2`。第一次 postmerge Windows CI 52018582454/job160837333509 成功，实际 checkout 同一主分支提交，1282 passed、302 warnings、192 subtests、零跳过，341.47 秒，各语言 2728 键，全部一致性、i18n、隐私、站点及字节编译门禁成功。明确本机固定 DHCP Client 服务的报告时点状态与配置启动模式仅作为辅助观察；无输入、用户主动读取、无自动读取，无依赖、服务控制、原始数据、持久化、报告/导出、评分或自动修复建议，不发起 DHCP 流量、释放/续租、网络探测或系统写入。未返回匹配行不证明服务不存在；状态或模式不证明服务器、租约、实际地址、路由、互联网可达、故障，丢弃读取不停止服务。v1.7.70 仅准备标准 12 路径元数据，旧更新清单结构保留，正式发布/三标准资产/SHA256SUMS/Pages 实际部署仍须独立核验，不把候选元数据当作公开发布。最后已经独立核实正式版是 v1.7.69；旧孤立诊断/核心候选不单独合并。历史覆盖 8/15 不是本次原生系统验证。

### 2026-12-27 IPv4 私网邻居缓存只读观察（孤立核心 V1 候选，未集成界面）

v1.7.70 正式公开版本：最终主分支 `ce3ab788f0db8ffdd8874298ffd7fab0e0517d8a`、树 `d7c60c17dbd8288eca1c1cde0c1bced73fc1547e`，Windows 主 CI 52020658714/job160844006886 实际 1282 passed、302 warnings、192 subtests、零跳过、302.07 秒，两语言各 2728 键及全部门禁。标签创建 52021501158，正式 Release 52021697544/job160847369133 实际标签 checkout 同一提交、1282 主用例/192 子测试/零跳过、338.65 秒，各 2728 键；公开稳定 release498956219，三项标准资产及独立校验清单核实。发布后 Pages 52022636133（build160850296642、deploy160850387837）同一提交成功，独立 HTTPS 核验中英下载页与旧格式 latest.json 实际 Git blob 唯一吻合，版本 1.7.70，各页正式链接完整；已发送正式版消息。没有下载或执行发行二进制。

用户遇到 VPN、多网卡、虚拟机与私网主机通信异常，已有路由指向与 IPv6 默认邻居观察，但两者不读取用户指定私网 IPv4 与明确选择网卡的缓存状态。微软文档：[Get-NetNeighbor](https://learn.microsoft.com/en-us/powershell/module/nettcpip/get-netneighbor?view=windowsserver2025-ps)、[MSFT_NetNeighbor](https://learn.microsoft.com/en-us/windows/win32/fwp/wmi/nettcpipprov/msft-netneighbor)、[ARP 缓存行为](https://learn.microsoft.com/en-us/troubleshoot/windows-server/networking/address-resolution-protocol-arp-caching-behavior)。现象实例（非流行率、非病因证明）：[Amnezia #2581](https://github.com/amnezia-vpn/amnezia-client/issues/2581)、[Microsoft Q&A 私网虚拟机](https://learn.microsoft.com/en-gb/answers/questions/6019324/virtual-machine-connectivity-issues-arp-and-mac-ad)、[Windows 11 主机通信](https://learn.microsoft.com/en-us/answers/questions/4018280/windows-11-home-ping-and-ssh-works-after-reboot-th)。没有复制第三方代码，也不检查来宾系统路径。

孤立 `core/ipv4_neighbor_cache.py` 拟接受精确 RFC1918 ASCII 规范 IPv4（不根据后缀猜测广播/网络地址，不支持 IPv6 或公共地址）及调用方明确选择的规范正整数网卡索引 1..4294967294；只有用户显式操作时才可调用（界面尚无）。Python、PowerShell 双重校验；固定本机默认 compartment、ActiveStore、IPv4、接口索引、精确目标、5 秒子进程等待、2 行哨兵检测歧义，并不保证提供程序内部工作或捕获内存上限。没有默认/自动选接口、枚举、实际查询、远程、回退、重试、路由或活动 ARP/网络探测、刷新/清理、服务或其他系统写入。接口索引可能变化或被重新使用，时点报告不证明永久接口身份、目标是否本地链路/广播、路径、网络可达、MAC 正确/冲突、设备状态、来宾路径、故障或互联网。未返回匹配行、重复、不可读、身份格式错误、已观察但状态未知分别独立；某个状态（包括 Reachable）仅为 Windows 报告的邻居缓存状态，不是连通性或安全性证明，不据此自动建议修复。

严格真实 sealed CimInstance、PSBase 原始类/命名空间、CimProperty、CimType 与实际 CLR 类型，固定默认范围身份 AddressFamily UInt16=2、Store UInt8=1、InterfaceIndex UInt32 等于选择值、IPAddress String 与规范输入逐字符相等；只有 State UInt8 的 0..6 映射 Unreachable/Incomplete/Probe/Delay/Stale/Reachable/Permanent，缺失/错误/其他值为 unknown。不返回原始 IP/索引/MAC/网卡名/记录/输出/错误或任何其他属性；调用方 owner 独立，不进入报告、导出、评分或持久化。256 字符是捕获后 JSON 解析接受上限，不是进程输出内存上限；闭合 schema、重复键、非有限常量、过长或异常均拒绝。Windows 命令审计可能记录用户明确输入，应用不保存。四项新增测试覆盖精确输入与闭合状态、固定调用与 owner/隐私、实际 helper 的合成超时，以及 Windows PS AST 固定命令和脱离提供程序的 MMI 合成对象（含碰撞/伪 ETS 等）；后者不执行原生命令，没有读取真实邻居缓存。基础测试和旧门禁不改变，预期 1286 主用例、192 子测试、各语言 2728 键、零跳过，以实际正式 Windows 全门禁及独立审查为准；当前源码未单独合并、未执行测试、未连接实际提供程序、未集成 UI、未修改版本或发布。核心不得单独合并主分支。

### 2026-12-27 IPv4 私网邻居缓存只读观察（#367 核心 V1 已过正式 CI，完整 UI V2 候选）

#367 核心 V1 首次正式 Windows PR 52024357935/job160855774155 成功，head `82cc55dd7db9949bac9b62b98162d8ca6eea5e14`，实际 checkout `efc5ef282e9a37b242c276034ae8df34c35923ed`，精确树 `165445f64eb12c8536b5a09e97e1b13785a7734b`，父提交 `ce3ab788f0db8ffdd8874298ffd7fab0e0517d8a` 与上述 V1 head。1286 passed、302 warnings、192 subtests、零跳过，342.79 秒，两语言各 2728 键，一致性、i18n 无缺失/重复、隐私、站点、字节编译全部通过。四核心合成/模拟用例及固定 AST provider 隔离均通过，pytest -q 未展示 EXPOSED/BASE_PRECEDENCE 分支实际值，不宣称已观测普通适配 accessor 遮蔽。没有执行真实邻居提供程序，不声明真实兼容性或网络状态。孤立核心不单独合并主分支。

完整 UI V2 基于上述精确核心，仅增加场景面板、主窗口独立 owner 入口、双语文案及测试/README/HANDOFF，不动核心、已有路由提示、IPv6 默认邻居、DNS/DHCP 观察、其他诊断或系统写入。分别明确输入规范私网 IPv4 与用户所选当前接口索引，不默认、不枚举或主动关联路由结果；可参考微软 [Get-NetIPInterface](https://learn.microsoft.com/powershell/module/nettcpip/get-netipinterface)，本应用不执行该查询。各字段整段贴入校验、不截断有效前缀、不支持拖放、上下文菜单或撤销重放；对两字段编辑（含 ABA）、同步重入及整段贴入/清除过程中重填重新准入，统一使旧结果无效且禁止未完成贴入或清除过程中的新读取。不把当前字段或之前选择作为新的默认值。用户显式读取（非自动），独占现有 runner；关闭、丢弃、过期 owner、错误任务及并发请求不采纳旧结果，不提前释放仍运行读取；清除两个输入字段与结果，不持久化或进入报告、导出、评分、自动建议。停止丢弃不保证结束原生提供程序。界面状态明确区分无匹配项、多项、不可读取、格式未确认、匹配但报告状态未知；详情只呈现七个已知状态及未知，不显示原始身份/记录。仅 Windows 报告的一个时点状态，即使 Reachable 也不是设备可达、MAC 正确、子网/广播、路由、来宾/VPN 路径、故障或实际互联网连通性证明；不读取链路层地址字段、不主动 ARP、发包、清缓存或改设置，不据此推荐修复。Windows 命令审计可能记录两项输入，应用不保存。

五新增实际 Qt 主用例拟覆盖两输入整段校验、独立 owner/输入/ABA/关闭/取消与清除和粘贴同步重入、详情各枚举与双语/正常与放大字体/窄窗几何、阻断跨任务并发和隔离三种报告/另行 DNS/DHCP/路由等面板、读取调用完全模拟且所有进程/网络调用禁止。原 #358 全局恢复前后几何门禁增加独立新面板四原生动作与两个输入的物理归属断言，其余原始门禁不减。预计 1291 主用例、192 子测试、各 2763 键、零跳过；正式完整 Windows CI、独立审核和所有合并/发行仍待，未宣称实际 Qt 或 Windows 原生提供程序结果，未修改版本或公开发布。当前实际公开版本仍为已独立核实的 v1.7.70。

### 2026-12-27 SMB 指引自有最小高度修正（正式 v1.7.71 元数据暂停，产品源码候选）

实际 #367 IPv4 邻居缓存完整 UI V2 Windows PR 52025619808/job160859797625 attempt1 成功，head `82575985458b28fccd8ed888e99510b1ca6921cb`，实际 checkout `37bdacac17322f931ae03ed7c8f1d36f99f4e63f`，树 `4902f910398b59127fecaac14b57d1919fef5526`，父 `ce3ab788f0db8ffdd8874298ffd7fab0e0517d8a` 与 V2 head。1291 passed、323 warnings、192 subtests、零跳过、378.65 秒，每语言 2763 键；一致性、i18n、隐私、站点及字节编译全部通过。完整集成 squash 至产品主分支 `f6f2e9a0ae93dc7cc618b71088053b6e27af403e`，同树、唯一父 ce3ab788；首次产品主分支 CI 52026537233/job160862725182 attempt1 同一提交 1291 主用例、323 warnings、192 子测试、零跳过、355.59 秒、各 2763 键及全部门禁通过。未实际读邻居提供程序或网络，不能证明真实提供程序兼容性、系统缓存或连通性。当前实际公开正式版仍 v1.7.70。

另行 v1.7.71 元数据 #368 head `72f050b37b5f0dc4d953406417ab168a64b5c38c`、实际 Windows PR 52027775463/job160866682111 checkout `0bed25269ceba76ce6c4da92b9c27e9b1c723259` 树 `143f00a18e4079d478d62200788ed124054d1739`，父 f6f2e9a0 与上述元数据 head，1 failed、1290 passed、323 warnings、192 subtests、373.61 秒，因既有 `tests/test_smb_client_policy.py::test_actual_main_min_window_both_locales_overflow_safe_no_probes` 失败，后续门禁未运行；初次中文转英文（行 327）、原行 321 hint 顶点 (23,-116) 超出 813×487 viewport；原最小高度等于自身 HFW 的断言通过，不能判定根因。元数据无此面板代码或测试变更，未合并、打标签、发布或部署，也不绕过原断言。

独立诊断一次 52029173204/job160871199661 成功，实际 checkout `b7dac3c364d81def5c73fde63bfd60e615405b2a`、树 `ac68d6ee6337ae69091e09d5917e6154033d85a8`、唯一父上述 #368 head，scope PASS，固定合成隔离测试 1 passed、3 warnings、2.41 秒。原中文与英文首次定位均 PASS，英文宽 759、最小高度/自身 HFW/实际高度均 223，viewport 813×487，实际顶部214、底部436，后续两相同样本稳定、计时器未活动、水平溢出0；相同字体/样式/布局策略且无已设最小高度的独立 QLabel 以同宽 759 得自然 HFW 148，实际自有最小高度多75；原宽重建与稳定测量均 inflation TRUE，测量不改原始 geometry。中文宽520高103。诊断未复现原 y=-116，不能证明此次过大最小高度是原失败唯一或直接原因，但已独立确认真实的自有最小高度膨胀，故修产品不放宽测试。中心重新定位未执行、无真实提供程序/网络、诊断成功不是产品接受，独立新鲜 Qt 上下文不等同此前完整套件。#368 保持 HOLD。

最小产品修正仅将实际 SMB 指引 label 接入已用于 WLAN、WPAD 等面板的自有最小高度释放与缓存失效实现（旧 `_WlanHistoryResultLabel` 的算法原样重用）。其宽度/文案/字体样式 revision 签名不变则不重复写；仅当当前 minimumHeight 等于自身上次设置值时释放为0、重置同样 wordWrap 以刷新 QLabel 缓存、计算该实际宽度的自然 HFW，最后恢复有效最小高度；外部所有者另设的最小高度不清除。不修改 SMB 文案、命令、网络、防护设置、其他面板或共享布局，不移动或裁剪控件。原 SMB MainWindow 最小尺寸、滚动顶/底、正常与放大字体、双语及强制横向溢出、读/取消/关闭等所有断言保留，另增加独立 min0 自然 HFW 证据；一项新的实际 Qt 场景测试预期验证相同英文内容窄→宽时自有高度必须随自然高度缩小、语言与字体复原、外部最小高度保留及无自动读取、无真实进程或网络。预期 1292 主用例、192 子测试、各语言 2763 键、零跳过；源候选、双审、正式产品 PR 全 Windows 门禁及合并后全门禁、之后重新基于新主分支准备元数据、独立正式 CI 与实际资产和 Pages 部署均必须完成，未运行上述产品候选，未改版本、未发布。不得以原诊断替代正式产品验收。

### 2026-12-27 SMB 指引自有最小高度修正（#369 V1 已合并，v1.7.71 元数据 V2 候选）

#369 最小 SMB 产品修正正式 Windows PR 52029932754/job160873678141 attempt1 成功，head `78aa5e57a7074a129a21dee0c71bb11f1720c4e2`，实际 checkout `9703ba3e012226a7635a6b7fdd6fe3d472550db0`，精确树 `7085d5e61f0905f78bc0fcc8ccc861f9420fda00`，父 `f6f2e9a0ae93dc7cc618b71088053b6e27af403e` 与上述 head。1292 passed、323 warnings、192 subtests、零跳过、376.65 秒，各语言 2763 键及一致性、i18n 无缺失/重复、隐私、站点、字节编译全部门禁成功。原 SMB 主窗最小尺寸、自然换行、滚动顶/底、双语、放大字体、强制横向溢出、读/取消/关闭及原全局恢复前后几何断言全保留且通过；独立 min0 QLabel 自然高度和新增实际 Qt 窄窗扩大时同文案的自有最小高度随自然高度缩小、两语言/字体复原及外部最小高度保留验证通过。正式测试不改变原诊断：曾独立证实 SMB 自有最小高度膨胀 75 像素，而旧 #368 的 y=-116 未在隔离诊断复现，不声明膨胀为该失败的直接或唯一原因。没有修改 SMB 文案、查询、网络、防护建议或其他面板，不调用真实邻居/SMB 提供程序，不证明真实网络、设备状态或全部系统 DPI。

#369 squash 合并产品主分支 `12d3a33f6d93344c3102fa201127755a64b703b1`，同精确树，唯一父 `f6f2e9a0ae93dc7cc618b71088053b6e27af403e`。首次 postmerge Windows CI 52030817751/job160876589624 attempt1 成功，实际 checkout 同主分支提交，1292 passed、323 warnings、192 subtests、零跳过、376.29 秒，各语言 2763 键，所有一致性、i18n、隐私、站点及字节编译门禁成功。重新基于该确定主分支准备 v1.7.71 标准 12 路径元数据 V2，补充 SMB 指引尺寸变化后多余自有最小高度修正，保留原 IPv4 邻居只读手动双输入、时点缓存状态与所有网络/隐私/修复限制、旧更新清单五字段和三标准资产链接。当前公开发行仍 v1.7.70；2026-12-27 UTC 独立只读复核 v1.7.71 标签与 Release 均 404、latest v1.7.70。旧 #368 元数据候选不合并、不强制改写，新的独立元数据正式 PR 与合并 CI、标签、发布资产、SHA256SUMS、Pages 实际部署均须重新核验；不把源码或测试通过当作正式发布。历史 8/15 动作覆盖不是本次原生系统验证。

### 2026-12-27 RSC 配置与运行状态只读观察（孤立核心 V1 候选，未集成界面）

v1.7.71 正式公开版本：最终主分支 `01885ff24f0681a3601425816db14015074fb1ea`、树 `d3acb1844b9d0d45ed8859c9d6fb623fb01ecd2d`，正式主 CI 52033049151/job160883851057 attempt1 实际 1292 passed、323 warnings、192 subtests、零跳过、367.70 秒，各语言 2763 键及全部门禁。标签工作流 52034874488 成功，实际轻量标签 v1.7.71 指向同主分支；正式 Release 52035099898/job160890543467 attempt1 实际同标签 checkout、1292 主用例、323 warnings、192 子测试、零跳过、366.62 秒，各 2763 键及全部门禁；公开稳定 release499042439，三项标准资产及独立重建校验清单精确吻合。发布后 Pages 52036012979（build160893509766、deploy160893610097）实际同一提交与 artifact17946655900 成功，01:09:34 UTC 报告部署成功；独立实际 HTTPS 中英文页与旧格式 latest.json 精确对应源码 Git blob，版本 1.7.71、三类正式链接完整，已发送正式版消息。没有下载或执行发行二进制。原 #368 元数据候选已关闭未合并，后续 #370 新元数据正式门禁并合并，#369 SMB 修正独立确证，不重写旧失败历史。

真实痛点来源：Windows/VPN 或虚拟机宿主下载很慢但上传正常，现有全局 TCP 检查 RSS/自动调节/ECN/时间戳及网卡速率、两次错误/丢弃计数、供电配置观察，未区分逐 RSC 返回记录中 IPv4/IPv6 配置与运行状态。微软 [Get-NetAdapterRsc](https://learn.microsoft.com/en-us/powershell/module/netadapter/get-netadapterrsc?view=windowsserver2025-ps) 描述默认本机可见 RSC-capable 网卡范围；[MSFT_NetAdapterRscSettingData](https://learn.microsoft.com/en-us/windows/win32/fwp/wmi/netadaptercimprov/msft-netadapterrscsettingdata) 类精确 Root/StandardCimv2，四字段为 Boolean；该类要求表仍标注 Minimum supported client: None supported，故 Windows 客户端真实兼容性未知、不可声称 Windows 10/11 一定可用。[微软 NIC 指南](https://learn.microsoft.com/en-us/windows-server/networking/technologies/network-subsystem/net-sub-choose-nic) 表明 RSC 有降低处理开销的用途而且工作负载/虚拟化场景有差异；[SonicWall 特定旧构建 GVC 分流慢速 KB](https://www.sonicwall.com/ja-jp/support/knowledge-base/kA1VN0000000LHO0A2) 与 [Broadcom Windows VM 配置组合案例](https://knowledge.broadcom.com/external/article/329062) 是具体情境，不是通用禁用依据。近期用户现象（非流行率/因果证明）：[Windows 11 VPN 下载明显变慢，2026-09-29](https://learn.microsoft.com/en-us/answers/questions/6019687/how-to-fix-decreased-internet-speed-when-connected) 仅有人建议查看 RSC，未验证解决；[VirtualBox 桥接症状 2026-08 用户反馈](https://github.com/VirtualBox/virtualbox/issues/200#issuecomment-5300750731) 与 [2026-12-18 不改善的反例](https://github.com/VirtualBox/virtualbox/issues/200#issuecomment-7849520827) 均为个案，不证明 RSC 导致其他机器故障或可由 LanPulse 修复。只借鉴观察配置与运行状态，未复制第三方代码。

孤立 `core/adapter_rsc_status.py`：无输入且未来仅明确用户读取动作可调用，界面尚无。固定本机默认 `NetAdapter\Get-NetAdapterRsc -Name '*'`，星号为固定文档示例范围（非用户通配符）；不 IncludeHidden、不远程，不保证所有网卡、物理网卡、当前使用网卡、虚拟/来宾路径或提供程序内部工作。5 秒子进程等待、256 返回记录接受上限，第257项为超限哨兵，不显示部分结果；512 字符仅捕获后的 JSON 解析接受上限，不是进程输出内存上限。严格实际 sealed CimInstance、PSBase 原始 CimSystemProperties 的类/命名空间和真实 CimProperty/CimType.Boolean/CLR bool，拒绝身份或集合错误。仅对 IPv4Enabled、IPv4OperationalState、IPv6Enabled、IPv6OperationalState 四标志各自精确 yes/no/unknown（缺失、null、非实际 bool/错误类型独立 unknown），IPv4 与 IPv6 各 3×3 配置 yes/no/unknown × 报告运行 yes/no/unknown 矩阵，固定行优先顺序，两矩阵各九个非负整数之和等于实际接收记录数；包括部分未知、组合矛盾或重复返回行，不凭此去重/关联/猜测原因。只显示返回记录计数，不代表独立网卡数量；空、超限、不读/不可用、返回身份不符合固定类型或类/命名空间、格式未确认各区分，无真实客户端支持结论，空不代表不支持/缺失。

不访问或返回网卡身份、名称、MAC、硬件能力、FailureReason、原始记录/错误，不读取/保存用户数据、设置/报告/导出/评分或自动建议，不发送探测包、不启停卸载、无任何系统或网络写入、远程或回退重试。配置和报告运行状态不等于实际某流的卸载、网速、CPU瓶颈、VPN/来宾路径或故障，不自动启用/禁用 RSC 或其他卸载/转发/防护。闭合 JSON schema、重复键、非有限常量、超长/异常拒绝。四新增测试拟验证所有矩阵单元与部分未知/总数边界、精确固定调用和 owner/隐私、实际 helper 合成超时、Windows PowerShell AST 和脱离提供程序的 MMI 真实类型/布尔值/错类/命名空间/碰撞/伪 ETS/边界257及模拟读，不执行真实 cmdlet。预期完整正式 Windows 1296 主用例、192 子测试、各语言 2763 键、零跳过，独立审核及全部门禁尚待；当前候选未集成 UI、未合并、未改版本、未运行测试，不得孤立核心单独合并主分支。

### 2026-12-27 RSC 配置与运行状态只读观察（#371 核心 V1 已过正式 CI，完整 UI V2 候选）

#371 RSC 核心 V1 第一次 formal Windows PR 52037126807/job160897095282 attempt1 成功，head `c22dafe183b3ac79faa46318746509b15c8bdc65`，实际 checkout `92dddcc88dd312a07d5fcff1e951b3f42a445d5c`，精确树 `b7a649e06144e26d81d03f01f7bf4ce0b6b1b8f7`，父 `01885ff24f0681a3601425816db14015074fb1ea` 与上述 V1 head。1296 passed、323 warnings、192 subtests、零跳过，369.38 秒，两语言各 2763 键，一致性、i18n 无缺失/重复、隐私、站点及字节编译全部成功。四核心用例实际通过（严格矩阵及闭合 JSON、固定调用/owner/隐私、合成超时、实际 Windows PS AST 与分离 MMI 身份/四真实 bool/碰撞/伪 ETS/256和257边界及注入模拟读取）；pytest -q 未显示 EXPOSED/BASE_PRECEDENCE 分支实际值，不宣称普通适配 accessor 遮蔽实测。未执行真实 RSC cmdlet 或读取实际提供程序，客户端兼容性、实际 RSC/网络状态不可推断，孤立核心不单独合并主分支。

完整 UI V2 基于精确核心，不改变其任何字节或提供程序范围。场景页网卡供电观察后新增独立 RSC 只读面板，无输入、用户显式点击读取，不自动读取、不从其他场景触发。四短原生按钮（读取、停止丢弃、详情、清除）、独立 owner 与共享 runner 独占准入、实际任务排空前保持所有权、同步渲染/详情重入检查、异常结果未确认、关闭/清除/取消时丢弃旧结果、语言切换保留有效结果，不自动重新读取。主面板与可滚动详情按返回空/超限/不可用/返回对象身份不符合预期/格式未确认/已返回记录分开；仅在有效已返回结果提供总记录数与 IPv4、IPv6 TCP 各自完整九格的垂直列表（配置是/否/未确认 × 报告运行是/否/未确认，固定行优先，含零、部分未知及异常组合），不用水平宽表、不隐藏任何单元。各语义是返回记录数而非独立网卡，未确认不等于否，空/不可用不证明不存在或不支持。只显示固定状态计数，无网卡身份或名称、原始记录/原因/错误，不保存至设置、日志、三类报告或导出，不改评分或自动建议；不主动发包或读流量、不改设置/卸载/转发/防护。配置和 Windows 报告运行状态是独立的时点信息，不代表真实流量卸载、所用网卡、网速、CPU瓶颈、VPN/来宾路径、故障或实际客户端提供程序兼容性；不据此启停 RSC 或修复。停止丢弃只丢弃结果，系统提供程序可能继续。

五新增实际 Windows 离屏 Qt 主用例预期：双语独立验证两族 9×9 合计所有单元组合及零/部分未知/异常结果，18 单元与全部说明/原生按钮在实际主窗、正常和放大字体、强制横向溢出及 570×460/420×300 滚动详情完整文本自然 HFW 与可达；用户实际按键读取与 owner 旧值/异任务/停止/清除/关闭和排空、同步渲染及 modal 重入、语言切换与 DNS/DHCP/邻居等面板和三格式报告/设置隔离；独立场景 813×700（1.0/1.4/1.6 样式字体倍数）、810×700、570×700 全动作自然几何、原 #358 全局恢复前后检查增加新面板四按钮准确物理归属，其余既有 SMB/滚动及全部门禁不减。所有真实进程/网络提供程序调用禁止，读取仅模拟。预计 1301 主用例、192 子测试、各语言 2792 键、零跳过，以实际独立审核与正式完整 Windows CI 为准。当前完整 UI 候选未合并/未测试/未改版本/未发布，v1.7.71 是已独立核验的正式公开版本。

### 2026-12-27 RSC 配置与运行状态只读观察（#371 完整 UI V2 已合并，v1.7.72 元数据候选）

#371 V2 完整 UI 第一次 formal Windows PR 52038301842/job160900867009 attempt1 成功，head `0b9030425852ee903008ff3259b51b250439a8b9`，实际 checkout `19de6e640a8a5ca3cf2776a311240d5ca9ea72ae`，精确树 `ddae211b1edbf3cf3d0349a6fcec5c6efd6f3b8b`，父 `01885ff24f0681a3601425816db14015074fb1ea` 与上述 V2 head。1301 passed、345 warnings、192 subtests、零跳过、391.13 秒，两语言各 2792 键，一致性、i18n 无缺失/重复、隐私、站点及字节编译全部成功。原 V1 四合成/模拟核心用例实际通过，包含固定 PS AST、分离 MMI 原始类型与四字段/矩阵、碰撞及伪 ETS 反例（pytest -q 未输出 EXPOSED/BASE_PRECEDENCE 分支，不宣称已实测普通适配 accessor 遮蔽）；新增五实际离屏 Qt 主用例覆盖两族全组合、零和部分未知、18 格详情物理可达、双语正常与放大字体/主窗和窄窗/强制溢出、原 #358 全局恢复前后原生动作门禁、跨任务和三格式报告/设置隔离、同步重入与 owner/排空，既有 SMB 自然高度修正及全部旧门禁均通过。未调用真实 RSC cmdlet，不证明实际客户端提供程序支持、网络或所有系统 DPI。

仅完整 UI V2 squash 合并产品主分支 `f2fe8b5d537079e7b0f01e3659b5eeb2b4d4e1e2`，同精确树，唯一父 `01885ff24f0681a3601425816db14015074fb1ea`。第一次 postmerge Windows CI 52039246032/job160903858417 attempt1 成功，实际 checkout 同主分支提交，1301 passed、345 warnings、192 subtests、零跳过、388.74 秒，各语言 2792 键及全部一致性、i18n、隐私、站点、字节编译门禁均成功。明确 RSC 仅读取用户显式动作的本机默认可见 RSC-capable 返回记录、两族各自配置启用与 Windows 报告运行状态九格计数，不代表独立网卡、全部网卡、是否实际卸载流量、网速、CPU 瓶颈、实际使用网卡、VPN/来宾路径、故障或客户端兼容性。微软底层类最低支持客户端标注 None supported，不宣称真实 Windows 客户端可用。四标志独立未知，不检查 FailureReason 或硬件/身份字段，不发包、不测速、不修改或启停 RSC/转发/防护、无自动修复/报告/评分/持久化，任务丢弃不保证提供程序停止。v1.7.72 仅准备标准 12 路径元数据，旧更新清单五字段与三标准资产链接保留；正式标签/发行资产/校验文件/发布后 Pages 实际部署均须独立验证。2026-12-27 UTC 只读复核 v1.7.72 标签和 Release 404，最后实际公开版本 v1.7.71。历史 8/15 动作覆盖不是本次原生系统验证，孤立核心不单独合并，当前元数据尚未公开发布。


### 2026-12-27 WLAN 无线电状态只读核心 V2 候选（未接 UI）

当前已独立核验公开版本 v1.7.72，精确主分支及标签 `0ce3f0864a79441c5020524decefcae352402848`、树 `86babfa7cd6b86ea17b31184ca5800d7cbab3b88`。正式 Release 52042642948/job160914733797 实际 1301 主用例、192 子测试、各语言 2792 键及全部门禁成功，公开三标准资产、校验清单、发布后 Pages 52043511487 和实际双语页面/旧更新清单已独立核验；此前 RSC 元数据段的未发布说法是当时历史状态。

既有 #351 只提供 Wi-Fi 网络不可见手动指引。先前孤立 WLAN ABI QA 51808509702/job160167839773 在固定工具/头文件哈希后取消，未取得编译退出/ABI/清理凭证，具体阻塞阶段不明。已通过不同方法的孤立固定 x64 ABI V2：run 52044885754/job160922009914 attempt1，Windows Server 2025 实际 checkout `6781c4e391c2c927f90d9a929bd9b6b4fc7435d2`，唯一父当前正式主分支，树 `76fa37ce601fef0afb6f01719ffc35694bb30307`。直接固定 cl.exe 和三个 SDK 头哈希一致，SDK 10.0.26100.0/MSVC 14.44.35207/x64，编译约 4.81 秒，退出 0、stdout 27049、stderr 0、260 个 include 路径且 windot11 可见、静态断言 PASS、AMD64 未链接 COFF 对象 547 B、清理 PASS。仅证明固定工具链编译期类型/尺寸/偏移/枚举和函数签名；无链接、可执行文件或真实 WLAN 调用，不证明真实 Windows 客户端可用。

本候选核心仅接受显式单一规范非零小写 D 格式 GUID，当前无 UI/自动调用；仅 x64 Windows，固定 System32 kernel32 路径查询获取系统 Windows 目录和精确系统 PowerShell 路径，无 PATH 回退；WLAN DLL 仅 System32 搜索。子进程静态 C# 编译，GUID 只经 37 字节 stdin（含 LF、验证 EOF）输入，不进入命令行或编译内容。固定 WlanOpenHandle v2、所选 GUID 的 WlanQueryInterface radio_state=4、预留/可选指针空；成功非空有效句柄才建立所有权，成功非空且非保留/冲突分配才建立内存所有权，成功后尺寸必须恰好 772 字节，最多 64 条、仅首 count 条、保守索引 0–63 且唯一；0 未知、1 开、2 关，其余值/无效尺寸或重复索引整份拒绝；只返回硬件 × 软件开/关/未知九格与记录数，不返回索引或选择身份。零条、拒绝访问、不兼容、无法读取、格式异常各自独立，无网络/故障/飞行模式/硬件损坏/自动归因。不枚举接口、不扫描、不查询当前连接/位置、不发起权限请求、无流量、无设置/修复/评分/报告/持久化。微软位置行为变化存在，不承诺系统不提示或所有客户端兼容。

成功取得的拥有内存和句柄分别一次 Free/Close，即使尺寸或内容错误；异常/失败调用的非空输出不认定所有权，不解引用/尝试释放未知指针，已拥有句柄仍释放；清理失败拒绝之前结果，无重试。5 秒子进程 communicate 和超时后仅该 Popen 精确进程 kill/1 秒 wait；不二次 communicate、close/join、上下文管理器等待或杀进程树。V1 源码审核发现 Popen 尝试构造、通信或退出码读取时的 BaseException 可越过原有锁止，未提交或执行。V2 仅修正此路径：开始尝试构造后，即使 FileNotFoundError/PermissionError 也不凭异常类别认定未创建进程；未知构造/排空/退出永久锁止当前应用进程此功能、最多保留一个失联 Popen。先锁止再有限清理，KeyboardInterrupt/SystemExit 在可行时保留原异常传播，清理时再次中断不得重新开放启动门；只有已知完整排空且精确退出 0 才解除本次不确定性。启动前已知输入/路径不合格不会锁止。忙或锁止独立，不自动重试。Add-Type 可能使用编译子进程/仅固定源码临时文件；不承诺子进程清理、系统提供程序取消、finally 在强制结束时执行、或 OS 启动阶段硬时限。子进程输出 512 字节是捕获后解析门禁而非进程输出内存上限。后续 UI 必须显式选择且尊重单任务/latch、旧结果丢弃和关闭，不把停止丢弃描述成真实提供程序停止。官方依据：[WlanOpenHandle](https://learn.microsoft.com/en-us/windows/win32/api/wlanapi/nf-wlanapi-wlanopenhandle)、[WlanQueryInterface](https://learn.microsoft.com/en-us/windows/win32/api/wlanapi/nf-wlanapi-wlanqueryinterface)、[WLAN_RADIO_STATE](https://learn.microsoft.com/en-us/windows/win32/api/wlanapi/ns-wlanapi-wlan_radio_state)、[WLAN_PHY_RADIO_STATE](https://learn.microsoft.com/en-us/windows/win32/api/wlanapi/ns-wlanapi-wlan_phy_radio_state)、[WlanFreeMemory](https://learn.microsoft.com/en-us/windows/win32/api/wlanapi/nf-wlanapi-wlanfreememory)、[WlanCloseHandle](https://learn.microsoft.com/en-us/windows/win32/api/wlanapi/nf-wlanapi-wlanclosehandle)、[Wi-Fi 位置 API 变化](https://learn.microsoft.com/en-us/windows/win32/nativewifi/wi-fi-access-location-changes)。

五新增静态主用例预期：严格 GUID/闭合 JSON/九格、系统路径与 x64 guard 模拟、固定启动和身份仅 stdin、超时/未知构造和排空/退出码/忙及禁止重试模拟（包括两种 BaseException 与清理中断）、Windows PS AST 与生产 C# 精确声明编译/反射及纯分离缓冲和假传输拥有权/清理（不实例化 NativeTransport，不调用真实 WLAN DLL/API；Windows 用例独立证明编译和合成行为，不证明提供程序）。全量预期 1306 主用例、192 子测试、各 2792 键、零跳过，实际结果须正式 CI 独立核验；核心不可单独合并，无 UI、版本或发行变化。

### 2026-12-27 WLAN 无线电完整 UI V4/V5 候选（V4 实际 CI 未通过）

V2 核心正式 #373 第一次 Windows PR run 52047250181/job160929669537 attempt1 全通过，head `84fca2318cfac74fcc4bc7173ceb6d46c3b49897`、实际 checkout `9e163cbc35f652a51d5cf1dc5a1ec0c698171e9f`，精确树 `c7442b20b678d158f4993e59563af052c4b2b3b0`，有序父 `0ce3f0864a79441c5020524decefcae352402848` 与上述 V2 head。1306 passed、345 warnings、192 subtests、零跳过、385.51 秒，各 2792 键及一致性、i18n、隐私、站点、字节编译全部成功；生产 C# 编译/固定 PInvoke 元数据的反射、纯分离缓冲/假传输所有权清理、PS AST 与启动/身份仅 stdin/未知进程状态锁止模拟测试实际通过（pytest -q 未单独显示 C# 终端 marker，不声称日志打印该 marker）；未实例化 NativeTransport 或调用实际 WLAN 提供程序。孤立核心不单独合并。

V3/V4 新增 Wi-Fi 历史和可用性面板之后的独立只读区域，保留既有手动 Wi-Fi 指引。仅手工输入一个当前 WLAN 接口规范小写非零 D 格式 GUID，不自动补全/修饰/关联/枚举；现有 GUI 未验证有直接展示 GUID 控件，可由用户自行在本机 PowerShell 执行只读 `Get-NetAdapter | Select-Object Name,InterfaceGuid` 并核实目标再按格式输入，此命令不是应用操作且不会由应用启动。全量拒绝错误粘贴、不接收拖放、不保留撤销历史；读取只发生在显式用户动作，通过精确 GUID 和 owner 绑定，任何修改/ABA/粘贴拒绝/清除/停止/关闭都使旧值无效，实际 runner 排空才释放任务，拒绝过期/异任务/同步重入。停止不是取消系统提供程序；清除只移除输入和本次结果，不重置锁止。新增纯 session_blocked() 读取核心锁止布尔值，不等待、不启动；渲染和独立入口均核对，即使超时结果被停止或清除丢弃、语言变化或同步重入，锁止仍可见且读取禁用，不能在当前应用进程再启动。显示已接受超时及其他状态、零记录/访问拒绝/不兼容/格式异常/无法读取/忙/锁止/无效输入；九格硬件 × 软件开启/关闭/未确认及 PHY 记录总数、零计数完整独立滚动详情，不含 GUID/索引或原始输出，不改变报告/评分/设置/审计。实际提供程序兼容性未验证；不枚举/扫描/连接查询/位置权限请求/流量/切换无线电或飞行模式/修复，不证明系统不会提示或故障原因。不得仅据此修复。

V3 源码审核发现 begin 的同步渲染可先启用 Stop，在主窗口尚未登记 owner/pending 时点击会被原入口忽略；V4 仅修正该入口，主窗口没有已登记 owner 时使仍处于 reading 的 provisional panel owner 失效，现有 post-begin guard 拒绝启动，保留已登记 owner 的 runner.cancel/排空路径。新增同一既有 Qt 用例中在 begin 状态 setText 同步点击真实 Stop 控件的回归，必须零启动、无 owner/pending、无 snapshot；未实际运行，其他 V3 路径和核心不改。

新增五项实际 Qt 静态主用例：严格输入/整份粘贴拒绝、同步粘贴重入、全部九格和独立状态双语、超时/清除后的锁止及主窗/正常与放大字体/强制溢出和 570×460、420×300 详情完整自然 HFW；实际按键启动及 owner/ABA/停止/排空后丢弃超时仍锁止、无第二启动；modal/其他任务/报告三格式与设置审计隔离；语言切换和同步 render/clear/输入 ABA/锁止及活动关闭；独立场景 813×700（1.0/1.4/1.6）、810×700、570×700 全原生动作与输入可达，原 #358 全局恢复前后检查增加此 panel/输入/四按钮准确物理归属，不放宽其他断言。所有网络/提供程序/进程调用在 Qt 用例仅模拟或禁止。新增 35 双语键，预期 1311 主用例、192 子测试、各 2827 键、零跳过及全部门禁，以实际正式 CI 为准。当前未合并/未发布，正式公开仍为 v1.7.72。

### 2026-12-27 WLAN 完整 UI V5 取消分发修正（待正式 CI）

V4 #373 第一次完整 Windows PR run 52048762152/job160934551003 attempt1 实际失败，head `babe86570ea9f5e554ee9a772fb87ad6492b047f`、实际 checkout `cf94fa01469c91e94a414f839ab153c3746b55c6`，精确树 `3244d33adc093ccbec3c0c7abd714ea7c8d479f6`，有序父 `0ce3f0864a79441c5020524decefcae352402848` 与上述 V4 head。2 failed、1309 passed、361 warnings、192 subtests、387.29 秒；一致性、i18n、隐私、站点、字节编译因前序测试失败均跳过，不宣称整体通过。旧门禁和另外三个新增 UI 主用例未失败。两失败定位 `test_actual_radio_runner_aba_stop_discarded_timeout_latch` 第 342 行（实际停止丢弃超时后 drain）及 `test_actual_radio_reentrant_render_input_and_latch_admission` 第 465 行（此前同步 Stop、锁止检查已执行，活动关闭后 drain）；实际 runner busy False 而 panel/main owner 仍存在，不归因于测试时序。精确源码确认 MainWindow 已接成功与失败分发，但 `_on_task_cancelled` 缺 WLAN 分支。TaskRunner 实际结束后清 busy 并发 cancelled，主窗口没有释放 WLAN owner，符合两个失败。V5 只补在 RSC cancellation 后调用 `_finish_wlan_radio(None)`，不提前 return，继续既有关闭和状态收尾；原五新增测试及全部旧断言字节不变，原两失败直接验证丢弃超时锁止、活动关闭和 owner/pending 清理。保留所有 V4/V2 原生安全/隐私及会话锁止边界；没有复跑 V4、无实际提供程序、未合并/发布，正式公开仍为 v1.7.72。新精确 V5 完整 Windows CI 预期 1311 主用例、192 子测试、各 2827 双语键、零跳过及全部门禁，以实际结果为准。

### 2026-12-27 WLAN 无线电完整 UI V5 已合并，v1.7.73 元数据候选

#373 V5 第一次完整正式 Windows PR run 52049992957/job160938509353 attempt1 全通过，head `8f4f7a867942a402f5fbcc5f58feee8badfac11f`、实际 checkout `a657c9304fb294902247fc59814385342a8f24d9`、精确树 `4f4e9ceeb0b9e289e65ca31a5ce27b05c56cb472`、有序父 `0ce3f0864a79441c5020524decefcae352402848` 与上述 V5 head。1311 passed、361 warnings、192 subtests、零跳过、418.93 秒，双语各 2827 键及一致性、i18n 无缺失/重复、隐私、站点、字节编译均通过。V4 两项实际失败的取消与活动关闭既有测试原样通过，包括丢弃超时后锁止仍有效、provisional Stop 阻止启动、真实 worker 排空与 owner/pending 清理；新五项 Qt 全通过，旧 #358 原生动作/恢复前后及既有 SMB 自然高度等门禁保持。孤立核心没有单独合并。

仅完整 UI V5 squash 合并精确主分支 `6a25c66681040257dd1222f5412702838adcaa49`、同精确树、唯一父 `0ce3f0864a79441c5020524decefcae352402848`。第一次 postmerge Windows CI 52050950175/job160941612189 attempt1 全通过，实际 checkout 同主分支提交，1311 passed、361 warnings、192 subtests、零跳过、412.60 秒，双语各 2827 键及全部一致性、i18n、隐私、站点、字节编译门禁成功。独立固定 x64 SDK ABI V2 的编译期断言/未链接对象及清理实际通过；正式用例编译生产 C#、检查 PS AST 和 PInvoke 元数据，仅分离合成固定缓冲/假传输和模拟进程，无真实 WLAN API 或设备状态读取。真实客户端提供程序兼容性未知，不声称实际无线电、故障或网络状态，亦不声称所有系统 DPI 实机验证。

仅用户主动输入已核实的一个当前规范小写非全零 WLAN 接口 GUID 后点击读取，应用不自动枚举/选择/扫描/连接查询/请求位置权限/发包或切换无线电、飞行模式、设置、评分、自动修复；仅报告九格硬件/软件状态与返回 PHY 记录数，不代表实际故障、硬件损坏、开关位置或互联网可达。GUID 仅经子进程 stdin，应用不保存到设置/日志/报告/导出，本机仍可能审计。超时或不确定构造、排空、退出后当前应用进程锁止，不重试或杀进程树，Clear 不解锁，Stop 仅丢弃结果，不保证编译子进程、提供程序停止或强制终止后清理。v1.7.73 只准备标准 12 路径元数据，旧更新清单五字段/URL 与三标准资产链接保留；正式标签、发行资产/校验清单、发布后 Pages 与实际双语站点仍需独立核验。2026-12-27 UTC 只读核查 v1.7.73 标签及 Release 均 404，最新正式公开仍为 v1.7.72（Release 499089157）。历史 8/15 动作覆盖不是本次原生系统验证。

### 2026-12-27 精确远端 IPv4 TCP 状态只读核心 V1 候选（未接 UI）

当前公开 v1.7.73 已独立核验，精确主分支及轻量标签 `364ec7576584fa272e5e5417155db4e716c37e3a`、树 `a391e74be0553cce7363c3f6e876d70456459eba`。元数据 #374 正式 CI 52052496551/job160946605992 实际 1311+192/各2827 全门禁通过；最终 main 52053361155/job160949372173 实际相同 1311+192/各2827，全通过；官方标签 52054257254 成功。正式 Release 52054452081/job160952850045 attempt1 实际精确 checkout、1311 passed、361 warnings、192 subtests、零跳过、421.65 秒、各2827键及全部门禁，三标准公开资产与严格 CRLF/两空格/大写摘要校验清单一致，Release 499164521。发布后 Pages 52055427810/build160956020631/deploy160956096626 成功、同精确源，实际双语 HTTPS 页面和旧更新清单分别验证 HTTP200、完整 Git blob 字节哈希、三标准链接和五字段。此前 v1.7.73 未发布描述为历史状态。未调用真实 WLAN 提供程序。

实际痛点（个案，非流行率或因果证明）：[Codex Windows 组件在系统代理正常时卡住 issue #69450](https://github.com/openai/codex/issues/69450) 2026-12-22 用户报告局部组件无法连接，用户自己的 netstat 样本观察到直接 TCP/443 的 SYN_SENT 而其他聊天可用；[NetBird Windows 短时断连 issue #5984](https://github.com/netbirdio/netbird/issues/5984) 有 TCP 尝试超时的用户个案。借鉴微软官方 [Sysinternals TCPView](https://learn.microsoft.com/sysinternals/downloads/tcpview) 区分本地/远端地址、端口与 TCP 状态的观察概念，不复制实现，不采用其全量端点列表、反向解析、进程标识或关闭连接。当前产品已有本地 TCP Listen 端口计数、UDP 端点、一般 TCP 主动测试及目标 DNS/路由提示，但没有手工指定远端字段的本机连接表状态计数。

V1 仅接受用户明确提供一个已知规范点分 IPv4（首字节 1–223，允许环回供本机代理/私网/公网等已知目标；拒绝 0/8、224/4、240/4、IPv6、域名、通配符、前导零、范围、掩码、作用域和非规范形式）及规范正十进制端口 1–65535，不自动转换/查询/选择，不推断子网/广播/路由。固定本机 CimCmdlets Get-CimInstance 命名空间 root/StandardCimv2、精确 MSFT_NetTCPConnection、WQL 等值 RemoteAddress 和 RemotePort 过滤、-Shallow、仅请求 RemoteAddress/RemotePort/State；微软 [Get-CimInstance](https://learn.microsoft.com/en-us/powershell/module/cimcmdlets/get-ciminstance?view=powershell-5.1) 明确 -Property 仍可返回键属性，应用不访问/检查/输出其他字段，不声称提供程序没有返回。128 返回行接受上限（第129条超限哨兵，不显示部分结果），五秒子进程等待，不保证系统提供程序停止/内部工作或捕获内存有界。严格实际 sealed CimInstance 与原始 PSBase 元数据/类/命名空间、不强制类型转换；每行 RemoteAddress 实际 CIM String、CLR string 精确 ordinal 地址，RemotePort 实际 CIM UInt16、CLR uint16 相等才接受；任何身份不匹配全量拒绝。State 实际 CIM UInt8、CLR byte，严格依 [MSFT_NetTCPConnection](https://learn.microsoft.com/en-us/windows/win32/fwp/wmi/nettcpipprov/msft-nettcpconnection) 文档已命名 1–12 计数（Closed、Listen、SynSent、SynReceived、Established、FinWait1、FinWait2、CloseWait、Closing、LastAck、TimeWait、DeleteTCB），其他值/缺失/空/错类型独立未确认；cmdlet 文档也列 Bound，但上述类未给该状态数值，不猜测映射。计数和等于返回记录数，不代表独立连接/进程或全部系统连接；零、超限、不可用、不兼容、格式未确认、无效输入分别显示，拒绝未知 schema/重复键/超长输出，512 字符为捕获后解析门禁。

不主动连接/发包、DNS/反向查找、不读 PID/进程/本地端点/时间/其他字段，不展示或保存远端地址、端口、原始记录/错误，不写设置、日志、报告、导出、评分或建议，不修改连接、路由、防护或自动修复。规范输入只作为固定 PowerShell 字面量，Windows 命令审计可能登记输入；应用不返回或持久化。时点 SYN_SENT 不证明超时或阻断，Established 不证明应用会话/TLS/可达性/互联网正常，无匹配不证明没有连接；不推断具体进程、代理/VPN 路径、故障原因或提供程序兼容性。文档声明最低客户端 Windows8，但真实 Windows 客户端提供程序未实测。本核心没有 UI/自动调用，不单独合并。

四新增静态主用例拟验证严格地址和端口/闭合13计数及边界；模拟固定本机命令、精确 owner/原始输出隐私与失败；真实 helper 模拟进程超时不泄露输入；Windows PowerShell AST 固定命令/三属性/129哨兵及纯分离 MMI 实例的真实类型、所有12状态+未知、错误身份/类型/碰撞/伪 ETS/128与129边界和注入假 reader（不执行实际 Get-CimInstance 或网络提供程序）。全量预期 1315 主用例、192 子测试、各语言2827键、零跳过及全部门禁，以独立源码审核与正式 CI 实际结果为准。候选未集成 UI、未执行测试、未合并或版本变化。

### 2026-12-27 精确远端 IPv4 TCP 状态核心 V1 正式 CI 通过，完整 UI V2 候选

#375 V1 第一次正式 Windows PR run 52056331896/job160958897960 attempt1 成功，head `dc04ebf27ac5cb013b0954e0bc171688e70755ea`、实际 checkout `a8f7a6a186d27520d40d63bf4e16b5cacfda14f2`，精确树 `9e78ab81fe4e7634ba0761a1429bfbd27c8a52d4`、有序父 `364ec7576584fa272e5e5417155db4e716c37e3a` 与上述 V1 head。1315 passed、361 warnings、192 subtests、零跳过、397.24 秒，各语言 2827 键及一致性、i18n 无缺失/重复、隐私、站点、字节编译均通过。实际四核心用例覆盖规范输入和严格闭合结果、模拟固定本机请求与 owner/隐私、helper 模拟进程超时及原始命令不外泄、实际 PS AST 固定请求和三属性与 129 哨兵、分离 MMI 真实原始类型/身份/状态/边界及碰撞、伪 ETS、注入假 reader。pytest -q 未单独显示合成碰撞分支 marker，不宣称日志显示该分支。未调用真实 Get-CimInstance 或网络提供程序；孤立核心不单独合并。

完整 UI V2 核心任何字节不改；场景页原本机 TCP Listen、UDP 端点之后新独立“远端 TCP 状态（只读）”面板。明确由用户输入一个已知当前规范 IPv4 地址字段与远端 TCP 端口，地址与端口必须精确，不自动填充、解析、选择、绑定或猜测；两独立 _ExactInput 整份拒绝无效粘贴/拖放，不保留编辑撤销历史，不触发真实连接。仅显式点读取，绑定独立 owner 与两输入，修改任何字段（即使改回）、拒绝粘贴、清除、停止、活动关闭均使旧结果失效，实际 worker 排空才释放共享 lane，拒绝异 owner、modal、同步重入和重复启动；普通语言切换保留有效结果，不自动读。采用已验证 WLAN V4/V5 约束：begin 同步启用 Stop 时即使主窗口尚未登记 owner，也立刻使准确 provisional panel owner 失效，post-begin guard 阻止启动；已登记任务沿原 runner.cancel 排空路径，成功、取消（不提前 return，继续现有关闭状态收尾）、失败三分发明确独立处理。

零匹配、超限、不可用、不兼容、结果未确认与无效输入分别显示；有效结果详情包含记录总数及全部 12 文档状态和未确认，共 13 垂直滚动计数行（包括零），不返回原始地址/端口、进程、PID、本地端点、时间或其他字段。SYN_SENT 是报告建连阶段而非超时/过滤/故障证明；Established 不证明应用/TLS/互联网或实际路径；关闭相关状态、无匹配或未确认不证明故障或连接不存在。仅时点本机返回记录数，不是独立连接数或实际进程；不推断子网、广播、代理/VPN 路径、路由、故障原因或提供程序兼容性。不发包/连接、DNS 或反向查询、不关闭连接、不改设置/路由/防护、评分、报告/导出或自动修复。Windows 命令审计可能记录两输入，应用不持久化输入或结果；清除删两输入和结果，停止仅丢弃，提供程序可能继续。

五新增实际 Qt 静态主用例预期：规范两输入/任一整份无效粘贴与同步重入、双输入 ABA/旧 owner、全部13状态和各封闭状态双语及零计数、实际主窗 1080×700 正常/放大字体与强制溢出、570×460/420×300 详情自然 HFW/完整可达；实际按键读取，两输入 ABA/清除/停止/排空、错误 owner 拒绝/假 worker 失败/活动关闭清理；跨任务 modal/原本地监听/UDP/邻居/WLAN 观察及三格式报告/设置审计隔离；语言切换与同步 render/clear/两字段 ABA 及 begin 中实际 Stop 控件点击无新启动；独立场景 813×700（1.0/1.4/1.6 样式字体）、810×700、570×700 全控件可达，既有 #358 恢复前后全局原生门禁加入独立 panel/两输入/四按钮的准确归属，不减既有几何与其他断言。所有真实进程/提供程序/网络调用在 Qt 测试均模拟或禁止。新增45双语键，预期1320主用例、192子测试、各2872键、零跳过与全部门禁，以独立审核和实际正式 CI 为准。当前源码候选未实际测试/合并/改版本或发布，正式公开仍为 v1.7.73。

### 2026-12-27 精确远端 IPv4 TCP 状态完整 UI V2 已合并，v1.7.74 元数据候选

#375 完整 V2 第一次正式 Windows PR run 52058009213/job160964241241 attempt1 全通过，head `66ba9f7d77ad6e194c276ba7233eaf26e76a08b7`、实际 checkout `a2ef9c64eb3b8f894d545aa942f064e96525df52`、精确树 `7d71e5356335b775461e656388ee1fcdfc70c9a9`、有序父 `364ec7576584fa272e5e5417155db4e716c37e3a` 与上述 V2 head。1320 passed、381 warnings、192 subtests、零跳过、453.47 秒，两语言各2872键，一致性、i18n 无缺失/重复、隐私、站点、字节编译均通过。新增五实际 Qt 用例全通过，包括双输入/拒绝粘贴/各字段 ABA、错误 owner、实际 worker 成功/取消/失败/活动关闭及排空、同步 Stop 未登记 owner 前禁止启动、跨任务/三格式报告及设置隔离、双语 13 类完整详情/自然 HFW/窄窗与放大字体和既有 #358 原生动作门禁；四新增核心实际 PowerShell AST、分离类型/碰撞/伪 ETS/状态边界/模拟及旧门禁保持。未调用实际提供程序。孤立核心不单独合并。

仅完整 V2 squash 合并产品主分支 `8b32840114e1f58a38f356bc1ac9c0a8fc82dd76`，同精确树，唯一父 `364ec7576584fa272e5e5417155db4e716c37e3a`。第一次 postmerge Windows CI 52058998466/job160967395705 attempt1 全通过，实际 checkout 同主分支提交，1320 passed、381 warnings、192 subtests、零跳过、452.26 秒，两语言各2872键及一致性、i18n、隐私、站点、字节编译全部成功。仅用户主动输入规范已知 IPv4（首段1–223，允许已知环回代理端点等）及远端正十进制端口1–65535后点击读取本机连接表，严格匹配身份和128/129返回边界，13类文档状态/未确认记录计数，不代表独立连接、进程、实际应用/TLS/Internet、路由、代理/VPN路径、超时/阻断或故障。无匹配不证明连接不存在；实际提供程序兼容性未验证，未调用真实 TCP 提供程序或联网。系统可能返回键属性但应用不检查其他字段，不显示或持久化目标/端口、进程或本地端点、原始数据；Windows 命令审计可能记录两项输入。无主动连接/发包/DNS/反向查询、关闭连接、写路由/设置/防护、评分/报告/导出或自动修复。Stop 仅丢弃结果，提供程序可能继续。v1.7.74 仅准备标准12路径元数据，旧更新清单五字段/URL 与三标准下载链接保留；正式标签、发行资产/校验清单、发布后 Pages 与实际双语站点仍需独立核验。2026-12-27 UTC 只读检查 v1.7.74 标签和 Release 均404，最后正式公开仍为 v1.7.73（Release499164521）。历史 8/15 动作覆盖不是本次原生验证。

### #377 活动存储前缀优先级（独立只读场景）

主动排查 IPv4/IPv6 双栈应用与代理、VPN 表现不同的问题。该入口仅在用户点击读取后，一次固定本机 `CimCmdlets\Get-CimInstance` 查询 `MSFT_NetPrefixPolicy`（root/StandardCimv2，Store=1，精确 `::/0` 与 `::ffff:0:0/96`），只请求 Prefix、Precedence、Store，浅层读取及第三条返回哨兵；不保证提供程序内部工作或捕获内存有界。严格真实 sealed CIM、原始类/命名空间/字符串标识/UInt8 Store=1、UInt32 Precedence，两个精确身份均各一条、各数值均确认才返回两数及大小关系；零行、缺一身份、重复、超限、不可用、不兼容、格式未确认、数值未确认彼此区分，无部分数值。固定五秒子进程等待，停止只丢弃本次结果，提供程序可能继续。系统还可能返回键属性，应用不检查其他字段。

与原 IPv6 全局注册表配置观察各自独立；仅比较两条 Windows 报告的活动存储前缀优先级数值，不证明全局 IPv4/IPv6 偏好、其他更具体规则/标签/源地址选择、实际应用路径、代理/VPN 泄漏、网络可达、故障原因、注册表策略生效或持久性；缺失不等于策略不存在或地址族禁用。无输入、主动网络/DNS/探测、配置或防护修改、评分、报告、导出、应用日志与持久化。Windows 命令审计可能记录固定查询文本。依据：[微软 MSFT_NetPrefixPolicy](https://learn.microsoft.com/en-us/windows/win32/fwp/wmi/nettcpipprov/msft-netprefixpolicy)、[微软 IPv6 配置说明](https://learn.microsoft.com/en-us/troubleshoot/windows-server/networking/configure-ipv6-in-windows)。

核心计数修正后的第二次正式 Windows PR run 52152885543/job161267686104，实际 checkout `4d8dc48bc9b6dd9114e4bb9022284636cb201b75`，精确树 `57a26a7cc8395c9854aa9eb78808e85f6dd1c32b`、有序父 `440c64c28e1b43867f87d2d7c932dab1e8f6b09e` 与 `f0adeef85662427363089d6985b702d08ac2cab7`，1324 passed、381 warnings、192 subtests、零跳过、467.71 秒，双语各 2872 键及一致性、i18n、隐私、站点、字节编译全部通过。仅独立核心正式合成验证，无真实提供程序读取或可用 UI 入口，不单独合并。

当前完整 UI 源码候选新增独立 owner 读取/停止丢弃/清除/滚动详情与五个实际 Qt 静态主用例，覆盖中英文两数及全部封闭无数状态、错误 owner 和错误数据、实际按键读取/排空/活动关闭、同步 Stop 入场保护/重译清除、跨任务及三格式报告/设置不变，1080×700 正常/放大、强制溢出、570×460/420×300 模态、813×700 1.0/1.4/1.6 倍样式与 810×700/570×700 正常字体；增强既有完整原生控件滚动和大小门禁，不放宽任何断言。实际提供程序和网络读均严格禁止或模拟；无实际 Windows 提供程序兼容性/网络修复验收。预计 1329 主用例、192 子测试、中英文各 2903 键、零跳过，须独立审核与实际正式 Windows CI，全量候选尚未执行、合并、升版或公开发布。

### 2026-12-27 前缀优先级完整 UI 已合并，v1.7.75 元数据候选

历史 v1.7.74 正式标签和公开 Release 已独立核验：标签 `v1.7.74` 指向 `440c64c28e1b43867f87d2d7c932dab1e8f6b09e`；正式 Release 52149182293/job161255843609 成功，公开 stable/latest Release 499855361 于 2026-12-27 18:11:37 UTC 发布，1320 主用例、192 子测试、零跳过，三项规范资产及校验一致。安装包 35729198 字节 SHA256 `d6cd86673768a20be07c638b48c5ab76fdc2d99a2dd34c38d81f90f13541571b`；绿色版 51652781 字节 SHA256 `499a14e36d012eef4c1e2a397638d2a25bd3951f2e9ffa3f7411c2b8a9e029c3`；SHA256SUMS.txt 195 字节 SHA256 `896a55b4c531005a661d950a43d96ddfc84b07f07382f952781ed9756b04ca6e`（两行大写哈希、双空格、CRLF 与发布日志完全一致）。自动 Pages 52150425922 的构建/部署均成功，同一源提交，artifact 17991863576 SHA256 `622c2d0c1bc908d698d8f148716a2195686c29ee13b19b79b726f4987c53b605`；中英文及 latest.json 实际线上 HTTP 200，精确 Git blob 分别为 686af105b45e8c0c9de3ea1c4615c7a65772dd61、ad00f9edc5a258a7b6e38cc25a85b8d98effca7c、abd31fb238efe1fc39e5709806360cdec10918c9，规范链接各 2/2/1，旧更新清单五字段和 URL 不变。

#377 完整 UI 第一次正式 Windows PR run 52154595226/job161273215802 attempt1 全通过；draft head `504fedc76a59700fd84f3274c71f97283fcc582a`，实际 checkout `32084102f37d397fa3deac08cb290c318fbc17c7`，精确树 `37ccd427e3134008bcc1635e629dc416a12adf5f`，有序父 `440c64c28e1b43867f87d2d7c932dab1e8f6b09e` 和上述 head。1329 passed、400 warnings、192 subtests、零跳过、469.35 秒，双语各 2903 键及一致性、i18n 无缺失/重复、隐私、站点、字节编译全部成功。五个新增实际离屏 Qt 主用例全通过：两数与全部无数状态双语、错误 owner/无效数据、独立 modal 与自然 HFW/滚动、实际按键读取、清除/停止/排空/失败/关闭、同步 Stop 入场和重译清除、跨任务及三格式报告、设置与既有观察隔离，独立窄窗 813×700 1.0/1.4/1.6 样式字体和 810×700/570×700 正常字体、既有完整原生控件前后门禁。仍未调用真实 Windows 提供程序。

仅完整 UI squash 合并主分支 `e028f4ee82a4e64f5a17f37e61255077cde2aeb9`，同精确树 `37ccd427e3134008bcc1635e629dc416a12adf5f`，唯一父 `440c64c28e1b43867f87d2d7c932dab1e8f6b09e`；第一次 postmerge Windows CI 52155782041/job161276999411 attempt1 全通过，实际 checkout 同一提交，1329 passed、400 warnings、192 subtests、零跳过、405.21 秒，双语各 2903 键及一致性、i18n、隐私、站点、字节编译全部成功。仅本机 Windows 活动存储两条报告值，显示两个已确认 UInt32 数或不显示数、只比较两个数值；不证明全局偏好、实际连接路径、VPN 泄漏、可达或故障原因，真实提供程序兼容性未验证；不联网、不修改、不写入应用设置/日志/评分/报告/导出。历史 8/15 动作覆盖非本次原生系统验证。

历史准备记录（2026-12-27 UTC，#378 元数据候选阶段）：当时仅准备标准十二路径版本元数据，保留旧更新清单五字段、URL、mandatory=false 与规范三下载资产名称/网页 2/2/1 下载链接，标签、发行和部署尚待独立核验。以下发布验收证据已更新此状态。

### 2026-12-27 UTC v1.7.75 已正式发布并部署（实际验收）

#378 标准十二路径元数据正式 Windows PR 52157515464/job161282520783 attempt1 成功；实际 checkout `e41a447206e80a0882375c06365bc33de54a48e6`，精确树 `d301a94f8d9d72d1d2317578495a3feef9ab9b98`，有序父 `e028f4ee82a4e64f5a17f37e61255077cde2aeb9` 与 `41e68a11c8277427a8d829547c91ce8250d07340`，1329 passed、400 warnings、192 subtests、零跳过、445.83 秒，两语言各 2903 键及全部门禁。squash 合并当前正式主分支 `bf5e3b3a682e6594a64a59b5725dc5f2c7bf920d`，同精确树，唯一父 `e028f4ee82a4e64f5a17f37e61255077cde2aeb9`；实际 postmerge Windows CI 52158666609/job161286187997 attempt1 成功，实际 checkout 同一提交，1329 passed、400 warnings、192 subtests、零跳过、475.25 秒，双语各 2903 键及全部门禁。发布前 Pages 52158666613 因未发布资产 HTTP404 正常扣留，部署跳过，不是现行站点失败。

正式 Prepare Tag 52159991803/job161290462700 成功，`v1.7.75` 标签指向上述精确主提交。正式 Release 52160221221/job161291170691 成功，实际 checkout 同一提交，1329 passed、400 warnings、192 subtests、零跳过、466.79 秒，双语各 2903 键及一致性、隐私、站点和打包全部成功。公开 stable/latest Release 499935694 于 2026-12-27 19:45:49 UTC 发布，发行正文按 LF 归一后与审定 merged 文件逐字一致；规范三项资产已上传并核验：安装包 35743113 字节 SHA256 `0be6e3a3d78a6f3a8776c1ec310a082254e447dc45512da25cb0f24bbb8107f3`，绿色版 51664775 字节 SHA256 `21a58b7d7306d66737ed7490ba786b85a271176d7f15bd19d62d98fdc5bb3a47`，SHA256SUMS.txt 195 字节 SHA256 `98259716d6ed917c0275baf42c182e26a89986949aecd078b72e5fe172e60cd4`。两条实际发布日志大写哈希、双空格、CRLF 重建字节数和摘要均完全一致。

发布后自动 Pages 52161886080 构建161296491272/部署161296605499 均成功，同一精确源提交和部署版本；artifact 17997265833，1619940 字节 SHA256 `fe0b9a24aba610a08ad5469d39a8b80ee6dd6bc56db53644e86dee8ff414c059`。独立 Python urllib 实测中英文官网及 latest.json 均 HTTP200，原始字节/精确 Git blob 分别为中文16676B `f83ae0379ed0b5ba8367f4b489b89661144703b1`、英文17508B `f35ca3a5b4e7162003e62c8af62dfc24c7c4703a`、更新清单6018B `d7b1060cfcac278ab7a94b1c469a1926e4bb338e`；双语规范链接各2/2/1，更新清单五字段精确、version=1.7.75、URL/releases/latest、mandatory=false。现行正式公开及部署版本为 v1.7.75；发布与离屏合成验证不等于真实 Windows 提供程序或网络状态证明。

### WLAN 接口报告的 PHY 能力（独立核心与共享 WLAN 门禁候选）

新一轮针对无线网络不可见、双频/三频和无线标准兼容性问题，区分本机所选 WLAN 接口报告的 PHY 类型与当前无线电状态、实际连接标准/频段、监管许可、硬件/驱动能力。HE 不区分 Wi-Fi 6 和 6E，EHT 不证明当前 Wi-Fi 7 连接或频段；未报告某类型不等于硬件不支持，未知值不等于关闭/故障。依据：[WlanGetInterfaceCapability](https://learn.microsoft.com/en-us/windows/win32/api/wlanapi/nf-wlanapi-wlangetinterfacecapability)、[WLAN_INTERFACE_CAPABILITY](https://learn.microsoft.com/en-us/windows/win32/api/wlanapi/ns-wlanapi-wlan_interface_capability)、[DOT11_PHY_TYPE](https://learn.microsoft.com/en-us/windows/win32/nativewifi/dot11-phy-type)、[微软无线网络排查](https://learn.microsoft.com/en-us/troubleshoot/windows-client/networking/wireless-network-connectivity-issues-troubleshooting)。

独立固定 x64 ABI V1 QA run 52162969413/job161299985135 attempt1 成功，实际 checkout `e6cdfb3691ee4bb231142877baf5e6c4b215ec56`、精确树 `5763fa01e40522b1aca2d037737e810f3a4dc013`、唯一父 `bf5e3b3a682e6594a64a59b5725dc5f2c7bf920d`。四个工具/SDK 文件摘要均匹配，SDK 10.0.26100.0、MSVC 14.44.35207 x64，直接 compile-only 约 4.76 秒，EXIT0 stdout27070 stderr0，260 个 include 路径含实际 windot11，静态断言通过、AMD64 未链接 COFF 对象559B、独立清理通过。仅证明固定 SDK WLAN_INTERFACE_CAPABILITY 276字节 align4、count DWORD offset16、64×4字节类型数组 offset20、文档枚举和精确函数签名；WlanGetInterfaceCapability 不返回分配长度，ABI 编译不等于真实提供程序或内存长度验证，无链接、WLAN 调用或真实设备。

历史独立核心阶段仅支持显式用户选定一个规范小写非全零 GUID 后的固定读取（当时尚无 UI）。使用已验证 x64 System32 固定启动路径、GUID 仅经37字节标准输入、WlanOpenHandle v2 与一次 WlanGetInterfaceCapability；成功且获得非空/非哨兵/非句柄别名指针后仅读 count offset16，0 行与超过64条分别处理；仅使用前 count 个数组值 offset20+4*i，不读取其他字段或未使用槽。固定12类计数含文档1–11和未确认（0/any、IHV、未来）；记录数而非独立硬件数或能力断言，不返回 GUID、原始枚举值、索引、其他字段或错误。成功确认的内存一次释放、已拥有句柄一次关闭，清理失败丢弃结果；异常指针可能导致隔离子进程失败，不能保证 native finally。无枚举、扫描、联网/DNS、频率/SSID/BSSID/连接/位置信息读取、设置、防护修改、评分、报告、日志或修复；系统可能审计进程活动。

原 WLAN radio C#/PowerShell、封闭结果与 UI 产品行为保持独立。将两种 WLAN 观测的父进程启动锁、未知 drain/启动退出锁止、固定 System32/x64 与 GUID 验证提取为同一个私有共享门禁（固定 feature 内部选择脚本，不接受调用者命令）；任一读取进行或 cleanup 未排空时不启动另一种，任一不确定 launch/timeout/退出均永久锁止本应用进程的两种 WLAN native 尝试，不自动重试。五秒通信等待及一次有限 exact Popen kill/wait 不保证 OS 创建阶段、提供程序或子进程树停止。原 radio 合成所有测试逻辑保留，只移动私有 mock 状态/固定路径所属模块，其他既有 UI 回归保留。新增四个静态主用例：12类闭合结果/严格 JSON、固定脚本及 owner 和无原始输出、真实线程假 Popen 两向共享锁/timeout cleanup 排空和锁止、实际 Windows PowerShell AST/C# PInvoke 类型/合成内存偏移与假传输所有权。仅合成或 mock，不调用实际 Windows 提供程序或联网。历史独立核心源码阶段预计 1333 主用例、192 子测试、各 2903 双语键、零跳过；不单独合并或公开发布，另完成 UI；历史 8/15 动作覆盖非本次验证。

#379 核心 V2 首次正式 Windows PR run 52164909610/job161306207460 失败：实际 checkout `485f24a98dca7e6cafce46f19db270b0180af0af`、精确树 `41250e6bb60d68ce42e63292057b15d8025f3487`，有序父 `bf5e3b3a682e6594a64a59b5725dc5f2c7bf920d` 和 `c5c5cb5a236f5e6a97c9a5233e5ca363018c34f5`。实际 1332 passed、1 failed、400 warnings、192 subtests、零跳过、408.00 秒；仅旧 radio UI 测试引用已移动的私有 `svc._ZERO` 失败，新核心四项全通过，其余门禁跳过。双独立审核及单行测试修复（引用改为 `session._ZERO`，断言和产品均不变）后的唯一新正式 Windows PR run 52166051499/job161309889593 全通过；实际 checkout `c15df18bf4ba499db2ab189e744030f20734e269`，日志明确合并精确 head `70eafa7a4ae6f1482d0bbe872ef6a1385521444d` 到主分支 `bf5e3b3a682e6594a64a59b5725dc5f2c7bf920d`，候选精确树 `5be59a30fb9e38bb0ad730b3fb5583f6ceaa589b`；实际 1333 passed、400 warnings、192 subtests、零跳过、412.55 秒，双语各 2903 键及一致性、i18n、隐私、站点、字节编译全通过。包括 Windows PowerShell AST、实际编译 C# 的离线合成内存和假传输，不调用真实 WLAN provider。不单独合并核心。

完整 UI 源码候选阶段在现有无线场景 radio 面板之后新增独立 PHY 手填规范 GUID、读取、停止丢弃、清除、可滚动双语详情。独立输入、严格 paste、任务 owner、同一输入 ABA、关闭和重入使过期结果丢弃；显示总记录数与固定已观察类别的正计数，未确认单独，零计数及错误不推断硬件缺失，请勿推断具体频段、6 GHz、Wi-Fi 6E 或当前 Wi-Fi 7、网络可见性、实际连接或故障原因。任一 native 启动或排空不确定导致两项 WLAN 读取同一应用进程内锁止，另一个面板即时显示锁止但既有独立快照仍保留，仅点时观察，不互相复制或恢复；停止是丢弃不是保证取消提供程序。用户自己可在 PowerShell 查询接口 GUID，应用不列举接口、不自动读取/扫描、不探测联网，不写设置、日志、报告、导出、评分或修复。原 radio 结果、其他场景、报告、设置行为不变。新增六个实际离屏 Qt 静态主用例覆盖严格输入/正值和全部无数状态双语/所有权 ABA、实际按键和停止/排空/关闭、无效 owner 和 payload/失败、模态与跨任务/报告/设置及独立 radio 快照、语言/输入/清除同步重入与锁止入场、窄窗/放大字体/自然滚动，以及两向实际共享门禁（假 Popen、一次 exact 子进程 kill/wait、接受与丢弃 timeout 后跨面板锁止），增强现有响应式面板断言。该源码候选阶段预计 1339 主用例、192 子测试、双语各 2947 键、零跳过；当时尚待完整 UI 独立审核及正式 Windows、合并和发布门禁。未执行真实 Windows WLAN provider、设备、网络或实际修复。随后验收见下文。

### 2026-12-27 UTC WLAN PHY 完整 UI 已合并，v1.7.76 元数据候选

#379 完整 UI 正式 Windows PR run 52167486511/job161314519334 attempt1 全通过；精确 head `6bcb7dc9df0fbb41888753cd1fe2abfc252ba60e`，实际 checkout `361979f7ba3c0c45de051523e49b2008515d01b6`，精确树 `5afe0a5d02cbc0c7b5961f6e5a56506022a53f1f`，有序父 `bf5e3b3a682e6594a64a59b5725dc5f2c7bf920d` 与上述 head。1339 passed、422 warnings、192 subtests、零跳过、504.39 秒，双语各 2947 键及一致性、i18n、隐私、站点、字节编译全部成功。六个新增实际离屏 Qt 主用例均通过：严格 GUID 输入/正计数/无数状态双语/滚动详情、实际按键和停止丢弃及错误 owner/payload/失败、模态跨任务/报告及设置隔离、同步重入/清除/锁止入场和活动关闭、窄窗放大字体及全控制可达、两向共享门禁假 Popen timeout 后锁止；原有响应式断言保留并增强。实际 Windows PowerShell AST/C# 离线合成内存和假传输、独立 SDK ABI 静态编译证据仍有效；不代表真实提供程序兼容性。

仅完整 UI squash 合并精确主分支 `6a09b32b56d706aa05f521437f1cec77f86eea0f`，同精确树 `5afe0a5d02cbc0c7b5961f6e5a56506022a53f1f`，唯一父 `bf5e3b3a682e6594a64a59b5725dc5f2c7bf920d`；首次实际 postmerge Windows CI 52168836576/job161318881337 attempt1 全通过，实际 checkout 同一精确提交，1339 passed、422 warnings、192 subtests、零跳过、485.64 秒，双语各 2947 键及一致性、i18n、隐私、站点、字节编译全部成功。 仅手动指定已核实的单个 WLAN GUID，读取固定已报告正计数及未确认正计数，不推定硬件、频段、实际连接标准、网络可见性、故障或修复。两 WLAN 读共享锁/不确定排空锁止，另一面板仅刷新呈现并保留独立旧快照，不混合输入或结果；清除不解锁。无真实 WLAN 提供程序、设备、网络、枚举、扫描、位置请求、设置写入、报告、日志、评分或修复验证。历史 8/15 动作覆盖非本次原生验证。

历史准备记录（2026-12-27 UTC，#380 元数据候选阶段）：仅准备标准十二路径版本元数据，保留旧更新清单五字段、URL、mandatory=false 及规范三下载资产名称和网页 2/2/1 链接。以下发布验收证据已更新此状态。

### 2026-12-27 UTC v1.7.76 已正式发布并部署（实际验收）

#380 标准十二路径元数据正式 Windows PR run 52170363775/job161323837774 attempt1 全通过；实际 checkout `86fc4df85d2c5dd879100d184bb4101eac457ea3`、精确树 `2a7f3603c07baad9644c853dea0752f9768117e8`，有序父 `6a09b32b56d706aa05f521437f1cec77f86eea0f` 和 `2b8519a3efd8de3c4fb43d2de64233cccf3bfbb9`；1339 passed、422 warnings、192 subtests、零跳过、482.83 秒，双语各 2947 键及全部门禁。squash 合并当前正式主分支 `72ad9d0c21a5e46d48784d025c36cb6b68350494`，同精确树，唯一父 `6a09b32b56d706aa05f521437f1cec77f86eea0f`；正式 postmerge Windows CI 52171779697/job161328329732 attempt1 成功，实际 checkout 同一提交，1339 passed、422 warnings、192 subtests、零跳过、552.38 秒，双语各 2947 键及全部门禁。发布前 Pages 52171779649 因未发布资产 HTTP404 正常扣留，部署跳过。

正式 Prepare Tag 52173222782/job161332989884 成功，标签 `v1.7.76` 指向上述精确主提交。正式 Release 52173376711/job161333482635 成功，实际 checkout 同一提交，1339 passed、422 warnings、192 subtests、零跳过、434.84 秒，双语各 2947 键及一致性、隐私、站点和打包全通过。公开 stable/latest Release 500028133 于 2026-12-27 21:31:04 UTC 发布，发行正文按 LF 归一后 Git blob `9b07dbb34a4ec0b9da89a855384647bfac271eb4` 与批准 merged 文件完全一致。三项规范资产已公开核验：安装包 asset954552082、35763870 字节、SHA256 `fce25e39d43a4f19ace62c60c2fe5e4d933d3d17d2fc25ce8e626c48b8f7748a`；绿色版 asset954552077、51684084 字节、SHA256 `3db45c6641fee98a743a3526c7979b70741cd673ce5d6e5c430c6346b4c792f4`；SHA256SUMS.txt asset954552079、195 字节、SHA256 `60cfa88b40aea231964cd874f9a5e75066392d7692f3263aa6aaaf687ae305c7`。实际线上校验文件两行大写哈希、双空格、CRLF 与发布日志逐字一致。

正式发布后自动 Pages 52174487925 构建161337109869/部署161337234809 均成功，同一精确源提交和部署版本；artifact 18002171221，1619774 字节 SHA256 `8e5652de9d4315f3f32eb6d97666f9a0bccbd62e760eafe9c831e6cd221ce0ef`。独立 Python urllib 实际线上中英文官网及 latest.json 均 HTTP200，原始字节/精确 Git blob 分别为中文16710B `f82acbe75820e101a3ea46d233b16f79da67e1ae`、英文17536B `cd88dec792e7dc8b679f24cab8be9c1f8b3b42cf`、更新清单5714B `5b8e0fe7b8da6e07e1d325ca52ca2f8e0033b14c`；双语规范链接各 2/2/1，清单旧五字段、version=1.7.76、URL/releases/latest、mandatory=false。现行正式公开及部署版本为 v1.7.76；不代表真实 WLAN 提供程序、硬件或网络修复验证。

### NCSI 探测配置（独立核心候选，只读）

主动调研 Windows 显示未联网但浏览器或部分应用可正常使用的情况，参阅 [微软 NCSI 概述](https://learn.microsoft.com/en-us/windows-server/networking/ncsi/ncsi-overview)、[微软 NCSI 排查指南](https://learn.microsoft.com/en-us/troubleshoot/windows-server/networking/troubleshoot-ncsi-guidance)、[微软主动/被动探测配置说明](https://learn.microsoft.com/en-us/troubleshoot/windows-client/networking/internet-explorer-edge-open-connect-corporate-public-network) 和实际用户报告 [Windows-Dev-Performance #140](https://github.com/microsoft/Windows-Dev-Performance/issues/140)。公开用户报告仅说明可能存在状态与实际应用不一致现象，不代表发生频率或确定策略是原因。微软文档不建议禁用探测作为修复。精确主树中的 283 个相关源码/测试/工具/文档分别按 Git blob 及字节核验，原无三个固定 NCSI 策略名或 RegGetValueW。原场景 NCSI 连接状态、代理及门户只读指引不变。

独立 SDK ABI 隔离 QA run 52174905519/job161338479340 attempt1 成功，实际 checkout `630839c6ff07a439ddbc77135c76d15fa557e600`、精确树 `2942e7d16cc2cbbe050e804f5227dd3d6240d503`、唯一父 `72ad9d0c21a5e46d48784d025c36cb6b68350494`。实际 hosted AST、scope、attempt1/push 入场通过；SDK 10.0.26100.0、MSVC 14.44.35207 x64，cl.exe 与 Windows.h 预先固定摘要编译前后完全一致，winreg.h、winerror.h、type_traits 首次实测摘要编译前后相同且实际 include 路径核验。直接 compile-only EXIT0、stdout24935、stderr0、239 个 include 含真实 winreg 与 winerror；实际 HKLM 预定义句柄宏展开、x64 符号扩展、DWORD/LSTATUS 承载与 WINAPI RegGetValueW 精确函数类型、REG_DWORD=4、固定标志 0x30010010 和错误码断言均通过，AMD64 未链接 COFF 对象559B、独立清理通过。仅 SDK 编译证据，无实际注册表调用、提供程序、网络或设备，隔离分支不合并主分支。

历史独立核心候选阶段在显式读取时仅访问固定本机 HKLM 的三个值：SYSTEM 管理的 EnableActiveProbing（本机主动探测配置）、SOFTWARE Policies 的 NoActiveProbe（禁止主动）与 DisablePassivePolling（禁止被动）。只使用固定 x64 Advapi32.dll 名称与 System32 搜索限制的 RegGetValueW，严格 DWORD-only、64 位视图、禁止扩展、失败清零，四字节缓冲区一次固定调用，每个值仅确认原始返回类型 DWORD 和长度4、成功后 0/1，其余 DWORD 未确认；本机项 0/1 为配置关闭/开启，两项禁止策略 0/1 为配置不禁止/禁止，均不等于有效状态；找不到指定值、拒绝访问、格式未确认及不可用独立表示，不输出原始值、错误、路径或非固定数据。非成功不读返回值/类型/长度；不扩大缓冲区、不重试、不枚举或读探测地址/内容。三项顺序时点，不能据此推定默认、有效 GPO、策略优先级、NCSI 当前工作、实际连接或故障；不会写注册表、调用 NCSI 探测、发包/DNS、改配置或防护、自动修复、日志、报告、导出、评分。真实 Windows 提供程序兼容性未验证。

本机固定读取在独立 daemon 线程，私有非阻塞单槽；两秒只限制调用方等候，不保证原生调用、OS 内部工作、线程启动耗时或取消。超时无部分结果，保留槽至原工作者真实返回；尝试停止后续固定读取（不能保证中止已开始或竞态即将开始的调用），不得并发重试。Thread.start 不确定则当前应用该读取永久锁止，尚未取得启动回执的工作者不进入原生调用；结果绑定本次调用 owner，仅供后续独立 UI 验证丢弃及不跨任务，当前无 UI。新增六个主测试覆盖闭合结果与无有效策略推断、固定本机 ABI binding 模拟及 x64 guard、精确三次固定名称/四字节/错误分类、真实线程模拟超时/槽保持/后续读取抑制及排空/新 owner、线程构造与不确定启动锁止、工作者异常和无效结果不泄露数据。独立本地 Python AST 及六个合成测试体实际已通过（不等于 Windows formal、真实提供程序或 UI 验收）；历史独立核心阶段预计 1345 主用例、192 子测试、双语各 2947 键、零跳过；当时尚无 UI，未单独合并或发布。以下实际正式 Windows 验收更新了核心候选状态。

#381 独立核心正式 Windows PR run 52175764281/job161341286815 attempt1 全通过，实际 checkout `435e48990cf4b75a1cfa4761b00c40bdbac0b234`，精确树 `01d5a114bc229a473c7d5def7e21bc96299543fe`，有序父 `72ad9d0c21a5e46d48784d025c36cb6b68350494`、`b9535b2f877e4b6607ece76cee475f1a6791d5c7`。实际 1345 passed、422 warnings、192 subtests、零跳过、494.76 秒，双语各 2947 键及一致性、i18n、隐私、站点、字节编译全部成功，六个新增核心测试全通过：模拟固定 DWORD 读取与调用路径、类型/长度/状态及严格闭合结构，真实线程假传输超时/排空、下一次读取及不确定线程启动入场锁止。没有调用实际注册表提供程序、探测或网络；独立核心不单独合并。

完整 UI 源码候选阶段在现有网络配置文件（Network profiles）面板之后新增独立 NCSI 探测配置面板，无输入或自动读取，只支持显式读取、停止丢弃、清除和可滚动双语详情。逐项显示本机主动探测配置、禁止主动探测策略、禁止被动轮询策略明确 0/1 的各自条目语义及缺失/其他 DWORD/格式未确认/拒绝访问/不可用；不合成有效策略、默认、优先级、实际探测、互联网、VPN/代理路径或故障结论，不显示原始非固定值。独立任务 owner、同步重入、重译、清除、活动关闭及任务排空保护旧结果。错误 owner/无效 payload 仅显示界面格式未确认，不保留无效核心快照。新增仅内存只读 session_blocked 查询，供界面入场/呈现检查，不改变原有原生读取/线程锁止逻辑；即使用户 Stop 丢弃不确定线程启动结果，界面仍显示锁止并禁用读取，清除不能解锁。超时若原工作者仍未排空，用户主动再次读取显示忙；无自动轮询、重试或取消原生调用保证。原网络配置文件、前缀优先级、其他任务、报告、设置及评分不变；不枚举、读取探测端点/内容、DNS、联网、写注册表、防护设置、日志、报告、导出或修复。

新增六个实际离屏 Qt 主用例源码，覆盖闭合三项明示语义/所有无结果状态及中英文滚动详情、正常/放大字体与窄窗、实际按键/错误 owner/payload/失败/停止丢弃/清除/排空/关闭、跨任务与三格式报告/设置及既有网络配置/前缀快照隔离、重译/清除/Stop 同步入场保护、锁止刷显、实际 core 真实线程假原生传输超时/Busy/排空后新读取/不确定启动 Stop 丢弃后锁止，增强既有所有原生控件响应式前后门禁。新增 39 对双语键，不改变既有键或数值、无新重复定义。历史完整 UI 候选阶段预计 1351 主用例、192 子测试、双语各 2986 键、零跳过；当时尚待完整独立审核、正式 Windows 全门禁、精确完整 UI 合并及 postmerge 验收。未调用真实 Windows NCSI 注册表提供程序、未执行探测、联网、设备或修复验证。以下实际验收更新候选状态。

### 2026-12-27 UTC NCSI 完整 UI 已合并，v1.7.77 元数据候选

#381 完整 UI 正式 Windows PR run 52177418401/job161346655334 attempt1 全通过；精确 head `475400ee4a8cde5b76065e5df4843b3b45dc96eb`、实际 checkout `016954c385b05a96edd0b4f617ee8c2a4b4d2212`、精确树 `f5eeb764cf1d28aefd63a9dc9a2a0c2c5653ece2`、有序父 `72ad9d0c21a5e46d48784d025c36cb6b68350494` 与上述 head。实际 1351 passed、444 warnings、192 subtests、零跳过、504.14 秒，双语各 2986 键及一致性、i18n、隐私、站点、字节编译全部成功。六个新增实际离屏 Qt 主用例全通过：固定三项独立配置语义及无结果状态双语、正常/放大/窄窗和滚动详情、实际按键及错误 owner/payload/失败、停止丢弃/清除/关闭/排空、跨任务/报告/设置和既有配置观察隔离、同步入场与重译/清除保护、actual core 真实线程假传输超时/Busy/排空、Stop 丢弃不确定启动结果后仍锁止。原有响应式控制门禁增强；未调用实际 Windows 注册表提供程序、网络或设备。

仅完整 UI squash 合并精确主分支 `32e9b27d8facf7f0cb9348ab88264f89ed59fbf3`，同精确树 `f5eeb764cf1d28aefd63a9dc9a2a0c2c5653ece2`，唯一父 `72ad9d0c21a5e46d48784d025c36cb6b68350494`。实际首次 postmerge Windows CI 52178736044/job161350848185 attempt1 成功，实际 checkout 同一提交，1351 passed、444 warnings、192 subtests、零跳过、512.69 秒，双语各 2986 键并且一致性、i18n、隐私、站点、字节编译全部成功。仅本机三项固定顺序配置观察，不合成、推定有效策略、默认、优先级、实际 NCSI、联网可达、VPN/代理路径或故障。两秒限制调用者等候，不保证原生工作或线程启动结束；实际工作者未排空时不重叠、不自动重试，不确定线程启动锁止本项至应用进程结束，Clear 不解锁。未调用真实 Windows 注册表提供程序；不联网、不枚举、不读探测端点/内容、不写注册表或设置、不修复、不评分、不将结果写入报告或日志。历史 8/15 动作覆盖非本次原生验证。

历史准备记录（2026-12-27 UTC，#382 元数据候选阶段）：仅准备标准十二路径版本元数据，保留旧更新清单五字段、URL、mandatory=false、规范三下载资产名称及网页 2/2/1 链接；以下实际发布验收更新此状态。

### 2026-12-27 UTC v1.7.77 已正式发布并部署（实际验收）

#382 标准十二路径元数据正式 Windows PR run 52180503301/job161356560302 attempt1 成功，实际 checkout `340f372237ebd605f9a56a1cafc03562bce0eddd`，精确树 `46f108d062fbf88face7f481d81f6b96d3af7d12`，有序父 `32e9b27d8facf7f0cb9348ab88264f89ed59fbf3` 和 `9eeabcc0a7eaa151f28cf51c7f728219294b56cb`。1351 passed、444 warnings、192 subtests、零跳过、492.87 秒，双语各 2986 键及全部门禁。squash 合并当时正式主分支 `d7066862fb83be0a19d16af2ded773fb48f94a14`，同精确树，唯一父 `32e9b27d8facf7f0cb9348ab88264f89ed59fbf3`；实际 postmerge Windows CI 52181713536/job161360513008 attempt1 成功，实际 checkout 同一提交，1351 passed、444 warnings、192 subtests、零跳过、526.95 秒，双语各 2986 键及全部门禁。发布前 Pages 52181713491 因资产尚未发布 HTTP404 正常扣留，部署跳过。

正式 Prepare Tag 52183073028/job161364884772 成功，标签 `v1.7.77` 指向上述精确主提交。正式 Release 52183243632/job161365427800 成功，实际 checkout 同一提交，1351 passed、444 warnings、192 subtests、零跳过、522.65 秒，双语各 2986 键及一致性、隐私、站点和打包全部成功。公开 stable/latest Release 500096553 已于 2026-12-27 UTC 正式发布，发行正文按 LF 归一后的 Git blob `6fee80a370275c7606a58f14683b6f6b53a997fa`（6037 字节）与审定 merged 文件完全一致。三项规范资产实际上传及公开校验：安装包 35779300 字节 SHA256 `550f4dadf432f0ca308c02356baedd53476a268c210d3335cc08e814814311ad`；绿色版 51698717 字节 SHA256 `f68e98cd14abac578fa45357d81154f1b3b0ca6e06efe94c1f2c6d910888abfe`；SHA256SUMS.txt 195 字节 SHA256 `11d74536ecb1315a6f3c90f5cffc4ea0922da1a4766066d3f9832c1d82c41673`。实际线上校验文件 HTTP200 两行大写哈希、双空格、CRLF 与发布日志完全相同；独立公开资产列表摘要及三项 HEAD 实际长度也完全匹配，公开最新发行链接跳转 v1.7.77，发行页面正文全部 16 个文本元素与审定双语正文匹配。

发布后自动 Pages 52184544479 构建161369642189/部署161369736296 均成功，同一精确源提交和部署版本；artifact 18005182778，1619788 字节 SHA256 `5a977b63a61c7c123b185a73f1bd69fa8fe9e22347bc14c331cb60224e6ca2c2`，实际部署 Reported success。独立 Python urllib 实际线上中英文官网及 latest.json 均 HTTP200，原始字节/精确 Git blob 分别为中文16677B `378d7f50f54bad97536079a6e8be272c703ab5d0`、英文17537B `de309a924dad74e3d640007415737a555f8e36f7`、更新清单5884B `a3ad1104f5432b5b5eb23e4ed74c5d89225f0e81`；双语规范链接各 2/2/1，更新清单旧五字段、version=1.7.77、URL/releases/latest、mandatory=false。现行正式公开及部署版本为 v1.7.77；未验证真实注册表提供程序、实际网络或修复。

### 常用诊断索引（界面纯导航历史候选与实际验收）

主动梳理现有场景页：精确当前 ScenarioPage 源码有 41 处 lay.addWidget，仅代理/私网/ DNS 三个固定快捷跳转。随着 NCSI、WLAN、端口和网卡观察增多，已有功能入口难找是基于源码的可用性风险推断，不是用户投诉或测量结果。借鉴 [微软 Get Help 症状入口](https://support.microsoft.com/en-gb/support/get-help/windows-troubleshooters) 和 [PowerToys Command Palette 查找工具](https://learn.microsoft.com/windows/powertoys/command-palette/overview) 的导航概念，不复制软件代码，不执行命令。保留三个原快捷跳转及其独立响应式行；新增常用诊断索引按钮置于同一导航容器的另一独立行，独立模态由显式点击打开。端口绑定指引只聚焦实际外部 btn_guide 按钮，不打开它的另一个模态或访问其内部选择器。

候选包含 22 个固定内部 ID（NCSI、网络类别、Wi-Fi 手动指引、WLAN 历史/无线电/PHY、网卡计数、休眠对照、代理环境/WPAD、DNS 后缀/策略/缓存、私网路由/IPv4 邻居、本机 TCP/UDP、远端 TCP、端口绑定指引、MTU、有线链路、RSC），每项固定双语标题、描述和内部现有 hint/控件映射，不从输入动态选择属性或方法。可在本次对话框内最多 120 字符进行本地 NFKC/casefold 分词后所有词均须字面包含，不解析命令、文件、URL、地址、域名或网络数据，不保存检索词、选中项或结果。不改变实际场景面板显示、所有权、输入、运行状态、报告、设置、修复或评分；检索、选择、Enter 在搜索/列表均不启动任务或自动导航，只有显式点击/键盘激活“前往面板”才滚动及聚焦已经存在的控件。目标禁用但仍可见时仍滚动，焦点返回索引按钮，不解锁或取消现有任务。关闭、取消、重译、页面隐藏、过期控件、同步重入均阻止旧选择在模态关闭后导航；索引专用导航在 setFocus、setValue 同步回调后重新核实 epoch、可见页面、模态、精确锚点和控件身份，失效后不再执行后续滚动；同一时刻只允许一个索引，既有三个快捷跳转行为保持。无枚举、联网、实际检测、自动读取、配置修改、执行命令、日志、报告或修复。

新增六个主用例源码：双语固定 ID 与本地字面查询纯合成；全部 22 项的两语言实际 Qt 目标身份、滚动、鼠标/键盘导航和零动作；查询筛选/无匹配/Return 不自动跳转/取消及下次清空；实际异步假读取占用时目标禁用焦点回退及任务/结果不变；模态重译、过期映射、隐藏关闭、同步重入无旧导航；实际 focusChanged 同步重译及真实 setValue 后同步失效均阻止后续旧滚动；正常/窄窗与放大字体下索引按钮、模态列表、全标题、滚动、详情和键盘控制几何。已有快捷跳转与响应式测试保持不变。新增 55 对双语键不删除既有键或增加重复。实际本地 Python AST 和纯模型测试体通过（无真实 Qt、提供程序或网络）；历史 V1 源码候选阶段预计 1357 主用例、192 子测试、双语各 3041 键、零跳过；当时尚待双独立审核及正式 Windows CI，未合并、升版或发布。以下保留各次实际 HOLD 与最终 V9 实际验收。

#383 V2 实际正式 Windows PR run 52187617225/job161379579099 attempt1 HOLD，精确 checkout `a186c2a99374104edae58081dae362fbe61ae546`，base `d7066862fb83be0a19d16af2ded773fb48f94a14`、head `a6d32705639b151920fbd24760d1f3a96f3a8a2f`，目标树 `a94deaa2299fe3047b898120491bc756be9a2602`。实际 10 failed、1347 passed、447 warnings、192 subtests、382.91 秒，后续门禁跳过。五项索引 Qt 测试受错误的端口指引 family 属性影响（其中一项模态未打开），五项既有响应式测试检测到旧快捷行 4 而非 3 个元素。V3 仅修正实际外部 btn_guide 控件引用、将索引独立于旧三个按钮的响应式行，并将新增索引几何测试扩展为验证两个独立行/三原入口不变；原响应式及既有快捷测试完全未修改。V2 未通过，不合并。V3 双审核后正式 Windows CI 52189014552/job161384043269 attempt1 HOLD，精确 checkout `52785080a07877ee48db6728674ba8dbcc3d6e27`，base `d7066862fb83be0a19d16af2ded773fb48f94a14`、head `61b2b46c51093ddd8aacea41f0f0a557babd2df7`，目标树 `19f79118e2d7e1c1b86d32389ef10a6a5b4848c8`。实际 5 failed、1352 passed、452 warnings、192 subtests、490.38 秒，后续门禁跳过；五项既有响应式回归已通过，五项新增 Qt 测试仍 HOLD：NCSI 目标焦点、初始搜索焦点、忙时索引焦点、同步 focusChanged 未收到，以及放大字体选中长描述后 420x360 扩大为 420x438。V4 不降低焦点和安全断言，仅明确真实 offscreen 窗口激活夹具（模态激活及结束后仅在原页面可见且无其他模态时恢复实际所有者窗口），产品不强制激活。将描述置于可聚焦的有界独立垂直滚动视口，保留完整双语文本和自然换行高度，键盘 Tab 可访问描述区域，选择时重置滚动；不改变确认、关闭、查询、导航或现有面板行为。新增几何断言覆盖 420x300/360、完整标签自然高度、视口无横滚及实际上下滚动到描述两端。V3 未通过，不合并。V4 实际正式 Windows CI 52190741888/job161389610229 attempt1 HOLD，精确 checkout `79e7e9817d617630ec01e5e141d09f9296a8bad8`，head `ca302a0696eaba83714e3e9e87b1dbf3bff535d6`、目标树 `f96d262c8242e1717e97fd9cbf52a0c8b72911a1`。实际 2 failed、1355 passed、624 warnings、192 subtests、498.80 秒，后续门禁跳过。全部 22 项双语导航、忙时禁用目标和真实同步焦点重入已通过；剩余键盘单项匹配在 Down 后仅 current 未选中，Go 未启用，以及选中详情后 420x360 增至 420x373。V5 无修饰键方向/首页/末页/翻页先由原生移动，再明确选择当前项（包括单项边界），Space 明确选择当前项；焦点不自动选中，Return/Enter 不接受，选择不跳转，仍须显式 Go。新增实际键盘断言验证 no action、选中以及后续显式 Go。使用独立稳定描述滚动视口最小提示 120x56、首选 240x92，不随描述高度或滚动条改变，外边距 6、间隙 4，保留原 420x300/360 严格窗口、完整文本自然高度和实际滚动两端断言。V4 未通过，不合并。V5 实际正式 Windows CI 52192814076/job161396304554 attempt1 HOLD，精确 checkout `37beef571e707b01cdce9d08cf31ebdd2264e7cd`、head `cfcf7b3877e2b69d1f16023da0c76bf5f3abdf16`、目标树 `37ee544de3462968391dd9547e98f19bd77b083a`。实际 1 failed、1356 passed、624 warnings、192 subtests、526.54 秒；后续门禁跳过。键盘测试通过，唯一剩余几何失败为列表 Sleep/resume comparison 实际 rect(0,19,443,19) 超出 397x61 视口，不能把隐去横向滚动当成完整展示。V6 仍使用原生固定列表模型及选择/键盘语义，以实际视口宽度提供逐行尺寸提示，Qt QTextLayout 按词边界/必要时任意位置换行、全标题无省略；同一计算用于绘制及逐行高度，保留原生焦点/选择底色及对应调色板。视口真正变宽/窄或滚动条出现时合并安排重新布局，逐行纵向像素滚动；无新的动作/输入或外部 I/O。参考 [Qt QListView](https://doc.qt.io/qt-6/qlistview.html)、[QStyledItemDelegate](https://doc.qt.io/qt-6/qstyleditemdelegate.html)、[QAbstractItemView](https://doc.qt.io/qt-6/qabstractitemview.html)。几何测试仍严格 420x300/360、全部真实双语标题可见、无横滚、完整详情自然高度和两端可达；将不适合换行的单行宽度断言替换为独立原生 Qt QTextLayout 的完整标题逐行宽高、实际整行矩形及绘制检查，并在 420x460 对实际不变标题增大其单项字体，强制并验证至少两行完整展示。V5 未通过，不合并。V6 实际正式 Windows CI 52194836649/job161402752795 attempt1 HOLD，精确 checkout `abcb94efd57604cfdffa57b943d7179972e0ee54`、head `44ce4c6cbf1d41db1c3abfe6181a9d9657258b9d`、目标树 `7ea54d8b6d828a1773087a0b9dccb6746282656b`。实际 1 failed、1356 passed、628 warnings、192 subtests、457.47 秒；后续门禁跳过。唯一失败为请求 420x360 初始窗口实际 428x360（未进入该轮标题选择），前面已完成的几何样本和全部其他测试通过，不能宣称整个双语矩阵通过。V7 独立稳定列表最小提示 120x60、首选 240x120，不让动态标题/视口反向扩大窗口；同时针对 Qt 单行搜索原生最小宽度基于整套字体最大字形的可能宽度压力（参见 [Qt QLineEdit](https://doc.qt.io/qt-6/qlineedit.html) 和 [Qt 源码](https://github.com/qt/qtbase/blob/dev/src/widgets/widgets/qlineedit.cpp)），用六个正常字符宽度加 40、最低 140 保留正常输入、内边距/清除入口与原生高度，单行输入保留原生滚动，原双语占位说明也加入无障碍描述。实际几何断言逐控制保留原按钮自然宽高、完整搜索标签、原生搜索高度及可用宽度、完整标题与描述换行/绘制/两端可达、严格 420x300/360，并在失败时提供真实控件/布局尺寸提示及语言/放大倍率，区分实际宽度来源；没有修改其他导航或现有测试。V6 未通过，不合并。V7 实际正式 Windows CI 52196411518/job161407824304 attempt1 HOLD，精确 checkout `1e04082255b7e7eacfcc2bdb10f6bb29941afc83`、head `d02f9714a0c8dcf8a0b504e7d20f62c33be43961`、目标树 `9cb1de118550333c9385299ab5fa4627a996c372`。实际 1 failed、1356 passed、628 warnings、192 subtests、516.10 秒，后续门禁跳过。实际诊断明确 EN 1.6 倍字体、813 场景页，420x360 请求成为 428x360；布局真实按钮行最小 416x41 加外边距 12 正好等于 428，列表 120x60、详情 120x56 并非宽度来源。V8 只将索引模态两个 Ghost 按钮的左右内边距从继承的 18px 改为 12px，不缩字体、不改变上下内边距/边框/焦点样式/原生点击，也不改其余布局或旧快捷入口。新增实际独立原生 QStyleOptionButton 内容矩形/完整双语按钮文本宽高测量，并和实际同字体继承 Ghost 样式对照原生高度不变，在 EN 1.6/420 验证原按钮行需要超过 420、新行不超过 420 且节约至少 8 像素；保持严格整窗 420x300/360、全部标题实际换行与详情两端可达及真实键盘行为，实际鼠标关闭。V7 未通过，不合并。V8 实际正式 Windows CI 52198487482/job161414523660 attempt1 HOLD，精确 checkout `98e1c92b21be9d1faf67abacab08102800868fde`、head `2172abb6d85234d9f7563613364a6da78ace1008`、目标树 `6be5092df95c044250cede380dbe91d5b16a4753`。实际 1 failed、1356 passed、628 warnings、192 subtests、469.09 秒，后续门禁跳过。EN 1.6/813 请求 420x360 初次尺寸及实际标题整行通过，随后选中项后实际 420x367；真实按钮行最小宽度已减至 392（节约 24px，实际最小宽度 404），剩余为实际最小高度 367；不宣称几何矩阵通过。V9 针对真实纵向空间不足，保留现有 60/56 两滚动视口最小高度、原生控制自然高度、标题/详情与完整提示及计数；仅模态上下外边距 6→3（节约 6）、纵向五间隙 4→2（节约 10），左右仍 6，搜索和按钮的独立横向间隙明确保持 4。当前 367px 观测约束下预计有 9px 余量，不能视为实测结果。实际几何断言仍严格 420x300/360，新增所有样本中完整提示/计数自然换行高度和真实布局最小高度不超过目标、以及失败时明确阶段/项目和全量控制/行尺寸；不隐藏提示、改字体/按钮高度、减少文字或放宽原测试。历史 V9 源码候选阶段仍须双独立审核及新精确完整 Windows CI，1357/192/3041 预期不变；未通过的 V8 不合并。

### 2026-12-28 UTC #383 常用诊断索引完整 V9 正式实际验收

V9 双独立源码审核与完整正式 Windows PR 52200340204/job161420432945 attempt1 实际 SUCCESS。精确 checkout `17ed22464ce136fdf64c4e96cb622cb7fb1ca2e0`，精确树 `43ed2f25ed459506585656e46d631218390ca272`，有序父 `d7066862fb83be0a19d16af2ded773fb48f94a14` 和 `ff84ec271de497c1b838221019d3e582d7e48584`。实际 1357 passed、648 warnings、192 subtests、零跳过、470.08 秒；zh=3041、en=3041，一致性/i18n/隐私/站点/源码 byte-compile 全门禁成功。完整 #383 squash 合并主分支 `f559a5a8a02d8069795c40ec927fd6b4808da16e`，唯一父 `d7066862fb83be0a19d16af2ded773fb48f94a14`，同精确树。实际 postmerge Windows CI 52201539359/job161424220429 attempt1 checkout 同一主提交，实际 SUCCESS，1357 passed、648 warnings、192 subtests、零跳过、457.63 秒；双语各 3041 键及全部门禁成功。

最终源码保留 22 现有固定身份的纯本地双语索引和原三个快捷入口；独立模态、120 字符固定文本检索，显式 Go 后精确目标滚动/聚焦，禁止自动读取/修复、命令、网络、日志/报告/设置/保存。确认前搜索/选择/Enter、取消不导航；禁用目标仅定位且焦点回退索引，不改变活跃工作；重译、隐藏、失效目标和同步焦点/滚动回调之后再次核实身份、epoch、可见性及原锚点，避免后续旧操作。V2 至 V8 的失败都曾被正式门禁扣留，最终 V9 完整实际离屏 Qt 已通过 22 项双语、真实键盘/鼠标、无动作/忙时保护、同步重入、813/570 场景页、正常与 1.4/1.6 倍样式字体、570×460 与 420×300/360 模态、实际全标题完整逐行 Qt 布局/行矩形与抓取、强制换行、完整提示/计数自然高度、独立详情滚动首尾、完整原生按钮内容与原先快捷入口回归。实际抓取不是 OCR/像素级文字识别；未验证真实系统提供程序、网络、设备、所有实际 DPI、字体或辅助技术组合。

历史 v1.7.78 元数据准备记录：标准十二路径版本元数据保留旧更新清单五字段、URL、mandatory=false、规范三资产名称和网页 2/2/1 下载链接；当时尚未执行标签/正式发行，以下实际验收更新此状态。

### 2026-12-28 UTC v1.7.78 已正式发布并部署（实际验收）

#384 标准十二路径元数据独立双审核后正式 Windows PR run 52203375855/job161430099979 attempt1 SUCCESS，实际 checkout `4ffe60320fe005e611f8b7a66f7da3f089d7cdac`，精确树 `8eac7614da62305672982f1c01bea77ec4090844`，有序父 `f559a5a8a02d8069795c40ec927fd6b4808da16e` 和 `d356db4ce1501d8baa81df4f628a79a7ef1c7b07`。1357 passed、648 warnings、192 subtests、零跳过、529.19 秒，双语各 3041 键及全部门禁。精确 squash 合并正式 main `4099f89074a78b04aed999b17073d3dad0b84142`，同树，唯一父 `f559a5a8a02d8069795c40ec927fd6b4808da16e`。实际主分支 CI 52204639481/job161434190987 SUCCESS、checkout 同提交，1357 passed、648 warnings、192 subtests、零跳过、468.24 秒，双语各 3041 键及全部门禁。发布前 Pages 52204639534 精确源提交，资产尚未发布 HTTP404，正常扣留部署。

正式 Prepare Tag 52205928381/job161438324307 SUCCESS，标签 v1.7.78 精确指向上述主提交；正式 Release 52206063301/job161438763397 SUCCESS，实际 checkout 同一提交，1357 passed、648 warnings、192 subtests、零跳过、479.71 秒，双语各 3041 键及一致性、隐私、站点、打包与全部上传门禁。公开 stable/latest Release 500243219，正式 v1.7.78 双语发行正文归一 LF 精确 Git blob `5a132035d0cdc46c78a3500531d25cd711b0d698`（4769B）。规范资产实际上传：安装包 asset955646156、35801623B、SHA256 `5710cc0c0cf731e27b4566a3596b6333c262e6e00d632a6168456adc14e63c5a`；绿色版 asset955646165、51718263B、SHA256 `b2cf97963cf1577f3b74342deb5bc69eb037e3509b3669d962688e0eb63249a2`；校验文件 asset955646154、195B，公开独立 Python 实际 HTTP200、两行大写哈希、双空格、CRLF 原始内容与正式日志完全一致，SHA256 `ff03e7b0560d9c69cd93df916300b272389193b400a76ec521faa99735513f7a`。

发布后自动 Pages 52207433144 构建161443101050/部署161443205222 均 SUCCESS，精确 checkout/部署版本同一主提交，artifact18014931596、1619234B、SHA256 `2f4b39c7ba4db3ba511969fd098da05d13d3cb01cd6fa633ce17a358bb70cbcc`，02:10:42 UTC Reported success。实际公开独立 Python urllib 中英文官网与 latest.json 均 HTTP200，原始字节/Git blob 中文16636B `dd8037bf29f2a5978191bacd00f17a78c42e6073`、英文17460B `f813464e2a8a3754f0d8107ca41ef70fc1badad3`、更新清单4616B `6180a11d439647759a9f069e3c3c14429aee9005`；双语规范下载各 2/2/1，旧五字段、version=1.7.78、URL/releases/latest、mandatory=false 完全匹配。现行正式公开及部署版本 v1.7.78，未验证真实提供程序、网络、设备或所有 DPI/辅助技术组合。

### 诊断详情页“跳过与执行失败”组合筛选（界面历史候选与实际验收）

精确现行 DiagnosePage 源码原状态筛选 all、attention（仅 warn/critical）及六项独立状态，用户若想一次查看体检中未完成的观察须先后切换 skip、failed。现有 Attention 显式表示警告及严重；组合筛选是源码可用性改进推断，不是用户投诉或实际故障率。微软 [NdfDiagnoseIncident](https://learn.microsoft.com/en-us/windows/win32/api/ndfapi/nf-ndfapi-ndfdiagnoseincident) 将等待超时与成功诊断区分，[Visual Studio Test Explorer](https://learn.microsoft.com/en-us/visualstudio/test/run-unit-tests-with-test-explorer?view=vs-2022) 区分失败、通过、跳过与未运行；借鉴展示已知执行结果状态，不调用这些提供程序。

新增固定内部 `incomplete`，仅以已有 `_result_status` 精确 canonical skip 或 failed 筛选当前完整报告列表；failed 优先规则不变，即带执行错误的 SKIP 等仍显示 failed。既有 all、attention、六个独立状态、原始顺序和行身份均保留。不枚举本次未返回的其他检查，不判定检查为何跳过，不计算覆盖率或推断异常/成功。仅在非空当前报告选组合时附短双语中性提示“跳过可能是有意的；两种状态均不能证明网络正常或故障”，计数可见与无障碍名称同步，空报告、迟到报告、无匹配、重译等保留现有所有权与选择规则。无扫描、补跑、Provider、网络、权限、修复、修改报告/评分、导出、设置、日志、剪贴板或持久化。

原测试闭合集合扩展一项预期、原有全部状态语义及实际 Qt 断言保留。新增一项实际 Windows 离屏 Qt 源码用例，双语 1080x700/14pt 下实际鼠标与键盘选组合、路径只保留正确行、SKIP+error/失败 proxy canonical 优先、源报告分值/身份/序列化不变、独立 skip/failed 与组合切换选择保留或清除、隐藏/失败 proxy 不启动 Windows 设置、历史/迟到报告/实际替换、无匹配和空状态的可见/无障碍计数与中性提示、字体/详情几何；既有诊断状态、工具与报告不变。历史候选阶段新增两对双语键，预计 1358 主用例、192 子测试、双语各 3043 键、零跳过；当时尚待双独立审核及精确正式 Windows CI，未合并、升版或发布。

### 2026-12-29 UTC #385 组合筛选正式实际验收

双独立源码审核与完整正式 Windows PR 52431680252/job162192480638 attempt1 SUCCESS，实际 checkout `e9c716ea89cc9553b0ee0211608325abfb867090`，精确树 `4680e6cd947d777b47b0fdac8d214867c40d2c84`，有序父 `4099f89074a78b04aed999b17073d3dad0b84142` 和 `b0c268930c55dc195e5b7260cd6dd432db65c476`。实际 1358 passed、648 warnings、192 subtests、零跳过、519.12 秒，双语各 3043 键及一致性、i18n、隐私、站点、源码 byte-compile 全门禁成功。完整 #385 squash 合并主分支 `b9e74c6728baa773fadfdcaddacb208f73ad7a64`，唯一父 `4099f89074a78b04aed999b17073d3dad0b84142`，同精确树。实际主分支 CI 52433009747/job162197008179 SUCCESS、checkout 同提交，1358 passed、648 warnings、192 subtests、零跳过、493.47 秒，双语各 3043 键及全部门禁。

实际 Windows 离屏 Qt 通过原筛选回归及新增组合筛选，含双语 1080×700/14pt、鼠标与键盘、规范失败优先、当前源行保持或清除、历史/迟到/替换报告、无匹配/空状态、可见/无障碍计数和简短中性提醒、报告身份/序列化/分值不变、隐藏/失败 proxy 不启动设置。仅显示层与合成/mock 测试，不验证实际网络、提供程序、所有 DPI 或辅助技术组合。

v1.7.79 仅准备标准十二路径版本元数据，保留旧更新清单五字段、URL、mandatory=false、规范三资产名称和网页 2/2/1 下载链接。须双独立元数据审核、完整正式元数据 PR 和精确合并主分支 CI、正式 Prepare Tag/Release 三项资产和校验、发布后自动 Pages/实际线上内容核验，方可报告正式发布。当时尚未执行 v1.7.79 标签或公开发行，当时现行正式公开及部署版本为 v1.7.78。


### 2026-12-29 UTC v1.7.79 正式发布及 #387 已保存 Wi-Fi 网络回顾候选

v1.7.79 主分支实际 `27299ca46d9f84b2a2fee1faadfcd08406eb1a80`，Windows CI 52437668404 全门禁成功；官方 Prepare release tag 52440700407、Release 52441046781 及发布后 Pages 52442315803 均成功。正式公开 release 501821991 非草稿、非预发布，三个规范资产已发布，正式版本现为 v1.7.79；此历史记录不代表后续候选已发布。

Windows 无法重新连接之前使用过的 Wi-Fi 与已有“找不到 Wi-Fi 网络”可见性指引是不同情景。独立按钮“查看已保存的 Wi-Fi”先展示简短安全提醒，包括密码/其他登录信息、可能中断和受管理网络咨询 IT，然后仅由另一次明确的鼠标或键盘操作请求固定 `ms-settings:network-wifisettings` 页面；请求失败显示手动设置路径，不泄露异常细节。打开、切换语言、关闭、取消、过时接受、不可见或禁用的入口不触发请求，原有可见性指引不变。新的查找诊断入口仅定位控件，不触发打开、联网、读取/枚举配置文件、忘记/重连网络、任何修改或修复建议，不改变报告、评分或设置。不保证 Windows 页面实际可用或问题得到解决。参考 [Microsoft Wi-Fi 连接排查](https://support.microsoft.com/en-us/windows/experience/connectivity-networking/fix-wi-fi-connection-issues-in-windows) 和 [Windows 设置 URI](https://learn.microsoft.com/en-us/windows/apps/develop/launch/launch-settings)，公开用户个案仅作为情景示例，不代表流行程度或故障成因。

#387 V1 正式 Windows PR 52442390747/job162228376774，head `76fe65cb55b7ae9edbee3281aa76c5978312db0a`，实际 checkout `5b9bc6a643176569bbba30e6aa1169589f0a190c`，有序父 `27299ca46d9f84b2a2fee1faadfcd08406eb1a80` 和上述 head，精确树 `f5ff35d593a2cbac4885ae725094b2096bfe4790`。实际 pytest 1362 passed、666 warnings、192 subtests、零跳过、550.27 秒，包括新增四项实际 Qt/源审测试和已有索引回归；一致性语言各 3055 键通过，但第 10 节因旧 HANDOFF 计数 1358 未更新而失败，后续 i18n、隐私、落地页和字节编译未执行，整次 CI 不通过。无实际 Windows Settings 页面启动、真实 Wi-Fi 或配置文件读取。

V2 仅增加一个几何及默认键盘焦点测试和本 HANDOFF 现行计数/状态修正，不改变产品源码。候选测试覆盖中英文 520×365 正常字体、380×310 放大字体与恢复正常，独立新 QLabel 自然高度、滚动可达、按钮不重叠；初始 Close 焦点不由测试制造，Space 关闭、Tab 可到达 Open、Escape 不请求系统页。当时静态主用例预期 1363、既有 192 子测试和双语各 3055 键，尚待完整正式 Windows CI，未合并或发布。


### 2026-12-29 UTC #387 V2 完整正式实际验收与 v1.7.80 元数据候选

V2 双独立源码审核；正式 Windows PR 52444357882/job162234915610 attempt1 SUCCESS，head `688152907df3ea4cc4fca276f71b84bdb647eb50`，实际 checkout `f60f28322fd43ea85ca7ab006d4e754bbf4e7f7c`，精确树 `3286a62c979147882c3c4e16e7607c4241c138a2`，有序父 `27299ca46d9f84b2a2fee1faadfcd08406eb1a80` 和上述 head。实际 1363 passed、671 warnings、192 subtests、零跳过、510.96 秒，双语各 3055 键及一致性、i18n、隐私、站点、源码 byte-compile 全门禁成功。正式 squash 合并主分支 `5f511760ff77841995e283b3352915d3f33e7e5a`，唯一父 `27299ca46d9f84b2a2fee1faadfcd08406eb1a80`，同一精确树。实际主分支 CI 52445703982/job162239295518 SUCCESS，checkout 同提交，1363 passed、671 warnings、192 subtests、零跳过、526.66 秒，两语言各 3055 键及全部门禁。

新增实际离屏 Qt 验收包含中英文固定入口与手动提醒、鼠标和键盘、过期确认/隐藏与禁用、失败反馈、原报告和结果不变、原查找诊断目标回归及 23 项导航、未制造初始 Close 焦点、Space 关闭、实际 Tab 到达 Open、Escape 不请求系统页、正常 520×365／放大字体 380×310／恢复正常、独立 QLabel 自然高度与滚动可达、按钮不重叠。验证模拟 `os.startfile` 固定 URI 请求，未真实启动 Windows 设置、读取无线配置、忘记/重连网络或修改配置；不证明实际 Wi-Fi 可用性、修复效果、所有 DPI 或辅助技术组合。

v1.7.80 标准十二路径元数据候选，仅在上述产品验收基础上更新版本、双语发布说明、CHANGELOG、README 的下载文件名与索引当前 23 项计数、官网双语版本/亮点/规范 2/2/1 下载链接及更新清单五字段，保留旧发布 URL、mandatory=false、既有范围和产品源码。仍须双独立元数据审核、完整正式元数据 PR 和精确合并主分支 CI、官方 Prepare Tag/Release、三项公开资产与校验、发布后自动 Pages 及实际线上内容核验；当时未执行 v1.7.80 标签或公开发行，当时正式公开和部署版本仍为 v1.7.79。


### 2026-12-29 UTC v1.7.80 正式发布与独立线上验收

标准元数据 #388 双独立源码审核，精确 head `3e2451e799797944df7dcfe9f9780f44350c8b21`，完整正式 Windows PR 52447541735/job162245371820 SUCCESS，实际 checkout `317a383955e6dee78d0bf1cbafa4b9546c8b3c8d`，精确树 `62df60e7284ca0b99f3c2a04d8ad9f2f0f439020`，有序父 `5f511760ff77841995e283b3352915d3f33e7e5a` 与上述 head；1363 passed、671 warnings、192 subtests、零跳过、516.86 秒，双语各 3055 键及全门禁。正式 squash 合并主分支 `ff638aee8086eb2670e0bfedb4b5b798a8462960`，唯一父 `5f511760ff77841995e283b3352915d3f33e7e5a`，同精确树；主 CI 52448932798/job162249991629 SUCCESS，checkout 同提交，1363 passed、671 warnings、192 subtests、零跳过、501.53 秒，各 3055 键及全部门禁。发布前 Pages 52448932810/job162249991531 唯一预期门禁为新版本公开资产尚不存在（HTTP 404），未部署候选页。

官方 Prepare release tag 52450274929 SUCCESS，实际 lightweight `refs/tags/v1.7.80` 指向 `ff638aee8086eb2670e0bfedb4b5b798a8462960`；Release 52450373995/job162254774911 SUCCESS，实际 checkout 同提交，1363 passed、671 warnings、192 subtests、零跳过、545.20 秒，双语各 3055 键，全部构建/审计/打包/发布门禁。正式公开 release 501881973（非草稿、非预发布、latest，2026-12-29 04:51:00 UTC），双语正文完整归一化 LF 精确匹配 Git blob `bcfe3cd246a538b3079488f67807b931bd34d092`，4054 字节。Setup.exe 资产 962873232，35800559 字节，SHA256 `fef5a8a324355d702a368dfaac9d0f258ae7cb388975673448e85e69fcaae518`；portable.zip 资产 962873233，51725836 字节，SHA256 `4d8460105170d4c8c4d2f733265ccaa511f0a83bee0e364b1d95e3c11292c99f`；SHA256SUMS.txt 资产 962873234，195 字节，SHA256 `2d3a9451bba677a50b078da2129704128af4034de0190ca478c3ff7a334d0cca`。公开原始校验文件独立 HTTP 读取核对两条大写 SHA256、两个空格、CRLF、准确资产名、长度和实际摘要；不声称安装包签名或真实安装体验。

发布后自动 Pages 52451827919 构建 162259562708／部署 162259698957 均 SUCCESS，源提交 `ff638aee8086eb2670e0bfedb4b5b798a8462960`。独立实际线上 HTTP 200：中文 16641 字节 Git blob `b00d753b15c405e6d98318657668b090b7b71935`，English 17452 字节 `20b937da1683e0caf58a3fab6905b996e95b56a6`，latest.json 3901 字节 `579da733b69a7870898dd73e6863995d1e634324`，均与源精确一致；两页各 2 安装包、2 绿色版、1 校验链接且无上一版本，更新清单保留五字段、版本 1.7.80、正式 latest URL 和 mandatory=false。v1.7.80 正式公开和部署验证完成。

### 2026-12-29 UTC 时间准确性语义修正与证书有效期手动设置指引（新源码候选）

已有环境自检把本地 ntdll.dll 文件修改时间与当前本机时间的绝对差值作为时钟准确性的阈值，过一年倾向报告故障、差值以内倾向报告正常，文件不可读也报告成功。文件时间是文件元数据，可被设置，不是独立参考时钟；旧文件可能导致误报，错误时钟也可能落在原阈值以内。保留原八行和前七项环境检查原探测流程及顺序，移除仅第八行文件时间读取和阈值判断；此行展示“系统时间／未独立验证时钟准确性”，EnvCheck.ok 采用明确的 None（未确认）、severity='unknown' 中性显示且无修复提示。界面只对显式 False 的实际失败显示原修复提示；现有未知状态的可视/无障碍文字保留，不把未知算作实际故障或成功。精确基线全文件核验及调用者检索仅见 MainWindow._show_env_checks 到 _EnvDialog，无聚合、评分或报告结论消费者。此行不读取系统文件、当前时钟、NTP 源或状态，不执行查询、同步、提权或配置修改，不新增时间检测工具。依据：[Microsoft 文件时间](https://learn.microsoft.com/en-us/windows/win32/sysinfo/file-times)、[GetFileTime](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-getfiletime)、[SetFileTime](https://learn.microsoft.com/en-us/windows/desktop/api/fileapi/nf-fileapi-setfiletime)、[Windows Time 服务](https://learn.microsoft.com/en-us/windows-server/networking/windows-time-service/how-the-windows-time-service-works)。

部分证书有效期错误的用户需要核对 Windows 日期和时间，而已有网页分层计时已在真实捕获的证书验证失败中产生中性尚未生效／已过期类别。本候选仅在当前实际报告、当前可见且选中的网页分层计时 WARN/CRITICAL 结果含精确合法 Metric 类型、固定名称、中性 ok=None 和固定两项有效期备注键时显示“核对 Windows 日期和时间”入口，拒绝历史/替换/隐藏/失效选择、执行失败、其他证书类别、畸形指标及自由文本匹配；原代理设置按钮和显示/筛选路径保持。仅显式鼠标或键盘激活当前可见启用按钮后请求固定 `ms-settings:dateandtime` 页面；失败提示手动路径，不泄露异常详情，不解析指标值、URL 或证书文本为启动目标。证书链中证书可能无效，即使本机时间正确；不据此判定时钟、浏览器路径或服务端故障，不随意改时间或绕过证书验证，受管设备请咨询 IT。此入口不读取或修改日期时间设置、不同步、不联网、不创建检测样本、不改变报告、评分、修复或原证书验证。参考 [Microsoft 证书有效期](https://learn.microsoft.com/en-us/windows/win32/com/com-error-codes-4)、[Windows 日期时间设置 URI](https://learn.microsoft.com/windows/apps/develop/launch/launch-settings-app)；实际用户公开个案说明困扰但不代表流行程度或故障成因。

两项现行候选为独立来源的范围受限合并复核；产品版本及现行发布/官网元数据仍为 v1.7.80。预计新增 7 主用例（环境中性边界/八行顺序/真实 Qt 状态语义三项；固定 URI 双语、精确当前选择及鼠标键盘/放大字体、过时与畸形指标拒绝、失败提示四项）与 5 对双语键，静态主用例 1370、原 192 子测试、双语各 3060 键；只作为待正式 CI 的源码预期，不声称实际新的 Qt/Windows、网络、设置启动或时钟正确性验证。v1.7.80 原正式发布不变，新候选须双独立源码审核、完整正式 Windows CI 和精确主分支门禁，之后方可升版、正式发布及实际线上核验。


### 2026-12-29 UTC #389 V1 实际 Windows 门禁 HOLD 与 V2 窄幅日期时间入口布局修正

#389 V1 正式 Windows PR 52452709302/job162262453072，head `1220cc2410e3ec8010192263d62859263b01b6f2`，实际 checkout `0e162b4aab985096e12d02fb9ef32bd569b17a80`，有序父 `ff638aee8086eb2670e0bfedb4b5b798a8462960` 与上述 head，精确树 `9ea8cb8a03d8c92191ef19a87ca09dbaca3025f8`。实际 pytest 1369 passed、1 failed、674 warnings、192 subtests、零跳过、503.74 秒；仅 `test_current_exact_neutral_validity_selection_and_language` 的实际英文放大字体几何断言失败：900×650 下日期时间按钮实际宽 340，小于原生所需 462（文字宽 448）。这是新入口的实际显示裁切风险，非测试放宽理由；其余时钟中性语义及 TLS 入口源码/Qt 回归实际通过，后续一致性、i18n、隐私、站点、源码编译门禁未运行，整次 CI 不通过，未合并或发版。

V2 窄修仅针对上述新日期时间按钮：保留完整当前双语原生文本/无障碍名称、原 tooltip/描述、焦点策略和明确鼠标/键盘激活，按当前详情面板和控件宽度在必要时于 Windows 后分两行原生绘制，采用原生 QStyle 文本尺寸和可缩小的换行最小宽度，延迟刷新几何避免布局同步重入；原资格判断、当前行/历史/替换/畸形状态拒绝及固定 URI 启动逻辑完全不变，原 proxy 设置入口、报告、评分、修复和时间设置均不变。既有失败用例保留原实际 900×650/放大字体自然布局及键盘启动断言，再显式收窄可由用户调整的详情分隔窗至原量级以确保覆盖换行，并增加双语正常/放大/恢复、完整规范可见文本与无障碍名称、每行自然宽度、原生多行高度和实际面板包含、英文确实需要双行而非省略/放宽，以及未激活不请求系统页。没有新增测试函数、文案键或原生调用。静态预期仍为 1370 主用例、192 子测试、双语各 3060 键，V2 尚待完整正式 Windows 验收。


### 2026-12-29 UTC #389 V2 完整正式实际验收与 v1.7.81 元数据候选

V2 双独立源码审核，正式 Windows PR 52454777262/job162269203496 attempt1 SUCCESS，精确 head `d925605493e23ce6811a6399dc79ef89774b48b5`，实际 checkout `dd65a0d506a4ca071b8b5e2de1a27e30c2a3d39a`，精确树 `e78a10e22f6a024c1b52daf469d0a1700eb0adb9`，有序父 `ff638aee8086eb2670e0bfedb4b5b798a8462960` 和上述 head。实际 1370 passed、674 warnings、192 subtests、零跳过、537.29 秒，双语各 3060 键及一致性、i18n、隐私、站点、源码 byte-compile 全门禁。正式 squash 合并主分支 `67a8a70588a1e43008994555f9c3cbce5fad9e67`，唯一父 `ff638aee8086eb2670e0bfedb4b5b798a8462960`，同一精确树。实际主分支 CI 52456271568/job162274142585 SUCCESS，checkout 同提交，1370 passed、674 warnings、192 subtests、零跳过、565.06 秒，双语各 3060 键及全部门禁。

实际环境自检中性状态及八行原顺序、前七项原流程、日期时间入口精确当前结果资格、固定 URI 模拟请求、鼠标及键盘、过时/其他证书类别/畸形指标拒绝、失败手动路径等回归通过；V1 真实英文按钮裁切风险已通过 V2 实际 Qt 的原 900×650 放大字体和收窄详情面板、双语正常/放大/恢复、完整规范文本/无障碍名称、各行原生宽度和多行高度、实际面板包含测试验证修正。未真实打开 Windows Settings，未核实实际时钟准确性、证书链、网络路径或修复效果；无时钟读取/同步/修改、额外网络探测、绕过证书验证或报告评分修复逻辑修改。不证明所有 DPI、字体、提供程序或辅助技术组合。

v1.7.81 标准十二路径元数据候选，只更新品牌/安装脚本版本、双语发布说明、CHANGELOG、README 下载文件名、官网双语版本/亮点/规范 2/2/1 下载链接及更新清单五字段，保留旧发布 URL、mandatory=false、原 23 项导航计数与产品源码。仍须双独立元数据审核、完整正式元数据 PR 和精确合并主分支 CI、官方 Prepare Tag/Release、三项公开资产与校验、发布后自动 Pages 及实际线上内容核验；未执行 v1.7.81 标签或公开发行，当前正式公开和部署版本仍为 v1.7.80。


### 2026-12-29 UTC v1.7.81 正式发布与独立线上验收

标准元数据 #390 双独立源码审核，精确 head `5d41a534e06248f92f8ee9c2d84fe37b86787f79`，完整正式 Windows PR 52458558607/job162281628087 SUCCESS，实际 checkout `8a29de1f3a95320a2b18248e4673f07066ed551c`，精确树 `dd92ddb1b07f7a07f8924a571601561d4f56d9c5`，有序父 `67a8a70588a1e43008994555f9c3cbce5fad9e67` 与上述 head；1370 passed、674 warnings、192 subtests、零跳过、525.92 秒，双语各 3060 键及全门禁。正式 squash 合并主分支 `51c3ad02aabc8636d01d780b125dcba7ab1d3c07`，唯一父 `67a8a70588a1e43008994555f9c3cbce5fad9e67`，同精确树；主 CI 52459905164/job162286023788 SUCCESS，checkout 同提交，1370 passed、674 warnings、192 subtests、零跳过、541.43 秒，各 3060 键及全部门禁。发布前 Pages 52459905157/job162286023347 唯一预期门禁为新版本公开资产尚不存在（HTTP 404），未部署候选页。

官方 Prepare release tag 52461334981/job162290722055 SUCCESS，lightweight `refs/tags/v1.7.81` 指向 `51c3ad02aabc8636d01d780b125dcba7ab1d3c07`；Release 52461485549/job162291206565 SUCCESS，实际 checkout 同提交，1370 passed、674 warnings、192 subtests、零跳过、533.35 秒，双语各 3060 键，全部构建/审计/打包/发布门禁。正式公开 release 501952586（非草稿、非预发布、latest，2026-12-29 06:16:38 UTC），双语正文完整归一化 LF 精确 Git blob `0f46f48e1bb4e8d05de5c7e0da56b0aa273a8b81`，4202 字节。Setup.exe 资产 963233303，35809219 字节，SHA256 `4cbf2c1cf02fc8df280dcbafb1dfd55e4cf49cc7f30842d57c1704e83ed0a9a3`；portable.zip 资产 963233293，51729626 字节，SHA256 `9473eee21b792dce25f6f91a4b9c6a745cff48a8d0d1bed653ad6c69c9cf6f43`；SHA256SUMS.txt 资产 963233298，195 字节，SHA256 `1c5bb38f2d9c59f6914247c3b57b2c70234e63b5fbf5e8bcd9f47dd447e0d51a`。公开原始校验文件独立实际 HTTP 200，完整两条大写 SHA256、双空格、CRLF、准确资产名、长度和实际摘要与正式日志完全一致；未声称安装包签名或实际安装体验。

发布后自动 Pages 52463013637 构建 162296203042／部署 162296310778 均 SUCCESS，精确 checkout 与部署版本 `51c3ad02aabc8636d01d780b125dcba7ab1d3c07`，artifact 18119249493、1618687 字节、SHA256 `fae9fe20583d83a4ce3e60fc8b6ed8849a3b5a0ebfc49c1a02a46717db15eb43`，06:17:34 UTC Reported success。独立实际公开 Python urllib HTTP 200：中文 16650 字节 Git blob `a01433299ef3decc95f453a42adeb49a3dcc78da`、English 17487 字节 `6d64c998bec0fa0f6f95b11d7d32b106e697d8c0`、latest.json 4053 字节 `33d4d4b437e58abf1764c3e4c8d2a9ee636596f6`；均与源精确一致。两页各 2 安装包、2 绿色版、1 校验链接且无上一版本，更新清单五字段、version=1.7.81、正式 latest URL 和 mandatory=false 完全匹配。v1.7.81 正式公开发布和部署验证完成。

### 2026-12-29 UTC DHCP 续租执行记录的隐私与阶段语义优化（源码候选）

公开用户个案中有 Windows DHCP/APIPA、续租超时和服务排查困扰；仅作为场景例子，不能推断发生率、LanPulse 因果或网络故障具体原因。参考 [Windows ipconfig 命令](https://learn.microsoft.com/windows-server/administration/windows-commands/ipconfig)、[Windows DHCP 客户端排查](https://learn.microsoft.com/en-us/troubleshoot/windows-server/networking/troubleshoot-problems-dhcp-client)。现有 DHCP 续租执行记录复制 ipconfig 的完整原始控制台输出，包括可能包含本机其他配置的信息；原始命令错误和异常文本还可能进入动作详情、错误及提示。新候选只调整这个既有直接操作的阶段记录及失败说明，不新增工具或探测。

仍使用原精确 release/renew 命令、同一目标别名、30/60 秒时限、原备份、前后新鲜目标/GUID/明确启用 DHCP 模式核验、等待和读回、成功必须原网卡唯一确认及规范非 APIPA 首 IPv4 的 Windows AddressState Preferred；不验证互联网可达性。释放返回非零的现行流程仍经原新鲜护栏后考虑原计划续租；没有新增自动重试、补偿、探测或服务操作。数值返回码保留，命令等待超时或执行器无法执行的提示区分；不等于确认命令无实际效果。无法获得合法释放状态时不发送续租；意外命令异常通过固定本地化错误进入既有引擎失败路径，读回异常固定提示未确认，均不复制原异常详情。保留用户选择识别所需的目标别名/GUID、原新 IPv4/网关与本机备份证据，不是匿名化。失败提示人工核对预期连接、按需使用既有“读取 DHCP 客户端”只读观察服务状态并咨询 IT 或路由器管理员；命令失败或服务状态不确定故障成因，不改变系统策略。

旧原修复测试、身份与模式护栏、备份和恢复行为均保留。新增三项合成测试覆盖成功/非零/超时/执行器失败、原始输出及异常私有标记不外泄、畸形命令状态/释放后护栏失败不发送续租/读回异常、原准确命令次数与时限及备份不变，并在真实离屏 Qt 验证错误提示/动作 tooltip 的合成文本和本地化人工指导；尚未执行新候选正式 Windows CI。两语言各加入八项固定阶段和人工指导文案，并修正两项已有失败/目标未确认措辞；静态预期 1373 主用例、原 192 子测试、双语各 3068 键，不声称真实 DHCP 操作、命令执行、地址变化、恢复或网络验证。候选基于已正式发布的 v1.7.81 精确主分支，仍保持版本元数据及官网不变，须双独立源码审核、完整正式 Windows PR 和精确主分支门禁，之后另行审核发版元数据。


### 2026-12-29 UTC #391 V2 完整正式实际验收与 v1.7.82 元数据候选

V2 双独立产品源码审核及 HANDOFF 两处当前静态计数修正的独立差异审核，正式 Windows PR 52464581781/job162301370941 attempt1 SUCCESS，精确 head `79f5d979e9b029591e28431e670cea90513596d0`，实际 checkout `35eb7c97063fb75042e987c7278740788e9ccb14`，精确树 `2db4e5b750ff96e95db3257da0d6424d3b9425c8`，有序父 `51c3ad02aabc8636d01d780b125dcba7ab1d3c07` 与上述 head。实际 1373 passed、674 warnings、192 subtests、零跳过、485.06 秒，双语各 3068 键及一致性、i18n、隐私、站点、源码 byte-compile 全门禁。正式 squash 合并主分支 `37462f8b841a61db7f5c46b7529f5fdc4ff439da`，唯一父 `51c3ad02aabc8636d01d780b125dcba7ab1d3c07`，同精确树。实际主分支 CI 52465966968/job162305926138 SUCCESS，checkout 同提交，1373 passed、674 warnings、192 subtests、零跳过、500.69 秒，双语各 3068 键及全部门禁。

原 DHCP 续租测试、原有目标/模式/地址状态验证、备份、命令/计时/读回等保护继续通过。新增三项合成测试验证记录保留必要目标/状态、原控制台输出及命令或读回异常私有标记不入合成动作收据/错误/tooltip、非零/超时/执行器失败与无法确认状态、释放后护栏阻止续租、无新增重试/补偿/探测等，并通过实际离屏 Qt 中英文提示。未执行真实 DHCP 释放/续租、真实读回、联网、服务修改或恢复；不证明实际地址、故障原因或网络恢复。记录仍可能包含目标别名、GUID、原新地址/网关和本机备份，不声称匿名化。

v1.7.82 标准十二路径元数据候选，仅更新品牌/安装脚本版本、双语发布说明、CHANGELOG、README 下载文件名、官网双语版本/亮点/规范 2/2/1 下载链接及更新清单五字段，保留旧发布 URL、mandatory=false、现有 23 项诊断导航计数、全部产品源码。仍须双独立元数据审核、完整正式元数据 PR 和精确合并主分支 CI、官方 Prepare Tag/Release、三项公开资产与校验、发布后自动 Pages 及实际线上内容核验；未执行 v1.7.82 标签或公开发行，当前正式公开和部署版本仍为 v1.7.81。

### 2026-12-29 UTC v1.7.82 正式公开发布及站点部署

上述 v1.7.82 元数据候选段落保留当时历史状态。标准元数据实际已合并精确正式 main `b4cf00a8269021529a33a2541f849e1e88b73c28`，精确树 `9a9a0f386c1e110d82dd71b6446870a91a620d46`。正式 Release 52476779078/job162341344345 SUCCESS，实际 1373 passed、674 warnings、192 subtests、零跳过、493.87 秒，双语各 3068 键与一致性、i18n、隐私、站点、源码及发布门禁通过。公开 stable/latest Release 502057257 于 2026-12-29 08:05:35 UTC 正式发布。规范资产独立核验：安装包 asset963721056、35811970B、SHA256 `a972399de5eaaad7c39f625a7de88683c1afc02102df68207803109000dc2ca7`；绿色版 asset963721054、51729491B、SHA256 `fd68103102c60cdd6e1bcf878b8dcd236cd940b60adbf957f2f4128f386adf48`；校验文件 asset963721062、195B、SHA256 `df69b14f553bbc2787334c6307a22c6fc558578d604fbe6374ee294e45c3d0d0`。发布后正式 Pages 52478363988 build162346533530/deploy162346674082 SUCCESS，独立线上中英文页面、latest.json 和公开校验文件与精确发布内容核验通过。

现行正式公开并部署版本为 v1.7.82。当前 #393 WLAN AutoConfig 候选尚未合并：V1 正式 Windows CI 有三项失败；用户可见英文详情按钮换行、原索引六项 Wi-Fi 匹配断言和无障碍名称等 V3 修正已审定源码并通过相关原生 Python AST，仍待新的完整正式 Windows 与实际离屏 Qt 门禁。1383 主用例、192 子测试、双语各 3102 键、24 项诊断导航仅为新候选静态预期，不是实际正式验收；无真实 WLAN 提供程序验证，不声明故障、联网、修复或设置修改。

### 2026-12-29 UTC #393 WLAN AutoConfig V4 正式产品验收及 v1.7.83 元数据候选

上述 #393 尚未合并的文字记录 V4 文档编制时的历史状态。V1 正式 Windows PR 52476246452/job162339585199 attempt1 HOLD，精确 checkout `4d6916c99c53a91cf62a1bebd5efe84854237bb0`、tree `eeddd480b061448dc3ad8054ca55197c5918a075`，实际 3 failed、1380 passed、696 warnings、192 subtests passed、407.64 秒；后续门禁跳过。索引旧五项 Wi-Fi 匹配期待与实际六项不符，原响应式检查及新增窄窗口检查同时确认 EN 1.6 倍 / 813px 下详情按钮单行文字超宽（实际 750px、自然 756px、原生首选/最小 794px）。V2 未提交，源码独立审核发现新增测试缩进错误；V3 仅修正该缩进、保留英文原词的显式换行、单行无障碍名称/独立对话框标题，严格验证六项真实索引身份及自然最长行/完整原生按钮宽高。V4 仅更新 HANDOFF 已核验 v1.7.82 正式发行和部署状态，产品/测试不变。

V4 双独立源码审核及正式 Windows PR 52479214058/job162349334221 attempt1 SUCCESS，精确 head `6ed7e7780689a1f03e453847a4439a58f78fbcf8`，实际 checkout `570ad671d167432a8862c914c644e6ae886245cf`，精确树 `f62ff7947318749b319db07c24257f1d21058806`，有序父 `b4cf00a8269021529a33a2541f849e1e88b73c28` 和上述 head。实际 1383 passed、702 warnings、192 subtests passed、零跳过、566.33 秒，双语各 3102 键及一致性、i18n、隐私、站点、源码 byte-compile 全门禁成功；上述三项失败均通过。精确 squash 合并主分支 `f91872eaa5183de258fb71c2b44221e15e1fd329`，唯一父 `b4cf00a8269021529a33a2541f849e1e88b73c28`，同精确树。实际 postmerge Windows CI 52480929166/job162355012186 attempt1 SUCCESS，checkout 同提交，1383 passed、702 warnings、192 subtests passed、零跳过、554.35 秒，两语言各 3102 键及全部门禁。

新增显式单一规范 WLAN GUID 自动配置状态观察，仅调用固定 Native Wi-Fi WlanQueryInterface opcode 1，成功且精确四字节 BOOL 才确认零为禁用、非零为启用，否则未确认。不等同 WLAN 自动配置服务、已保存网络配置、实际连接、重连成功或故障原因。禁用可能是有意或管理策略，先核对预期接口，受管理设备咨询 IT。无接口枚举、扫描、连接、网络探测、SSID/BSSID、主动位置权限请求或设置更改；不保证系统不会提示权限。固定子进程仅 stdin 传递规范 GUID，无身份/结果持久化、报告、应用日志或导出；Windows 可能审计。与无线电状态、PHY 能力共用单一序列化与不确定启动/排空锁止，停止丢弃且不保证工作立即终止，清除不解锁；无修复、评分或写入。双语本地查找诊断扩展 24 项，显式前往仅定位，不启动读取。实际验收含新增四项严格合成/ABI 和六项实际离屏 Qt 用例，以及旧索引/响应式回归。未调用真实 WLAN 提供程序、真实网络或配置操作，不证明实际兼容性、故障原因、联网或恢复。

v1.7.83 标准十二路径元数据候选仅更新品牌/安装脚本版本、双语发布说明、CHANGELOG、README 下载文件名/24 项诊断导航及 WLAN 共享锁止现行说明、官网双语版本/亮点/规范 2/2/1 下载链接及五字段更新清单，保留旧发布 URL、mandatory=false、全部产品源码。仍须双独立元数据审核、完整正式元数据 PR 和精确合并主分支 CI、官方 Prepare Tag/Release、三项公开资产与校验、发布后自动 Pages 及线上核验。未执行 v1.7.83 标签或公开发行；现行正式公开并部署版本仍为 v1.7.82。


### 2026-12-29 UTC IPv4 DNS 配置执行阶段记录的隐私和部分写入提示（新源码候选）

现行 v1.7.83 WLAN AutoConfig 产品正式公开及站点部署已经核验。其标准元数据已 squash 合并正式主分支 `b2089e1d2700b4762022943d278cbfc1cce6d533`，唯一父 `f91872eaa5183de258fb71c2b44221e15e1fd329`，精确树 `4809a18be4c6792eb494425d8539dc354433811c`。本 DNS 候选基于该精确正式发布源码准备，实际发行收据见下节；上述旧 v1.7.83 元数据候选及 #393 产品实际验收仍保留历史记录。

Windows 用户在跨网络连接、手工/自动 DNS 切换或使用 VPN 后遭遇解析/联网问题的公开个案仅用于说明情景，不代表发生率、LanPulse 因果或故障根因。参考 [Microsoft netsh interface](https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/netsh-interface) 与 [DNS 客户端解析排查](https://learn.microsoft.com/en-us/troubleshoot/windows-client/networking/troubleshoot-dns-client-resolution-issues)。现有 static IPv4 DNS 修复按原首条 set、后续 add 逐条写入；后置命令失败可能留下不完整配置，原命令输出/异常可能进入执行记录。现候选仅改善正向 DNS 设置动作反馈，不新增诊断面板、系统操作或联网探测。

原目标别名与备份、同 GUID/网卡索引/别名、完整配置来源、有序地址与注册模式新鲜护栏、原命令 argv/顺序/30 秒时限/错误识别及读回保持不变。共享命令封装默认分支（含回滚调用）仍直接使用既有 run_or_raise 与旧返回、异常行为，仅正向设置显式使用内部阶段计数。记录首个 static set、第 N 个 add 或自动获取单次操作，统计命令封装未报告失败的返回次数与未进入的后续计划数量；不把成功返回当成生效，失败、超时或执行器异常也不证明命令无实际效果。正向设置失败通过固定本地化 RuntimeError 进入原引擎失败路径、不做校验；新鲜写前复核无法读取时固定提示未开始设置。异常和原始设置命令控制台输出不入该正向执行收据/错误/提示，不更改备份预览及旧回滚路径；所选目标/地址及本机备份可能保留，非匿名化。成功路径仍通过原独立读回，明确不足以验证域名解析、联网或加密。保留原备份，核对预期连接及 DNS，受管理网络咨询 IT；无新重试、补偿、探测或自动回滚。

源码增加四项合成测试：首/后置阶段失败、非零/超时/执行器异常/零返回文本错误与私有标记隔离，自动获取和成功命令后的读回、写前复核失败及真实离屏 Qt 双语动作 tooltip、默认共享 helper 原始返回/异常行为；避免真实命令或提供程序，保留原 DNS 备份/回滚/目标/模式/注册/有序读回测试和断言。新十对固定双语键，静态预期 1387 主用例、原 192 子测试、双语各 3112 键、24 项诊断导航。尚未实际执行新候选 formal Windows/Qt CI，不证明真实 DNS 修改、地址变化、解析、恢复效果或所有 Windows 环境。正式 v1.7.83 发行及部署已核验，当前状态与实际发布收据已更新；新 DNS 候选仍须完整双独立源码审核、正式 PR 与合并主分支门禁，之后另行审核发版元数据。


### 2026-12-29 UTC v1.7.83 正式公开发布及独立线上验收

上述 v1.7.83 元数据候选段落保留其当时历史状态。标准元数据已合并精确正式 main `b2089e1d2700b4762022943d278cbfc1cce6d533`，唯一父 `f91872eaa5183de258fb71c2b44221e15e1fd329`，精确树 `4809a18be4c6792eb494425d8539dc354433811c`。实际主分支 CI 52485758594/job162371200871 SUCCESS，checkout 同提交，1383 passed、702 warnings、192 subtests、零跳过、529.13 秒，双语各 3102 键及全部门禁。正式 Release 52490582823/job162387444634 SUCCESS，实际 checkout 同提交，1383 passed、702 warnings、192 subtests、零跳过、492.03 秒，双语各 3102 键及正式构建/审计/发布门禁。公开 stable/latest Release 502154463（非草稿、非预发布）于 2026-12-29 09:34:03 UTC 正式发布。安装包 Setup.exe 资产 964140183、35822153 字节、SHA256 `4562b34a035e2f6c3ef03abc479f1a81ba3bc8b782b2c8b4d1042e8b472363d9`；绿色版 portable.zip 资产 964140182、51744558 字节、SHA256 `005ed0918830bdc8a26de789398fea73c60ca84b162c0254c74d23d50e135fa5`；SHA256SUMS.txt 资产 964140181、195 字节、SHA256 `b10ff373cb2c760a9e82ef14f2a5f8c1b631694bd787f5e364b5e6ee3cbabdf6`。独立公开校验文件原始 HTTP 200，两条精确大写 SHA256、双空格、CRLF、规范资产名、长度及摘要均核验一致；不声明安装包签名或实际安装体验。

发布后自动 Pages 52492230650 构建 162392983067／部署 162393189410 均 SUCCESS，精确 checkout 和部署版本 `b2089e1d2700b4762022943d278cbfc1cce6d533`。独立公开线上 HTTP 200：中文 16650 字节 Git blob `67d18c863bf5851fef7d6d39d866e565867490fa`，English 17466 字节 `aea392b84ddda465c385d6a278b1bc99a8bbd85b`，latest.json 4456 字节 `0bf097f0a20cae6f0d3c26e41cd7106d01788dbc`，完全匹配精确发布源。两页各 2 安装包、2 绿色版、1 校验链接；更新清单五字段、version=1.7.83、保留旧正式 latest URL、mandatory=false，均已核验。v1.7.83 正式公开发行及站点部署验证完成。上述为发布、构建和合成/离屏 UI 验收，不证明真实 WLAN 提供程序、故障成因、联网、恢复或配置操作；新 IPv4 DNS 候选仍是未合并、未经正式 Windows CI 的源码，1387 主用例、既有 192 子测试及双语各 3112 键仅为静态预期。


### 2026-12-29 UTC #395 IPv4 DNS 正向设置记录 PR 验收及 v1.7.84 标准元数据候选

#395 真实正式 Windows PR 52493198780/job162396279151 SUCCESS，实际 checkout 合并测试提交 fada296（head f6bc6eae907d9ee69fb20543e1737907ae772efd、base b2089e1d2700b4762022943d278cbfc1cce6d533），1387 passed、702 warnings、192 subtests、零跳过、579.06 秒，双语各 3112 键及全部门禁。精确产品主分支已 squash 合并为 `76fef8c692cad3f6d133b14f49466827555e364d`，唯一父 `b2089e1d2700b4762022943d278cbfc1cce6d533`，精确树 `0f416f2ac38237e9aa632f66a74fe0e6b284cebd`。实际主分支 CI 52495149019/job162402839980 SUCCESS，checkout 同精确主分支，1387 passed、702 warnings、192 subtests、零跳过、535.09 秒，双语各 3112 键，全部 13 个工作流步骤成功，一致性、i18n、隐私、站点、字节编译及清理等全门禁通过；现行正式公开及线上部署版本仍为 v1.7.83。此前各候选及发行段落历史状态不改。

v1.7.84 标准十二路径元数据候选仅更新版本声明、品牌/安装脚本版本、双语发布说明、CHANGELOG、README 下载文件名及官网双语版本/亮点/规范 2/2/1 下载链接和五字段更新清单；保留旧正式 latest URL、mandatory=false、全部 DNS 产品逻辑/命令/备份/回滚/校验及其独立测试。当前新功能主分支 CI 已通过，实际收据已更新；仍须进行双独立元数据审核、正式元数据 PR 与精确合并主分支 CI、官方 Prepare Tag/Release、三规范公开资产与校验、发布后自动 Pages 及线上验收。不声明实际 DNS 修改、真实提供程序、解析、互联网或恢复；当前未执行 v1.7.84 标签、正式公开发行或站点部署。


### 2026-12-29 UTC v1.7.84 正式公开发布及独立线上验收

上述 v1.7.84 元数据候选及 #395 DNS 产品实际验收段落记录当时历史状态。标准元数据 #396 已合并精确正式 main `5a6e85f3eb2437e9467f5154fb81114144b065d3`，唯一父 `76fef8c692cad3f6d133b14f49466827555e364d`，精确树 `7cbaaee5e9c1947f7f1369f2e69347656ac5af2e`。实际主分支 CI 52499669274/job162418060197 SUCCESS，checkout 同提交，1387 passed、702 warnings、192 subtests、零跳过、498.75 秒，双语各 3112 键及全部门禁。正式 Release 52501565142 attempt2/job162444368382 SUCCESS，实际 checkout 同提交，1387 passed、702 warnings、192 subtests、零跳过、547.53 秒，双语各 3112 键及正式构建/审计/发布门禁。正式公开 stable/latest Release 502234711（非草稿、非预发布）于 2026-12-29 11:18:48 UTC 发布。Setup.exe 资产 964643042、35833885 字节、SHA256 `b3509a69dc65b1d9f80dd18f31b85ce5f1109fd3d9468a7efa62c5462ecb2ffa`；portable.zip 资产 964643017、51747187 字节、SHA256 `b867ea6feff7764f1f45e14acb6ef929b316e3cbe5cce3fed2ca6377c0ac251d`；SHA256SUMS.txt 资产 964643043、195 字节、SHA256 `b87ac20b2f820301ccc435743b49c7766c98d661f20fb0cd78583526e877626b`。独立实际公开校验文件 HTTP 200，两条精确大写 SHA256、双空格、CRLF、规范资产名、长度及摘要均一致；不声明安装包签名或真实安装体验。

发布后自动 Pages 52509346342 构建 162450859547／部署 162451023007 均 SUCCESS，精确 checkout 和部署版本 `5a6e85f3eb2437e9467f5154fb81114144b065d3`。独立实际公开线上 HTTP 200：中文 16636 字节 Git blob `4f03e3cf7ec63056b213dc75031c48b250ece9c4`，English 17466 字节 `1642bad0f7a8c1b12d745643547e2a37ee033b6d`，latest.json 3788 字节 `96f16e5bf4fd900fd74f369132235dbbfcaaa728`，与精确发布源相同；两页各 2 安装包、2 绿色版、1 校验链接，更新清单五字段、version=1.7.84、保留旧正式 latest URL 和 mandatory=false。v1.7.84 正式公开发行及站点部署验证完成，不证明真实 DNS 配置、提供程序、解析、互联网或恢复。

### 2026-12-29 UTC 休眠后无此前基线的 Wi-Fi 历史导航（新源码候选）

基于上述精确正式发布 main，休眠后故障已发生、无此前基线的场景面板增加中英文即时说明及显式 Wi-Fi 历史导航按钮；复用原 `_jump_to`、目标现有历史提示和按钮，不直接读取或刷新日志，不触发修复、探测、报告或状态变化。保留既有四个历史时间段、计数及 24 项诊断导航。没有此前基线时不能重建此前状态；事件记录不能证明与此次唤醒有关或确定故障原因。保留原 V1 两项中英文真实 Qt 交互测试源码和扩展的原有缩放几何测试，仅把原三对文案加入 v1.7.84 双语目录。静态预期 1389 主用例、既有 192 子测试、双语各 3115 键、24 项导航；本候选尚未执行正式 Windows/Qt 门禁、合并或发版，不证明真实 Wi-Fi 历史、提供程序、故障成因、联网或恢复。仍须完整双独立源码审核、正式 PR 与精确合并主分支门禁，之后另行审核发版元数据。


### 2026-12-29 UTC #397 休眠后 Wi-Fi 历史导航正式 PR、主分支 HOLD、#398 测试诊断增量及 v1.7.85 标准元数据候选

#397 正式 Windows PR 52510603499/job162455125606 SUCCESS，实际 checkout 合并测试提交 `291328a92f5059eefc937a0e95e1af80244af190`，1389 passed、702 warnings、192 subtests、零跳过、495.96 秒，双语各 3115 键及全部门禁。精确产品主分支已 squash 合并为 `d2f150c5942a9c4727d848af2a4b98b4fe651542`，唯一父 `5a6e85f3eb2437e9467f5154fb81114144b065d3`，精确树 `836341c2817b7f07ff750c2c0af924c4db136613`；实际精确合并主分支 Windows CI 52512237464/job162460609178 HOLD，1388 passed、1 failed、702 warnings、192 subtests、零跳过、575.98 秒（既有 `tests/test_smb_client_policy.py::test_actual_main_min_window_both_locales_overflow_safe_no_probes` 在 SMB 取消后的最后一次英文切换，视口完整可达性断言 line 349，实际顶部 `(23, -93)`、视口 `(0, 0, 813, 450)`；其余测试通过，后续门禁未执行）。已有证据不能确认布局根因、产品缺陷或偶发失败。

#398 仅修改上述既有测试的失败诊断：在原有等待、单次 `ensureWidgetVisible` 及事件处理前后记录有限的几何与焦点类别，异常回退 `unavailable`，仅断言失败时报告，不添加产品逻辑、事件循环、探测、滚动尝试或放宽验收。正式 Windows PR 52514867772/job162469418781 SUCCESS，精确 checkout 合并测试提交 `effbab3e516019c2b75d368f68b38f87b816960d`，顺序父 `d2f150c5942a9c4727d848af2a4b98b4fe651542`、`021ea5e84a81c8f7c427ef7daa8b7f20d83d584e`，精确树 `7c125042b8836ca52b88a370066e377e2c3abf87`，实际 1389 passed、702 warnings、192 subtests、零跳过、558.70 秒，双语各 3115 键及全部门禁。精确主分支已 squash 合并为 `e876387a282177ff3d6cb11ef6be45f9212a9126`，唯一父 `d2f150c5942a9c4727d848af2a4b98b4fe651542`、同精确树；实际主分支 Windows CI 52516724274/job162475682860 SUCCESS（attempt 1，2026-12-29 12:15:24 UTC 完成），实际 checkout `e876387a282177ff3d6cb11ef6be45f9212a9126`，1389 passed、702 warnings、192 subtests、零跳过、576.81 秒，双语各 3115 键，全部 13 步成功（包括测试、一致性、i18n、隐私、落地页、字节编译及清理）。本次 PR 与主分支均通过，未出现失败诊断记录；不将测试诊断或后续通过解释为产品修复、根因确认或偶发失败证据。上述源码候选、既有正式发行及验收段落保留当时历史状态。现行正式公开及已部署版本仍为 v1.7.84。

v1.7.85 标准十二路径元数据候选仅更新品牌和安装脚本版本、双语发布说明、CHANGELOG、README 下载文件名、官网双语版本/亮点/规范 2/2/1 下载链接及五字段更新清单，保留旧正式 latest URL、mandatory=false、全部产品逻辑。导航仅引导至既有 Wi-Fi 历史控件，不读取或刷新记录，不新增探测、设置变更、修复、报告、历史时间段、计数或诊断导航；无此前基线不能重建此前状态，事件记录不能确定与该次唤醒的关系或故障成因。未验证真实 Wi-Fi 历史、Windows 提供程序、联网或恢复。#398 后精确主分支 CI 已实际验收；仍须双独立元数据审核、正式元数据 PR 与精确合并主分支 CI、官方 Prepare Tag/Release、三项公开资产与校验、发布后自动 Pages 及线上验收；尚未执行 v1.7.85 标签、公开发行或站点部署。

### 2026-12-29 UTC v1.7.85 正式公开发行与部署验收（当前正式版本）

v1.7.85 元数据 #399 正式 Windows PR 52519653557/job162485556184 SUCCESS，实际 checkout 合并测试提交 `70a552cf6669c307d3c48718e3b0d26b6fd5f2fa`，顺序父 `e876387a282177ff3d6cb11ef6be45f9212a9126`、`198b5e0f7496e19b38fbf56ece076c0d2e32d49d`，精确树 `930786762028e45555589002d220dbaddbf9c753`，1389 passed、702 warnings、192 subtests、零跳过、566.17 秒，双语各 3115 键及全部 13 步成功。元数据主分支 squash 提交 `26c641497fa79ac334d25c751831a447e9c59000`，唯一父 `e876387a282177ff3d6cb11ef6be45f9212a9126`、同精确树；Windows CI 52521627278/job162492238543 实际 SUCCESS，checkout 同精确主分支，1389 passed、702 warnings、192 subtests、零跳过、590.00 秒，双语各 3115 键、版本 1.7.85 及全部 13 步成功。发布前 Pages 52521627225 在资产 HTTP 404 完整性门禁阻断，未部署，实际是预发行安全行为。#397 的既有 SMB 最小窗口可达性失败历史保留；#398 仅增加测试失败诊断，后续通过未产生失败诊断，不确立根因、偶发失败或产品修复。

官方 Prepare Release Tag 52523712903/job162499327658 实际 SUCCESS，轻量 tag `v1.7.85` 的 commit ref 精确指向 `26c641497fa79ac334d25c751831a447e9c59000`。官方 Release 52523928470/job162500078154 实际 SUCCESS，同精确 checkout，1389 passed、702 warnings、192 subtests、零跳过、523.06 秒，双语各 3115 键及全部 18 步成功，安装包、绿色包和校验文件构建上传成功。正式公开发行 [v1.7.85](https://github.com/Levanll/LanPulse/releases/tag/v1.7.85)（release ID 502394621，非草稿、非预发行，2026-12-29 12:59:21 UTC），三项资产：
- [安装包](https://github.com/Levanll/LanPulse/releases/download/v1.7.85/LanPulse-1.7.85-Setup.exe)：asset 965124530，35827884 字节，SHA256 `f9d8ac6f4d6da155993a39ae9ae1dd74581041c43755c7d686e6580e6de1ca74`。
- [绿色包](https://github.com/Levanll/LanPulse/releases/download/v1.7.85/LanPulse-1.7.85-win64-portable.zip)：asset 965124527，51748533 字节，SHA256 `9c9a6a0ec087d2453dbdf7aaa1a1932eac6c598c74d78126d5a1c2a32e72eff9`。
- [SHA256SUMS.txt](https://github.com/Levanll/LanPulse/releases/download/v1.7.85/SHA256SUMS.txt)：asset 965124528，195 字节，SHA256 `92f3a3fb3e5fba308018442a3a67f3c76d7738b9c0d67f5229f81edd835724e8`；两条大写校验行与公开资产摘要一致。

发布后自动 Pages 52525773170 构建 162506395795／部署 162506535390 均 SUCCESS，同精确 checkout 和 pages_build_version `26c641497fa79ac334d25c751831a447e9c59000`，构建资产 18146756371、1617682 字节、SHA256 `88c17a1c8f75487087410eade15a7e397f5ca1978b4f9866103fbfca2dd46bad`，2026-12-29 13:00:03 UTC 完成；正式 [中文站](https://levanll.github.io/LanPulse/)／[英文站](https://levanll.github.io/LanPulse/en/)／[更新清单](https://levanll.github.io/LanPulse/latest.json)／校验文件线上验收已核验，保留原 latest URL 和 mandatory=false。导航仅前往既有 Wi-Fi 历史控件，未读取真实 Wi-Fi 历史或提供程序，不证明联网、故障成因或实际恢复。

### 2026-12-29 UTC 已保存 Wi-Fi 随机硬件地址人工核对指引（源码候选）

针对反复门户登录或预期地址保留未获分配的排查线索：部分网络按 Wi-Fi MAC 地址识别设备，症状本身不能确定成因，应咨询网络管理员核对设备登记或地址保留。沿用既有已保存 Wi-Fi 指引及明确的“打开 Windows 设置”按钮和确认边界，只增加三条双语纯文本提示：核对可用的全局随机硬件地址选项及预期已知网络单独设置、受管理或不可用咨询 IT、随机硬件地址有助于保护隐私且不应仅凭症状停用隐私保护或改变身份。本指引不读取 MAC 地址、Wi-Fi 网络名称或已保存的 Wi-Fi 配置文件设置；此为指引本身的局部声明，不是 LanPulse 应用整体匿名保证。无新提供程序、查询、诊断导航、设置入口、URI、别名、自动修复、网络探测、报告或配置写入。扩展既有双语文本、实际离屏 Qt 控件、非交互提示、窄窗放大字体、原有明确设置请求及无联网／无配置读取保护测试；未执行候选正式 CI、真实 Windows 设置、网络或恢复验收。不改变 v1.7.85 版本号，正式发布仍为上述 v1.7.85。参考：[微软 Wi-Fi 连接说明](https://support.microsoft.com/en-gb/windows/experience/connectivity-networking/connect-to-a-wi-fi-network-in-windows)、[随机 MAC 配置 schema](https://learn.microsoft.com/en-us/windows/win32/nativewifi/wlan-profileschema-macrandomization-wlanprofile-element)；社区症状示例并非普遍性或成因证据。

### 2026-12-29 UTC 已保存 Wi-Fi 指引 #400 正式 PR HOLD 及窄窗按钮文案 V3 源码修正

#400 V2 正式 Windows PR 52527883170/job162513492235 实际 HOLD，checkout 合并测试提交 `93dc826644734837c2fbb5a5f62e3da75a04e9a4`，顺序父 `26c641497fa79ac334d25c751831a447e9c59000`、`4c380c0c92b5e7315ddd00fb94ec9ac1cf86b2aa`，精确树 `290a72f78045eebdf3f5e3908f77a02ffc19761a`，1 failed、1388 passed、700 warnings、192 subtests、零跳过、569.21 秒，后续门禁跳过。既有 `test_actual_bilingual_narrow_dialog_large_text_and_initial_close_focus` 的扩展英文放大字体档位请求 380×310，实际 456×310，原有精确窗口尺寸断言失败；记录未保留该档位比例或各子控件实际最小尺寸，不能声称确定根因或产品修复。根据 Qt 6.12.1 源码，_GuideText 水平 Ignored 策略不把文本提示宽度传给布局，QAbstractScrollArea 最小尺寸提示来自滚动条容器和边框，QPushButton 则以文字度量和样式计算完整尺寸提示，其最小提示同尺寸提示。因此既有英文打开 Windows 设置按钮的长文案是合理的直接宽度约束候选，未取得实际 Windows 运行几何，尚属因果假设。参考：[Qt 布局](https://doc.qt.io/qt-6/layout.html)、[Qt 6.12.1 滚动区源码](https://github.com/qt/qtbase/blob/v6.12.1/src/widgets/widgets/qabstractscrollarea.cpp)、[按钮源码](https://github.com/qt/qtbase/blob/v6.12.1/src/widgets/widgets/qpushbutton.cpp)、[最小尺寸计算](https://github.com/qt/qtbase/blob/v6.12.1/src/widgets/kernel/qlayoutengine.cpp)。

V3 仅将既有动作标签缩短为 “Open Settings”／“打开系统设置”，保留指引内明确 Windows Settings 核对路径、原有可访问名称、原生按钮、显式同意、固定 URI 与所有生命周期安全边界，不改变三条新双语提示或设置行为。扩展测试核实两种语言动作标签及可访问名称；原有 380×310 精确窗口、文本完整可见、字号增大、滚动、键盘和无探测断言全部保留，仅在精确窗口断言失败时附加固定档位比例、对话框/直接子控件尺寸、最小提示、字号度量宽度等合成几何（异常固定 unavailable；不包含原始用户数据）。不增加事件等待、强制宽度、剪裁、减小字体、自动跳过或放宽验收。V3 尚未正式 CI 或真实 Windows 设置验证；当前正式公开及已部署版本仍为 v1.7.85。

### 2026-12-29 UTC #400 已保存 Wi-Fi MAC 指引 V3 正式 PR 验收及 v1.7.86 标准元数据候选

#400 V3 正式 Windows PR 52530655445/job162522947920 SUCCESS，实际 checkout 合并测试提交 `89914e2eb9722f33893034af1c71f8451c8f9e20`，顺序父 `26c641497fa79ac334d25c751831a447e9c59000`、`3e6d4aaaf0eadceda48ea0505c00c46b703d138a`，精确树 `f3d313c34e1b0e718fb0a2df2b2b8e4924f6afca`，1389 passed、702 warnings、192 subtests、零跳过、590.44 秒，双语各 3118 键及全部 13 步成功。V3 保留 V2 既有精确 380×310 窗口、字号、完整文字、滚动及明确操作断言；实际通过未产生失败诊断，不能据此确认 V2 失败原因或实际 Windows 设置功能。精确主分支已 squash 合并为 `e311e1c9c80f85343f67c296edffdf3ee9f09603`，唯一父 `26c641497fa79ac334d25c751831a447e9c59000`、同精确树；实际主分支 Windows CI 52532729986/job162530094767 SUCCESS（attempt 1，2026-12-29 13:50:03 UTC 完成），实际 checkout `e311e1c9c80f85343f67c296edffdf3ee9f09603`，1389 passed、702 warnings、192 subtests、零跳过、570.98 秒，双语各 3118 键，版本 1.7.85、14 项检测／15 个修复登记项／7 个场景及全部 13 步成功（包括测试、一致性、i18n、隐私、落地页、字节编译及清理）；此次仅产品主分支，未触发 Pages。V3 正式 PR 与主分支均通过，未产生失败诊断，不确立 V2 失败原因、偶发失败或实际 Windows 设置功能。上述 V2 HOLD、V3 源码候选及既有正式发行验收段落保留当时历史状态，现行正式公开及已部署版本仍为 v1.7.85。

v1.7.86 标准十二路径元数据候选仅更新品牌和安装脚本版本、双语发布说明、CHANGELOG、README 下载文件名、官网双语版本/亮点/规范 2/2/1 下载链接及五字段更新清单，保留旧正式 latest URL、mandatory=false、全部产品逻辑。已保存 Wi-Fi MAC 人工核对指引仅新增双语纯文本，建议核对可用全局及预期已知网络的单独随机硬件地址设置、咨询管理员、不凭症状停用隐私保护或改变身份；既有 Windows 设置动作按钮仅缩短文案，明确同意、固定 URI 与失效保护均保持。本指引不读取 MAC、Wi-Fi 网络名称或已保存 Wi-Fi 配置，不是应用级匿名保证；无新提供程序、查询、自动修复、设置修改、联网、报告或诊断导航。未真实打开 Windows 设置、读取无线配置、验证联网或恢复。#400 后精确主分支 CI 已实际验收；仍须双独立元数据审核、正式元数据 PR 与精确合并主分支 CI、官方 Prepare Tag/Release、三项公开资产与校验、发布后自动 Pages 及线上验收；尚未执行 v1.7.86 标签、公开发行或站点部署。

### 2026-12-29 UTC #401 v1.7.86 元数据正式 PR HOLD 及既有 SMB 测试布局就绪条件候选

#401 v1.7.86 元数据正式 Windows PR 52535863947/job162540875437 实际 HOLD，实际 checkout 合并测试提交 `0a747fcbf613de388f48cf3432caa5d2575d6906`，顺序父 `e311e1c9c80f85343f67c296edffdf3ee9f09603`、`b60ef31259d0e8107802c91dae1ecb3360950831`，精确树 `1059141490f5e4bfc59f7616e7e969b86c056ed0`；1 failed、1388 passed、702 warnings、192 subtests、零跳过、578.20 秒；后续一致性、i18n、隐私、落地页及字节编译门禁未执行。既有 `tests/test_smb_client_policy.py::test_actual_main_min_window_both_locales_overflow_safe_no_probes` 在初始双语切换英文（line 412、尚未调用提供程序）时，line 404 原始顶部可达性断言失败，实际顶部 `(23, -678)`、最终视口 `(0, 0, 813, 450)`。#398 失败诊断实际记录的原始可见部分：等待前 viewport `(813, 528)`、inner `(813, 12526, 0, 0)`、hint `(759, 223, 0, 223)`、position `(23, 424)`；事件处理后 viewport `(813, 450)`、inner `(813, 16014, 0, 0)`、hint `(759, 148, 0, 148)`、position `(23, -678)`，实际 HFW 148。pytest 对长对象 repr 截断，不能恢复中间几何、焦点、滚动条或自然 HFW 诊断，也不能确定变化发生在单次 ensure 前还是后。上述实测证明该测试期间视口、内容与提示几何发生显著变化，不等于确认布局根因、偶发失败、真实用户界面缺陷或产品修复。先前 #397 在 SMB 取消后最后一次英文切换出现类似顶部不可达失败；历史记录保留。

本次仅测试就绪条件源码候选：产品场景页的文字高度调整使用零毫秒单次定时器，重译及宽度变化可延后布局。保留原固定 30 毫秒事件处理，再最多 40 轮每轮 5 毫秒正常事件处理，读取视口、内容、提示及父面板、滚动条、焦点和滚动内容下活动的零毫秒单次定时器数量；要求 4 次连续完整几何快照相同（3 次稳定过渡）且上述定时器为零才执行原有单次 `ensureWidgetVisible`。不以提示是否已在视口内为等候条件，不重复滚动、不修正滚动条、不强制布局、不重新试跑；未稳定直接失败。单次滚动后保留原有双角完整可见、独立自然文字高度、正高度、字体及所有操作/无探测验收。仅失败时通过捕获的标准输出附加完整紧凑 JSON `SMB_LAYOUT_V3` 固定合成几何、阶段、定时器数及 HFW，诊断异常固定 unavailable；不依赖 pytest 缩略对象 repr。参考：[Qt 事件处理](https://doc.qt.io/qt-6/qcoreapplication.html)、[Qt 定时器](https://doc.qt.io/qt-6/qtimer.html)、[Qt 测试事件等待](https://doc.qt.io/qt-6/qtest.html)、[Qt 滚动区](https://doc.qt.io/qt-6/qscrollarea.html)。此候选不得当作产品修复；在布局稳定后仍不可达、或无法稳定均为正式失败，需另行排查。未改变产品代码、版本号或真实 SMB/网络行为；候选正式 CI、v1.7.86 标签、发行及部署均未执行，当前公开及部署版本仍为 v1.7.85。

### 2026-12-29 UTC v1.7.86 正式发布验收及 APIPA／无 IPv4 受管理网络人工核对文案候选

#401 V3 仅测试就绪条件修正后实际正式 Windows PR 52539522530/job162553399155 SUCCESS（head `49343902fb40fe4a31d8a2b9456ef532cb34b42d`，精确树 `f942d710ec7015080e5dfd2f855c53f7aab3d172`）：1389 passed、702 warnings、192 subtests、零跳过、582.19 秒、双语各 3118 键。最终 squash 主分支 `20297b768f444d3a0c85413a01ee3263226a8f88`，唯一父 `e311e1c9c80f85343f67c296edffdf3ee9f09603`，同精确树；正式主分支 CI 52541538834/job162560356150 SUCCESS，1389 passed、702 warnings、192 subtests、零跳过、576.43 秒、双语各 3118 键及全部门禁。实际无失败诊断输出，不确立此前 SMB 窗口断言失败原因、偶发失败或产品修复。首次主分支 Pages 52541538926/job162560356429 在发布资产尚不存在时完整性门禁 HTTP 404，部署跳过；不当作线上部署成功。

v1.7.86 轻量标签指向上述精确主分支，正式 Release 52544101696/job162569195711 SUCCESS，实际 checkout 同 SHA，1389 passed、702 warnings、192 subtests、零跳过、529.53 秒，双语各 3118 键、全部门禁。公开 Release 502547132（非草稿、非预发布）三标准资产：安装包 965691281，35829096 B，SHA-256 `bfe49a8ecc6b2a987107fc82173873e83b8278369d9c38e9b46c1687bf3cae1d`；绿色版 965691290，51748649 B，SHA-256 `21cebe5d815bbe0e1a5f158214611781d77fae70f7767bd5685e068d3848543e`；校验清单 965691287，195 B，SHA-256 `8114cf642ee6317dc276e6209bc7dce07ab563c9923bb851fc9dd11d44ad2020`。发布后 Pages 52546162262（构建 162576310803、部署 162576465238）2026-12-29 14:55:01 UTC SUCCESS；实际双语页面、五字段更新清单与校验清单线上内容已核验匹配，现行正式公开及部署版本为 v1.7.86。前述未发版说法保留当时历史状态。

下一独立源码候选仅改两个语言包的四个既有建议键：`check.adapter.advice.apipa`、`check.ip.advice.regain`、`check.ip.advice.apipa`、`rootcause.dhcp_failed.advice`。无 IPv4 或链路本地 IPv4 不能确定故障原因；应使用 DHCP 的家庭网络可先核对路由器 DHCP，原符合条件的续租建议保留；受管理或 VPN 网络先核对预期配置，受管理网络修改或重复续租前咨询 IT。仅在要求 802.1X 时，由 IT 核对认证及相应 Windows Wired-AutoConfig／WLAN-AutoConfig Operational 日志，不自行改变认证策略或证书。依据：[Microsoft 802.1X 认证故障排查](https://learn.microsoft.com/troubleshoot/windows-client/networking/802-1x-authentication-issues-troubleshooting) 适用于尝试 802.1X 连接而未能建立的场景，不证明本机 APIPA 由认证失败导致。原不符合续租条件的建议不新增续租按钮提示；检查级别、根因规则、评分、汇总动作、历史报告、配置、原生调用、联网及修复均不改变。无新增查询、读取日志、采集认证信息、改变证书或权限、启动设置或诊断导航。

新增一个实际离屏 Qt 合成主用例（中英文、具备／不具备原续租资格、无 IPv4／链路本地 IPv4、网卡与 IP 检测、根因／动作／评分、完整详情及滚动、原报告精确不变、无原生／网络／启动调用）。不读取真实提供程序、不验证实际 802.1X、DHCP、网络或恢复。预计 1390 主用例、既有 192 子测试、双语各 3118 键（无新增键）、24 项诊断导航；仅源码静态预期，须双独立审核及标准完整正式 Windows PR 与精确合并主分支 CI，未升版、未发布、未部署。

### 2026-12-29 UTC #402 APIPA／无 IPv4 受管理网络 802.1X 人工核对正式 PR 验收及 v1.7.87 标准元数据候选

#402 正式 Windows PR 52547951769/job162582478999 SUCCESS（attempt 1），实际 checkout 合并测试提交 `99b1b3b306c335cca487a4260ea42da5d3c87345`，顺序父 `20297b768f444d3a0c85413a01ee3263226a8f88`、`e77cbe70cbe2f1ff600061b17df6805b342e010b`，精确树 `b3c13cdcd6e73754b7e058bf41c9036f3f743bc3`，1390 passed、702 warnings、192 subtests、零跳过、560.21 秒，双语各 3118 键，版本 1.7.86、14 项检测／15 个修复登记项／7 个场景及全部 13 步成功。精确主分支已 squash 合并为 `b03221d982cf3f0b70173f1d537214f3a1c363fa`，唯一父 `20297b768f444d3a0c85413a01ee3263226a8f88`、同精确树；实际主分支 Windows CI 52550091880/job162589863778 SUCCESS（attempt 1，2026-12-29 15:24:28 UTC 完成），实际 checkout `b03221d982cf3f0b70173f1d537214f3a1c363fa`，1390 passed、702 warnings、192 subtests、零跳过、504.33 秒，双语各 3118 键，版本 1.7.86、14 项检测／15 个修复登记项／7 个场景及全部 13 步成功（包括测试、一致性、i18n、隐私、落地页、字节编译及清理）；此次仅产品主分支，未触发 Pages。不读取真实提供程序或认证日志，不证明实际 802.1X、DHCP、网络、故障原因或恢复。上述源码候选、既有正式发行及验收段落保留当时历史状态。现行正式公开及已部署版本仍为 v1.7.86。

v1.7.87 标准十二路径元数据候选仅更新品牌和安装脚本版本、双语发布说明、CHANGELOG、README 下载文件名、官网双语版本/亮点/规范 2/2/1 下载链接及五字段更新清单，保留旧正式 latest URL、mandatory=false、全部产品逻辑。#402 仅修改原有四个双语建议值，区分应使用 DHCP 的家庭网络与受管理／VPN 网络；保留原符合条件的人工续租建议，仅在要求 802.1X 时由 IT 核对认证及对应 Operational 日志，禁止自行修改认证策略或证书，不确定无 IPv4／链路本地 IPv4 故障原因。不新增查询、日志读取、认证信息采集、设置入口或修改、修复、联网探测、诊断导航、动作资格、评分或报告变化。新增一项已有合成数据范围内的离屏 Qt 主用例验证实际检查结果、原动作和评分、双语详情与滚动、原报告不变及无原生／网络／启动调用。未读取真实提供程序或认证日志、执行真实续租、验证联网或恢复。#402 后精确主分支 CI 已实际验收；仍须双独立元数据审核、正式元数据 PR 与精确合并主分支 CI、官方 Prepare Tag/Release、三项公开资产与校验、发布后自动 Pages 及线上验收；尚未执行 v1.7.87 标签、公开发行或站点部署。

### 2026-12-29 UTC v1.7.87 正式公开发行与部署验收（当前正式版本）

上文 #402 已实际验收及 v1.7.87 元数据候选段落保留当时历史状态。标准元数据已合并到精确正式 main `95fc7dd5a89112220eb8f3ad4abe6d7236638fef`，精确树 `88cbce32bbc6f62f868b869d2e271da6143097ad`。Windows CI 52555242192/job162607822696 实际 SUCCESS，checkout 同提交，1390 passed、702 warnings、192 subtests、零跳过、535.03 秒，双语各 3118 键及全部 13 步成功。正式 Release 52557891940/job162617116972（attempt 1）2026-12-29 16:08:16 UTC 实际 SUCCESS，同精确 checkout，1390 passed、702 warnings、192 subtests、零跳过、514.61 秒，双语各 3118 键及全部 18 步成功。公开 stable/latest [v1.7.87](https://github.com/Levanll/LanPulse/releases/tag/v1.7.87)（release ID 502650240，非草稿、非预发行）2026-12-29 16:08:12 UTC 发布，三项标准资产：
- [安装包](https://github.com/Levanll/LanPulse/releases/download/v1.7.87/LanPulse-1.7.87-Setup.exe)：asset 966073086，35829482 字节，SHA256 `4ad5124ab36bc575a3b349a992a4efcb74f30c642273550efd4eb4765219c664`。
- [绿色包](https://github.com/Levanll/LanPulse/releases/download/v1.7.87/LanPulse-1.7.87-win64-portable.zip)：asset 966073085，51749197 字节，SHA256 `4564ceb48ff4d07d81c3e4e6ffefb0d1f14d5ec334eed2fd6ab4bcaa8c1094a9`。
- [SHA256SUMS.txt](https://github.com/Levanll/LanPulse/releases/download/v1.7.87/SHA256SUMS.txt)：asset 966073078，195 字节，SHA256 `0fe0ca92623e08cb8951dd03c389b33230e6cc1e3654fee4cc3cb534345dc242`。

发布后自动 Pages 52560104048（workflow_run；构建 162624778867／部署 162624960991）2026-12-29 16:08:56 UTC 实际 SUCCESS，同精确 checkout 及 pages_build_version，构建资产 18160559086、1617904 字节、SHA256 `b9ab96c6cf745f7275b94d614f75c0dc87f078865e9df56711dde3d6bbee10af`。正式 [中文站](https://levanll.github.io/LanPulse/) HTTP 200、16651 字节、Git blob `818d160028104b82f957b074a8c493476e245a13`；[英文站](https://levanll.github.io/LanPulse/en/) HTTP 200、17496 字节、Git blob `36b338017932ea8660706fb33a380e97b9040e38`；[更新清单](https://levanll.github.io/LanPulse/latest.json) HTTP 200、2807 字节、Git blob `bb9bbf2ce1452b671e135528ab2e51de772942bd`，均匹配精确发布源。两页各 2 安装包、2 绿色版、1 校验链接；五字段 version=1.7.87，保留原 latest URL、mandatory=false。实际公开校验清单精确 195 字节，两条大写摘要、双空格、CRLF 及规范资产名与公开资产摘要一致。v1.7.87 正式公开发行与站点部署已核验，不证明实际 802.1X、DHCP、提供程序、网络、故障原因或恢复。

### 2026-12-29 UTC WSL2 主机与发行版网络边界人工核对指引（源码候选）

针对 Windows 主机应用能够联网而 WSL2 发行版内工具无法连接的场景，场景页现有代理环境检查面板增加一个不可交互的双语纯文本折行提示，纳入已有自然文字高度测量机制；不新增独立控件入口、诊断导航、设置、URL 请求、信号或外部操作。主机结果不能证明 WSL2 连通性或故障原因；参考微软 WSL 文档人工核对预期版本、网络模式（NAT 或可用的镜像模式）、DNS 隧道与代理集成，或咨询 IT。不凭此证据切换模式、关闭 VPN／防火墙保护或重置主机；本指引不运行 WSL、不读取其设置，没有查询、提供程序、命令、报告、日志、联网、自动修复或配置变更。参考：[微软 WSL 网络说明](https://learn.microsoft.com/en-us/windows/wsl/networking)、[故障排查](https://learn.microsoft.com/en-us/windows/wsl/troubleshooting)；社区问题 [#40688](https://github.com/microsoft/WSL/issues/40688)、[#41595](https://github.com/microsoft/WSL/issues/41595)、[#41261](https://github.com/microsoft/WSL/issues/41261) 仅为症状示例，不是普遍性或成因证据。

新增一个实际离屏 Qt 合成主用例，核对双语文本、纯文本及不可交互标志、正常及窄窗放大字体后恢复、独立自然文字高度、分次滚动边缘可达、模拟点击及原报告/索引/查询/启动保护；不实际使用 WSL 或验证 Windows/发行版网络。原始 V1 源码独立候选的 ScenarioPage 与测试原样复用；双语目录各插入同一条已有候选提示。预计 1391 主用例、既有 192 子测试、3119 双语键、24 项诊断导航；仅源码静态预期，尚待双独立源码审核与正式 PR 和精确主分支完整 CI。版本仍为 v1.7.87，未升版、发布或部署。

### 2026-12-29 UTC #404 WSL2 主机与发行版网络边界人工核对正式验收及 v1.7.88 标准元数据候选

#404 正式 Windows PR 52561763504/job162630547173 实际 SUCCESS，2026-12-29 16:27:23 UTC 完成，实际 checkout 合并测试提交 `ad90385cc360ca8d707fa55bce6c1ae1e99557ef`，顺序父 `95fc7dd5a89112220eb8f3ad4abe6d7236638fef`、`ad374c8a887e7cc41c62cf6a1ebad35e8818f301`，精确树 `f1959aad197c5f977d89355a3b9561bf12d87719`，1391 passed、702 warnings、192 subtests、零跳过、573.65 秒，双语各 3119 键及全部门禁。精确主分支已 squash 合并为 `ff5fcb8c9c24f53baaa75123b3630c7b5f1224aa`，唯一父 `95fc7dd5a89112220eb8f3ad4abe6d7236638fef`、同精确树。实际主分支 Windows CI 52563962312/job162638214673 SUCCESS（attempt 1，2026-12-29 16:38:36 UTC 完成），实际 checkout 同上述精确主分支，1391 passed、702 warnings、192 subtests、零跳过、542.47 秒，双语各 3119 键，版本 1.7.87、14 项检测／15 个修复登记项／7 个场景及全部 13 步成功（包括测试、一致性、i18n、隐私、落地页、字节编译及清理）。上述 WSL2 源码候选及既有正式公开发行验收段落保留当时历史状态；现行正式公开及部署版本仍为 v1.7.87。

v1.7.88 标准十二路径元数据仅更新品牌和安装脚本版本、双语发布说明、CHANGELOG、README 下载文件名、官网双语版本/亮点/规范 2/2/1 下载链接及五字段更新清单，保留原正式 latest URL、mandatory=false、全部产品逻辑。#404 仅在场景页现有代理环境面板增加一个不可交互双语纯文本提示和一项合成离屏 Qt 测试。提示解释 Windows 主机结果不能证明 WSL2 发行版网络可达性或故障原因，参考微软文档或 IT 人工核对预期版本、网络模式、DNS 隧道及代理集成。不运行 WSL、不读取设置、不新增设置/URL 入口、命令、查询、提供程序、联网、修复、报告或诊断导航；不凭症状切换网络模式、关闭 VPN／防火墙保护或重置主机。正式 CI 仅合成测试，未验证实际 WSL、网络、故障原因或恢复。#404 后精确合并主分支 CI 已实际验收；仍须双独立元数据审核、正式元数据 PR 与精确合并主分支 CI、官方 Prepare Tag/Release、三项公开资产与校验、发布后自动 Pages 及线上验收。未执行 v1.7.88 标签、公开发行或站点部署。

### 2026-12-29 UTC v1.7.88 正式公开发行与部署验收（当前正式版本）

上文保留当时历史状态。精确 main `92d751151570a749971153d5357eb48b7c9d55f6`，树 `188f8eda190c9ff9a47958ba51f3d3d2b20697ef`；正式 Windows CI 52569412304/job162657257559 实际通过 1391 主用例、192 子测试、702 warnings、零跳过、585.30 秒、双语各 3119 键、全部 13 步。正式 Release 52572104563/job162666619092 2026-12-29 17:24:51 UTC SUCCESS，同精确 checkout，1391 主用例、192 子测试、702 warnings、零跳过、567.75 秒、双语各 3119 键、全部 18 步。公开 stable/latest [v1.7.88](https://github.com/Levanll/LanPulse/releases/tag/v1.7.88)（release ID 502754695）17:24:46 UTC 已发布，三项标准资产：

- 安装包 asset966447666，35832599 字节，SHA256 `bf3d3366c4b36203c0020cafe5b45009bc9333284851b8621ac5e24170bded6f`。
- 绿色版 asset966447681，51749937 字节，SHA256 `ca366f1d4111f94f1029b8ddbebdfb6bc82fb1097fd0b6370b3dedfddd193730`。
- 校验清单 asset966447663，195 字节，SHA256 `b8a4cacf8aa2488ad800ae5fe29670e5bf921760c0a60e5b172c3be8ff5da757`。

发布后自动 Pages 52574363153（workflow_run，构建162674488276、部署162674635466）17:25:29 UTC SUCCESS，精确 checkout 及 pages_build_version 92d75115，构建资产18167601096、1617738 字节、SHA256 `e3a6bd9499a186287cd428dde00df2b72856515e90a26b40cc304da38ec20cb9`。线上中文页 HTTP 200、16645 字节、Git blob `f3847675f35727cf20f21d565a6012639b25e83d`，英文页 HTTP 200、17468 字节、`8a94f7b5ed8259b0e197d486819c0c6b50f92a5c`，latest.json HTTP 200、2331 字节、`2abb0b2857f45533f58cfac47b61e9677fe432f4`，双语每页规范 2/2/1 链接，version=1.7.88、原 latest URL、mandatory=false；实际公开校验清单 HTTP 200，精确 195 字节，两条大写 SHA256、双空格、CRLF，匹配上述公开资产。当前正式公开发行和站点部署已核验，不证明实际 WSL、网络、提供程序、故障原因或恢复。

### 2026-12-29 UTC IPv4 TCP 活动端口排除范围成员核对（源码候选）

针对绑定端口报错而本机监听状态不能解释的情况，在现有绑定错误人工指引下方增加独立的本机端口只读小节。仅用户显式输入一个规范 ASCII 十进制端口 1–65535 并点击读取时，在现有单任务工作线程提交固定 `netsh interface ipv4 show excludedportrange protocol=tcp store=active`；输入不进入命令参数、环境、日志、报告或历史。原人工指引、八条命令纯展示、诊断导航 24 项、七个场景、评分、修复和配置保持不变。仅支持已核实的本机 Windows AMD64 进程及系统 API 观察到的固定 System32 路径，不提权、不回退、无 shell、无 socket 或联网探测、不修改排除范围。固定输出保留上限 stdout 64 KiB、stderr 1 KiB、每次读取缓冲 4 KiB；完整双管 EOF、确切子进程退出 0、空 stderr 才解析已支持的英／简中完整表格语法，未知格式、错误、超限、时间不确定均不确认。只输出列入／未列入或固定失败类别，不显示原始表格或范围。结果不证明端口可用、绑定权限、占用方、监听状态、失败原因或 WSL/VPN/防火墙状态。原生创建及管道清理不确定时会话锁定，不重新读取，不声称任意阻塞子进程或管道已清理。保留数组尽力原地清理，不等于全堆或系统缓冲擦除。显式 Stop、输入代次、拥有者、任务取消 Event、页面离开和关闭防止迟到结果回填，无自动重试或读取。依据：[Microsoft netsh interface](https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/netsh-interface)。详见 `docs/ipv4-tcp-active-exclusion-membership.md`。

前置独立纯解析器 13 合成测试和固定边界 31 合成测试实际通过（Python3.12/pytest8.4.2、无实际提供程序）；V1 源码整合仅适配包导入，增加界面边界封闭异常与锁定和 1 项合成边界测试、7 项实际 Qt 夹具，预计完整 1443 主用例、既有 192 子测试、每语言 3141 键。V1 双独立源码审核 HOLD，未运行此整合的正式 Windows CI、实际 Windows netsh、打包验收或生产数据，未升版、发版或部署。须新一轮独立源码审核与正式 CI。

### 2026-12-29 UTC IPv4 TCP 活动端口排除范围成员核对 V2 源码候选（未执行）

V1 双独立审核发现共享 TaskRunner 不确定提交、旧信号串扰及既有 peer 在发布 pending 前同步渲染的竞态；V1 未运行正式 CI。V2 仅此功能使用显式敏感任务通道：固定异常类别、无原始调度／工作异常文本或 traceback；pool.start 抛出不能证明未入队，保留准确 runnable、owner、pending、busy，显式设置该请求 Event，禁止其他任务直至确切信号发出者、终态及池活动线程数为零的证据。仅非阻塞 Qt 定时器有限检查，不在 UI 调用 waitForDone 或强制终止；不确定、未收到终态或无法确认排空时隔离，正常退出无法核实，不伪造完成或自动重试。普通任务原有提交行为保留，仅限制迟到不同发出者信号及在普通提交不确定后拒绝此敏感功能。29 个既有 peer 在发布 pending 前同步 begin 调用用 try/finally 深度保留，仅敏感功能拒绝此窗口；其余已发布 pending 后渲染或无界面渲染，反向重入由原 post-begin 复核拒绝敏感提交。原人工指引、index24、parser、固定原生命令及已审核 runner 核心不变。新增固定隔离及退出提示，不宣称任意系统或子进程清理、端口可用或网络恢复。

V2 合成源码：13 项前置纯解析器、31 项前置边界夹具（已有独立实际通过，整合只适配导入）、1 项 UI 边界纯测试、12 项 Qt 整合及静态 peer 调度范围测试、6 项 TaskRunner 合成调度／信号测试，当前预计完整 1454 主用例、既有 192 子测试、3143 双语键、24 项诊断导航。V2 再次源码审核 HOLD；V1/V2 端口整合均未执行正式 Windows CI、实际 netsh、打包验收、升版、发行或部署；实际正式公开版本仍为 v1.7.88。须新独立审核和正式完整 CI。

### 2026-12-29 UTC IPv4 TCP 活动端口排除范围成员核对 V3 源码候选（未执行）

V2 双独立审核确认在已 Stop 后敏感任务外层意外异常可能被普通取消掩盖；另有既有 15 个未绑定 MainWindow 方法的合成 SimpleNamespace 夹具未提供新增 peer 保留字段。V3 敏感工作线程仅使用闭合内部返回／调用前取消／意外失败三类精确类型终态，意外失败独立于 Stop，确切终态和排空后永久封闭本敏感通道，固定失败回执使对应 exact owner 功能锁定；正常调用前取消及正常运行中取消不改变。已确认退出在精确终态及池排空后继续原退出流程，不声称任意系统清理。合成真实 Qt 夹具覆盖 Stop 与已确认关闭两类迟到意外失败、无原始异常日志／无新敏感提交，以及正常调用前取消后仍可读。对正式 v1.7.88 的 123 个既有 Python 测试文件逐个读取、核对精确 Git blob 和字节数；仅 15 个直接调用未绑定已保留 peer 方法的既有夹具增加真实 helper 绑定及初始深度，原断言、测试数量和产品行为不变。原端口解析、固定原生边界、manual 指引、index24、诊断/修复逻辑不变。

V3 静态预计完整 1457 主用例（正式 v1.7.88 实际 1391 + 13 纯解析 + 32 固定边界 + 14 整合/静态 + 7 TaskRunner 合成）、既有 192 子测试、每语言 3143 键；仍须新独立源码审核、正式 Windows 完整 CI 和独立实际 Windows provider／打包验收，未运行 V1/V2/V3 整合正式 CI、实际 netsh、升版、发布或部署。现行实际正式公开版本 v1.7.88 不变。

### 2026-12-30 UTC #406 IPv4 TCP 活动端口排除范围成员核对 PR、精确主分支及独立原生提供程序验收；v1.7.89 标准元数据候选

V3 正式 Windows PR 52662552335/job162974226893（attempt 1）2026-12-30 02:35:17 UTC 实际 SUCCESS，实际 checkout 合并测试提交 `784d9fc27506702f083a9092b28a83c7d8b67831`，顺序父 `92d751151570a749971153d5357eb48b7c9d55f6`、`016523b00764fd206594872f601e9d2144da610f`，精确树 `76c827a3dfaaba574d90a863ad6115a7afa0470b`；1457 passed、741 warnings、248 subtests、零跳过、573.09 秒、双语各 3143 键、版本 1.7.88、14 项检测／15 个修复登记项／7 个场景及全部 13 步成功。上述 V1/V2/V3 源码候选段落保留当时历史状态；此前静态预计既有 192 子测试，正式 #406 PR 实际为 248 子测试，增加的 56 个子测试为 30 个非法端口与 26 个数字行用例。#406 已 squash 合并至精确 main `89fd9b971461e2f798c754e6382399ba6cb9f83b`，唯一父 `92d751151570a749971153d5357eb48b7c9d55f6`，同精确树。实际主分支 Windows CI 52664244377/job162979814970（attempt 1）2026-12-30 02:47:47 UTC SUCCESS，同精确 checkout，1457 passed、741 warnings、248 subtests、零跳过、598.79 秒、双语各 3143 键，版本 1.7.88、14 项检测／15 个修复登记项／7 个场景、全部 13 步成功；PR 和精确主分支均以实际 248 子测试为准。

独立实际原生提供程序核对在 GitHub 托管 Windows Server 2025 AMD64（非用户设备）执行一次，独立 QA 分支 `qa/excluded-port-native-v3-20261230`，提交 `dbb6b0b78970ccfa811ff12af9fe20147dbff275`，唯一父上述产品 main，精确树 `cb7b172c4958567f75c59cff139906535e2e7cd2`。push 52665928490/job162985392813（attempt 1）全部 8 步 SUCCESS，2026-12-30 02:49:47.0105477 UTC 唯一固定回执 `native_exclusion_provider_v1:PASS_ASCII`，零 artifact。一次本机 IPv4 TCP 活动端口排除范围实际固定查询命令，经生产路径观察子进程完整受控退出、输出解析及独立同快照语法/成员核对一致，不展示或持久化原始输出或成员关系状态。不构成独立权威的 OS 成员关系验证，不证明端口可用、绑定权限、占用方、网络或故障原因，不代表全部 Windows 版本／语言／环境均受支持。未实际绑定端口、联网探测或修改设置，不证明网络恢复；该原生查询并非网卡查询；打包模块验收单独进行，结果见下段。

独立打包模块验收在 GitHub 托管 Windows Server 2025 AMD64、Python 3.12.10 x64、PyInstaller 6.22.3 执行一次；独立 QA 分支 `qa/excluded-port-packaging-v3-20261230`，提交 `09cb148f99747d64525e6d2c6aaac7931ee58bcd`，唯一父精确产品 main `89fd9b971461e2f798c754e6382399ba6cb9f83b`，精确树 `c5865b8d3f6d9e638ac5926225ae8daa5464b2ef`，仅两个测试文件新增。push 52735268372/job163214652346（attempt 1）全部 9 步实际 SUCCESS，2026-12-30 10:57:00.4960574 UTC 唯一固定结果 `excluded_port_packaging_v1:PASS_ARCHIVE`，run 2026-12-30 10:57:04 UTC 完成，零 artifact。经现有 `build.spec` 的独立新鲜 PyInstaller 构建后，检查实际新构建 exe 内唯一 PYZ 中 `core.excluded_port_member_parser`、`core.excluded_port_member_runner`、`app.ui.pages.port_exclusion_membership` 三个精确模块类型与不同的正值压缩跨度对、非空解压字节。未导入或执行模块、启动程序／GUI／提供程序、联网探测或绑定端口，未生成公开资产或部署；不证明压缩跨度无重叠、模块实际运行、最终官方发版资产等价或网络恢复。

v1.7.89 标准十二路径元数据候选仅更新品牌和安装脚本版本、双语发布说明、CHANGELOG、README 下载文件名、官网双语版本/亮点/规范 2/2/1 下载链接及五字段更新清单，保留原正式 latest URL、mandatory=false、全部产品逻辑。仅显式核对本机 IPv4 TCP 活动端口排除范围的单个端口成员关系，不将端口传入命令参数、不展示或保存原始范围，不提权、不回退、不实际绑定或探测、不修改设置、排除范围、评分、修复或报告，不证明端口可用、权限、占用方、监听状态或故障原因。当前正式公开及部署版本仍为 v1.7.88。独立打包模块验收实际通过，现锁定最终候选；尚未提交，须双独立元数据审核、正式元数据 PR 与精确合并主分支 CI、官方 Prepare Tag/Release、三项公开资产与校验、发布后自动 Pages 及线上验收；未执行 v1.7.89 标签、公开发行或站点部署。

### 2026-12-30 UTC v1.7.89 正式发布及部署；WSL2 与 Windows 主机本地端口绑定补充指引源码候选

上述 v1.7.89 元数据候选历史段落保留当时状态。#407 正式元数据 PR 52736395440/job163218485047（attempt 1）2026-12-30 11:13:49 UTC 实际 SUCCESS，实际 checkout 合成提交 `c7aee2e2e4beaba9a1593b226c96baf0e0ffa5d1`，顺序父 `89fd9b971461e2f798c754e6382399ba6cb9f83b`、`2d07d1cc59e84cf99b06f995ddb9a88d71a2cf11`，精确树 `0bad0f67986b44eea7d0abf93eb037eb74ff756d`，1457 passed、741 warnings、248 subtests、零跳过、605.08 秒、双语各 3143 键、版本 1.7.89、14/15/7，全部 13 步成功。#407 已合并至精确 main `0e86e743f43f3c1d9e2e2f660052fe40a500a699`，唯一父上述产品 main、同精确树。主分支 CI 52738440788/job163225329646（attempt 1）2026-12-30 11:24:41 UTC 实际 SUCCESS，精确 checkout，1457 passed、741 warnings、248 subtests、零跳过、527.69 秒、双语各 3143 键、版本 1.7.89、14/15/7，全部 13 步成功。预发行 Pages 52738440704 当时完整性校验 HTTP 404（新资产未公开）阻止部署，属预期保护，历史事实保留。

官方 Prepare Tag run 52740307757 实际成功，轻量 tag v1.7.89 精确指向上述 main。官方 Release 52740470014/job163232143997（attempt 1）2026-12-30 11:39:56 UTC 实际 SUCCESS，tag checkout 同一提交、1457 passed、741 warnings、248 subtests、零跳过、579.45 秒、双语各 3143 键、版本 1.7.89、14/15/7，全部 18 步成功。公开最新正式发行 503842583，2026-12-30 11:39:52 UTC published，非草稿/预发行，三项资产：安装包 971331541（35868975 B，SHA256 `2c0c1c4741c137ca8e516bc782b8f685ab4f2f6b3ab14188ea841eb826db6fb0`）、绿色包 971331539（51785520 B，SHA256 `c8149ce05300fd6edc76adedd87d5f3f131cc0b54a4a6982013af669087c6352`）、校验文件 971331543（195 B，SHA256 `fda334f3c11ef004c449a1c70018f777f9ae89d7edde4de93e4a7e4c02c79c4f`）；正式日志两资产哈希与 API 元数据一致。发布后 Pages 52742325384（workflow_run，attempt 1）2026-12-30 11:40:35 UTC 实际 SUCCESS，构建 163238392931、部署 163238532450 均 checkout 同一精确提交，`pages_build_version` 同一提交，完整性检查通过、artifact 18235529994（1617544 B，SHA256 `c5b1b6db5492a57c003dcb022cdd44c7169a40417e9dd0488009288a5796d33d`），线上双语站点、latest JSON 和校验文件已核验。实际正式公开及部署版本为 v1.7.89。上述单次实际托管 Windows IPv4 TCP 活动排除范围原生查询与独立打包模块发现各自的边界保持，不代表真实端口绑定成功、用户设备故障原因或恢复。

针对 [Microsoft WSL #40169](https://github.com/microsoft/WSL/issues/40169) 公开个案中 Windows 主机程序本地绑定 WinError 10013 与镜像模式 ignoredPorts 的误解，依据 [WSL 配置说明](https://learn.microsoft.com/en-us/windows/wsl/wsl-config#experimental-settings) 及 [Winsock 错误代码](https://learn.microsoft.com/en-us/windows/win32/winsock/windows-sockets-error-codes-2)，仅在原 WSL2 主机/发行版网络边界纯文本提示末尾补充双语引导，Windows 主机本地端口绑定错误与 Linux 发行版无法联网分开。使用原「查找诊断」→「端口绑定指引」现有入口；镜像模式 ignoredPorts 涉及 Linux 端绑定而非释放 Windows 端口，IPv4 TCP 活动排除范围未列入不证明可用或绑定权限。个案不代表普遍性或确认用户环境、WSL/HNS 与 Windows 排除表关系或故障原因。保留原纯文本标签、原句、原保护及索引 24 项。不新增按钮、导航动作、自动跳转、命令、提供程序、探测、配置读取/修改、日志、报告、评分、修复或持久保存；不执行 WSL、端口绑定、联网探测。

源码候选仅两语言既有同键末尾文案扩展、既有 WSL2 离屏 Qt 测试强化双语语义/原独立高度正常及窄窗放大字体/两端可达、点击无新信号且端口输入空、无自动弹窗/读取；既有全索引导航测试强化按提示中实际双语索引名查找唯一现有绑定指引、键盘 Go、导航到原按钮（不点击它）、保留合成 prior not_listed 会话回执及输入、无读/写/清除/停止信号。源码预计 1457 主用例、248 子测试、双语各 3143 键、24 项索引均不变；尚未执行上述补充候选 Qt 或正式 Windows CI，须双独立源码审核及正式 CI，不能宣称实际 WSL 连通性、绑定或修复。

### 2026-12-30 UTC #408 WSL2 与 Windows 主机本地端口绑定补充指引正式 PR、精确主分支及 v1.7.90 标准元数据候选

上述 #408 源码候选段落保留其当时历史状态。正式 Windows PR 52743757876/job163243221506（attempt 1）2026-12-30 11:59:39 UTC 实际 SUCCESS，实际 checkout 合成提交 `ffe5eb6458c2ed85216ca92c0a15bd990f7a9103`，顺序父 `0e86e743f43f3c1d9e2e2f660052fe40a500a699`、`131bf6fb5e244c28ba84db7302fcc943a0002b91`，精确树 `2eafba4d9348dc5b64627bca7c56d3859a71413e`，1457 passed、741 warnings、248 subtests、零跳过、573.58 秒、双语各 3143 键、版本 1.7.89、14/15/7，全部 13 步实际成功。#408 已 squash 合并至精确 main `ce8a7c3073ccb9ce5d03a49d37cb1030a443656f`，唯一父 `0e86e743f43f3c1d9e2e2f660052fe40a500a699`，同精确树。精确主分支 CI 52745571703/job163249328589（attempt 1）2026-12-30 12:10:45 UTC 实际 SUCCESS，2026-12-30 12:00:59.6035143 UTC 实际 checkout 同精确 main，1457 passed、741 warnings、248 subtests、零跳过、549.38 秒、双语各 3143 键、版本 1.7.89、14/15/7，全部 13 步实际成功，零 artifact。前节 v1.7.89 实际发布、资产、Pages 与独立提供程序及打包验收回执不变。

v1.7.90 标准十二路径元数据候选仅更新品牌及安装脚本版本、双语发布说明、CHANGELOG、README 下载文件名、官网双语版本/亮点/规范 2/2/1 下载链接与五字段更新清单，保留原正式 latest URL、mandatory=false、全部产品逻辑。#408 只扩展现有 WSL2 纯文本提示，区分 Linux 发行版无法联网与 Windows 主机本地端口绑定错误，引导用户通过已有查找诊断定位端口绑定指引；镜像模式 ignoredPorts 涉及 Linux 端绑定而非释放 Windows 端口，IPv4 TCP 活动排除范围未列入不证明可用或绑定权限。扩展既有两项离屏 Qt 合成回归，保留输入与合成 prior 回执；不新增诊断导航、按钮、自动跳转、命令、提供程序、真实读取、联网探测、端口绑定、设置修改、报告、评分或修复。不证明实际 WSL 连通性、端口可用、绑定、故障原因或网络恢复。实际正式公开及部署版本仍为 v1.7.89。精确产品主分支 CI 实际成功，现锁定最终候选；尚未提交，须双独立元数据审核、正式元数据 PR 与精确合并主分支 CI、官方 Prepare Tag/Release、三项公开资产与校验、发布后自动 Pages 与线上验收；未执行 v1.7.90 标签、公开发行或站点部署。


### 2026-12-30 UTC v1.7.90 正式公开发行／发布后部署及移动热点主机纯文案源码候选

上一节标准 v1.7.90 元数据候选保留其当时状态。精确 main `4f535359311d44dfad74cc0bcd228082d94bba4a`、树 `cb1a34e5fa72d9f971e444dbf6795b2a95df5b65`，实际正式主分支 CI 52750310823/job163265344946（首次）2026-12-30 12:41:16 UTC SUCCESS，精确 checkout、1457 passed、741 warnings、248 subtests、零跳过、593.27 秒、双语各 3143 键，全部 13 步成功；预发行 Pages 52750310843 当时失败保留历史。轻量 tag v1.7.90 精确指向同一 main；官方 Release 52752638404/job163273175845（首次）2026-12-30 12:56:04 UTC SUCCESS、精确 checkout、1457 passed、741 warnings、248 subtests、零跳过、550.64 秒、双语各 3143 键及全部 18 步成功。公开最新正式发行 503930574，2026-12-30 12:56:00 UTC published，非草稿／预发行，三项资产：安装包 971700412（35868801 B，SHA256 `072fe5bcd9543b9be35aa87fa913955e890bb5d58100be6bbe1b7d67ebedf126`）、绿色包 971700416（51786663 B，SHA256 `4c09df34160a6683bbbed720939f74a40677cd82ab692b9e576f8367992e8e4f`）、校验文件 971700415（195 B，SHA256 `e32cd04acd8e6c5933c3e6df202ca8e70107a4460818c91629a75c0aec9e2e14`）。发布后自动 Pages 52754478675（首次）2026-12-30 12:56:43 UTC SUCCESS，构建 163279419896、部署 163279554191、实际 checkout 和 pages_build_version 同一精确提交；artifact 18242114033（1617584 B，SHA256 `4e7d27e58b8cc4dc445d081adc64a8a8896e66314972fcf9835fc436da33bb50`），线上双语站点、latest JSON、校验文件均已核验。正式公开及部署版本为 v1.7.90。既有历史 v1.7.89 及 WSL2、端口排除范围原生查询与独立打包边界保持；不证明实际 WSL 连通性或端口绑定、故障原因或修复。

针对公开 Windows 移动热点主机问题个案（[Microsoft Q&A 5971345](https://learn.microsoft.com/en-us/answers/questions/5971345/mobile-hotspot-broken-on-windows-11-pro-build-2630)、[5875215](https://learn.microsoft.com/en-in/answers/questions/5875215/network-sharing)、[5599045](https://learn.microsoft.com/en-us/answers/questions/5599045/mobile-hotspot-not-working-on-windows-11-25h2-os-b)），区分 Windows 电脑分享连接与电脑连接手机热点，区分客户端无法关联、无法获得可用 IP 地址、连接但不能上网，不据此推断根因或普遍性。仅在既有 Wi-Fi 可用性结果之后、原人工核对按钮之前添加独立始终可见的双语静态纯文本指引，人工作业路径 Windows 设置 → 网络和 Internet → 移动热点；旧版 Hosted Network 不支持不等于现代移动热点失败。主机侧结果不能证明客户端关联／地址分配／转发／DNS／互联网可达，不读取热点设置、服务、客户端、SSID、密码、二维码、流量或标识，不修改设置、不新增按钮、链接、导航、命令、提供程序、探测、评分、报告或修复；不据此重置网卡或关闭 VPN／防火墙。复用现有纯文本自然高度控件，独立测量正常／窄窗放大字体及恢复，覆盖三点滚动可达、点击无作用、语言切换、既有合成 Wi-Fi 结果与报告不变及清除后仍显示。扩展现有 1 项离屏 Qt 主用例，预计仍为 1457 主用例、248 子测试、24 项导航，仅每种语言新增 1 键（各 3144）。源码候选尚未正式 CI、真实热点提供程序／客户端或修复验收，不改变当前版本／公开元数据。依据：[Windows Mobile hotspot 官方使用说明](https://support.microsoft.com/en-gb/windows/experience/connectivity-networking/use-your-windows-device-as-a-mobile-hotspot)、[微软 Wi-Fi Direct 与 Hosted Network 边界说明](https://learn.microsoft.com/en-us/windows-hardware/drivers/partnerapps/wi-fi-direct)；当前候选须双独立源码审核及正式完整 CI。


### 2026-12-30 UTC #410 移动热点主机人工核对指引正式 PR、精确合并 main 与 v1.7.91 元数据候选

上一节源码候选保留当时状态。正式 Windows PR 52756431418/job163285960620（attempt 1）2026-12-30 13:18:19 UTC 实际 SUCCESS，实际 checkout 合成提交 `286474d774a31427665111d39a785bad611f5af9`，顺序父 `4f535359311d44dfad74cc0bcd228082d94bba4a`、`687f1a65df1db9171dc6b5ed1e3888aaf99c7e71`，精确树 `9fbeb2df220199379b0a66d423dbf5dad4414230`，1457 passed、741 warnings、248 subtests、零跳过、572.12 秒、双语各 3144 键、版本 1.7.90、14/15/7，全部 13 步实际成功。#410 已 squash 合并至精确 main `e0eb7d42a149ea6c42502043d37246907fcfe3a8`，唯一父上述正式发布 main，同精确树；精确 main CI 52758422725/job163292698937（attempt 1）2026-12-30 13:29:41 UTC 实际 SUCCESS，2026-12-30 13:20:00.6937949 UTC 实际 checkout 同精确 main，1457 passed、741 warnings、248 subtests、零跳过、537.84 秒、双语各 3144 键、版本 1.7.90、14/15/7，全部 13 步实际成功，零 artifact。

v1.7.91 标准十二路径元数据候选仅更新品牌与安装脚本版本、双语发布说明、CHANGELOG、README 下载文件名、官网双语版本／亮点／规范 2/2/1 下载链接、五字段更新清单及本 HANDOFF，保持原正式 latest URL、mandatory=false 与全部产品逻辑。实际正式公开及部署版本仍为 v1.7.90，前节正式 Release、三项资产、Pages 及线上回执保持。#410 只增加独立静态双语非交互指引，区分 Windows 热点主机与加入手机热点及客户端关联、地址和互联网三阶段；唯一既有离屏 Qt 合成测试强化双语、正常／窄窗放大字体、滚动可达、点击无作用、原合成结果／报告及清除后显示。新增每种语言 1 键，不新增测试数量或诊断导航、按钮、读取热点设置／客户端数据、命令、联网探测、配置修改或修复；不证明实际热点提供程序、客户端连通性、故障原因或恢复。精确产品 main CI 已实际成功，现锁定最终元数据源码候选；尚未提交，须双独立元数据审核、正式元数据 PR 与精确合并 main CI、官方 Prepare Tag／Release、三项公开资产及校验、发布后自动 Pages 与线上验收；未执行 v1.7.91 标签、公开发行或站点部署。


### 2026-12-30 UTC Windows 多连接管理人工核对指引（源码候选）

针对 Windows 主机接入网线、扩展坞或 VPN 后 Wi-Fi 自动切换、断开或无法重连的公开用户症状，只在原 WLAN 自动配置面板现有三条指引之后、GUID 输入之前增加 3 条依次排列的独立双语静态纯文本指引：Windows 多连接管理或设备策略可能影响是否同时保持多种连接，与路由接口跃点数和 WLAN 自动配置标志不同，不证明网卡故障、具体策略或 VPN 故障；请核对预期连接方式与厂商或 IT 管理策略，不据此关闭 VPN、安全防护或绕过管理策略。依据 [Microsoft Windows Connection Manager](https://learn.microsoft.com/en-us/windows-hardware/drivers/mobilebroadband/understanding-and-configuring-windows-connection-manager)、[WCM Policy CSP](https://learn.microsoft.com/en-us/windows/client-management/mdm/policy-csp-admx-wcm)。公开 [Q&A 3916933](https://learn.microsoft.com/en-us/answers/questions/3916933/wifi-disconnects-when-ethernet-is-plugged-in-solut)、[Q&A 4127767](https://learn.microsoft.com/en-ie/answers/questions/4127767/wifi-connection-doesnt-disconnect-when-ethernet-is) 仅症状个案，不证明普遍性或原因。

不新增按钮、链接、命令、查询、提供程序、读取或写入策略、主动探测、导航、诊断评分、报告、日志、修复或持久化；不修改原 WlanQueryInterface、共享终端状态锁、既有 owner/输入/读取/停止/清除/详情、24 项诊断索引等行为。新增每语言 3 个键、1 项实际离屏 Qt 合成主用例，既有两项几何用例纳入全部 3 个新标签，覆盖双语纯文本和不可交互、正常／窄窗和放大字体及恢复、自然文字高度、完整滚动可达、点击不触发读取/停止或改变已有合成快照/GUID/owner/报告/偏好/审计/索引、所有提供程序与网络调用禁止。预计 1458 主用例、248 子测试、双语各 3147 键、24 项导航；当前 V4 源码修正尚未运行正式 Windows CI，未读取 Windows 策略、联网或验证实际症状或恢复。当前候选重基至 v1.7.91 标准元数据已合并精确 main `e07a9be572c73605c49510dc6eb205f80a333a26`、唯一父 `e0eb7d42a149ea6c42502043d37246907fcfe3a8`、树 `e4d47d3330f23325b01c51592b7ae15cae442e78`；V4 四项产品／测试文件仅变更静态标签拆分／缩短及相应几何验收，不改变提供程序、owner、原输入／读取／停止／清除／详情、报告行为。v1.7.91 正式元数据 PR #411 run52760943599/job163301230288（attempt 1）2026-12-30 13:45:56 UTC 实际 SUCCESS，实际 checkout 合成提交 `bd2f7549767f6b6b16f95d18ab43467e6e777ec4`，1457 passed、741 warnings、248 subtests、零跳过、606.89 秒、双语各 3144 键、版本 1.7.91、14/15/7，全部 13 步成功；精确合并 main CI 52762988370/job163308207760（attempt 1）2026-12-30 13:57:56 UTC 实际 SUCCESS，精确 checkout、1457 passed、741 warnings、248 subtests、零跳过、598.21 秒、双语各 3144 键、全部 13 步成功；预发行 Pages 52762988291 当时因新资产尚未公开未通过完整性门禁，历史事实保留。官方 Prepare Tag 52766272699 实际成功，轻量 tag v1.7.91 精确指向上述 main；官方 Release 52767121192/job163322235376（attempt 1）2026-12-30 14:24:03 UTC 实际 SUCCESS，精确 checkout、1457 passed、741 warnings、248 subtests、零跳过、601.00 秒、双语各 3144 键、全部 18 步成功。公开最新正式发行 504042435，2026-12-30 14:23:57 UTC published，非草稿／预发行，三项资产：安装包 972132630（35872226 B，SHA256 `05ce5a9d4b6033758b6c043f73f5175c914c29eef7a344cbfef25e00e748a65b`）、绿色包 972132631（51788096 B，SHA256 `36b07624456eb4765c466f4686614f01c3db05afc93a58eccc068aa51980faa3`）、校验文件 972132634（195 B，SHA256 `f298cdf63b9a73998b7ab2f11d042d5c38c2d1a48957405c78e9951ada9e9bcc`）。正式发行后未出现自动 Pages run，线上仍为旧 v1.7.90，经独立双审核、精确根门禁和首次一次限定调度桥，仅调度既有官方 Pages workflow、ref main；不直接部署、不改变 main。官方发布后 Pages 52770955767（workflow_dispatch，attempt 1）2026-12-30 14:33:45 UTC 实际 SUCCESS，构建 163335305742 全部 10 步成功、部署 163335478576 全部 6 步成功，实际 checkout 与 pages_build_version 同一精确 main；artifact 18249361700（1617797 B，SHA256 `51441f2d0438baf0188eb03970788bccd30c8ab03857809647f34c2cd4af8e0c`），线上双语站点、latest JSON、校验文件及规范 2/2/1 下载链接均已核验。当前实际正式公开及部署版本 v1.7.91；其静态移动热点指引不证明实际提供程序、客户端连通性或网络修复。当前 Windows 多连接管理静态源码候选须双独立审核、完整正式 PR 和精确 main CI；不升版、发布或部署，实际 Qt、Windows 策略、故障原因及修复仍未验证。


首次正式 PR #412 实际 run 52772266643/job163339785381（attempt 1）2026-12-30 14:51:27 UTC FAILURE：精确 head d93815e584055b218c49dcbf3705c2ba532b8301，实际合成 checkout 34afae84fbfd5512d3176135d8c34e1b92b23cee，候选树 46222d52e51cdce57b629f2b86eac342ce164bd4。Run tests 1 failed、1457 passed、744 warnings、248 subtests、608.14 秒，唯一失败为新主用例 test_actual_wcm_guidance_is_static_and_keeps_existing_result 的英文约 2 倍字号：原单条标签 402×986，而 viewport 813×450，naturalHFW、ownHFW 与 minimum 均 986，完整标签无法同时进入可视区；后续一致性／语言包／隐私／落地页／字节编译门禁跳过，未合并或发布。V4 仅将该静态文案缩短并拆分为 3 条独立 GuideText（保留原症状、连接管理／策略与同时连接、接口跃点数／WLAN 自动配置边界、厂商／IT、安全提醒语义），不降低原测试的自然文字高度、同一时点完整可视、滚动可达或复原断言。原主用例在中英文正常与约 2 倍字号下逐条验证全部 3 个标签、顺序及点击无作用，既有两项正常／窄窗几何主用例逐条纳入所有 3 个标签，并在 813／570 页面宽度对这些标签附加约 2 倍字号与复原的完整可达验收。预计仍为 1458 主用例、248 子测试、双语各 3147 键、24 项诊断导航；V4 未运行正式 CI，不声称已修复实际 Windows 几何失败，须双独立审核及同一 PR 新精确代码的正式 CI。无实际 Windows 策略、网络或故障恢复验收，不改变版本、发布或部署。


第二次正式 PR #412 实际 run 52775852177/job163352045143（attempt 1）2026-12-30 15:12:01 UTC FAILURE：精确 head 61b437e9d878015b23674f5e7ec6279ccb57eaa2，实际合成 checkout 8586d26f17290b4fd0db61195cafe3e998e52ca3，候选树 b2f6fcca45d91d25f1951239478b8715576af6c9。Run tests 1 failed、1457 passed、744 warnings、248 subtests、617.55 秒；唯一失败同一新几何主用例 line 363 在逐条 _fit_reach 等待前读取 ordered 几何且不重叠断言失败，未记录具体发生的语言、字号或各标签几何，不据此认定布局已达到稳定或实际重叠原因；后续一致性／语言包／隐私／落地页／字节编译门禁跳过。V6 仅调整这一新增测试时序：保留原 _fit_reach 自然高度／完整同时可视及逐条点击无副作用门禁，逐条稳定后，取得同一父控件坐标、viewport／父控件尺寸和 5 个控件矩形的连续两次完全一致快照，再断言每个矩形正宽高及严格上下不重叠；稳定重叠立即失败，父控件不同／有限等待内未稳定立即失败，失败带固定语言、字号和几何诊断，不以等待掩盖稳定重叠。复原字号同样验收严格顺序；不改变原其他几何测试、生产标签或文案，不主张已修复实际布局问题。预计仍 1458 主用例、248 子测试、双语各 3147 键、24 项导航；V6 尚未实际正式 CI，不发布、部署或验证 Windows 运行／策略及恢复。


### 2026-12-30 UTC #412 Windows 多连接管理人工核对指引正式 PR、精确合并 main 与 v1.7.92 元数据候选

前述首次与第二次正式 PR 失败及 V6 源码修正保留当时状态。第三次正式 Windows PR #412 run52778839154/job163362218994（attempt 1）2026-12-30 15:27:56 UTC 实际 SUCCESS，精确 head fccc09a1c912c0d4becfb9e72e3f00e848723adb，实际合成 checkout 39043b462933600dc23790435515639638613544（2026-12-30 15:17:15.5461494 UTC），顺序父 e07a9be572c73605c49510dc6eb205f80a333a26、fccc09a1c912c0d4becfb9e72e3f00e848723adb，树 6460a4ca80fd55df6870bf8b0e064c61c56b579a；1458 passed、744 warnings、248 subtests、零跳过、603.70 秒、双语各 3147 键、版本 1.7.91、14/15/7、13 节 32 项一致性检查及全部 13 步实际成功，零 artifact。#412 squash 合并至精确 main fb8e62099b60ac1dc974626ce0100872fbd00bd5，唯一父 e07a9be572c73605c49510dc6eb205f80a333a26，同精确树；精确 main CI 52781078211/job163369872267（attempt 1）2026-12-30 15:41:00 UTC 实际 SUCCESS，实际 checkout 2026-12-30 15:29:36.3329441 UTC，1458 passed、744 warnings、248 subtests、零跳过、640.73 秒、双语各 3147 键，版本 1.7.91、14/15/7、13 节 32 项一致性检查及全部 13 步实际成功，零 artifact。仅证明正式 Windows 合成 Qt 几何及原功能回归通过，不确立前两次失败原因、真实 Windows 连接管理策略、故障原因或网络恢复。

v1.7.92 标准十二路径元数据源码候选仅更新品牌／安装脚本版本、双语发布说明、CHANGELOG、README 下载文件名、官网双语版本／亮点／规范 2/2/1 下载链接、五字段更新清单及本 HANDOFF；原正式 latest URL、mandatory=false 与全部产品功能逻辑保持。#412 仅新增 3 条双语静态非交互指引，区分 Windows 多连接管理或设备策略与接口跃点数、WLAN 自动配置标志；不据此关闭 VPN、安全防护或绕过管理策略，不新增诊断导航、按钮、策略读取或写入、命令、联网探测、配置修改或修复。新增每种语言 3 键及一项实际离屏 Qt 合成测试，原两项几何测试纳入三条指引，正常／窄窗放大字体、自然高度、完整滚动可达、稳定顺序、点击无作用及合成结果／报告不变均通过正式 Windows PR 与精确合并 main CI。当前正式公开及部署仍为 v1.7.91（公开发行 504042435、三项资产、官方 Pages 52770955767 与线上回执见前节），尚未提交或运行 v1.7.92 元数据正式 CI，未执行标签、发布、网站部署。须双独立审核、正式元数据 PR 与精确合并 main CI、官方 Prepare Tag／Release、实际公开资产及校验、发布后 Pages（若自动运行未发生，仅经独立审核的限定既有工作流调度）与线上核验；不提前声称新正式版本或真实网络恢复。


### 2026-12-30 UTC 有线默认端口未认证运行状态只读指示（独立源码候选）

针对已插入网线但无法正常联网、受管理网络锁屏或插拔后认证异常的公开个案（[Microsoft Q&A 5835377](https://learn.microsoft.com/en-us/answers/questions/5835377/windows-11-802-1x-computer-auth-inconsistent)、[486684](https://learn.microsoft.com/en-us/answers/questions/486684/802-1x-wired-connection-fails-to-reconnect-after-i)），在原有线速率显式读取的同一次本机 Get-NetAdapter -Physical 前 64 条 + 超限哨兵、5 秒时限及相同严格已连接物理 IEEE 802.3 记录内，仅从每条现有 CIM 记录读取两个附加属性：严格 UInt32 InterfaceOperationalStatus（仅 1/2）及严格 Boolean OperationalStatusDownDefaultPortNotAuthenticated。仅 Down=2 与 true 返回已报告，Up=1 与 true 等矛盾返回未确认；精确 Up／Down 与 false 返回未报告，缺失、错误类型、其他状态或读取异常独立未确认。不读取其他属性，不改变接收／发送速率、结果状态、连接或介质资格、记录数、超限、原 8192 字符解析上限、读取命令、时限、owner、停止丢弃、清除及报告。仅现有匿名结果详情按同一记录序号显示闭合三种状态，不保存跨次身份，不新增页面、操作、命令、读取、日志／认证资料／地址／标识、联网、探测、策略、评分或修复。未报告不证明认证成功或无需认证，未确认不证明故障；默认 NDIS 端口不是 TCP/UDP 或交换机端口编号，媒体已连接不证明接口可通信、实际 802.1X、DHCP、证书、策略、故障原因或恢复。预期网络要求 802.1X 时仅建议 IT 核对认证，不据此禁用认证、改证书、重置网卡或重复续租。

依据 [MSFT_NetAdapter 官方类](https://learn.microsoft.com/en-us/previous-versions/windows/desktop/legacy/hh968170(v=vs.85))、[NDIS_OPER_STATE](https://learn.microsoft.com/en-us/windows-hardware/drivers/ddi/ntddndis/ns-ntddndis-_ndis_oper_state)、[NET_IF_OPER_STATUS](https://learn.microsoft.com/en-us/windows/win32/api/ifdef/ne-ifdef-net_if_oper_status)、[802.1X 故障排查](https://learn.microsoft.com/en-us/troubleshoot/windows-client/networking/802-1x-authentication-issues-troubleshooting)。个案不证明此指示或普遍性。不同于 #402 APIPA 纯文案、WLAN AutoConfig、WCM 多连接管理、热点及 DHCP/DNS/代理。本次新增每语言 3 键、1 个主用例；扩展既有 Windows 合成真实类型 CIM、固定包装器及 Qt owner／详情回归，拒绝不闭合 JSON 及原始值，核对所有状态、字段缺失／异常、速率独立性、原限额与一次只读命令、双语、只读详情和报告保持。预计在实际 v1.7.92 基线上为 1459 主用例、248 子测试、双语各 3150 键、24 项导航；无实际 Windows 提供程序、真实网络或修复验收，正式 PR/精确 main CI 尚未运行。当前基线是已正式公开及部署 v1.7.92 精确 main 3b14449f005c4d2ca6bf08e87afb1e0f3728b0b2，唯一父 fb8e62099b60ac1dc974626ce0100872fbd00bd5，树 a8a3f3e8cbefcdfea68e83f2281022b422637c6c；原独立 v1.7.91 源码候选重基时核心有线读取与测试原始文件不变，两语言已有 WCM #412 三键，本候选仍只修改原两条有线文案并新增三键，不能沿用早期 WCM 一键时的预计数量。前述 WCM #412 正式 PR、精确 main、两次失败与修正事实，及 #413 元数据正式 PR 的当时状态均保留。v1.7.92 元数据正式 PR #413 run52784256269/job163380773039（attempt 1）2026-12-30 15:58:08 UTC 实际 SUCCESS、真实 checkout 合成 541afce93555b3e1c98c3cafdd2f3d107a6266df，顺序父 fb8e62099b60ac1dc974626ce0100872fbd00bd5、ddeef62fb98b05d77a5a5371de7ccb650893c207，同精确树，1458 passed、744 warnings、248 subtests、零跳过、619.97 秒、双语各 3147 键、版本 1.7.92、14/15/7、13 节 32 项一致性检查与全部 13 步成功；精确合并 main CI 52786372427/job163388059614（attempt 1）2026-12-30 16:10:02 UTC 实际 SUCCESS，精确 checkout、1458 passed、744 warnings、248 subtests、零跳过、615.09 秒、双语各 3147 键与全部 13 步成功，零 artifact。预发行 Pages 52786372535 当时因新资产尚未公开触发完整性 HTTP404，未部署；历史事实保留。官方 Prepare 52789221920/job163397826012 实际成功，轻量 tag v1.7.92 精确指向上述 main；官方 Release 52789905461/job163400139952（attempt 1）2026-12-30 16:29:53 UTC 实际 SUCCESS，精确 checkout、1458 passed、744 warnings、248 subtests、零跳过、557.46 秒、双语各 3147 键，全部 18 步成功。公开最新正式发行 504203343，2026-12-30 16:29:49 UTC published，非草稿／预发行，三项资产：安装包 972761461（35873908 B，SHA256 e6988f85f1b9a07bbcd816fcd6df123788972639d2467b5ab45828d604e3222b）、绿色包 972761459（51788317 B，SHA256 e6b5e3ea4dd61a763e3ec39e3bda87b9de4bc42ec47a8ddb537f374624322fda）、校验文件 972761460（195 B，SHA256 3c82c3930c4aeaf0a58e86da7c5ddfae6c5c495b374f2ee26dc81375c23ce056）。正式发行后未出现自动 Pages run，线上仍为旧 v1.7.91，经双审核、精确根门禁和首次一次限定调度桥仅调度既有官方 Pages workflow、ref main；不直接部署、不改变 main。官方发布后 Pages 52793428446（workflow_dispatch，attempt 1）2026-12-30 16:38:09 UTC 实际 SUCCESS，构建 163412341642 全部 10 步成功、部署 163412548940 全部 6 步成功，实际 checkout 与 pages_build_version 同一精确 main；artifact 18258681366（1617590 B，SHA256 43bfa33784646c3041b5b5e5912cf26ee021763f830c4a8829a14fd3d9910b3a），线上双语站点、latest JSON、校验文件及规范 2/2/1 下载链接已逐项核验。现在实际正式公开及部署 v1.7.92，v1.7.91 及早期实际发布证据保留。#412 只证明静态提示的正式 Windows 合成 UI 验收，不证明真实连接管理策略或恢复。本有线只读候选须双独立审核、完整正式 PR 和精确 main CI；不升版、发布或部署，不声明实际提供程序、认证或网络恢复。


### 2026-12-30 UTC #414 有线默认端口未认证运行状态只读指示正式 PR、精确合并 main 与 v1.7.93 元数据候选

上一节独立源码候选保留当时状态。正式 Windows PR #414 run52794793435/job163417021931（attempt 1）2026-12-30 16:56:22 UTC 实际 SUCCESS，精确 head 802b3e4f8853ed4126c36db5958219c39d4d145b，实际合成 checkout 9104cef37f998b421fcc1ab0468a2e58e08ff91d（2026-12-30 16:45:18.7721838 UTC），顺序父 3b14449f005c4d2ca6bf08e87afb1e0f3728b0b2、802b3e4f8853ed4126c36db5958219c39d4d145b，精确树 cc74489ce2df05f244d0be077e0b444c3a909f93；1459 passed、744 warnings、248 subtests、零跳过、615.88 秒、双语各 3150 键、版本 1.7.92、14/15/7、13 节 32 项一致性检查与全部 13 步实际成功，零 artifact。#414 squash 合并至精确 main efa40db145024dc9c69dad804a379f697bd4c160，唯一父上述正式发布 main，同精确树；精确 main CI 52796949705/job163424383076（attempt 1）2026-12-30 17:08:16 UTC 实际 SUCCESS，实际 checkout 2026-12-30 16:57:15.6714451 UTC，1459 passed、744 warnings、248 subtests、零跳过、619.12 秒、双语各 3150 键、版本 1.7.92、14/15/7、13 节 32 项一致性检查与全部 13 步实际成功，零 artifact。完整 Windows pytest 包含原合成真实 CIM 类型、固定 PowerShell 包装器及离屏 Qt 合成测试，无跳过；静默测试汇总无每条方法独立回执，不声称实际真实 Windows 提供程序、认证、故障原因或网络恢复。

v1.7.93 标准十二路径元数据源码候选仅更新品牌／安装脚本版本、双语发布说明、CHANGELOG、README 下载文件名、官网双语版本／亮点／规范 2/2/1 下载链接、五字段更新清单及本 HANDOFF；原正式 latest URL、mandatory=false 与全部产品功能逻辑保持。#414 只在现有一次本机物理有线速率读取的匿名合格记录中增加严格类型双属性的默认 NDIS 端口未认证运行状态指示；只在 Down=2 与 true 时报告，Up／Down 加 false 仅未报告，矛盾／缺失／未知未确认，不证明身份认证、连通性或具体原因。速率、结果状态、固定命令、时限、记录限额、原只读 owner／停止／清除及报告不变，不新增查询、认证资料／日志／标识读取、诊断导航、按钮、探测、设置修改或修复。既有公开及部署仍为 v1.7.92（正式发行 504203343、三项资产、官方 Pages 52793428446 及线上核验见前节），尚未提交或运行 v1.7.93 元数据正式 CI，未执行标签、发布或网站部署。须双独立审核、正式元数据 PR 与精确合并 main CI、官方 Prepare Tag／Release、实际公开资产及校验、发布后 Pages（若自动运行未发生，仅经独立审核的限定既有工作流调度）及线上核验；不提前声称新正式版本、真实认证或网络恢复。


### 2026-12-30 UTC SMB NTLM 阻止人工核对指引（独立源码候选）

此前独立暂存候选以 fb8e6209 为基线。现在有线默认端口未认证状态批次已正式发布并部署，重基精确 main 1291af43cd281409240a59652b04b5f432b0585c（唯一父 efa40db145024dc9c69dad804a379f697bd4c160，树 db645a7a965591c169d387d6e31afd2e5c3eaf04）。预计新增 1 项离屏 Qt 主用例和每种语言 3 键，合计 1460 主用例、248 子测试、3153 双语键、24 项诊断导航；当前候选正式 Windows CI 尚未运行，未改变产品版本、发布或部署。#415 元数据正式 Windows PR run52800298197/job163435764581（attempt 1）2026-12-30 17:25:02 UTC 实际 SUCCESS、实际合成 checkout 9c2b778b517fb9b39125dd8ef5361575b502f35e，顺序父 efa40db145024dc9c69dad804a379f697bd4c160、5ed13ae84ef0e21611c1ef6fd67a9eaae1e9b837，同精确树，1459 passed、744 warnings、248 subtests、零跳过、538.36 秒、双语各 3150 键、版本 1.7.93、14/15/7、13 节 32 项一致性检查及全部 13 步成功。精确合并 main CI 52802205734/job163442265572（attempt 1）2026-12-30 17:37:02 UTC 实际 SUCCESS，精确 checkout、1459 passed、744 warnings、248 subtests、零跳过、606.20 秒、双语各 3150 键及全部 13 步成功，零 artifact。预发行 Pages 52802205640 当时因新资产未公开的 HTTP404 完整性门禁失败，未部署，历史保留。官方 Prepare 52804749919/job163451024704 成功，轻量 tag v1.7.93 精确指向上述 main；官方 Release 52805477221/job163453497664（attempt 1）2026-12-30 17:57:03 UTC 实际 SUCCESS，实际精确 checkout、1459 passed、744 warnings、248 subtests、零跳过、597.16 秒、双语各 3150 键、全部 18 步成功。公开最新正式发行 504317675 于 2026-12-30 17:56:58 UTC published，非草稿／预发行，仅三项资产：安装包 973202317（35868576 B，SHA256 e6e7f3fca2c70f6e65d4c13a616508c5fa1b462657d8dce69fdafaf6c0571178）、绿色包 973202324（51790671 B，SHA256 51f39081a64f137e2c099307b76a0cddd0f8c5e494505072a547bb85717eca85）、校验文件 973202326（195 B，SHA256 4e40d92ff4fa1019f55b8844ae5c7721b7f61475acf2ed8d571d1167411d69dd）。正式发行后未出现自动 Pages run，线上仍为旧 v1.7.92，经双独立审核和首次一次限定调度桥仅调度既有官方 Pages workflow、ref main；不直接部署、不改变 main。官方发布后 Pages 52809276080（workflow_dispatch，attempt 1）2026-12-30 18:06:58 UTC 实际 SUCCESS，构建 163466526673 全部 10 步成功、部署 163466713717 全部 6 步成功，实际 checkout 与 pages_build_version 同一精确 main；artifact 18265595519（1617876 B，SHA256 5341e0887570456578db48efec29fdc418b4092ca208091b278ac464fa1511f0），线上双语站点、latest JSON、校验文件及规范 2/2/1 下载链接均逐项核验。当前实际正式公开及部署 v1.7.93，前述 v1.7.92 等历史保留。#414 正式 Windows 合成 CIM/PS/Qt 验收不证明真实 NDIS 提供程序、认证、故障原因或恢复。

Windows 11 24H2 及后续版本可配置 SMB 客户端阻止 NTLM；当 Kerberos 不可用时（如部分 IP、工作组或 NAS 目标）可能拒绝共享访问，不能依症状确定策略或故障原因。既有 SMB 只读面板仅确认本机 RequireSecuritySignature 与 EnableInsecureGuestLogons 两项，不读取 NTLM 策略、实际认证、服务器地址或凭据。暂存源码原两条文案重基后缩短为三条独立非交互纯文本，分别提示条件、范围和 IT/管理员核对、安全约束；不改变既有事件 31017 访客说明，不建议关闭 NTLM 阻止、增加例外或削弱其他保护。无新增提供程序、查询、命令、事件读取、共享连接、探测、设置写入、复制／报告、评分、修复、导航、持久化或自动操作；未验证实际策略、协议、故障原因或恢复。新增实际 Qt 合成测试在双语 570 窄窗正常、局部样式表请求约两倍字号且用实际字体度量断言至少近两倍、恢复原有效度量及 813 宽窗／570 窄窗恢复后，对三条独立标签验证自然文字高度、稳定共同父控件顺序无重叠、全部边界完整滚动可达、纯文本不交互及点击不触发读取/停止；已有合成策略结果、报告和诊断索引保持，清除后指引仍显示。既有几何主用例纳入三个新标签，所有 provider/network mock 拒绝调用。未运行本候选实际 Windows Qt／正式 CI，须双独立审核、完整正式 PR 和精确 main CI；不升版、发布或部署。依据 [SMB 共享拒绝访问](https://learn.microsoft.com/zh-cn/troubleshoot/windows-client/networking/access-denied-access-smb-file-share)、[SMB NTLM 阻止](https://learn.microsoft.com/en-us/windows-server/storage/file-server/smb-ntlm-blocking)；[用户案例](https://learn.microsoft.com/ja-jp/answers/questions/3882682/windows11-24h2-ntlm-nas) 仅个案，不证明该策略、普遍性或 LanPulse 因果。


### 2026-12-30 UTC #416 SMB NTLM 阻止人工核对指引正式 PR、精确合并 main 与 v1.7.94 元数据候选

上一节独立源码候选保留当时记录。正式 Windows PR #416 run52810569230/job163470952946（attempt 1）2026-12-30 18:24:05 UTC 实际 SUCCESS，精确 head 56e48cc71cbb86d0bfa90bf3306a83d44705c909，实际合成 checkout 80bd97d2381d9b331ec475cc17d14a6134bfdb11（2026-12-30 18:13:43.9192826 UTC），顺序父 1291af43cd281409240a59652b04b5f432b0585c、56e48cc71cbb86d0bfa90bf3306a83d44705c909，精确树 bb7bd8ec8f0f316855a930ba3c23ac24511aca3d；1460 passed、744 warnings、248 subtests、零跳过、584.26 秒、双语各 3153 键、全部 13 步实际成功，零 artifact。#416 squash 合并至精确 main e2b8e49f8988b3844d4fc7713ed5b256bbafc71d，唯一父为上述已发布 main，同精确树；精确 main CI 52812696550/job163478240449（attempt 1）2026-12-30 18:36:46 UTC 实际 SUCCESS，实际 checkout 2026-12-30 18:25:51.5415833 UTC，1460 passed、744 warnings、248 subtests、零跳过、617.60 秒、双语各 3153 键、版本 1.7.93、14/15/7、全部 13 步实际成功，零 artifact。完整正式 Windows pytest 包含实际离屏 Qt 合成新测试的有效字体度量近两倍、恢复、窄窗完整可达、稳定顺序无重叠和点击无副作用断言；静默汇总无单条方法独立回执，不声称真实 SMB/NTLM 策略、认证、故障原因或网络恢复。

v1.7.94 标准十二路径元数据源码候选仅更新品牌／安装脚本版本、双语发布说明、CHANGELOG、README 下载文件名、官网双语版本／亮点／规范 2/2/1 下载链接、五字段更新清单及本 HANDOFF；原正式 latest URL、mandatory=false 与全部产品功能逻辑保持。#416 在既有 SMB 客户端只读策略面板增加三条非交互静态人工核对指引：Windows 11 24H2 及后续版本如配置 SMB 客户端阻止 NTLM，在 Kerberos 不可用时可能拒绝共享访问；既有签名要求及不安全访客登录读取和结果、报告、清除不变，不读取 NTLM 策略或认证，不新增提供程序、查询、按钮、命令、探测、设置修改或修复，不建议关闭 NTLM 阻止或添加例外。既有公开及部署仍为 v1.7.93（正式发行 504317675、三项资产、官方 Pages 52809276080、线上核验见前节），尚未提交或运行 v1.7.94 元数据正式 CI，未执行标签、发布或网站部署。须双独立审核、正式元数据 PR 和精确合并 main CI、官方 Prepare Tag／Release、实际公开资产与校验及发布后 Pages（如自动运行未发生，仅经独立审核的限定既有工作流调度）和线上核验；不得提前声称公开新版本、真实认证或网络恢复。


### 2026-12-30 UTC v1.7.94 实际正式发布及部署、TCP 临时端口分配人工核对指引独立源码候选

上一节 #416、v1.7.94 元数据候选保留当时记录。元数据正式 Windows PR #417 run52815600292/job163488093847（attempt 1）2026-12-30 18:53:27 UTC 实际 SUCCESS，精确 head 65f77b9bc0d90cc299d0d5f24d43f9f6e4cae344，实际合成 checkout 85d51abef053bfed288d90d8c5a5c77e162064d9（18:42:21.5019108 UTC），顺序父 e2b8e49f8988b3844d4fc7713ed5b256bbafc71d、65f77b9bc0d90cc299d0d5f24d43f9f6e4cae344，同精确树 11156b840308ba1f24edbc2c40f0fdaa6a8cc343；1460 passed、744 warnings、248 subtests、零跳过、624.68 秒、双语各 3153 键。精确 squash main 0b503b653ee037213294c79329bee15b1ac12ca1，唯一父 e2b8e49f8988b3844d4fc7713ed5b256bbafc71d、同精确树；实际精确 main CI 52817722340/job163495320975（attempt 1）19:05:36 UTC SUCCESS，1460 passed、744 warnings、248 subtests、零跳过、617.79 秒、双语各 3153 键及全部 13 步成功，零 artifact。预发行 Pages 52817722468 构建 163495321021 因 v1.7.94 资产未公开触发 HTTP404 完整性门禁，部署 163495463687 跳过；该历史事实保留。

首次限定官方 Prepare 工作流调度桥 52820791923/job163505724807 在 POST 前 HOLD_BRIDGE_RUN，原因未确定、未调度；独立修正并双审核后第二次限定调度桥 52821501486/job163508128670 实际 SUCCESS，官方 Prepare 52821539654/job163508271502 19:16:46 UTC 全部 5 步成功，轻量 tag v1.7.94 精确指向上述 main。独立限定官方 Release 调度桥 52822328679/job163510930071 实际 SUCCESS，官方 Release 52822370853/job163511078635（attempt 1）19:32:55 UTC 全部 18 步成功，实际 tag checkout 19:21:33.362Z 同一精确 main，1460 passed、744 warnings、248 subtests、零跳过、570.27 秒、双语各 3153 键、版本 1.7.94。公开最新正式发行 504421125，19:32:51 UTC published，非草稿／预发行，仅三项资产：安装包 973654879（35869531 B，SHA256 1c46fadd8b372c65d52b17691f524af9715eae2eeff489aa5549a6038e14dbc8）、绿色包 973654884（51789838 B，SHA256 391fb685d55bd8bb90c2ea7b87463d305fed5340903ee701b408727cacedef59）、校验文件 973654876（195 B，SHA256 6adf6af65a893542c11ac4356574baa5258203d1ff8deaf32c4fc47c253eeedd）。实际公开校验 HTTP 200，精确 195 字节、双空格、大写 SHA256、CRLF，两条资产哈希吻合。

正式发行后未出现自动 Pages run，线上当时仍 v1.7.93，经独立双审核和一次限定既有官方 Pages 调度桥，仅调度既有 workflow、ref main，不直接部署或修改 main。官方发布后 Pages 52825883493（workflow_dispatch，attempt 1）19:42:31 UTC 实际 SUCCESS，构建 163523031013 全部 10 步、部署 163523148395 全部 6 步成功；实际构建 checkout 19:42:02.580654Z 与部署 checkout 19:42:19.698944Z、pages_build_version 均为上述精确 main，构建 artifact 18272780020（1617642 B，SHA256 872ac3706ab317c84ad17756d23c7a7ff218da26b10578924a2e9f58f7f38a3d）。线上中文 HTTP 200、16606 B、Git blob 006fd78034bc83bdbb7b2142fff23c11b5f23db6；英文 HTTP 200、17424 B、Git blob 24b4813d052f42c89ff1b229efacdb399d8cf8e0；latest.json HTTP 200、2151 B、Git blob cb346ce7da71acadc0be45a168c9f52c810bc00f，均与精确 main 匹配，双语每页规范 2 个安装包／2 个绿色包／1 个校验文件链接，无旧 v1.7.93 下载链接；version=1.7.94、原 latest URL、mandatory=false。当前正式公开及部署 v1.7.94；此前正式版本各自发布及失败历史保留。本批 #416 静态合成 UI 验收不证明真实 SMB/NTLM 策略、身份验证、故障原因或网络恢复。

下一独立源码候选为 TCP 临时端口分配人工核对指引，针对新建出站连接在多个已知目标或应用中开始失败、WSAENOBUFS 10055 等公开个案；不把个案当作普遍性、实际原因或 LanPulse 因果。原候选以 e2b8e49f 为基线，现重基在已公开及部署的精确 v1.7.94 main 0b503b653ee037213294c79329bee15b1ac12ca1／树 11156b840308ba1f24edbc2c40f0fdaa6a8cc343；六项原产品源码／测试候选文件的完整原始字节不变。本地 TCP 临时端口分配异常仅是多目标新连接失败的可能原因；10055 表示套接字缓冲区不足或队列已满，其本身不证明端口耗尽。新增三条双语非交互纯文本，在原远端 TCP 状态面板目标输入前常驻；手动在事件查看器 Windows 日志／系统的 Tcpip 来源查找故障时间附近 4227 或 4231 事件，没有相关事件、不能查看或事件无关均不能排除该问题，LanPulse 不读取这些日志。原单个已知 IPv4／远端 TCP 端口本机连接表计数，乃至大量 TIME_WAIT 或 CLOSE_WAIT 记录，都不能确认临时端口耗尽、应用身份、实际可达性或具体原因。建议应用厂商或 IT 核对，不据此改端口范围、注册表／计时器、终止进程或削弱防护；不提供命令或自动修复。原远端 TCP 提供程序、输入／结果、读取、停止丢弃、清除、owner／报告、隐私、网络探测及修复不变；新增目标输入前静态文案与既有 24 项诊断索引的原 remote_tcp 项关键词 10055/WSAENOBUFS/4227/4231/ephemeral/port exhaustion/端口耗尽/临时端口，导航不执行读取、不添加索引项、介面操作或新的网络请求。

依据 [微软 TCP/IP 端口耗尽排查（2026-02-12 更新）](https://learn.microsoft.com/en-us/troubleshoot/windows-client/networking/tcp-ip-port-exhaustion-troubleshooting)、[Winsock 错误代码](https://learn.microsoft.com/en-us/windows/win32/winsock/windows-sockets-error-codes-2)；[近期个案](https://learn.microsoft.com/en-us/answers/questions/6023341/intermittent-connection-failures-under-high-concur)、[Chromium 公开问题](https://issuetracker.google.com/issues/572515601)、[Windows 11 10055 个案](https://learn.microsoft.com/en-us/answers/questions/5634282/windows-socket-fehler-an-operation-on-a-socket-cou)仅用于确定值得人工核对的症状，未采用其未经证实的更改建议。源码新增每语言 3 键及 1 项离屏 Qt 主测试，合计预计 1461 主用例、248 子测试、双语各 3156 键、24 项诊断导航；原窄窗几何与双语诊断索引测试纳入指引和关键词，新增真实 Qt 合成双语切换、正常及请求两倍字号且实际字体度量近两倍、指引纯文本／无交互、完整滚动可达、目标尚为空、无读取／停止信号／报告或 owner 变更、无 provider/network/process 调用。原生 Python 源码及精确双语索引模型验证通过；当前选定原生环境未安装 PySide6／pytest，新离屏 Qt 用例与完整正式 Windows CI 尚未实际运行，须双独立源码审核、正式 PR 与精确 main CI；不升版、发布或部署，不声明真实事件、端口耗尽、应用身份、网络恢复或实际提供程序验收。

### 2026-12-30 UTC #418 TCP 临时端口分配人工核对正式 PR、精确合并 main 与 v1.7.95 元数据候选

正式 Windows PR #418 run52827392519/job163528131413 attempt 1 实际 SUCCESS 20:01:53 UTC，精确 head fea5d270d0943422e31faadc43fce1c1f56195c2，合成 checkout b1271a15a64f68fdd0706f94e3d8701ee932c4c2，顺序父 0b503b653ee037213294c79329bee15b1ac12ca1、fea5d270d0943422e31faadc43fce1c1f56195c2，精确树 4b80d795975881dfd2be2393d656385d32d95f2e；1461 passed、744 warnings、248 subtests、零跳过、576.22 秒、双语各 3156 键、全部 13 步成功、零 artifact。精确合并 main 5e563421d68671b1b9bb75bdc3630d46a72dc0e0，唯一父为上述 v1.7.94 发布提交，同树；main CI 52829479313/job163535225482 全 13 步实际成功，实际 checkout 20:03:28.7232134 UTC，1461 passed、744 warnings、248 subtests、零跳过、626.32 秒、双语各 3156 键。整个离屏 Qt 合成回归包含有效字体与滚动可达等测试，不验证真实端口耗尽、实际提供程序或网络恢复。

标准 v1.7.95 元数据候选仅更新版本、发布说明、下载链接和更新清单；当下实际已公开和部署的仍为 v1.7.94（release504421125，官方 Pages52825883493），v1.7.95 尚未正式 CI/发布/部署，更新非强制，未改变产品行为。


### 2026-12-31 UTC v1.7.95 公开部署、官网视觉优化与仪表盘响应式布局

v1.7.95 标准元数据 main 089378e3208a48f6c2034691e7b98d32e73484d9／树 1588ecf355b59ba66a1968e868a698fed84715c4，正式 main CI 52892283608、Release 52894970700 实际成功；正式 Release 504873637 在 03:46:23 UTC 公开，安装包、绿色包及校验文本三项同版本资产均核验。官方 Pages 52896913701 实际构建与部署成功，中英文页和更新清单实测 HTTP 200、v1.7.95、mandatory=false（更新非强制）。官网视觉 CSS 候选独立 Chrome 52897674782 实际通过中英文、360／768／1366 宽度及两种明暗偏好共十二种场景，静态截图完整滚动、每语言六张真实加载尺寸／比例／alt、遮挡与溢出、键盘焦点及下载链接；截图使用合成数据，不声称真实网络或最新版界面实机。CSS-only #420 精确 main 9b516550f5697fc6eedc319ea12b3b252a26faac／树 eea5e7ffed5bc5f8fc55bc392b61b7aecbc14910，仅 site/style.css，实际 Windows PR 52897832469 与官网 Pages 52899426381 成功，实际在线 CSS、原中英文 HTML 和更新清单均核验，仍为同一正式 v1.7.95。

仪表盘 #421 仅调整现有界面的响应式几何：真实可用 viewport 宽度不足时健康度和指标／问题区域纵向排列，既有四个功能入口随实际宽度切换一列或两列，不重建控件、不改变按键连接与功能。合并窗口 Resize 和相关控件 LayoutRequest，通过所属单次 QTimer 延迟刷新，当前宽布局下健康度列宽随有效字体重新计算；避免同步递归重排及不必要的重复布局调整。原有仪表盘读、建议、修复、导航、状态、报告与设置保持，不增加提供程序、命令或网络探测。正式离屏 Qt 合成测试覆盖中英文各自实际主窗口、正常／放大有效字体、窄窗、真实可视角点及完整滚动可达、同宽字体变化及恢复、原按键初始可用性、既有信号和模块身份；禁止真实网络／进程调用，不声明实际提供程序或修复恢复。

首次 #421 Windows PR 52898064695/job163765884581 精确合成树 8b78a16fcdc1243623946afda3046ae332bcb426，全量 pytest 1463 passed、750 warnings、248 subtests、627.71 秒、零跳过；一致性门禁因 HANDOFF 历史计数 1461 与实际 1463 不符失败，后续门禁未运行。仅更正 HANDOFF 计数／证据并同步已合并 CSS main，产品和两项测试字节不变。V3 正式 PR 52899985544/job163772145104（head f0af7f3693f6cdef2359e68f9fc47d7584d8edab，合成 checkout 22f0c2a85e57c3c59f208288fecab490a8fac956，顺序父 9b516550f5697fc6eedc319ea12b3b252a26faac 和 f0af7f3693f6cdef2359e68f9fc47d7584d8edab）1463 passed、750 warnings、248 subtests、599.51 秒、零跳过、双语各 3156 键及全部门禁。精确 squash 合并 main 1d9d9cb758840ec89504e0340c2fedd577e31cfd／树 ee3012fccac0750188ba2196f8a8fd130b1b41fe，唯一父为 CSS main；main CI 52901445314/job163776951592 实际 checkout 04:28:17.4834077 UTC，1463 passed、750 warnings、248 subtests、627.04 秒、零跳过、双语各 3156 键及全部门禁成功，零 artifact。

标准 v1.7.96 元数据候选只同步版本、发布说明、下载链接及更新清单，更新非强制；正式发布和官网当前仍为 v1.7.95。此候选未改变产品、CSS、检测提供程序、网络行为、安全策略、修复或数据，须独立源码审核、正式 PR／精确 main CI、正式 tag／Release 和实际发布后 Pages 核验成功后，才可宣告 v1.7.96 发布部署。

### 2026-12-31 UTC v1.7.96 正式公开部署及远程桌面人工核对源码候选

正式 v1.7.96 元数据 main 2d6328373acceb251e3d5de0219fe320cb1d28e8／树 3e1f32c4c03b1162d52965e6df0dc999f9de8b28，唯一父为仪表盘 V3 main 1d9d9cb758840ec89504e0340c2fedd577e31cfd；#422 正式 PR 52903975150、main CI 52905413777、Prepare 52907911635、Release 52908218348 全部实际成功。Release 实际 checkout 05:24:12.9949888 UTC，1463 passed、750 warnings、248 子测试、零跳过、589.02 秒、双语各 3156 键及全部门禁。正式 Release 504957130 在 05:36:19 UTC 公开，安装包 35,874,561 B，绿色包 51,793,518 B，SHA256SUMS.txt 195 B，三项资产及校验文本精确两行均独立核验。发布前自动 Pages 因未来版本资产 HTTP 404 拒绝部署；发布后官方 Pages 52910343735 精确 main 构建和部署均实际成功，中英文页、更新清单及 CSS 真实 HTTP 200 与不可变源码逐字节一致；每语言下载链接精确 2 安装包／2 绿色包／1 校验，清单 v1.7.96、mandatory=false、旧版客户端 releases/latest URL 保留。

新候选为现有远端 TCP 状态面板增加三条双语纯文本人工核对远程桌面（RDP）指引，现有 24 项诊断索引的 remote_tcp 项新增 RDP/Remote Desktop/3389/远程桌面字面别名及描述；不增加独立动作、入口、提供程序、连接、输入或诊断导航。先区分完全不能连接、登录界面后拒绝、登录后卡死／掉线；远端所有者或 IT 核对主机唤醒、支持内置 RDP 主机的 Windows 版本、远程访问配置及账号授权，达到登录界面不证明访问权限或会话稳定；获准直连 RDP 的主机名／地址及实际端口由 IT 核对，TCP 3389 仅默认，网关、VPN、UDP、IPv6 或其他端口路径可能不同。反复卡死记录阶段和时间，由 IT 核对客户端与主机系统版本及微软官方版本运行状况；本机 IPv4 TCP 状态计数、即使 ESTABLISHED 也不能证明认证或桌面正常，不读取 RDP 设置、会话、账号或日志，不建议暴露 RDP 或关闭 NLA 或防火墙防护、更改 UDP 设置、绕过获准使用的 VPN、重置网络。

依据微软 [如何使用远程桌面](https://support.microsoft.com/zh-cn/windows/experience/connectivity-networking/how-to-use-remote-desktop)、[远程桌面客户端常见问题](https://learn.microsoft.com/en-us/windows-server/remote/remote-desktop-services/remotepc/remote-pc-connections-faq)、[直连排查](https://learn.microsoft.com/en-us/troubleshoot/windows-server/remote/remote-desktop-cannot-connect-remote-computer)、[Windows 11 24H2 已解决问题](https://learn.microsoft.com/en-us/windows/release-health/resolved-issues-windows-11-24H2)；[远程会话冻结个案](https://learn.microsoft.com/en-us/answers/questions/2225258/win-11-freezes-using-remote-desktop)及[VPN 重连冻结个案](https://learn.microsoft.com/en-us/answers/questions/2260151/how-can-i-troubleshoot-remote-pc-freezing-over-rdp)仅作为症状案例，不推定普遍性、根因或采用未核实设置建议。扩展现有真实离屏 Qt 测试、双语索引字面搜索、正常及放大有效字体、纯文本／无交互、滚动可达、空输入且无请求／停止／报告／owner/provider/network/process 变更；预计 1463 主用例、248 子测试、双语各 3159 键、24 项导航。尚未正式运行新源码 Windows 全量门禁，不升版、发版、部署或声明真实 RDP／网络恢复验收。

### 2026-12-31 UTC #423 RDP 首次正式测试具体失败与静态排版修正候选

#423 初次正式 Windows PR 52912007077/job163811448526 精确合成 checkout 101fe41e1717bb8c458eca82aabbdf7fc653e1e4（顺序父 main 2d6328373acceb251e3d5de0219fe320cb1d28e8、head cac375246f9552cacb657c63c4fb05f440b9a4bc），树 6ef46f65cd00d17bf33e9a692d80a345bb63058d。实际 1 failed、1462 passed、750 warnings、248 子测试、583.20 秒；英语 1080 宽度、请求两倍有效字体时首个 RDP 长文案控件实际 632×585，视口 1071×451，自然高度、控件实际 HFW 及最小高度均为 585；既有严格单控件完整可视性断言失败，未运行后续一致性及其他门禁，零 artifact。尚未合并、升版或发布该候选。

V2 仅把原三条 RDP 静态长文案按症状、主机、连接路径、反复卡死、计数边界、安全提醒分为六条短文案并重译；每语言新增三键，相对正式 v1.7.96 共新增六键（预计 3162）；原索引别名、描述、导航目标、远端 TCP 输入、状态、所有者与提供程序、修复及网络行为保持不变。保留原严格完整可视性断言而非放宽为分段滚动，所有九条既有和新增静态标签纳入原两项实际离屏 Qt 几何／纯文案测试，在中英文正常和放大有效字体及窄窗下核验。预计 1463 主用例、248 子测试、24 项导航不变；V2 正式 CI 尚未运行。

### 2026-12-31 UTC #423 RDP V2 正式 PR、精确合并 main 与 v1.7.97 元数据候选

#423 V2 正式 Windows PR 52914016927/job163818000826 实际 SUCCESS，精确合成 checkout d026ae0da341a074bb14238f7db932b8c35cf5d3 于 06:12:31.0652666 UTC，顺序父 2d6328373acceb251e3d5de0219fe320cb1d28e8、8cec353ec6a35da636c8426f53b6250ad1701f1e，精确树 e10b194629c218a69825ad120205759f76cc68b5。实际 1463 passed、750 warnings、248 子测试、651.97 秒、零跳过、双语各 3162 键、全部 13 步成功，零 artifact；之前英语两倍字号单标签完整可视性失败的严格断言未放宽。精确 squash 合并 main 6acb9c18249f4b8d16bdf0a68549456980787d36 唯一父为 v1.7.96 main 2d6328373acceb251e3d5de0219fe320cb1d28e8，同树；正式 main CI 52915636473/job163823348700 实际 checkout 06:25:30.8149719 UTC，1463 passed、750 warnings、248 子测试、591.28 秒、零跳过、双语各 3162 键、全部 13 步成功，零 artifact。实际离屏 Qt 合成回归覆盖中英文、正常／放大有效字体、窄窗、严格单控件完整可视性、所有新增和原有指引滚动可达、空输入、既有索引导航与无请求／停止／报告／owner/provider/network/process 变更，不验证真实 RDP 认证、会话、故障原因、提供程序或网络恢复。

标准 v1.7.97 元数据候选仅同步版本、发布说明、下载链接及更新清单，更新非强制，当前正式公开及部署版本仍为 v1.7.96（release504957130，正式 Pages52910343735，实际在线双语页／清单／CSS 和公开校验文件已核验）。v1.7.97 尚未正式元数据 CI／标签／发布／部署；候选不改变任何产品、CSS、检测提供程序、网络行为、安全策略、修复或数据，须双独立源码审核、正式 PR／精确 main CI、正式标签／Release 和发布后 Pages 实测通过后方可声明发布部署。

### 2026-12-31 UTC 网络打印机人工核对源码候选

基于冻结 v1.7.97 元数据 main 7baecde64de4f5301a7c956e9b0dec94851181fb / tree 1b7ecfa04b1d3a45bc57a2cde344ee91871cdba8。正式 main CI 52919179885/job163834897769 已实际 13 步通过，1463 主用例、248 子测试及双语各 3162 键；原正式 Release 流程独立运行，本文不声明 v1.7.97 发布或 Pages 部署完成。

网络打印机找不到、显示脱机或队列卡住是不同故障阶段。现有私网 IPv4 路由观察仅返回本机选路，不验证设备发现、可达、端口、打印服务或实际打印。微软官方打印连接／脱机、打开打印队列及共享主机与 WS-Print/IPP 指引支持人工区分：
- https://support.microsoft.com/en-us/windows/hardware/printer/fix-printer-connection-and-printing-problems-in-windows
- https://support.microsoft.com/en-us/windows/hardware/printer/troubleshooting-offline-printer-problems-in-windows
- https://support.microsoft.com/en-us/windows/hardware/printer/view-a-printer-s-print-queue-in-windows
- https://support.microsoft.com/en-au/windows/hardware/printer/fix-shared-printer-connection-problems-in-windows
- https://learn.microsoft.com/en-us/windows-hardware/drivers/print/ws-print-v1-1
Microsoft Q&A 个案 https://learn.microsoft.com/en-us/questions/6029026/windows-11-computers-lose-wi-fi-network-printer-co 仅说明手机仍可打印、Windows PC 间歇失去打印机连接的报告，不证明普遍性或任何本机故障原因。

V1 完整正式 Windows PR #425 52925072864/job163854125508 实测 checkout a1e5a25（db682b74 合入 7baecde6），2 failed、1462 passed、750 warnings、248 子测试、448.98 秒，后续一致性及其他门禁未运行。英语 813 宽度两倍有效字体时首标签 902×120 超出场景视口 804×442（自然 HFW 和最小高度皆 120）；另原场景动作行测试要求路由按钮原有 slot6，而六标签先插入使 slot6 不再是响应式布局。不能据此推断已有整个场景 813×2 水平布局已修复。

V2 保留六条原短指引及现有私网路由索引别名（24 项不变），把纯静态内容移至原路由结果后面的独立只读人工指引按钮及滚动对话框，恢复原路由 slot6；三个附加双语键用于入口、可访问说明和标题。无打印机／队列／账号读取、系统导航或命令、实际打印、网络探测或提供程序、设置／安全策略、修复、报告或评分行为变更。人工只查看 Windows 11 已有打印队列，勿取消任务、重启打印服务、改驱动／端口、降低防护或重置网络，受管理环境联系 IT。新增一项实际离屏 Qt 主用例覆盖中英文、正常和两倍有效字体、813／1080 场景宽度及 570×460／760×550 对话框；严格自然高度、完整可视性、零对话框水平溢出、垂直滚动、真实键盘打开关闭、恢复焦点、原有动作槽、空输入、owner、结果、报告和无提供程序／系统操作信号，保留所有既有几何测试和索引模型／实际导航测试。预计 1464 主用例、248 子测试、双语各 3171 键；V2 正式 CI 后续实际结果见下文，不声明真实设备、打印恢复或全场景 813×2 横向布局修复。

V2 完整正式 Windows PR #425 52926968045/job163860294330 实测合成 checkout b8690c4（0991d075 合入 7baecde6），1 failed、1463 passed、753 warnings、248 子测试、660.43 秒；原响应式动作行测试通过，后续一致性及其他门禁未运行。唯一新测试失败为 EN 813 宽度两倍有效字体时独立打印机指引入口控件 821×47，场景视口 804×442；失败早于该轮对话框及原测试后续 native sizeHint 检查，未保存实际单行自然宽度／minimumSizeHint，不能确认是父布局扩展还是原本 sizeHint 过宽。EN 1080 正常／两倍字号及 EN 813 正常的既有对话框步骤已执行通过；不推断未执行的其它语言／字号。QSizePolicy 官方说明（https://doc.qt.io/qtforpython-6.8/PySide6/QtWidgets/QSizePolicy.html）Fixed 使用原生 sizeHint，按钮默认可横向扩展（https://doc.qt.io/qt-6/qwidget.html）。现有场景 Wi-Fi 指引入口对长英文有独立原生两行显示与视口更新机制；新打印机入口可直接使用更短但完整可访问的原生文本，避免引入另一套自绘或更改测试要求。V3 仅缩短该新增双语入口（Printer guide／打印机指引），设置独立按钮固定原生尺寸策略，不固定像素、不缩字号、不截断，保留人工指引标题、可访问说明、索引及全部六条指引。严格原生 text/hint／完整控件视口断言与对话框既有测试不放宽，前置加入实际 natural/preferred/min/viewport 具体测量及策略核对；原有场景动作行测试不变。预计仍 1464 主用例、248 子测试、双语各 3171 键。V3 正式 CI 未运行；不宣称全场景 813×2 水平布局、真实打印或网络恢复。

### 2026-12-31 UTC #425 网络打印机人工指引 V3 正式 PR、精确合并 main 与 v1.7.98 元数据候选

正式 Windows PR #425 V3 52933465193/job163881711901 实际 checkout 4cddc888b1811593c950e6bf53a7d446ff2829cb 于 08:43:13.4852727 UTC，顺序父 c8377540f085b439070cceb5afb14c8ef9086cf3、9f9e8946443eb2609f7de77647ef14d8f73ca2e7，精确树 1f50d84b2ba74307496e64f505f936aeae474983。实际 1464 passed、758 warnings、248 子测试、652.78 秒、零跳过、双语各 3171 键及全部 13 步成功，零 artifact；V1 与 V2 的严格失败历史保留。精确 squash 合并 main b135564010331ad503a36ee6260440ec6a0df6e8 唯一父 c8377540f085b439070cceb5afb14c8ef9086cf3，同树。正式 main CI 52935224079/job163887603087 实际 checkout 2026-12-31T08:56:20.3024035Z，1464 passed、758 warnings、248 子测试、653.33 秒、零跳过、双语各 3171 键及全部 13 步成功，零 artifact。 #426 已同步双语 README 至实际公开 v1.7.97；#425 后续正常双父提交保留两份 README 原始字节，不提前写入未发布指引。本次标准十二路径元数据随新版本同步两份 README 的真实功能入口、人工范围及安全限制。

当前正式公开及部署版本为 v1.7.97（release505047572，直接轻量标签 7baecde64de4f5301a7c956e9b0dec94851181fb；官方 Release52922182303/job163844696482 实际 1463 主用例、248 子测试、587.15 秒，3162 双语键，三项公开标准资产与 SHA256SUMS.txt；发布后 Pages52924242097 实际双语页及非强制更新清单核验）。v1.7.98 仅元数据候选，尚未正式元数据 PR／精确 main CI、标签、Release 或部署。更新清单保留五字段、原 latest URL、mandatory=false 及双语 2／2／1 规范下载链接。新增功能仅静态人工指引与索引别名，24 项导航不变；不读取打印任务，不发起设备发现、端口／打印服务／认证或实际打印测试，不改变探测、提供程序、命令、设置、评分、修复或报告。V3 严格原生入口、对话框、键盘、滚动和无新增操作回归通过；不代表全场景 813×2 水平布局、真实网络打印故障、可达性或恢复。须双独立源码审核及正式主分支、标签、Release 三项资产和发布后 Pages 实测通过后，方可报告正式发布。

### 2026-12-31 UTC v1.7.98 正式版本与线上部署实际收据

标准元数据 #427 正式 Windows PR 52937749271/job163896023072 实际 checkout b255bb407e4003a1e18f77f6395fb5cc3539a3dd，1464 主用例、248 子测试、648.02 秒、双语各 3171 键及全部 13 步成功。精确主分支 a8eb3ce6e41ea007ef9f30a9649da8c10fa0b79b 唯一父 b135564010331ad503a36ee6260440ec6a0df6e8，树 679a1fe0e9cb1d888ee53a91da06aa4f0ccc9d1a；实际 main CI 52939614425/job163902248037 checkout 09:27:36.0866202 UTC，1464 passed、758 warnings、248 子测试、610.06 秒，双语各 3171 键、零跳过、全部 13 步成功、零 artifact。官方 Prepare 52941315787/job163907994708 实际成功，直接轻量标签 v1.7.98 指向精确主提交。官方 Release 52941860240/job163909809545 全部 18 步实际成功，checkout 同 SHA、1464 passed、758 warnings、248 子测试、602.32 秒、双语各 3171 键。公开稳定 Release 505183089 于 09:55:48 UTC 发布，三项实际公开标准资产：安装包 977249429、35878352 B、SHA256 `7ce898fc92f720eb01e3d3b8611acffa04afbcc08b721445a1f4ccc896d74404`；绿色包 977249428、51797989 B、SHA256 `9d4781437914c198ebb0a90e96c3baaaa2b0c6e8520f12561164497fb71b242e`；校验清单 977249424、195 B、SHA256 `48c7f78fb820f2ceeb167e7f129f87a9e632fb25ac799f170195ada3c2bdb919`。独立匿名公开 HTTPS 实际校验清单 HTTP200，两个大写 SHA256 条目、双空格及 CRLF 字节与正式 Release 日志、公开 API 一致。此前 push Pages 52939614581 因 v1.7.98 资产尚未发布 HTTP404 而停止，部署未执行；发布后官方 Pages 52944096269 构建 163917318890 全10 步、部署 163917444806 全6 步实际成功，同精确 checkout 与部署版本，10:00:32.4670526 UTC Reported success。独立实际公开 HTTPS 中英文页、latest.json 和 CSS 均 HTTP200，原始 Git blob 分别为 `72c23188b5cd40c642993c5922034aeae89af297`、`237ad868db1b1d3c46b1437f4d1deea58e7166dd`、`dac45215fe561c24b48a5aa8bdfd8145e1c6a63c`、`ec3eb5135c4a6b707c60fc15050c1a6d6de3ac27`，双语规范下载各 2／2／1、无旧 v1.7.97 链接，五字段非强制清单 version=1.7.98、原 releases/latest URL、mandatory=false。双语 README 已同步实际打印机人工指引入口及安全边界。现行正式公开及部署版本为 v1.7.98；历史候选段保留原时点，不等于真实打印机故障或网络恢复。

## 首选互联网连接费用与流量限制：既有只读诊断入口可发现性（源码候选）

针对浏览器仍可用但 Windows 更新、Microsoft Store 下载或 OneDrive 后台同步暂停，参考 [Microsoft 按流量计费连接](https://support.microsoft.com/en-us/windows/experience/connectivity-networking/metered-connections-in-windows)、[OneDrive 暂停及恢复同步](https://support.microsoft.com/en-us/onedrive/how-to-pause-and-resume-onedrive-sync) 与 [Windows ConnectionProfile.GetConnectionCost](https://learn.microsoft.com/en-us/uwp/api/windows.networking.connectivity.connectionprofile.getconnectioncost)。按流量计费可能影响不同应用的后台操作；OneDrive 还可能因节电等其他条件暂停，不推断故障原因或普遍性。既有费用观察只呈现 Windows 首选连接费用类别与独立限制标志，不代表任一程序实际路径、可用配额、账单或连通性。本次只在查找诊断添加一个固定导航 ID 及双语索引标题、说明、别名；显式前往定位现有提示和读取按钮，不点击、不读取、不开始或停止任务、不改变先前回执、owner、报告、诊断分数、修复、配置或持久化。保持原 24 项及其相对顺序、原导航路径、筛选、只读提供程序和所有设置边界。扩展既有模型、双语实际 Qt 导航、忙碌 owner 和结果保留测试及原全标题几何循环，既有主用例、子测试数不增；预期 25 项导航、双语各 3173 键、1464 主用例及 248 子测试。尚未实际运行正式 Windows/Qt CI；不得宣称实际费用读取兼容性、后台同步恢复或网络故障修复。当前公开发行不变，需正式发布后同步 README 与官网公开版本信息。

### 2026-12-31 UTC #428 连接费用与流量限制索引 V2 实际正式 PR、精确合并 main 与 v1.7.99 元数据候选

V1 正式 Windows PR 52945247941/job163921096609 checkout 473362699dfc18ebeb489fecc735975fc777c1b7，实际 3 failed、1461 passed、770 warnings、248 子测试、627.76 秒，后续门禁未运行；三个旧测试分别在 test_port_exclusion_membership_ui.py:119、test_wifi_availability.py:254、test_wlan_autoconfig_ui.py:366 仍断言旧 24 项而实际 25 项；新索引用例通过，但三个旧用例后续步骤未执行。V2 只把这三个具体旧计数 24→25（各一字节）而保留对象身份、hotspot 排除条件及后续全部测试，不改变任何产品或 HANDOFF 候选；独立实际公开精确 head archive 原生扫描 307 活跃源码／测试／检查器文件，298 Python AST，比对 len/count 与常量24，确认只有上述三处。正式 Windows PR 52947534571/job163928734967 实际 checkout 6060d57f0096ff45646129bfee235de9bd4dae5a 于 10:24:18.2073322 UTC，顺序父 a8eb3ce6e41ea007ef9f30a9649da8c10fa0b79b、644a5771b2d045d37f611f3e321c95114bab8930，精确树 517756ecc8639be29061b1650165388e6c09916b，实际 1464 passed、770 warnings、248 子测试、655.23 秒、零跳过、双语各 3173 键及全部 13 步成功、零 artifact；三个旧测试后续原断言均通过。精确 squash 合并 main 47311b4aeff6a951e34a01008677d374900ef64a 唯一父 a8eb3ce6e41ea007ef9f30a9649da8c10fa0b79b，同树。正式 main CI 52949272006/job163934540532 实际 checkout 2026-12-31T10:36:45.2701927Z，1464 passed、770 warnings、248 子测试、661.01 秒、零跳过、双语各 3173 键及全部 13 步成功、零 artifact。

当前正式公开及部署版本仍为 v1.7.98（release505183089，直接轻量标签 a8eb3ce6e41ea007ef9f30a9649da8c10fa0b79b，正式 Release52941860240、发布后 Pages52944096269，实际公开双语页／五字段清单／CSS 与公开校验原始字节已核验）。v1.7.99 标准十二路径版本元数据候选，仅同步版本、两份 README 的现有功能入口与安全边界、发布说明、下载链接及更新清单。新增一个固定导航 ID 与双语两词条，旧24项相对顺序和原提供程序、查询、设置、命令、评分、修复及报告不变；实际双语离屏 Qt 验证闲置／忙碌导航无额外读取、无任务占用或既有回执／输入／报告变化，原全标题窄窗口／大字体几何不放宽。无真实费用提供程序、应用暂停原因、同步恢复或网络修复证明。更新清单保持 mandatory=false、原 releases/latest URL、双语规范下载各 2／2／1。v1.7.99 尚未正式元数据 PR／精确 main CI、标签、Release 或部署，必须双独立源码审核及正式发布／部署实际核验后才报告。

### 2027-01-01 UTC #430 DoH 诊断索引新增入口及前版实际公开收据

v1.7.99 已正式公开及部署：精确元数据 main edc7b905bdb61164907c896fb32023440b9a1413、tree b4d582f163067425da7456288dd291eba662a440，main CI 52952950726/job163946830635 全13 步，官方 Prepare 52954925444、Release 52955379792/job163954962262 全18 步，1464 主用例、248 子测试、627.21 秒、双语各 3173 键。公开稳定 Release505281091 于 2026-12-31 11:33:11 UTC 发布，直接标签同主提交；真实公开安装包 977687873、35882712 B SHA256 fc62f1ab9bf870ea6c854a3dd8684ab966ee335af2912a72b317fce8e9dbbdb0，绿色包 977687883、51800260 B SHA256 d0c91aaca6004aba7852c4804243e71e0fef4119a583938597a36a32702a01ff，校验清单 977687881、195 B SHA256 8102117f6559c0a951b5446f2fdfe4b2aa9b90e59c6ebafff5937765ffce979b；独立匿名 HTTP200 实际双行 CRLF 校验原始字节匹配。发布后官方 Pages52957575844 构建163962233582 全10 步、部署163962378702 全6 步，实际 11:37:26.615 UTC 成功；双语页面各 2／2／1 下载、原五字段 latest.json mandatory=false 及 CSS 实际 HTTP200 原始 Git 字节一致，双语 README 已同步。历史候选段保留原时间状态。

#430 正式 Windows PR 52958207825/job163964328594 在 2026-12-31 11:41:40.9148846 UTC 实际 checkout df1d58699760849987bd918341107e36735e9849，顺序父 edc7b905bdb61164907c896fb32023440b9a1413、644fc9a27ce21c3de09647acf3dc3128296d095a，同树 577e96eeda7fc93f19f7aeab4c27b2605f7135bb；1464 passed、788 warnings、248 子测试、598.62 秒、双语各 3175 键、全部 13 步成功。精确 squash 合并 main 43fcec4fff86960777b2c0b5a207f7b1fd0f7cb6 唯一父 edc7b905，同树。正式 main CI 53113098258/job164471207192 实际 checkout 2027-01-01T08:28:01.0398430Z，1464 passed、788 warnings、248 子测试、646.92 秒、零跳过、双语各 3175 键及全部 13 步成功、零 artifact。

v1.7.100 标准十二路径元数据候选仅同步版本、双 README 真实入口及限制、发布说明、下载链接及五字段更新清单；当前公开及部署仍 v1.7.99，未进行 v1.7.100 正式元数据 PR／标签／发行／部署。#430 仅新增固定 DoH 导航项和每语言两键，旧25项及相对顺序不变；六处既有计数断言从25变26，其余断言保留。实际双语离屏 Qt 原有与新增入口、键盘、窄窗放大字体、忙碌及停止中 owner／结果／输入／报告与无请求信号回归通过；不改变提供程序、DNS 查询、加密 DNS 或浏览器设置、修复、评分、报告，不证明真实提供程序、实际加密流量、浏览器／VPN 解析路径或网络恢复。须双独立审核、实际发布和部署后方可宣称正式发布。

### 2027-01-01 UTC #432 V6 实际 Windows 全量 pytest 及一致性 HOLD 收据

正式 Windows PR 53129236109/job164521705846 实际 checkout 31e698f3d738a9b3c85bf0b9c6c8351acfc75411 于 2027-01-01T11:02:34.9488208Z，顺序父 340570c2e6baac7293de49814857fd56ea23b5f9、3740600a356e0181df8e45206b9cb63720729221，精确树 2147686b01da1c566c3822159ff744ce04bb256d。全量 pytest 实际 1468 passed、814 warnings、248 subtests passed、672.42 秒，原双语、窄窗／放大字体、键盘、任务 owner、临时基准及语言重新翻译合成回归通过。一致性步骤已实际确认两语言各 3187 键及静态 1468 项，随后唯一不一致为 HANDOFF 原 1464 测试数量锚点。整体正式 PR HOLD；独立 i18n 审计、隐私审计、站点检查及字节编译步骤未执行，不把已通过的 pytest 当作全部门禁通过。V7 只同步当前交接文档计数，不改产品、测试或检查器。#432 尚未合并、发版或部署；当前公开稳定版仍为 v1.7.100（Release506312282、直接轻量标签 340570c2e6baac7293de49814857fd56ea23b5f9），官方 Release53117612299 与发布后 Pages53119398917 已实际成功。以前的历史候选、版号及测试收据保留原时间状态。不声明真实 Windows 提供程序、VPN、实际路径、可达性、故障原因或恢复。

### 2027-01-01 UTC #432 私有 IPv4 路由读数对比及前版公开收据

v1.7.100 已正式公开及部署：精确元数据 main 340570c2e6baac7293de49814857fd56ea23b5f9、tree 635c7b7bfe22bbe91486be1d85cb02c3e4de5a7c，main CI 53115888550/job164479938334 全13 步，官方 Prepare 53117294689、Release 53117612299/job164485374716 全18 步，1464 主用例、248 子测试、双语各 3175 键。公开稳定 Release506312282 于 2027-01-01 09:25:21 UTC 发布，直接标签同主提交；安装包 982889889、35876234 B SHA256 dce50c8a68d4cb0468dbf6571fae828ece914b8724d12a153ce5895c3042d09e，绿色包 982889884、51799164 B SHA256 77783d4abfffd589042cadbce955860a830d2e92f5cb45eb440ec8952fb77824，校验清单 982889882、197 B SHA256 8000d905d00a2c3210a7909aefa951c0f35572f51cf9d009722770ce1be493c9；独立匿名 HTTP200 实际双行 CRLF 校验字节匹配，发布后官方 Pages53119398917 SUCCESS，实际双语页面、五字段更新清单及 CSS 已核验。历史候选段保留原时间状态。

#432 V7 正式 Windows PR 53131256880/job164528053422 于 2027-01-01T11:21:12.0669356Z 实际 checkout 04c17f49c525167928c2fa83c860e5ec6289931a，顺序父 340570c2e6baac7293de49814857fd56ea23b5f9、35e0e2c5c376f68711e84e0d70aa31f078c71279，精确树 53f38b1d763647bbe1575b8bb4d7ff62c01c943e。1468 passed、814 warnings、248 子测试、602.96 秒、零跳过、双语各 3187 键、全部 13 步成功。精确 squash 合并 main c866bb5d52a8b0f52c265b07aafd98066072787a，唯一父 340570c2e6baac7293de49814857fd56ea23b5f9，同树；正式 main CI 53132509250/job164531998017 在 2027-01-01T11:32:55.1356001Z 实际 checkout 同提交，1468 passed、814 warnings、248 子测试、672.99 秒、零跳过、双语各 3187 键、全部 13 步成功、零 artifact。原 V1–V4 布局诊断、V5 实际 1466 passed、248 子测试、1 failed（英语几何与键盘范围先通过，后续语言刷新 HOLD）、V6 全量 pytest 通过但一致性检查 HOLD 的历史不变。V6 修正 MainWindow.retranslate 遗漏 ScenarioPage 的原问题，V7 只同步 HANDOFF 当前计数。

私有 IPv4 设备在获准的网络变化前后表现不同？在场景页原有私有 IPv4 路由选择中输入单个规范 RFC1918 地址，先手动读取并选择“保留对比基准”，在获准的变化后对同一地址再次手动读取。只比较 Windows 原有结果中的接口索引、前缀长度和下一跳类别，分别显示相同或不同。第二次读数必须有效；读取中、取消或无法评估时不显示旧对比。

基准仅在当前场景页内存中保留；编辑地址（即使改回）、离开页面或选择“清除对比基准”即清除，不写入报告、日志或持久存储。无新增提供程序、请求、探测、网络设置修改、修复或报告行为。接口索引可能复用，字段相同不证明实际路由相同，字段变化不证明 VPN、故障原因、可达性或网络恢复；不要仅据此修改网络设置。

场景页六个现有读取按钮仅在可用宽度不足时对较长英文标签执行原生换行，保留完整文字；现有中文标签保持原样，模块卡片按实际可用宽度切换单列或双列，保留原操作、键盘访问和文字；修复场景页未随主窗口语言切换而重新翻译的问题。

实际正式 Windows PR 与精确合并 main 的离屏 Qt 合成回归覆盖双语、1080／813 宽度、正常／放大字体、完整自然高度、水平零溢出、原有六按钮和卡片布局、键盘、临时基准所有权及语言刷新。两条正式 CI 均为 1468 主用例、248 子测试、零跳过、双语各 3187 键及全部 13 步通过；不代表真实 Windows 提供程序、所有 DPI／辅助技术组合、实际线路或网络恢复。

v1.7.101 标准十二路径版本元数据候选；保留现有26项索引及旧五字段更新清单、releases/latest URL、mandatory=false、规范下载链接各2／2／1。尚未标签、公开发行或部署；现行正式公开和部署仍为 v1.7.100。实际双独立源码审核、产品和元数据 CI、官方 Prepare／Release、三项公开资产与校验、发布后 Pages 及实际线上内容核验为不可省略门禁。

### 2027-01-01 UTC #434 DHCP 客户端事件历史导航及前版公开收据

v1.7.101 已公开及部署：主提交 409ded1502904d4fc9b44436826bbe8302fd0400；正式 Release 53138248900/job164549923207 全18步，稳定 Release506460602 于 2027-01-01 12:38:37 UTC 发布，直接标签同提交，公开安装包／绿色包／校验清单及发布后双语页面、更新清单和 CSS 已实际核验。

#434 正式 Windows PR 53141706424/job164560743298 全13步成功，实际合并 main b6207ae67d5fc42fedab558f8606121cd5b7ff25，唯一父 409ded1502904d4fc9b44436826bbe8302fd0400，精确树 e0eb803152a76a90109352133fa8103f319af45f。正式 main CI 53143068226/job164565013094 在同提交实际 1468 主用例、248 子测试、832 warnings、592.78 秒、零跳过、双语各 3189 键、全部 13 步成功，零 artifact。

场景页“查找诊断”新增第 27 个固定导航项“DHCP 客户端事件历史”。地址获取异常时可搜索 DHCP、APIPA、169.254、无法获取 IP 地址或无有效 IP 配置，定位原有提示和读取按钮；原 26 项相对顺序不变。

前往仅滚动和聚焦，不自动读取、不抢占任务，也不改变既有结果、输入或报告。只有另行明确点击“查看近期 DHCP 客户端事件”，才读取本机过去 24 小时 DHCP 客户端 Admin 日志的严重、错误和警告记录计数（最多 200 条符合条件的记录；无事件正文）。记录可能来自不同网卡，不能证明特定网卡、当前租约、续租失败、故障原因或网络恢复；无记录不表示网络正常。新增导航不改变原提供程序、探测、系统设置、修复、评分或报告。

实际正式 Windows PR 与精确合并 main 的离屏 Qt 合成回归覆盖双语搜索、原有与新增导航、键盘、窄窗口／放大字体、原有结果及读取中／闲置状态保留、无读取或修复信号。两条正式 CI 均为 1468 主用例、248 子测试、零跳过、双语各 3189 键及全部 13 步通过；不代表真实 Windows 日志提供程序、所有设备或网络恢复。

v1.7.102 标准十二路径元数据候选，27 项诊断导航保留旧 26 项相对顺序；原五字段更新清单、releases/latest URL、mandatory=false、规范下载链接各2／2／1。当前实际公开及部署仍为 v1.7.101；须完成双独立审核、产品与元数据正式 CI、官方 Prepare／Release、公开资产及校验、发布后 Pages 和线上核验方可宣布 v1.7.102 正式发布。

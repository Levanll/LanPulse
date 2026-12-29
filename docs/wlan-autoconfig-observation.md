# Per-interface WLAN AutoConfig observation

This is an explicit read-only diagnostic for one canonical interface GUID entered by the user, distinct from the WLAN AutoConfig service status and the PHY/radio observations. It displays the Windows provider's reported auto-configuration enabled flag, disabled flag, or unknown. Disabled may be intentional; the observation does not prove why a connection failed, whether any specific network is available, or whether automatic reconnection will succeed. No automatic repair is offered.

The fixed Native Wi-Fi adapter queries only wlan_intf_opcode_autoconf_enabled (1) using WlanQueryInterface. A successful exact four-byte BOOL is projected as false when zero and true otherwise. No GUID, pointer, raw native result, SSID, BSSID, location, credentials or interface enumeration is emitted by the child. The supplied GUID stays transient in the UI and is passed to the fixed child via stdin, not command arguments; raw provider output is not displayed, logged or exported. Other OS auditing is outside LanPulse control. The radio, PHY and AutoConfig reads share the existing process-wide serialization and uncertain-child-drain latch. No setter, scan, connect, network probe, service change, registry change or profile operation is used. The provider or OS may deny or fail the request; unknown must remain unknown.

References:
- https://learn.microsoft.com/en-us/windows/win32/api/wlanapi/nf-wlanapi-wlanqueryinterface
- https://learn.microsoft.com/en-us/windows/win32/api/wlanapi/ne-wlanapi-wlan_intf_opcode
- https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/netsh-wlan
- https://learn.microsoft.com/en-us/windows/win32/nativewifi/wi-fi-access-location-changes

Source acceptance requires focused strict JSON/BOOL, ABI and cleanup tests; fixed input and no unexpected command; cross-feature serialization/latch behavior; bilingual index/navigation, explicit read, owner cancellation, stale-input and detail geometry regressions. Native fake-transport and Qt fixture tests do not prove an actual Windows WLAN provider result or guarantee the absence of OS permission prompts. Actual Windows runtime observation is a separate gate.

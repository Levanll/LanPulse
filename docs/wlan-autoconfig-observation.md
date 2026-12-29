# Per-interface WLAN AutoConfig observation

This is an explicit read-only diagnostic for one canonical interface GUID entered by the user, distinct from the WLAN AutoConfig service status and the PHY/radio observations. It displays the Windows provider's reported auto-configuration enabled flag, disabled flag, or unknown. Disabled may be intentional; the observation does not prove why a connection failed, whether any specific network is available, or whether automatic reconnection will succeed. No automatic repair is offered.

The fixed Native Wi-Fi adapter queries only wlan_intf_opcode_autoconf_enabled (1) using WlanQueryInterface. A successful exact four-byte BOOL is projected as false when zero and true otherwise. No GUID, pointer, raw native result, SSID, BSSID, location, credentials or interface enumeration is emitted by the child. The supplied GUID stays transient in the UI and is passed to the fixed child via stdin, not command arguments; raw provider output is not displayed, logged or exported. Other OS auditing is outside LanPulse control. The radio, PHY and AutoConfig reads share the existing process-wide serialization and uncertain-child-drain latch. No setter, scan, connect, network probe, service change, registry change or profile operation is used. The provider or OS may deny or fail the request; unknown must remain unknown.

References:
- https://learn.microsoft.com/en-us/windows/win32/api/wlanapi/nf-wlanapi-wlanqueryinterface
- https://learn.microsoft.com/en-us/windows/win32/api/wlanapi/ne-wlanapi-wlan_intf_opcode
- https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/netsh-wlan
- https://learn.microsoft.com/en-us/windows/win32/nativewifi/wi-fi-access-location-changes

Source acceptance requires focused strict JSON/BOOL, ABI and cleanup tests; fixed input and no unexpected command; cross-feature serialization/latch behavior; bilingual index/navigation, explicit read, owner cancellation, stale-input and detail geometry regressions. Native fake-transport and Qt fixture tests do not prove an actual Windows WLAN provider result or guarantee the absence of OS permission prompts. Actual Windows runtime observation is a separate gate.

## Formal candidate correction (not a release)

V1 draft #393 Windows PR CI 52476246452, job 162339585199, exact checkout 4d6916c99c53a91cf62a1bebd5efe84854237bb0 / tree eeddd480b061448dc3ad8054ca55197c5918a075, returned 3 failed, 1380 passed, 696 warnings, 192 subtests passed in 407.64 seconds. The index fixture expected the previous five Wi-Fi matches (six actual); existing Scenario and new AutoConfig geometry checks both found the same EN 1.6x/813-pixel details label did not fit (width 750 versus natural text 756 and native preferred/minimum 794). Later gates were skipped. V2 source correction preserves the label's words and action/accessible name using one explicit line break, checks independent longest-line width, multiline height and actual native content rect, and asserts six exact Wi-Fi result identities. Static expectations 1383 tests/192 subtests/3102 keys unchanged. New full formal and actual Qt gate results remain pending; native Windows provider results remain unverified.

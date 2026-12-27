// Isolated compile-only WLAN radio ABI check against installed Microsoft SDK.
// Static assertions only: no implementation, linking, executable, enumeration,
// provider calls, or WLAN access.
#include <windows.h>
#include <wlanapi.h>
#include <cstddef>
#include <type_traits>
#if !defined(_M_X64) || defined(_M_IX86) || defined(_M_ARM) || defined(_M_ARM64) || defined(_M_ARM64EC)
#error Expected native x64 MSVC target only
#endif
#if !defined(_MSC_VER) || _MSC_VER != 1944
#error Expected pinned MSVC 14.44 compiler family
#endif
#define LP_ABI_STR_I(x) #x
#define LP_ABI_STR(x) LP_ABI_STR_I(x)
#pragma message("WLAN_ABI_V2_MSC_VER=" LP_ABI_STR(_MSC_VER))
#pragma message("WLAN_ABI_V2_MSC_FULL_VER=" LP_ABI_STR(_MSC_FULL_VER))
#pragma message("WLAN_ABI_V2_MSC_BUILD=" LP_ABI_STR(_MSC_BUILD))

static_assert(sizeof(void*) == 8);
static_assert(sizeof(HANDLE) == 8);
static_assert(sizeof(DWORD) == 4);
static_assert(sizeof(GUID) == 16);
static_assert(sizeof(DOT11_RADIO_STATE) == 4);
static_assert(sizeof(WLAN_INTF_OPCODE) == 4);

using RadioArray = decltype(WLAN_RADIO_STATE::PhyRadioState);
static_assert(std::is_standard_layout_v<WLAN_PHY_RADIO_STATE>);
static_assert(std::is_standard_layout_v<WLAN_RADIO_STATE>);
static_assert(sizeof(WLAN_PHY_RADIO_STATE) == 12);
static_assert(offsetof(WLAN_PHY_RADIO_STATE, dwPhyIndex) == 0);
static_assert(offsetof(WLAN_PHY_RADIO_STATE, dot11SoftwareRadioState) == 4);
static_assert(offsetof(WLAN_PHY_RADIO_STATE, dot11HardwareRadioState) == 8);
static_assert(offsetof(WLAN_RADIO_STATE, dwNumberOfPhys) == 0);
static_assert(offsetof(WLAN_RADIO_STATE, PhyRadioState) == 4);
static_assert(WLAN_MAX_PHY_INDEX == 64);
static_assert(std::is_array_v<RadioArray>);
static_assert(std::extent_v<RadioArray> == 64);
static_assert(std::is_same_v<std::remove_extent_t<RadioArray>, WLAN_PHY_RADIO_STATE>);
static_assert(sizeof(WLAN_RADIO_STATE) == 772);
static_assert(wlan_intf_opcode_radio_state == 4);
static_assert(dot11_radio_state_unknown == 0);
static_assert(dot11_radio_state_on == 1);
static_assert(dot11_radio_state_off == 2);

// Unevaluated decltype only. No addresses used in runtime code.
using ExpectedOpen = DWORD (WINAPI*)(DWORD, PVOID, PDWORD, PHANDLE);
using ExpectedQuery = DWORD (WINAPI*)(HANDLE, const GUID*, WLAN_INTF_OPCODE, PVOID, PDWORD, PVOID*, PWLAN_OPCODE_VALUE_TYPE);
using ExpectedFree = VOID (WINAPI*)(PVOID);
using ExpectedClose = DWORD (WINAPI*)(HANDLE, PVOID);
static_assert(std::is_same_v<decltype(&WlanOpenHandle), ExpectedOpen>);
static_assert(std::is_same_v<decltype(&WlanQueryInterface), ExpectedQuery>);
static_assert(std::is_same_v<decltype(&WlanFreeMemory), ExpectedFree>);
static_assert(std::is_same_v<decltype(&WlanCloseHandle), ExpectedClose>);

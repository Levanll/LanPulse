// Compile-only check against the installed Microsoft Windows SDK headers.
// No function bodies, calls, import-library directives, executable or WLAN access.
#include <windows.h>
#include <wlanapi.h>
#include <cstddef>
#include <type_traits>

#if !defined(_M_X64) || defined(_M_IX86) || defined(_M_ARM) || defined(_M_ARM64) || defined(_M_ARM64EC)
#error Expected native x64 MSVC target only
#endif
#if !defined(_MSC_VER) || _MSC_VER != 1944
#error Expected pinned MSVC v143 14.44 compiler family
#endif

#define LANPULSE_STRINGIFY_IMPL(x) #x
#define LANPULSE_STRINGIFY(x) LANPULSE_STRINGIFY_IMPL(x)
#pragma message("WLAN_ABI_COMPILER_MSC_VER=" LANPULSE_STRINGIFY(_MSC_VER))
#pragma message("WLAN_ABI_COMPILER_MSC_FULL_VER=" LANPULSE_STRINGIFY(_MSC_FULL_VER))
#pragma message("WLAN_ABI_COMPILER_MSC_BUILD=" LANPULSE_STRINGIFY(_MSC_BUILD))

static_assert(sizeof(void*) == 8);
static_assert(sizeof(HANDLE) == 8);
static_assert(sizeof(DWORD) == 4);
static_assert(sizeof(GUID) == 16);
static_assert(sizeof(WCHAR) == 2);
static_assert(sizeof(DOT11_RADIO_STATE) == 4);
static_assert(sizeof(WLAN_INTF_OPCODE) == 4);
static_assert(sizeof(WLAN_INTERFACE_STATE) == 4);

using InterfaceArray = decltype(WLAN_INTERFACE_INFO_LIST::InterfaceInfo);
using DescriptionArray = decltype(WLAN_INTERFACE_INFO::strInterfaceDescription);
using RadioArray = decltype(WLAN_RADIO_STATE::PhyRadioState);

static_assert(std::is_standard_layout_v<WLAN_INTERFACE_INFO_LIST>);
static_assert(std::is_standard_layout_v<WLAN_INTERFACE_INFO>);
static_assert(offsetof(WLAN_INTERFACE_INFO_LIST, dwNumberOfItems) == 0);
static_assert(offsetof(WLAN_INTERFACE_INFO_LIST, dwIndex) == 4);
static_assert(offsetof(WLAN_INTERFACE_INFO_LIST, InterfaceInfo) == 8);
static_assert(std::is_array_v<InterfaceArray>);
static_assert(std::extent_v<InterfaceArray> == 1);
static_assert(std::is_same_v<std::remove_extent_t<InterfaceArray>, WLAN_INTERFACE_INFO>);
static_assert(offsetof(WLAN_INTERFACE_INFO, InterfaceGuid) == 0);
static_assert(offsetof(WLAN_INTERFACE_INFO, strInterfaceDescription) == 16);
static_assert(std::is_array_v<DescriptionArray>);
static_assert(std::extent_v<DescriptionArray> == 256);
static_assert(std::is_same_v<std::remove_extent_t<DescriptionArray>, WCHAR>);
static_assert(offsetof(WLAN_INTERFACE_INFO, isState) == 528);
static_assert(sizeof(WLAN_INTERFACE_INFO) == 532);
// This is the compile-time one-element inline layout, not the returned allocation size.
static_assert(sizeof(WLAN_INTERFACE_INFO_LIST) == 540);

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

// decltype operands are unevaluated, and no address is taken in runtime code.
using ExpectedOpenSignature = DWORD (WINAPI*)(DWORD, PVOID, PDWORD, PHANDLE);
using ExpectedEnumSignature = DWORD (WINAPI*)(HANDLE, PVOID, PWLAN_INTERFACE_INFO_LIST*);
using ExpectedQuerySignature = DWORD (WINAPI*)(HANDLE, const GUID*, WLAN_INTF_OPCODE, PVOID, PDWORD, PVOID*, PWLAN_OPCODE_VALUE_TYPE);
using ExpectedFreeSignature = VOID (WINAPI*)(PVOID);
using ExpectedCloseSignature = DWORD (WINAPI*)(HANDLE, PVOID);
static_assert(std::is_same_v<decltype(&WlanOpenHandle), ExpectedOpenSignature>);
static_assert(std::is_same_v<decltype(&WlanEnumInterfaces), ExpectedEnumSignature>);
static_assert(std::is_same_v<decltype(&WlanQueryInterface), ExpectedQuerySignature>);
static_assert(std::is_same_v<decltype(&WlanFreeMemory), ExpectedFreeSignature>);
static_assert(std::is_same_v<decltype(&WlanCloseHandle), ExpectedCloseSignature>);

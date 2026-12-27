// Isolated compile-only PHY capability ABI check against installed Microsoft SDK.
// Static assertions only: no implementation, linking, executable, enumeration,
// provider calls, WLAN access or device capability query.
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
#pragma message("WLAN_PHY_ABI_V1_MSC_VER=" LP_ABI_STR(_MSC_VER))
#pragma message("WLAN_PHY_ABI_V1_MSC_FULL_VER=" LP_ABI_STR(_MSC_FULL_VER))
#pragma message("WLAN_PHY_ABI_V1_MSC_BUILD=" LP_ABI_STR(_MSC_BUILD))

static_assert(sizeof(void*) == 8);
static_assert(sizeof(HANDLE) == 8);
static_assert(sizeof(DWORD) == 4);
static_assert(sizeof(BOOL) == 4);
static_assert(sizeof(GUID) == 16);
static_assert(sizeof(WLAN_INTERFACE_TYPE) == 4);
static_assert(sizeof(DOT11_PHY_TYPE) == 4);
static_assert(std::is_standard_layout_v<WLAN_INTERFACE_CAPABILITY>);

// No native size parameter is returned by WlanGetInterfaceCapability.
// These are compile-time SDK layout assertions, not a runtime length receipt.
static_assert(offsetof(WLAN_INTERFACE_CAPABILITY, interfaceType) == 0);
static_assert(offsetof(WLAN_INTERFACE_CAPABILITY, bDot11DSupported) == 4);
static_assert(offsetof(WLAN_INTERFACE_CAPABILITY, dwMaxDesiredSsidListSize) == 8);
static_assert(offsetof(WLAN_INTERFACE_CAPABILITY, dwMaxDesiredBssidListSize) == 12);
static_assert(offsetof(WLAN_INTERFACE_CAPABILITY, dwNumberOfSupportedPhys) == 16);
static_assert(offsetof(WLAN_INTERFACE_CAPABILITY, dot11PhyTypes) == 20);
static_assert(std::is_same_v<decltype(WLAN_INTERFACE_CAPABILITY::dwNumberOfSupportedPhys), DWORD>);
using PhyArray = decltype(WLAN_INTERFACE_CAPABILITY::dot11PhyTypes);
static_assert(WLAN_MAX_PHY_INDEX == 64);
static_assert(std::is_array_v<PhyArray>);
static_assert(std::extent_v<PhyArray> == 64);
static_assert(std::is_same_v<std::remove_extent_t<PhyArray>, DOT11_PHY_TYPE>);
static_assert(alignof(WLAN_INTERFACE_CAPABILITY) == 4);
static_assert(sizeof(WLAN_INTERFACE_CAPABILITY) == 276);

// 0 aliases unknown and any; vendor-specific and future values need no raw
// decoding outside a fixed unconfirmed bucket. These constants prove ABI,
// not a connection standard, band, regulatory availability or hardware support.
static_assert(dot11_phy_type_unknown == 0);
static_assert(dot11_phy_type_any == 0);
static_assert(dot11_phy_type_fhss == 1);
static_assert(dot11_phy_type_dsss == 2);
static_assert(dot11_phy_type_irbaseband == 3);
static_assert(dot11_phy_type_ofdm == 4);
static_assert(dot11_phy_type_hrdsss == 5);
static_assert(dot11_phy_type_erp == 6);
static_assert(dot11_phy_type_ht == 7);
static_assert(dot11_phy_type_vht == 8);
static_assert(dot11_phy_type_dmg == 9);
static_assert(dot11_phy_type_he == 10);
static_assert(dot11_phy_type_eht == 11);
static_assert(static_cast<DWORD>(dot11_phy_type_IHV_start) == 0x80000000u);
static_assert(static_cast<DWORD>(dot11_phy_type_IHV_end) == 0xffffffffu);

// Unevaluated decltype only. No addresses used in runtime code.
using ExpectedOpen = DWORD (WINAPI*)(DWORD, PVOID, PDWORD, PHANDLE);
using ExpectedCapability = DWORD (WINAPI*)(HANDLE, const GUID*, PVOID, PWLAN_INTERFACE_CAPABILITY*);
using ExpectedFree = VOID (WINAPI*)(PVOID);
using ExpectedClose = DWORD (WINAPI*)(HANDLE, PVOID);
static_assert(std::is_same_v<decltype(&WlanOpenHandle), ExpectedOpen>);
static_assert(std::is_same_v<decltype(&WlanGetInterfaceCapability), ExpectedCapability>);
static_assert(std::is_same_v<decltype(&WlanFreeMemory), ExpectedFree>);
static_assert(std::is_same_v<decltype(&WlanCloseHandle), ExpectedClose>);

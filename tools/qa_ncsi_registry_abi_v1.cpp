// Isolated compile-only NCSI fixed local registry getter ABI check.
// Static assertions only: no implementation, linking, executable,
// RegGetValueW call, live registry, provider read, network or device access.
#include <windows.h>
#include <winreg.h>
#include <winerror.h>
#include <type_traits>
#if !defined(_M_X64) || defined(_M_IX86) || defined(_M_ARM) || defined(_M_ARM64) || defined(_M_ARM64EC)
#error Expected native x64 MSVC target only
#endif
#if !defined(_MSC_VER) || _MSC_VER != 1944
#error Expected pinned MSVC 14.44 compiler family
#endif
#define LP_ABI_STR_I(x) #x
#define LP_ABI_STR(x) LP_ABI_STR_I(x)
#pragma message("NCSI_REG_ABI_V1_MSC_VER=" LP_ABI_STR(_MSC_VER))
#pragma message("NCSI_REG_ABI_V1_MSC_FULL_VER=" LP_ABI_STR(_MSC_FULL_VER))
#pragma message("NCSI_REG_ABI_V1_MSC_BUILD=" LP_ABI_STR(_MSC_BUILD))
#pragma message("NCSI_REG_ABI_V1_HKLM_EXPANSION=" LP_ABI_STR(HKEY_LOCAL_MACHINE))

static_assert(sizeof(void*) == 8);
static_assert(sizeof(HKEY) == 8);
static_assert(sizeof(DWORD) == 4);
static_assert(sizeof(LSTATUS) == 4);
static_assert(std::is_unsigned_v<DWORD>);
static_assert(std::is_signed_v<LSTATUS>);
static_assert(std::is_same_v<decltype(HKEY_LOCAL_MACHINE), HKEY>);
static_assert(static_cast<ULONG_PTR>(static_cast<LONG>(0x80000002u)) == 0xffffffff80000002ull);

// These are compile-time flag and type constants, not a registry result.
static_assert(REG_DWORD == 4);
static_assert(RRF_RT_REG_DWORD == 0x00000010);
static_assert(RRF_RT_DWORD == 0x00000018); // includes REG_BINARY, do not use
static_assert(RRF_SUBKEY_WOW6464KEY == 0x00010000);
static_assert(RRF_NOEXPAND == 0x10000000);
static_assert(RRF_ZEROONFAILURE == 0x20000000);
static_assert((RRF_RT_REG_DWORD | RRF_SUBKEY_WOW6464KEY |
               RRF_NOEXPAND | RRF_ZEROONFAILURE) == 0x30010010);
static_assert(ERROR_SUCCESS == 0);
static_assert(ERROR_FILE_NOT_FOUND == 2);
static_assert(ERROR_ACCESS_DENIED == 5);
static_assert(ERROR_MORE_DATA == 234);
static_assert(ERROR_UNSUPPORTED_TYPE == 1630);
static_assert(LOAD_LIBRARY_SEARCH_SYSTEM32 == 0x00000800);

// Unevaluated decltype only. No address or native API is used at runtime.
using ExpectedGet = LSTATUS (WINAPI*)(HKEY, LPCWSTR, LPCWSTR, DWORD, LPDWORD, PVOID, LPDWORD);
static_assert(std::is_same_v<decltype(&RegGetValueW), ExpectedGet>);

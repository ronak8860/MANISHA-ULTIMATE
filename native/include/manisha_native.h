#pragma once

#include <cstddef>
#include <cstdint>

#if defined(_WIN32)
  #if defined(MANISHA_NATIVE_BUILD)
    #define MANISHA_NATIVE_API __declspec(dllexport)
  #else
    #define MANISHA_NATIVE_API __declspec(dllimport)
  #endif
#else
  #define MANISHA_NATIVE_API
#endif

#ifdef __cplusplus
extern "C" {
#endif

// Stable C ABI. Keep exported types primitive and version this contract.
MANISHA_NATIVE_API std::uint32_t manisha_native_abi_version(void);

// Validates a packed image buffer without reading or retaining the pixels.
// Returns 0 for valid input, 1 for null/empty input, 2 for invalid dimensions,
// and 3 when the requested pixel count exceeds the safety bound.
MANISHA_NATIVE_API int manisha_native_validate_image(
    const std::uint8_t* pixels,
    std::size_t byte_count,
    std::uint32_t width,
    std::uint32_t height,
    std::uint32_t channels
);

#ifdef __cplusplus
}
#endif

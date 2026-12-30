#define MANISHA_NATIVE_BUILD
#include "manisha_native.h"

#include <limits>

extern "C" std::uint32_t manisha_native_abi_version(void) {
    return 1U;
}

extern "C" int manisha_native_validate_image(
    const std::uint8_t* pixels,
    std::size_t byte_count,
    std::uint32_t width,
    std::uint32_t height,
    std::uint32_t channels
) {
    constexpr std::uint64_t max_pixels = 64ULL * 1024ULL * 1024ULL;
    if (pixels == nullptr || byte_count == 0U) return 1;
    if (width == 0U || height == 0U || (channels != 1U && channels != 3U && channels != 4U)) return 2;
    const auto pixel_count = static_cast<std::uint64_t>(width) * height;
    if (pixel_count > max_pixels) return 3;
    const auto expected = pixel_count * channels;
    if (expected > std::numeric_limits<std::size_t>::max() || expected != byte_count) return 2;
    return 0;
}

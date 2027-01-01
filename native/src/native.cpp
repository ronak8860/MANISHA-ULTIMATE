#define MANISHA_NATIVE_BUILD
#include "manisha_native.h"

#include <limits>

extern "C" std::uint32_t manisha_native_abi_version(void) {
    return 1U;
}

extern "C" int manisha_native_validate_image(
    const std::uint8_t* pixels, std::size_t byte_count,
    std::uint32_t width, std::uint32_t height, std::uint32_t channels
) {
    constexpr std::uint64_t max_pixels = 64ULL * 1024ULL * 1024ULL;
    if (pixels == nullptr || byte_count == 0U) return 1;
    if (width == 0U || height == 0U ||
        (channels != 1U && channels != 3U && channels != 4U)) return 2;
    const auto pixel_count = static_cast<std::uint64_t>(width) * height;
    if (pixel_count > max_pixels) return 3;
    const auto expected = pixel_count * channels;
    if (expected > std::numeric_limits<std::size_t>::max() ||
        expected != byte_count) return 2;
    return 0;
}

extern "C" int manisha_native_analyze_rgb(
    const std::uint8_t* pixels, std::size_t byte_count,
    std::uint32_t width, std::uint32_t height, std::uint32_t channels,
    std::uint64_t* mean_luminance, std::uint8_t* min_luminance,
    std::uint8_t* max_luminance
) {
    if (mean_luminance == nullptr || min_luminance == nullptr ||
        max_luminance == nullptr) return 4;
    const int validation = manisha_native_validate_image(
        pixels, byte_count, width, height, channels);
    if (validation != 0) return validation;
    if (channels != 3U && channels != 4U) return 2;

    const std::uint64_t count = static_cast<std::uint64_t>(width) * height;
    std::uint64_t total = 0U;
    std::uint8_t minimum = 255U;
    std::uint8_t maximum = 0U;
    for (std::uint64_t index = 0; index < count; ++index) {
        const std::size_t offset = static_cast<std::size_t>(index * channels);
        const std::uint32_t red = pixels[offset];
        const std::uint32_t green = pixels[offset + 1U];
        const std::uint32_t blue = pixels[offset + 2U];
        const auto luminance = static_cast<std::uint8_t>(
            (77U * red + 150U * green + 29U * blue) >> 8U);
        total += luminance;
        if (luminance < minimum) minimum = luminance;
        if (luminance > maximum) maximum = luminance;
    }
    *mean_luminance = total / count;
    *min_luminance = minimum;
    *max_luminance = maximum;
    return 0;
}

#include "manisha_native.h"

#include <array>
#include <cassert>
#include <cstdint>

int main() {
    assert(manisha_native_abi_version() == 1U);
    const std::array<std::uint8_t, 12> rgb{};
    assert(manisha_native_validate_image(rgb.data(), rgb.size(), 2, 2, 3) == 0);
    assert(manisha_native_validate_image(nullptr, 0, 2, 2, 3) == 1);
    assert(manisha_native_validate_image(rgb.data(), rgb.size(), 0, 2, 3) == 2);
    assert(manisha_native_validate_image(rgb.data(), rgb.size(), 2, 2, 2) == 2);
    assert(manisha_native_validate_image(rgb.data(), rgb.size(), 100000, 100000, 3) == 3);
    assert(manisha_native_validate_image(rgb.data(), rgb.size(), 2, 2, 4) == 2);

    const std::array<std::uint8_t, 12> colors{
        255, 0, 0,  0, 255, 0,  0, 0, 255,  255, 255, 255
    };
    std::uint64_t mean = 0;
    std::uint8_t minimum = 0;
    std::uint8_t maximum = 0;
    assert(manisha_native_analyze_rgb(
        colors.data(), colors.size(), 2, 2, 3,
        &mean, &minimum, &maximum) == 0);
    assert(mean == 127U);
    assert(minimum == 28U);
    assert(maximum == 255U);
    assert(manisha_native_analyze_rgb(
        colors.data(), colors.size(), 2, 2, 3,
        nullptr, &minimum, &maximum) == 4);
    return 0;
}

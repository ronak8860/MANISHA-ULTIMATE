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
    return 0;
}

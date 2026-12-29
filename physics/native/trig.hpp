#pragma once

#include <array>
#include <cmath>
#include <cstddef>
#include <numbers>

namespace swordbot {
inline const auto sine_table = [] {
    std::array<float, 65536> table{};
    for (std::size_t i = 0; i < table.size(); ++i) {
        table[i] = static_cast<float>(std::sin(i * std::numbers::pi * 2.0 / 65536.0));
    }
    return table;
}();

inline std::array<float, 2> sin_cos(float radians) {
    const float index = radians * 10430.378f;
    return {sine_table[static_cast<int>(index) & 65535],
            sine_table[static_cast<int>(index + 16384.0f) & 65535]};
}
}

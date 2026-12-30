#pragma once

#include <array>
#include <cstdint>

namespace swordbot {
using Vec = std::array<double, 3>;
enum Kind : std::int32_t { Miss, Block, Entity };

struct Query {
    Vec eyes;
    Vec minimum;
    Vec maximum;
    double yaw, pitch, floor_height;
    std::int32_t has_floor, pickable;
};

struct Pick {
    Vec point{};
    std::int32_t kind = Miss, has_point = 0;
};

struct Terrain;
Pick pick(const Query& input, const Terrain* terrain = nullptr);
Pick trace_blocks(const Vec& start, const Vec& end, const Query& input, const Terrain* terrain = nullptr);
}

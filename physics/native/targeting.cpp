// Independent batch implementation of the flat-floor Survival targeting path.
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <limits>
#include <optional>
#include "trig.hpp"

#include "targeting.hpp"
#include "terrain.hpp"

namespace swordbot {
namespace {
constexpr double block_reach = 4.5;
constexpr double entity_reach = 3.0;

double squared_distance(const Vec& a, const Vec& b) {
    const auto x = a[0] - b[0], y = a[1] - b[1], z = a[2] - b[2];
    return x*x + y*y + z*z;
}

Vec look(double yaw, double pitch) {
    const auto [ys, yc] = sin_cos(-static_cast<float>(yaw) * 0.017453292f - std::numbers::pi_v<float>);
    const auto [ps, pc] = sin_cos(-static_cast<float>(pitch) * 0.017453292f);
    return {ys * -pc, ps, yc * -pc};
}

std::optional<Vec> intersection(const Vec& low, const Vec& high, const Vec& start, const Vec& end) {
    const Vec delta{end[0] - start[0], end[1] - start[1], end[2] - start[2]};
    double best = std::numeric_limits<double>::infinity();
    std::optional<Vec> closest;
    for (std::size_t axis = 0; axis < 3; ++axis) {
        if (delta[axis] * delta[axis] < 1.0000000116860974e-7) continue;
        for (double plane : {low[axis], high[axis]}) {
            const double fraction = (plane - start[axis]) / delta[axis];
            if (fraction < 0.0 || fraction > 1.0) continue;
            const Vec point{start[0] + delta[0] * fraction, start[1] + delta[1] * fraction,
                            start[2] + delta[2] * fraction};
            const auto b = (axis + 1) % 3, c = (axis + 2) % 3;
            if (point[b] < low[b] || point[b] > high[b] || point[c] < low[c] || point[c] > high[c]) continue;
            const double distance = squared_distance(start, point);
            if (distance < best) {
                best = distance;
                closest = point;
            }
        }
    }
    return closest;
}

Vec cell_of(const Vec& p) {
    return {std::floor(p[0]), std::floor(p[1]), std::floor(p[2])};
}

}  // namespace

Pick trace_blocks(const Vec& start, const Vec& end, const Query& input, const Terrain* terrain) {
    Vec cursor = start;
    const Vec destination = cell_of(end);
    Vec cell = cell_of(cursor);
    Pick result;
    if (terrain && terrain->solid(cell)) {
        const Vec high{cell[0]+1., cell[1]+1., cell[2]+1.};
        if (const auto face = intersection(cell, high, start, end)) return {*face, Block, 1};
    }
    for (int i = 0; i < 201 && cell != destination; ++i) {
        Vec remaining{};
        double fraction = std::numeric_limits<double>::infinity(), plane = 0.0;
        std::size_t axis = 0;
        bool positive = false;
        for (std::size_t j = 0; j < 3; ++j) {
            remaining[j] = end[j] - cursor[j];
            if (cell[j] == destination[j]) continue;
            const bool forward = destination[j] > cell[j];
            const double next_plane = cell[j] + forward;
            const double raw = (next_plane - cursor[j]) / remaining[j];
            const double crossing = raw == 0.0 ? -0.0001 : raw;
            if (crossing <= fraction) {
                fraction = crossing;
                axis = j;
                plane = next_plane;
                positive = forward;
            }
        }
        for (std::size_t j = 0; j < 3; ++j) {
            cursor[j] = j == axis ? plane : cursor[j] + remaining[j] * fraction;
        }
        cell = cell_of(cursor);
        if (!positive) cell[axis] -= 1.0;
        if (terrain ? terrain->solid(cell) : input.has_floor && cell[1] < input.floor_height) {
            Vec local_start{}, local_end{};
            for (std::size_t j = 0; j < 3; ++j) {
                local_start[j] = cursor[j] - cell[j];
                local_end[j] = end[j] - cell[j];
            }
            const auto face = intersection({0, 0, 0}, {1, 1, 1}, local_start, local_end);
            if (face) return {{(*face)[0] + cell[0], (*face)[1] + cell[1], (*face)[2] + cell[2]}, Block, 1};
        } else {
            result = {cursor, Miss, 1};
        }
    }
    return result;
}

Pick pick(const Query& input, const Terrain* terrain) {
    const Vec& eyes = input.eyes;
    const auto direction = look(input.yaw, input.pitch);
    const Vec end{eyes[0] + direction[0] * block_reach, eyes[1] + direction[1] * block_reach,
                  eyes[2] + direction[2] * block_reach};
    const auto block = trace_blocks(eyes, end, input, terrain);
    if (!input.pickable) return block;

    Vec low{}, high{};
    bool inside = true;
    for (std::size_t i = 0; i < 3; ++i) {
        low[i] = input.minimum[i] - static_cast<double>(0.1f);
        high[i] = input.maximum[i] + static_cast<double>(0.1f);
        inside = inside && low[i] < eyes[i] && eyes[i] < high[i];
    }
    const auto intercept = intersection(low, high, eyes, end);
    if (!intercept && !inside) return block;
    const Vec point = intercept.value_or(eyes);
    const double distance = std::sqrt(squared_distance(eyes, point));
    const double selected = inside ? 0.0 : distance;
    const double limit = block.has_point ? std::sqrt(squared_distance(eyes, block.point)) : block_reach;
    if (!inside && selected >= limit) return block;
    if (distance > entity_reach) return {point, Miss, 1};
    if (block.has_point && selected >= limit) return block;
    return {point, Entity, 1};
}
}  // namespace swordbot

extern "C" void swordbot_pick_batch(const swordbot::Query* inputs, swordbot::Pick* outputs, std::size_t count) {
    for (std::size_t i = 0; i < count; ++i) outputs[i] = swordbot::pick(inputs[i]);
}

#pragma once

#include <algorithm>
#include <cmath>
#include <span>
#include "targeting.hpp"

namespace swordbot {
struct BlockVolume {
    int x_min, y_min, z_min, x_max, y_max, z_max;
};

struct Terrain {
    bool enabled = false;
    std::span<const BlockVolume> platforms;
    double height = 0., slipperiness = .6;

    bool solid(const Vec& cell) const {
        if (!enabled) return cell[1] < height;
        return std::any_of(platforms.begin(), platforms.end(), [&](const auto& p) {
            return p.x_min <= cell[0] && cell[0] < p.x_max && p.y_min <= cell[1] && cell[1] < p.y_max
                && p.z_min <= cell[2] && cell[2] < p.z_max;
        });
    }

    double friction(const Vec& position) const {
        if (!enabled || solid({std::floor(position[0]), std::floor(position[1])-1., std::floor(position[2])}))
            return slipperiness;
        return .6;
    }
};

struct Box {
    Vec min, max;
    void shift(int axis, double value) {
        min[axis] += value;
        max[axis] += value;
    }
};

inline Box player_box(const Vec& p) {
    constexpr double radius = .6f / 2.;
    return {{p[0]-radius, p[1], p[2]-radius}, {p[0]+radius, p[1]+1.8f, p[2]+radius}};
}

struct ClippedMove {
    Vec position;
    std::array<bool, 3> clipped{};
};

inline ClippedMove move(const Terrain& terrain, const Vec& p, Vec request, bool edge_sneak) {
    if (!terrain.enabled) {
        const bool y = request[1] < terrain.height - p[1];
        return {{p[0]+request[0], y ? terrain.height : p[1]+request[1], p[2]+request[2]}, {false,y,false}};
    }
    auto box = player_box(p);
    if (edge_sneak) {
        auto& x = request[0];
        auto& z = request[2];
        const auto supported = [&](double dx, double dz) {
            return std::any_of(terrain.platforms.begin(), terrain.platforms.end(), [&](const auto& b) {
                return box.min[1]-1. < b.y_max && box.max[1]-1. > b.y_min &&
                       box.min[0]+dx < b.x_max && box.max[0]+dx > b.x_min &&
                       box.min[2]+dz < b.z_max && box.max[2]+dz > b.z_min;
            });
        };
        const auto reduced = [](double v) { return std::abs(v) < .05 ? 0. : v - std::copysign(.05, v); };
        if (terrain.platforms.empty()) x = z = 0.;
        while (x && !supported(x, 0.)) x = reduced(x);
        while (z && !supported(0., z)) z = reduced(z);
        while (x && z && !supported(x, z)) { x = reduced(x); z = reduced(z); }
    }

    Vec delta = request;
    ClippedMove result{};
    for (int i : {1, 0, 2}) {
        for (const auto& tile : terrain.platforms) {
            const Box block{{double(tile.x_min), double(tile.y_min), double(tile.z_min)},
                            {double(tile.x_max), double(tile.y_max), double(tile.z_max)}};
            const int a = (i+1)%3, b = (i+2)%3;
            if (!(box.max[a] > block.min[a] && box.min[a] < block.max[a] &&
                  box.max[b] > block.min[b] && box.min[b] < block.max[b])) continue;
            if (delta[i] > 0. && box.max[i] <= block.min[i]) delta[i] = std::min(delta[i], block.min[i]-box.max[i]);
            else if (delta[i] < 0. && box.min[i] >= block.max[i]) delta[i] = std::max(delta[i], block.max[i]-box.min[i]);
        }
        box.shift(i, delta[i]);
        result.position[i] = p[i] + delta[i];
        result.clipped[i] = delta[i] != request[i];
    }
    return result;
}
}

namespace swordbot {
constexpr int MULTISCALE_WIDTH = 536;

inline float* support_anchor(const Terrain& terrain, const Vec& feet, float* row) {
    constexpr int directions[8][2] = {{0,-1},{1,-1},{1,0},{1,1},{0,1},{-1,1},{-1,0},{-1,-1}};
    const int x = std::floor(feet[0]), y = std::floor(feet[1]), z = std::floor(feet[2]);
    // Simulator terrain is fully loaded static geometry.
    const auto top = [&](int cx, int cz) {
        if (!terrain.enabled) return std::min(y + 4, static_cast<int>(std::ceil(terrain.height)));
        int highest = y - 8;
        for (const auto& p : terrain.platforms)
            if (p.x_min <= cx && cx < p.x_max && p.z_min <= cz && cz < p.z_max && p.y_min < y+4)
                highest = std::max(highest, std::min(y+4, p.y_max));
        return highest;
    };
    const auto point = [&](int surface) {
        *row++ = 1.f;
        *row++ = surface > y-8;
        *row++ = surface > y-8 ? (surface-y)*.125f : 0.f;
    };
    *row++ = 1.f;
    point(top(x, z));
    for (const auto& direction : directions) {
        auto* edge = row;
        *row++ = 1.f;
        *row++ = 0.f;
        *row++ = 0.f;
        const auto sample = [&](int step) {
            const int stride = direction[0] && direction[1] ? (181*step+128)/256 : step;
            return top(x+direction[0]*stride, z+direction[1]*stride);
        };
        for (int step=1; step<=16; ++step) {
            const bool keep = step==2 || step==4 || step==6 || step==8 || step==12 || step==16;
            if (!keep && edge[1]) continue;
            const int surface = sample(step);
            if (keep) point(surface);
            if (!edge[1] && surface < y-1) {
                edge[0] = step * .0625f;
                edge[1] = 1.f;
            }
        }
        for (int step : {24,32,48,64}) point(sample(step));
    }
    return row;
}
}

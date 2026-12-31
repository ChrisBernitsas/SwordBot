#pragma once

#include <bit>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <numbers>
#include "targeting.hpp"
#include "trig.hpp"

namespace swordbot {
struct CombatRules {
    double horizontal = .4f, vertical = .4f, sprint_horizontal = .5, sprint_vertical = .1,
           vertical_limit = .4f, horizontal_divisor = 2., vertical_divisor = 2.;
    int immunity_ticks = 0;
};

struct Damage {
    double health, maximum, last;
    int resistance, max_resistance, hurt, armor, blocking;
};
enum HitKind { Rejected, Additional, Fresh };
struct Hit {
    double incoming = 0, applied = 0;
    int kind = Rejected, critical = 0, sprint = 0;
};

inline float weapon_damage(int weapon) {
    constexpr float values[]{1, 5, 5, 6, 7, 8};
    return values[weapon];
}

inline Hit damage(Damage& target, bool admitted, double attribute, bool sprint, bool ground, double fall, const CombatRules& rules = {}) {
    if (!admitted) return {};
    const bool critical = !ground && static_cast<float>(fall) > 0;
    const float base = static_cast<float>(attribute);
    const float incoming = critical ? base * 1.5f : base;
    Hit hit{incoming, 0, Rejected, critical, 0};
    if (target.health <= 0 || incoming <= 0) return hit;
    const bool resistant = rules.immunity_ticks
        ? target.resistance > std::max(0, target.max_resistance - rules.immunity_ticks)
        : target.resistance * 2LL > target.max_resistance;
    const float last = static_cast<float>(target.last);
    if (resistant && incoming <= last) return hit;
    hit.kind = resistant ? Additional : Fresh;
    hit.sprint = sprint;
    float applied = resistant ? incoming - last : incoming;
    if (target.blocking && applied > 0) applied = (1.f + applied) * .5f;
    applied = applied * (25 - target.armor) / 25.f;
    hit.applied = applied;
    target.health = std::clamp(static_cast<float>(target.health) - applied, 0.f, static_cast<float>(target.maximum));
    target.last = incoming;
    if (!resistant) {
        target.resistance = target.max_resistance;
        target.hurt = 10;
    }
    return hit;
}

template<class Overlap>
Vec knockback(const Vec& source, const Vec& target, Vec v, double yaw, const Hit& hit, Overlap overlap, const CombatRules& rules = {}) {
    if (hit.kind == Fresh) {
        double dx = target[0] - source[0], dz = target[2] - source[2];
        double square = dx*dx + dz*dz;
        if (square < 1e-4) {
            const auto dir = overlap();
            dx = dir[0];
            dz = dir[1];
            square = dx*dx + dz*dz;
        }
        const double length = static_cast<float>(std::sqrt(square));
        v = {v[0]/rules.horizontal_divisor + dx/length*rules.horizontal,
             std::min(v[1]/rules.vertical_divisor + rules.vertical, rules.vertical_limit),
             v[2]/rules.horizontal_divisor + dz/length*rules.horizontal};
    }
    if (hit.sprint) {
        const auto [sine, cosine] = sin_cos(static_cast<float>(yaw) * std::numbers::pi_v<float> / 180.f);
        v = {v[0] - sine*static_cast<float>(rules.sprint_horizontal), v[1] + rules.sprint_vertical,
             v[2] + cosine*static_cast<float>(rules.sprint_horizontal)};
    }
    return v;
}

inline Vec encode_velocity(Vec v) {
    for (auto& axis : v) axis = static_cast<int>(std::clamp(axis, -3.9, 3.9) * 8000);
    return v;
}

struct AttackInput { int miss, swings, attacks; };

inline AttackInput click_input(int miss, int pick, int queued, bool held, bool active) {
    miss = std::max(0, miss - 1);
    int swings = !active && !miss ? queued : 0;
    if (swings && pick == Miss) {
        miss = 10;
        swings = 1;
    }
    return {held ? miss : 0, swings, pick == Entity ? swings : 0};
}

struct UseInput { int blocking, delay, starts, released; };

inline UseInput use_input(int delay, bool active, bool continuing, bool sword, int presses, bool held) {
    delay = std::max(0, delay - 1);
    if (active) return {continuing && held, delay, 0, !held};
    const int calls = presses ? presses : int(held && delay == 0);
    return {calls && sword, calls ? 4 : delay, sword ? calls : 0, 0};
}

struct Arm {
    int frame = -2;
    bool swing() {
        if (frame < 0 || frame >= 3) { frame = -1; return true; }
        return false;
    }
    void tick() { if (frame >= -1) frame = frame < 5 ? frame + 1 : -2; }
};

// The initial state is transferred from Random.getstate once. Only a fresh,
// near-overlap hit draws from this stream, just as Duel._overlap_direction does.
struct OverlapRandom {
    std::array<std::uint32_t, 624> state;
    int index;
    std::uint32_t next() {
        if (index == 624) {
            for (int i = 0; i < 624; ++i) {
                const auto y = (state[i] & 0x80000000u) | (state[(i+1)%624] & 0x7fffffffu);
                state[i] = state[(i+397)%624] ^ (y >> 1) ^ ((y & 1) ? 0x9908b0dfu : 0);
            }
            index = 0;
        }
        auto y = state[index++];
        y ^= y >> 11;
        y ^= (y << 7) & 0x9d2c5680u;
        y ^= (y << 15) & 0xefc60000u;
        return y ^ (y >> 18);
    }
    std::uint64_t below(std::uint64_t n) {
        const int bits = std::bit_width(n);
        std::uint64_t draw;
        do {
            draw = bits <= 32 ? next() >> (32 - bits) : next();
            if (bits > 32) draw |= std::uint64_t(next() >> (64 - bits)) << 32;
        } while (draw >= n);
        return draw;
    }
    std::array<double, 2> direction() {
        const auto a = next() >> 5;
        const auto b = next() >> 6;
        const auto angle = ((a * 67108864. + b) / 9007199254740992.) * (2 * std::numbers::pi);
        return {std::cos(angle), std::sin(angle)};
    }
};
}

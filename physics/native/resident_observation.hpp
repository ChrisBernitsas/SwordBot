#pragma once

#include <algorithm>
#include <array>
#include <cstdint>
#include <cmath>
#include <deque>
#include <span>

namespace swordbot {
constexpr std::int64_t second = 1'000'000'000;
constexpr int legacy_width = 99;
constexpr int legacy_yaw[]{-180,-72,-24,-8,0,8,24,72,180};
constexpr int legacy_pitch[]{-72,-24,-8,0,8,24,72};

struct LegacyLane {
    std::array<double, 3> relative{};
    std::array<float, 7> recent{}, older{};
    std::array<float, 3> expanded{};
    bool valid = false;
    void record(const std::array<int, 9>& c, int yaw, int pitch) {
        const auto nearest = [](int count, const auto& bins) {
            int best = bins[0];
            for (int v : bins) if (std::abs(v - count) < std::abs(best - count)) best = v;
            return best;
        };
        older = recent;
        recent = {nearest(yaw, legacy_yaw)/180.f, nearest(pitch, legacy_pitch)/72.f,
                  float(c[2] == 2 ? -1 : c[2]), float(c[3] == 2 ? -1 : c[3]),
                  float(c[4]), float(c[5]), float(c[6] != 0)};
        expanded = {float(c[6] != 0), float(c[7]), c[8]/3.f};
    }
};

constexpr int current_width = 117, history_width = 33;
constexpr int hist_indices[]{0,1,2,3,10,11,20,24,25,26,30,31,40,43,46,49,50,51,34,22,23};
constexpr int yaw_counts[]{-1200,-900,-600,-433,-300,-180,-120,-72,-48,-24,-8,-4,-2,-1,0,
                          1,2,4,8,24,48,72,120,180,300,433,600,900,1200};
constexpr int pitch_counts[]{-600,-450,-300,-180,-120,-72,-48,-24,-8,-4,-2,-1,0,
                            1,2,4,8,24,48,72,120,180,300,450,600};

struct V2Spec {
    int attacks, cps, history; // attacks=0 disables encoding, cps=0 disables the time window
    int width() const { return current_width + history * history_width; }
};
using Choices = std::array<int, 9>;

struct DecisionHistory {
    std::int64_t time;
    std::array<float, history_width - 2> values;
};

struct ObservationLane {
    std::deque<std::int64_t> clicks;
    std::span<DecisionHistory> history;
    std::size_t cursor = 0, stored = 0;
    double damage_sample = 0;
    int swing_sample = 0, velocity_sample = 0;

    void clear() {
        clicks.clear();
        cursor = stored = 0;
        damage_sample = 0;
        swing_sample = velocity_sample = 0;
    }

    void expire(std::int64_t now) {
        while (!clicks.empty() && now - clicks.front() >= second) clicks.pop_front();
    }
    void write_history(float* row, std::int64_t now) const {
        for (std::size_t i = 0; i < stored; ++i, row += history_width) {
            const auto& past = history[(cursor + history.size() - 1 - i) % history.size()];
            row[0] = 1.f;
            row[1] = static_cast<float>((now - past.time) / double(second));
            std::copy(past.values.begin(), past.values.end(), row + 2);
        }
    }
    void store(const float* current, const Choices& c, int right_press, int right_held,
               double pitch_delta, std::int64_t now) {
        if (history.empty()) return;
        auto& past = history[cursor];
        cursor = (cursor + 1) % history.size();
        stored = std::min(stored + 1, history.size());
        past.time = now;
        auto* row = past.values.data();
        for (const int index : hist_indices) *row++ = current[index];
        *row++ = yaw_counts[c[0]] / 1200.;
        *row++ = pitch_delta / 90.;
        for (int i : {2, 3}) *row++ = c[i] == 2 ? -1 : c[i];
        for (int i : {4, 5, 6, 7}) *row++ = c[i];
        *row++ = right_press;
        *row = right_held;
    }
};
}

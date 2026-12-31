#pragma once

#include <array>
#include <cmath>
#include <cstdint>
#include "targeting.hpp"

namespace swordbot {
using WirePosition = std::array<std::int64_t, 3>;
using WireLook = std::array<int, 2>;

inline WirePosition wire_position(const Vec& feet) {
    return {static_cast<std::int64_t>(std::floor(feet[0] * 32)),
            static_cast<std::int64_t>(std::floor(feet[1] * 32)),
            static_cast<std::int64_t>(std::floor(feet[2] * 32))};
}

inline Vec decode_position(const WirePosition& p) {
    return {p[0] / 32., p[1] / 32., p[2] / 32.};
}

inline int wire_angle(double angle) {
    return static_cast<int>(std::floor((static_cast<float>(angle) * 256.f) / 360.f));
}

inline double decode_angle(int wire) {
    return (((wire + 128) & 255) - 128) * (360. / 256.);
}

struct TrackedBody {
    Vec feet;
    double yaw, pitch, head;
    bool grounded, sprinting, sneaking;
    int weapon = 0, blocking = 0;
};

struct Pose {
    WirePosition coordinates;
    WireLook look;
    bool has_look, grounded, absolute;
};

struct Tracker {
    WirePosition position{};
    WireLook look{};
    int head = 0, age = 2, since_absolute = 0;
    bool grounded = false, sprinting = false, sneaking = false;
    int weapon = 0, blocking = 0;

    void reset(const TrackedBody& body) {
        *this = {wire_position(body.feet), {wire_angle(body.yaw), wire_angle(body.pitch)}, wire_angle(body.head),
                 2, 0, body.grounded, body.sprinting, body.sneaking, body.weapon, body.blocking};
    }

    template <typename PoseSink, typename FlagSink, typename PropertySink, typename HeadSink>
    void tick(const TrackedBody& body, bool airborne_dirty, bool metadata_dirty, PoseSink pose, FlagSink flags, PropertySink properties, HeadSink head_update) {
        const int now = age++;
        const bool changed = metadata_dirty || body.sprinting != sprinting || body.sneaking != sneaking ||
                             body.weapon != weapon || body.blocking != blocking;
        if (now % 2 && !airborne_dirty && !changed) return;

        const auto pos = wire_position(body.feet);
        const WireLook angles{wire_angle(body.yaw), wire_angle(body.pitch)};
        WirePosition delta{};
        bool moved = now % 60 == 0;
        bool absolute = ++since_absolute > 400 || grounded != body.grounded;
        for (int i = 0; i < 3; ++i) {
            delta[i] = pos[i] - position[i];
            moved |= std::abs(delta[i]) >= 4;
            absolute |= delta[i] < -128 || delta[i] >= 128;
        }
        const bool turned = std::abs(angles[0] - look[0]) >= 4 || std::abs(angles[1] - look[1]) >= 4;
        if (absolute) {
            pose(Pose{pos, angles, true, body.grounded, true});
            grounded = body.grounded;
            since_absolute = 0;
        } else if (moved || turned) {
            pose(Pose{moved ? delta : WirePosition{}, angles, turned, body.grounded, false});
        }
        // A sub-threshold absolute update refreshes the receiver's base only.
        if (moved) position = pos;
        if (turned) look = angles;
        if (changed) {
            sprinting = body.sprinting;
            sneaking = body.sneaking;
            weapon = body.weapon;
            blocking = body.blocking;
            flags(sprinting, sneaking, weapon, blocking);
        }
        properties();
        const int heading = wire_angle(body.head);
        if (std::abs(heading - head) >= 4) {
            head = heading;
            head_update(head);
        }
    }
};

struct RemoteView {
    Vec feet{};
    double yaw = 0, pitch = 0, head = 0;
    std::int64_t pose_at = -1;
    int grounded = 0, sprinting = 0, sneaking = 0;
};

struct Remote {
    WirePosition wire{};
    RemoteView view;
    Vec target{};
    double yaw = 0, pitch = 0;
    int remaining = 0;

    void reset(const TrackedBody& body) {
        wire = wire_position(body.feet);
        view = {decode_position(wire), decode_angle(wire_angle(body.yaw)), decode_angle(wire_angle(body.pitch)),
                decode_angle(wire_angle(body.head)), -1, body.grounded, body.sprinting, body.sneaking};
        remaining = 0;
    }

    void apply(const Pose& pose, std::int64_t now) {
        for (int i = 0; i < 3; ++i) {
            wire[i] = pose.absolute ? pose.coordinates[i] : wire[i] + pose.coordinates[i];
        }
        target = decode_position(wire);
        if (pose.absolute && std::abs(view.feet[0] - target[0]) < 1./32 &&
            std::abs(view.feet[1] - target[1]) < 1./64 && std::abs(view.feet[2] - target[2]) < 1./32) {
            target = view.feet;
        }
        yaw = pose.has_look ? decode_angle(pose.look[0]) : view.yaw;
        pitch = pose.has_look ? decode_angle(pose.look[1]) : view.pitch;
        remaining = 3;
        view.grounded = pose.grounded;
        view.pose_at = now;
    }

    void tick() {
        if (!remaining) return;
        for (int i = 0; i < 3; ++i) view.feet[i] += (target[i] - view.feet[i]) / remaining;
        double wrap = std::fmod(yaw - view.yaw + 180., 360.);
        if (wrap < 0.) wrap += 360.;
        view.yaw = std::fmod(static_cast<float>(view.yaw + (wrap - 180.) / remaining), 360.f);
        view.pitch = std::fmod(static_cast<float>(view.pitch + (pitch - view.pitch) / remaining), 360.f);
        --remaining;
    }
};
}

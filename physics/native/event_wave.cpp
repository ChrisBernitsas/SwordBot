// Flat-ground event shard. Each arena owns its clocks, FIFO lanes and visible state.
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <stdexcept>
#include <vector>
#include "trig.hpp"
#include "resident_tracking.hpp"
#include "resident_combat.hpp"
#include "resident_observation.hpp"
#include "terrain.hpp"

extern "C" void swordbot_combat_spatial_v2(const double*, double*, std::size_t);

namespace {
using swordbot::Vec;
using Spatial = std::array<double, 16>;
using Time = std::int64_t;
enum Keys : int { Forward=1, Back=2, Left=4, Right=8, Jump=16, Sprint=32, Sneak=64, Use=128 };
enum PacketKind : int { Move=0, SprintFlag=1, SneakFlag=2, Velocity=3, TrackerPose=4, TrackerFlags=5, TrackerHead=6, Select=7, SwordUse=8, Swing=9, Attack=10,
                        OwnHurt=11, RemoteHurt=12, Health=13, RemoteSwing=14, ReplaceStack=15, OwnSprintFlag=16, OwnSprintSpeed=17 };
enum TrackerMode : int { Disabled=0, HeadYaw=1, BodyYaw=2 };
enum Stage : int { Generated=0, Delivered=1, Processed=2, Applied=3, ClientTick=4, ServerTick=5, TargetPick=6, HitResult=7 };

struct Motion {
    Vec position, velocity;
    int grounded, jump_ticks, sprint_ticks, collided, air_sprinting, sneaking;
    int sprint_flag = -1, sprint_speed = -1;
    bool sprinting() const { return sprint_flag < 0 ? sprint_ticks > 0 : sprint_flag != 0; }
};
struct Server {
    Vec feet, velocity;
    double yaw, pitch, fall;
    int grounded, sprinting, sneaking;
};
struct State {
    Motion local[2];
    Server server[2];
};
struct Command {
    double yaw, pitch;
    int keys, attack, held, selection, right_presses, right_held; // -1 selection keeps slot; -1 right_presses is legacy
    int release; // legacy: -1 derives release from Use
};
struct CombatSeed {
    swordbot::Damage damage[2];
    int weapon[2], armor[2][4], sharpness[2]; // -1 denotes unknown armor
    swordbot::OverlapRandom random;
    std::uint64_t protection_random;
    double latency_ms[2][2];
    Time jitter[2][2];
};
struct LinkRandom {
    swordbot::OverlapRandom lane[2][3]; // outbound, inbound, swing
};
// One represented hotbar slot per weapon type, matching the Python reference.
static constexpr std::array<int, 6> sword_durability{0, 59, 32, 131, 250, 1561};
static int wear_sword(int slot, int damage) {
    return slot == 0 || damage < 0 ? damage : (damage < sword_durability[slot] ? damage + 1 : -1);
}
struct CombatSide {
    swordbot::Damage damage;
    int selected, visible, active, own_weapon, sent_weapon, remote_weapon;
    std::array<int, 6> local_wear{}, server_wear{};
    unsigned dirty_slots = 0;
    int held_local() const { return local_wear[own_weapon] < 0 ? 0 : own_weapon; }
    int held_server() const { return server_wear[selected] < 0 ? 0 : selected; }
    double attribute, health, sent_health;
    int enchanted_weapon, sharpness;
    bool fall_velocity_pending = false;
    int own_hurt, remote_hurt, miss = 0, right_delay = 0;
    bool blocking, remote_blocking, pending_block, replaced = false;
    bool sent_sprint, sent_sneak;
    swordbot::Arm server_arm, remote_arm;
    Vec velocity{};
    double damage_total = 0., fall;
    int swing_total = 0, velocity_total = 0;
    Time swing_at = -1, damage_at = -1, velocity_at = -1;
};
struct Combat {
    CombatSide side[2];
    swordbot::OverlapRandom random;
    swordbot::ProtectionRandom protection;
    int outcome = -2; // -4 draw, -3 truncated, -2 running, -1 legacy timeout, 0/1 winner
    int end_reason = 0; // running, melee death, void death, timeout, truncation
    bool voided = false;
};
struct Frame {
    Time time;
    int first, count;
};
struct Impulse {
    Time arrival;
    std::array<int, 3> wire;
    int player, replacement;
};
struct Span { int first, count; };
struct Plan {
    Span client_frames[2], deadlines, impulses, outbound_delays[2], inbound_delays[2], swing_delays[2];
    Span platforms;
    double floor, slipperiness, void_y;
    Time outbound[2], inbound[2];
    int first_player, tracker, combat, terrain_enabled, deadline_kind;
    swordbot::CombatRules combat_rules;
};
struct Packet {
    Vec feet;
    float yaw, pitch;
    int type, player, grounded, has_position, has_look, flag;
};
struct Transit { Time due; std::int64_t sequence; Packet packet; };
struct Trace {
    Time time;
    std::int64_t sequence;
    Packet packet;
    int stage, arena;
    State state;
};
struct Request {
    Time time;
    Motion local;
    int arena, player, action_index;
    swordbot::RemoteView remote;
    double own_yaw, own_pitch;
    int has_previous;
    double health, head;
    int own_weapon, remote_weapon, own_hurt, remote_hurt, blocking, remote_blocking;
    int miss, right_delay, sent_sprint, sent_sneak, replaced;
};
void apply_tracking(swordbot::Remote& receiver, const Packet& p, Time now) {
    switch (p.type) {
        case TrackerPose:
            receiver.apply({{static_cast<std::int64_t>(p.feet[0]), static_cast<std::int64_t>(p.feet[1]),
                             static_cast<std::int64_t>(p.feet[2])}, {static_cast<int>(p.yaw), static_cast<int>(p.pitch)},
                            bool(p.has_look), bool(p.grounded), bool(p.has_position)}, now);
            break;
        case TrackerFlags:
            receiver.view.sprinting = bool(p.flag & 1);
            receiver.view.sneaking = bool(p.flag & 2);
            break;
        case TrackerHead:
            receiver.view.head = swordbot::decode_angle(static_cast<int>(p.yaw));
            break;
    }
}

bool inbound_kind(int kind) {
    return (kind >= Velocity && kind <= TrackerHead) || kind >= OwnHurt;
}

constexpr bool later(const Transit& a, const Transit& b) {
    return a.due > b.due || (a.due == b.due && a.sequence > b.sequence);
}

Vec jump(Vec velocity, double yaw, bool sprint) {
    if (sprint) {
        const auto [sine, cosine] = swordbot::sin_cos(static_cast<float>(yaw) * 0.017453292f);
        velocity[0] -= sine * 0.2f;
        velocity[2] += cosine * 0.2f;
    }
    velocity[1] = 0.42f;
    return velocity;
}

Motion travel(Motion body, const Command& command, const swordbot::Terrain& terrain, int sprint_override = -1) {
    const auto keys = command.keys;
    const int forward = bool(keys & Forward) - bool(keys & Back);
    const int strafe = bool(keys & Left) - bool(keys & Right);
    const bool sneak = keys & Sneak, use = keys & Use, jumping = keys & Jump;
    const bool old_sprint = body.sprinting();
    bool sprinting = old_sprint;
    bool speed_flag = body.sprint_speed < 0 ? old_sprint : body.sprint_speed != 0;
    auto& sprint = body.sprint_ticks;
    const bool expired = sprint == 1;
    sprint = std::max(0, sprint - 1);
    if (sprint_override >= 0) {
        sprinting = speed_flag = sprint_override;
        sprint = sprinting;
    } else {
        if (expired) sprinting = speed_flag = false;
        const bool can_sprint = forward >= 1 && !(body.collided || use || sneak);
        if (sprinting && !can_sprint) {
            sprinting = speed_flag = false;
            sprint = 0;
        } else if (!sprinting && can_sprint && (keys & Sprint)) {
            sprinting = speed_flag = true;
            sprint = 600;
        }
    }
    body.sprint_flag = sprinting == (sprint > 0) ? -1 : int(sprinting);
    body.sprint_speed = speed_flag == sprinting ? -1 : int(speed_flag);

    auto& v = body.velocity;
    for (double& axis : v) if (std::abs(axis) < 0.005) axis = 0;
    body.jump_ticks = jumping ? std::max(0, body.jump_ticks - 1) : 0;
    if (jumping && body.grounded && !body.jump_ticks) {
        v = jump(v, command.yaw, sprinting);
        body.jump_ticks = 10;
    }

    float friction = 0.91f;
    float speed;
    if (body.grounded) {
        friction *= static_cast<float>(terrain.friction(body.position));
        const float scale = 0.16277136f / ((friction * friction) * friction);
        const float walk = speed_flag ? static_cast<float>(0.1f * (1.0 + 0.3f)) : 0.1f;
        speed = walk * scale;
    } else {
        const bool air_sprinting = body.air_sprinting < 0 ? old_sprint : body.air_sprinting;
        speed = air_sprinting ? static_cast<float>(0.02f + 0.02f * 0.3) : 0.02f;
    }
    float input = sneak ? 0.3f : 1.0f;
    if (use) input *= 0.2f;
    float side = static_cast<float>(strafe * static_cast<double>(input) * 0.98f);
    float ahead = static_cast<float>(forward * static_cast<double>(input) * 0.98f);
    const float squared = side*side + ahead*ahead;
    if (squared >= 1e-4f) {
        const float scale = speed / std::max(1.0f, std::sqrt(squared));
        side *= scale;
        ahead *= scale;
        const float radians = static_cast<float>(command.yaw) * std::numbers::pi_v<float> / 180.0f;
        const auto [sine, cosine] = swordbot::sin_cos(radians);
        v[0] += side*cosine - ahead*sine;
        v[2] += ahead*cosine + side*sine;
    }
    const auto moved = swordbot::move(terrain, body.position, v, sneak && body.grounded);
    body.grounded = moved.clipped[1] && v[1] < 0;
    body.position = moved.position;
    v[0] = (moved.clipped[0] ? 0. : v[0]) * friction;
    v[1] = ((moved.clipped[1] ? 0. : v[1]) - 0.08) * 0.98f;
    v[2] = (moved.clipped[2] ? 0. : v[2]) * friction;
    body.collided = moved.clipped[0] || moved.clipped[2];
    body.air_sprinting = -1;
    body.sneaking = sneak;
    return body;
}

void push(Motion& travel, Server& other) {
    constexpr double radius = static_cast<double>(0.6f) / 2.0;
    constexpr double margin = 0.2f;
    constexpr double height = 1.8f;
    const Vec& a = travel.position;
    const Vec& b = other.feet;
    if (!(a[1] < b[1] + height && a[1] + height > b[1])) return;
    for (int i : {0, 2}) {
        if (!(a[i] - radius - margin < b[i] + radius && a[i] + radius + margin > b[i] - radius)) return;
    }
    const double dx = a[0] - b[0], dz = a[2] - b[2];
    const double largest = std::max(std::abs(dx), std::abs(dz));
    if (largest < 0.01f) return;
    const double root = static_cast<float>(std::sqrt(largest));
    const double scale = std::min(1.0, 1.0 / root);
    const double x = (dx / root) * scale * 0.05f, z = (dz / root) * scale * 0.05f;
    travel.velocity[0] += x;
    travel.velocity[2] += z;
    other.velocity[0] -= x;
    other.velocity[2] -= z;
}

bool handle_move(Server& state, Server& neighbor, const Packet& report, const swordbot::Terrain& terrain, bool pushable = true) {
    const Vec& feet = report.has_position ? report.feet : state.feet;
    const double yaw = report.has_look ? report.yaw : state.yaw;
    const double pitch = report.has_look ? report.pitch : state.pitch;
    auto motion = travel({state.feet, state.velocity, state.grounded, 0, state.sprinting, 0, -1, 0},
                         {state.yaw, state.pitch, terrain.enabled && state.sneaking ? Sneak : 0}, terrain, state.sprinting);
    const auto before_push = motion.velocity;
    if (pushable) push(motion, neighbor);
    const double dy = feet[1] - state.feet[1];
    auto velocity = motion.velocity;
    const bool jumped = motion.grounded && !report.grounded && dy > 0;
    if (jumped) velocity = jump(velocity, yaw, state.sprinting);
    const auto moved = swordbot::move(terrain, state.feet,
                                     {feet[0]-state.feet[0], dy, feet[2]-state.feet[2]},
                                     state.sneaking && state.grounded);
    for (int i = 0; i < 3; ++i) if (moved.clipped[i]) velocity[i] = 0.;
    if (report.grounded) state.fall = 0;
    else if (dy < 0) state.fall = static_cast<float>(state.fall - dy);
    state.feet = feet;
    state.velocity = velocity;
    state.yaw = yaw;
    state.pitch = pitch;
    state.grounded = report.grounded;
    return jumped || motion.velocity != before_push;
}

struct Reporter { Vec feet; float yaw, pitch; int ticks; };
struct TrackingLane {
    swordbot::Tracker sender;
    swordbot::Remote receiver;
    double server_head = 0., yaw = 0., pitch = 0.;
    bool dirty = false, metadata_dirty = false, speed_dirty = false, has_previous = false;
    bool sent_sprint = false;
    Vec previous{};
    swordbot::Pick cached_pick;
    int delay_at = 0, swing_delay_at = 0;
    Time due = 0;
};

struct PoolClock {
    Time phase, period, jitter;
    swordbot::OverlapRandom rng;
};
struct PoolSchedule {
    PoolClock client[2];
    Time server_phase, server_period;
};

struct ArenaClocks {
    std::vector<Frame> frames;
    std::vector<Time> deadlines;
    std::vector<swordbot::BlockVolume> terrain;
};

struct Arena {
    State state;
    Plan plan;
    swordbot::Terrain terrain;
    Reporter reporter[2];
    TrackingLane tracking[2];
    Combat* combat = nullptr;
    LinkRandom* link_rng = nullptr;
    Time jitter[2][2]{};

    struct Policy {
        swordbot::ObservationLane lane[2];
        swordbot::LegacyLane legacy[2];
        std::array<int, 4> armor[2];
        std::array<double, 2> latency_ms[2];
    };
    Policy* policy = nullptr;
    int cps[2]{};
    bool running() const { return !combat || combat->outcome == -2; }

    swordbot::TrackedBody body(int player) const {
        const auto& s = state.server[player];
        return {s.feet, s.yaw, s.pitch, tracking[player].server_head,
                bool(s.grounded), bool(s.sprinting), bool(s.sneaking),
                combat ? combat->side[player].visible : 0, combat ? combat->side[player].damage.blocking : 0};
    }
    std::array<int, 2> frame_at{};
    int server_at = 0, impulse_at = 0;
    std::array<Time, 2> lane_due{};
    std::array<int, 2> delay_at{};
    std::int64_t sequence = 0;
    Time now = 0;
    int client_phase = 2, logical_tick = 0;
    std::vector<Transit> transit, server_inbox;
    std::vector<Transit> client_inbox[2];
};

class Wave {
public:
    Wave(const State* states, const Plan* plans, const CombatSeed* seeds, const LinkRandom* links, swordbot::V2Spec spec, std::size_t size,
         const swordbot::BlockVolume* tiles, std::size_t tile_count)
        : arenas(size), spec(spec) {
        if (size) combats.resize(std::count_if(plans, plans + size, [](const Plan& p) { return p.combat; }));
        if (spec.attacks) {
            policies.resize(size);
            histories.resize(size * 2 * spec.history);
        }
        if (links && size) link_random.assign(links, links + size);
        if (tile_count) platforms.assign(tiles, tiles + tile_count);
        std::size_t combat_index = 0;
        for (std::size_t i = 0; i < size; ++i) {
            Combat* combat = plans[i].combat ? &combats[combat_index++] : nullptr;
            initialize(i, states[i], plans[i], seeds[i], combat, links ? &link_random[i] : nullptr,
                       std::span(platforms).subspan(plans[i].platforms.first, plans[i].platforms.count));
        }
        requests.reserve(size);
        if (spec.attacks) routes.reserve(2 * size);
        if (std::any_of(arenas.begin(), arenas.end(), [](const Arena& a) { return a.plan.tracker; }))
            spatial.reserve(size);
        if (spec.attacks) {
            observations.reserve(size * spec.width());
            masks.reserve(size * (spec.attacks + 1));
            legacy.reserve(size * swordbot::legacy_width);
            critic.reserve(size * 3);
        }
    }
    Wave(const Wave&) = delete;
    Wave& operator=(const Wave&) = delete;

    std::vector<Arena> arenas;
    std::vector<ArenaClocks> clocks;
    std::vector<int> routes;
    std::vector<swordbot::BlockVolume> platforms;
    std::vector<Combat> combats;
    std::vector<LinkRandom> link_random;
    std::vector<Arena::Policy> policies;
    std::vector<swordbot::DecisionHistory> histories;
    std::vector<Trace> trace;
    std::vector<Request> requests;
    std::vector<Spatial> spatial;
    swordbot::V2Spec spec;
    std::vector<float> observations, legacy, critic;
    std::vector<std::uint8_t> masks;

    void initialize(std::size_t i, const State& state, const Plan& plan, const CombatSeed& seed,
                    Combat* combat, LinkRandom* link, std::span<const swordbot::BlockVolume> terrain) {
        auto& a = arenas[i];
        a.state = state;
        a.plan = plan;
        a.terrain = {bool(plan.terrain_enabled), terrain, plan.floor, plan.slipperiness};
        std::fill_n(a.cps, 2, spec.cps);
        if (a.plan.combat) {
            a.combat = combat;
            *a.combat = Combat{};
            a.combat->random = seed.random;
            a.combat->protection.state = seed.protection_random;
            if (link) {
                a.link_rng = link;
                for (int p : {0, 1}) std::copy_n(seed.jitter[p], 2, a.jitter[p]);
            }
            for (int p = 0; p < 2; ++p) {
                auto& c = a.combat->side[p];
                const auto& d = c.damage = seed.damage[p];
                const int weapon = seed.weapon[p];
                c.selected = c.visible = c.own_weapon = c.sent_weapon = weapon;
                c.remote_weapon = seed.weapon[1-p];
                c.active = d.blocking ? weapon : -1;
                c.attribute = swordbot::weapon_damage(weapon);
                c.enchanted_weapon = weapon;
                c.sharpness = seed.sharpness[p];
                c.health = c.sent_health = d.health;
                c.own_hurt = d.hurt;
                c.remote_hurt = seed.damage[1-p].hurt;
                c.blocking = d.blocking;
                c.remote_blocking = c.pending_block = seed.damage[1-p].blocking;
                c.sent_sprint = a.state.local[p].sprinting();
                c.sent_sneak = a.state.local[p].sneaking;
                c.fall = a.state.local[p].grounded ? 0. : -1.;
            }
            if (spec.attacks) {
                a.policy = &policies[i];
                for (int p : {0, 1}) {
                    std::copy_n(seed.armor[p], 4, a.policy->armor[p].begin());
                    std::copy_n(seed.latency_ms[p], 2, a.policy->latency_ms[p].begin());
                    auto& lane = a.policy->lane[p];
                    lane.clear();
                    a.policy->legacy[p] = {};
                    if (spec.history) {
                        lane.history = std::span(histories).subspan((i*2 + p) * spec.history, spec.history);
                    }
                }
            }
        }
        for (int player = 0; player < 2; ++player) {
            const auto& s = a.state.server[player];
            a.reporter[player] = {a.state.local[player].position,
                                  static_cast<float>(s.yaw), static_cast<float>(s.pitch), 0};
            auto& lane = a.tracking[player];
            lane = {};
            lane.yaw = lane.server_head = s.yaw;
            lane.pitch = s.pitch;
            lane.sent_sprint = a.state.local[player].sprinting();
            if (a.plan.tracker) lane.sender.reset(a.body(player));
        }
        if (a.plan.tracker) {
            for (int p = 0; p < 2; ++p) a.tracking[p].receiver.reset(a.body(1 - p));
        }
    }

    void reset(std::size_t i, const State& state, Plan plan, const CombatSeed& seed, const LinkRandom& link,
               const PoolSchedule& schedule, const int* caps, std::span<const swordbot::BlockVolume> terrain) {
        if (clocks.empty()) clocks.resize(arenas.size());
        auto& a = arenas[i];
        auto& tape = clocks[i];
        const Time end = schedule.server_phase + (plan.deadlines.count - 1) * schedule.server_period;
        tape.deadlines.resize(plan.deadlines.count);
        for (int t = 0; t < plan.deadlines.count; ++t)
            tape.deadlines[t] = schedule.server_phase + t * schedule.server_period;
        plan.deadlines.first = 0;
        tape.frames.clear();
        constexpr Time tick = 50'000'000;
        for (int p : {0, 1}) {
            auto clock = schedule.client[p];
            Time accumulator = tick;
            const int first = static_cast<int>(tape.frames.size());
            for (Time now = clock.phase; now <= end;) {
                tape.frames.push_back({now, 0, static_cast<int>(std::min<Time>(10, accumulator / tick))});
                accumulator %= tick;
                const Time delta = clock.period + (clock.jitter
                    ? static_cast<Time>(clock.rng.below(2 * clock.jitter + 1)) - clock.jitter : 0);
                accumulator += std::min<Time>(delta, 1'000'000'000);
                now += delta;
            }
            plan.client_frames[p] = {first, static_cast<int>(tape.frames.size()) - first};
        }
        a.frame_at = {};
        a.server_at = a.impulse_at = 0;
        a.lane_due = {};
        a.delay_at = {};
        a.sequence = a.now = a.logical_tick = 0;
        a.client_phase = 2;
        a.transit.clear();
        a.server_inbox.clear();
        for (auto& inbox : a.client_inbox) inbox.clear();
        link_random[i] = link;
        tape.terrain.assign(terrain.begin(), terrain.end());
        initialize(i, state, plan, seed, a.combat, &link_random[i], tape.terrain);
        std::copy_n(caps, 2, a.cps);
    }

    void record(const Arena& a, Time time, const Transit& entry, int stage, bool log) {
        if (log) trace.push_back({time, entry.sequence, entry.packet, stage, static_cast<int>(&a - arenas.data()), a.state});
    }

    void queue(Arena& a, Time time, Time due, const Packet& packet, bool log) {
        a.transit.push_back({due, a.sequence++, packet});
        record(a, time, a.transit.back(), Generated, log);
        std::push_heap(a.transit.begin(), a.transit.end(), later);
    }

    void send(Arena& a, Time now, const Packet& packet, const Time* delays, bool log) {
        const int player = packet.player;
        const auto span = a.plan.outbound_delays[player];
        const Time delay = span.count ? sample(span, a.delay_at[player], delays, 0)
                                      : link_delay(a, player, 0);
        const auto due = a.lane_due[player] = std::max(now + delay, a.lane_due[player]);
        queue(a, now, due, packet, log);
    }

    static Time sample(Span span, int& at, const Time* delays, Time fallback) {
        if (!span.count) return fallback;
        if (at == span.count) throw std::out_of_range("packet delay tape exhausted");
        return delays[span.first + at++];
    }

    static Time link_delay(Arena& a, int player, int kind) {
        const Time base = kind == 0 ? a.plan.outbound[player] : a.plan.inbound[player];
        const Time jitter = a.jitter[player][kind != 0];
        if (!jitter) return base;
        const Time draw = a.link_rng->lane[player][kind].below(2 * jitter + 1);
        return std::max<Time>(0, base + draw - jitter);
    }

    void inbound(Arena& a, Time now, const Packet& packet, const Time* delays, bool log) {
        const int player = packet.player;
        auto& lane = a.tracking[player];
        const auto swing = a.plan.swing_delays[player];
        const auto delay = packet.type == RemoteSwing && swing.count
            ? sample(swing, lane.swing_delay_at, delays, a.plan.inbound[player])
            : a.plan.inbound_delays[player].count
                ? sample(a.plan.inbound_delays[player], lane.delay_at, delays, 0)
                : link_delay(a, player, packet.type == RemoteSwing ? 2 : 1);
        lane.due = std::max(now + delay, lane.due);
        queue(a, now, lane.due, packet, log);
    }

    void deliver(Arena& a, Time now, bool log) {
        while (!a.transit.empty() && a.transit.front().due == now) {
            std::pop_heap(a.transit.begin(), a.transit.end(), later);
            const auto entry = a.transit.back();
            a.transit.pop_back();
            if (inbound_kind(entry.packet.type)) a.client_inbox[entry.packet.player].push_back(entry);
            else a.server_inbox.push_back(entry);
            record(a, now, entry, Delivered, log);
        }
    }

    void move_client(Arena& a, int player, const Command& cmd, Time now, const Time* delays, bool log) {
        auto& state = a.state.local[player];
        auto* combat = a.combat ? &a.combat->side[player] : nullptr;
        auto& sent_sprint = a.tracking[player].sent_sprint;
        const bool old_sprint = sent_sprint;
        const bool old_sneak = combat ? combat->sent_sneak : state.sneaking;
        const double height = state.position[1];
        state = travel(state, cmd, a.terrain);
        if (state.sprinting() != old_sprint) {
            send(a, now, {.type=SprintFlag, .player=player, .flag=state.sprinting()}, delays, log);
        }
        if (state.sneaking != old_sneak) send(a, now, {.type=SneakFlag, .player=player, .flag=state.sneaking}, delays, log);
        sent_sprint = state.sprinting();
        if (combat) {
            combat->sent_sprint = sent_sprint;
            combat->sent_sneak = state.sneaking;
            if (state.grounded) combat->fall = 0.;
            else if (combat->fall >= 0.) {
                combat->fall = static_cast<float>(combat->fall + std::max(0., height - state.position[1]));
            }
        }
        auto& last = a.reporter[player];
        const auto& p = state.position;
        const double dx = p[0] - last.feet[0], dy = p[1] - last.feet[1], dz = p[2] - last.feet[2];
        const bool moving = dx*dx + dy*dy + dz*dz > 0.0009 || last.ticks >= 20;
        const float yaw = static_cast<float>(cmd.yaw), pitch = static_cast<float>(cmd.pitch);
        const bool rotating = yaw != last.yaw || pitch != last.pitch;
        if (moving) last.feet = p;
        if (rotating) { last.yaw = yaw; last.pitch = pitch; }
        last.ticks = moving ? 0 : last.ticks + 1;
        const Packet packet{moving ? p : Vec{}, rotating ? yaw : 0.f, rotating ? pitch : 0.f,
                            Move, player, state.grounded, moving, rotating, 0};
        send(a, now, packet, delays, log);
        record(a, now, {-1, -1, packet}, ClientTick, log);
    }

    void track_server(Arena& a, int player, Time now, const Time* delays, bool log) {
        auto& source = a.tracking[player];
        const int receiver = 1 - player;
        const auto send_inbound = [&](const Packet& packet) { inbound(a, now, packet, delays, log); };
        const auto own_updates = [&] {
            if (source.metadata_dirty)
                send_inbound({.type=OwnSprintFlag, .player=player, .flag=a.state.server[player].sprinting});
            if (source.speed_dirty)
                send_inbound({.type=OwnSprintSpeed, .player=player, .flag=a.state.server[player].sprinting});
            source.metadata_dirty = source.speed_dirty = false;
        };
        source.sender.tick(a.body(player), source.dirty, source.metadata_dirty,
            [&](const swordbot::Pose& p) {
                send_inbound({{static_cast<double>(p.coordinates[0]), static_cast<double>(p.coordinates[1]),
                               static_cast<double>(p.coordinates[2])}, static_cast<float>(p.look[0]),
                              static_cast<float>(p.look[1]), TrackerPose, receiver, p.grounded,
                              p.absolute, p.has_look, 0});
            },
            [&](bool sprint, bool sneak, int weapon, int block) {
                send_inbound({.type=TrackerFlags, .player=receiver, .flag=sprint | (sneak << 1) | (block << 2) | (weapon << 3)});
            },
            [&] { own_updates(); },
            [&](int head) {
                send_inbound({.yaw=static_cast<float>(head), .type=TrackerHead, .player=receiver});
            });
        source.dirty = false;
    }

    void attack(Arena& a, const Transit& entry, Time now, const Time* delays, bool log) {
        const int player = entry.packet.player, target = 1 - player;
        auto& source = a.state.server[player];
        auto& victim = a.state.server[target];
        auto& source_combat = a.combat->side[player];
        auto& target_combat = a.combat->side[target];
        const double dx = source.feet[0] - victim.feet[0], dy = source.feet[1] - victim.feet[1];
        const double dz = source.feet[2] - victim.feet[2];
        double reach_squared = 36.;
        if (a.terrain.enabled) {
            const auto eyes = [](const Server& p) {
                return Vec{p.feet[0], p.feet[1] + (p.sneaking ? 1.62f-.08f : 1.62f), p.feet[2]};
            };
            if (swordbot::trace_blocks(eyes(source), eyes(victim), {}, &a.terrain).kind == swordbot::Block)
                reach_squared = 9.;
        }
        const bool admitted = source_combat.damage.health > 0 && dx*dx + dy*dy + dz*dz < reach_squared;
        const int sharpness = source_combat.held_server() == source_combat.enchanted_weapon ? source_combat.sharpness : 0;
        const auto hit = swordbot::damage(target_combat.damage, admitted, source_combat.attribute,
                                          source.sprinting, source.grounded, source.fall, a.plan.combat_rules, sharpness, &a.combat->protection);
        if (hit.kind != swordbot::Rejected && source_combat.held_server()
                && !a.plan.combat_rules.unbreakable_equipment) {
            const int slot = source_combat.selected;
            source_combat.server_wear[slot] = wear_sword(slot, source_combat.server_wear[slot]);
            source_combat.dirty_slots |= 1u << slot;
        }
        const bool send_velocity = hit.kind == swordbot::Fresh ||
            (hit.kind != swordbot::Rejected && target_combat.fall_velocity_pending);
        Vec wire{};
        if (send_velocity || hit.sprint) {
            a.tracking[target].dirty |= hit.kind == swordbot::Fresh || hit.sprint;
            const auto velocity = swordbot::knockback(source.feet, victim.feet, victim.velocity, source.yaw, hit,
                                                      [&] { return a.combat->random.direction(); }, a.plan.combat_rules);
            if (send_velocity) {
                wire = swordbot::encode_velocity(velocity);
                target_combat.fall_velocity_pending = false;
            } else victim.velocity = velocity;
        }
        if (hit.sprint) {
            source.velocity[0] *= .6;
            source.velocity[2] *= .6;
            source.sprinting = false;
        }
        record(a, now, {now, entry.sequence, {.feet={hit.incoming, hit.applied, target_combat.damage.health},
            .type=Attack, .player=player, .grounded=admitted, .has_position=hit.critical, .has_look=hit.sprint,
            .flag=hit.kind}}, HitResult, log);
        if (hit.kind == swordbot::Fresh) {
            inbound(a, now, {.type=OwnHurt, .player=target, .flag=target_combat.damage.hurt}, delays, log);
            inbound(a, now, {.type=RemoteHurt, .player=player, .flag=target_combat.damage.hurt}, delays, log);
        }
        if (send_velocity) inbound(a, now, {.feet=wire, .type=Velocity, .player=target}, delays, log);
    }

    void server(Arena& a, Time now, const Time* delays, bool log) {
        for (const auto& entry : a.server_inbox) {
            const auto& packet = entry.packet;
            const int player = packet.player, other = 1 - player;
            auto& state = a.state.server[player];
            auto& neighbor = a.state.server[other];
            auto* c = a.combat ? &a.combat->side[player] : nullptr;
            const bool alive = !c || c->damage.health > 0;
            const bool sprint_before = state.sprinting, sneak_before = state.sneaking;
            if (c) record(a, now, entry, Processed, log);
            if (packet.type == Attack) {
                attack(a, entry, now, delays, log);
            } else if (packet.type == Move) {
                const double fall_distance = state.fall;
                bool fresh_fall = false;
                double health_report = c ? c->damage.health : 0.;
                if (alive && a.plan.tracker) {
                    auto& lane = a.tracking[player];
                    lane.server_head = state.yaw;
                    const auto before = neighbor.velocity;
                    lane.dirty |= handle_move(state, neighbor, packet, a.terrain,
                                             !c || a.combat->side[other].damage.health > 0);
                    a.tracking[other].dirty |= neighbor.velocity != before;
                } else if (alive) {
                    handle_move(state, neighbor, packet, a.terrain);
                }
                if (c && alive) {
                    c->server_arm.tick();
                    c->damage.hurt = std::max(0, c->damage.hurt - 1);
                    if (c->active >= 0 && c->active != c->held_server()) {
                        c->active = -1;
                        c->damage.blocking = false;
                    }
                    c->visible = c->held_server();
                    c->attribute = swordbot::weapon_damage(c->held_server());
                    if (packet.grounded && fall_distance > 3. &&
                        swordbot::fall_landing(c->damage, fall_distance, a.combat->protection) == swordbot::Fresh) {
                        fresh_fall = c->fall_velocity_pending = true;
                    }
                    if (a.terrain.enabled && state.feet[1] < a.plan.void_y) {
                        c->damage.health = health_report = 0.;
                        a.combat->voided = true;
                    }
                }
                if (c && health_report != c->sent_health) {
                    c->sent_health = health_report;
                    inbound(a, now, {.feet={c->sent_health, 0, 0}, .type=Health, .player=player}, delays, log);
                }
                if (c && fresh_fall) {
                    inbound(a, now, {.type=OwnHurt, .player=player, .flag=c->damage.hurt}, delays, log);
                    inbound(a, now, {.type=RemoteHurt, .player=other, .flag=c->damage.hurt}, delays, log);
                }
            } else if (alive) {
                if (packet.type == SprintFlag) state.sprinting = packet.flag;
                else if (packet.type == SneakFlag) state.sneaking = packet.flag;
                else if (packet.type == Swing && c->server_arm.swing())
                    inbound(a, now, {.type=RemoteSwing, .player=other}, delays, log);
                else if (packet.type == Select) c->selected = packet.flag;
                else if (packet.type == SwordUse && (!packet.flag || c->held_server())) {
                    c->damage.blocking = packet.flag;
                    c->active = c->damage.blocking ? c->selected : -1;
                }
            }
            auto& lane = a.tracking[player];
            const bool sprint_changed = sprint_before != bool(state.sprinting);
            lane.metadata_dirty |= sprint_changed || sneak_before != bool(state.sneaking);
            lane.speed_dirty |= sprint_changed || (alive && packet.type == SprintFlag && packet.flag);
            if (!c) record(a, now, entry, Processed, log);
        }
        a.server_inbox.clear();
        if (a.combat) {
            auto& combat = *a.combat;
            for (auto& c : combat.side) c.damage.resistance = std::max(0, c.damage.resistance - 1);
            const bool first = combat.side[0].damage.health <= 0, second = combat.side[1].damage.health <= 0;
            if (first || second) {
                combat.outcome = a.terrain.enabled && first && second ? -4 : int(first);
                combat.end_reason = combat.voided ? 2 : 1;
            } else if (a.server_at + 1 == a.plan.deadlines.count && a.plan.deadline_kind) {
                combat.outcome = a.plan.deadline_kind == 2 ? -3 : -1;
                combat.end_reason = a.plan.deadline_kind == 2 ? 4 : 3;
            }
        }
        if (a.combat) for (const int player : {a.plan.first_player, 1 - a.plan.first_player}) {
            auto& c = a.combat->side[player];
            if (!c.dirty_slots) continue;
            for (int slot = 1; slot < int(sword_durability.size()); ++slot) {
                if (c.dirty_slots & (1u << slot))
                    inbound(a, now, {.feet={double(c.server_wear[slot]), 0, 0},
                                     .type=ReplaceStack, .player=player, .flag=slot}, delays, log);
            }
            c.dirty_slots = 0;
        }
        for (const int player : {a.plan.first_player, 1 - a.plan.first_player}) {
            if (a.plan.tracker) track_server(a, player, now, delays, log);
            if (a.combat && a.combat->side[player].fall_velocity_pending) {
                const auto wire = swordbot::encode_velocity(a.state.server[player].velocity);
                inbound(a, now, {.feet=wire, .type=Velocity, .player=player}, delays, log);
                a.combat->side[player].fall_velocity_pending = false;
            }
        }
        record(a, now, {-1, -1, {}}, ServerTick, log);
        deliver(a, now, log);
    }

    void apply(Arena& a, int player, const Packet& packet) {
        auto& lane = a.tracking[player];
        auto* c = a.combat ? &a.combat->side[player] : nullptr;
        if (packet.type == Velocity) {
            const auto& w = packet.feet;
            const Vec v{w[0] / 8000., w[1] / 8000., w[2] / 8000.};
            a.state.local[player].velocity = v;
            if (c) {
                c->velocity = v;
                c->velocity_at = a.now;
                ++c->velocity_total;
            }
        } else if (packet.type == OwnSprintFlag) {
            auto& m = a.state.local[player];
            if (m.air_sprinting < 0) m.air_sprinting = m.sprinting();
            if (m.sprint_speed < 0) m.sprint_speed = m.sprinting();
            m.sprint_flag = packet.flag;
        } else if (packet.type == OwnSprintSpeed) {
            a.state.local[player].sprint_speed = packet.flag;
        } else {
            apply_tracking(lane.receiver, packet, a.now);
            if (!c) return;
            switch (packet.type) {
                case OwnHurt: c->own_hurt = packet.flag; break;
                case RemoteHurt: c->remote_hurt = packet.flag; break;
                case Health:
                    if (packet.feet[0] < c->health) {
                        c->damage_total += c->health - packet.feet[0];
                        c->damage_at = a.now;
                    }
                    c->health = packet.feet[0];
                    break;
                case RemoteSwing:
                    c->remote_arm.swing();
                    c->swing_at = a.now;
                    ++c->swing_total;
                    break;
                case TrackerFlags:
                    c->remote_weapon = packet.flag >> 3;
                    c->pending_block = bool(packet.flag & 4);
                    break;
                case ReplaceStack:
                    if (packet.flag) c->local_wear[packet.flag] = int(packet.feet[0]);
                    if (!packet.flag || packet.flag == c->own_weapon) c->replaced |= c->blocking;
                    break;
            }
        }
    }

    const Frame* upcoming(const Arena& a, const Frame* frames, int player) const {
        const auto span = a.plan.client_frames[player];
        return a.frame_at[player] < span.count ? &frames[span.first + a.frame_at[player]] : nullptr;
    }

    void begin_time(Arena& a, const Frame* frames, const Impulse* impulses, Time deadline, bool log) {
        Time now = deadline;
        for (int p = 0; p < 2; ++p) {
            if (const auto* frame = upcoming(a, frames, p)) now = std::min(now, frame->time);
        }
        if (!a.transit.empty()) now = std::min(now, a.transit.front().due);
        if (a.impulse_at < a.plan.impulses.count) {
            const Impulse* impulse = &impulses[a.plan.impulses.first + a.impulse_at];
            now = std::min(now, impulse->arrival);
            while (impulse->arrival == now) {
                const Vec wire{static_cast<double>(impulse->wire[0]), static_cast<double>(impulse->wire[1]),
                               static_cast<double>(impulse->wire[2])};
                queue(a, now, now, {.feet=wire, .type=impulse->replacement ? ReplaceStack : Velocity,
                                    .player=impulse->player}, log);
                if (++a.impulse_at == a.plan.impulses.count) break;
                ++impulse;
            }
        }
        deliver(a, now, log);
        a.now = now;
        a.client_phase = 0;
    }

    int player_at(const Arena& a) const {
        return a.client_phase == 0 ? a.plan.first_player : 1 - a.plan.first_player;
    }

    bool seek_input(Arena& a, const Frame* frames, const Time* deadlines, const Impulse* impulses,
                    const Time* delays, bool log) {
        const Time deadline = deadlines[a.plan.deadlines.first + a.server_at];
        for (;;) {
            if (a.client_phase == 2) begin_time(a, frames, impulses, deadline, log);
            while (a.client_phase < 2) {
                const int player = player_at(a);
                const auto* frame = upcoming(a, frames, player);
                if (frame && frame->time == a.now) {
                    if (!a.logical_tick) {
                        for (const auto& entry : a.client_inbox[player]) {
                            apply(a, player, entry.packet);
                            record(a, a.now, entry, Applied, log);
                        }
                        a.client_inbox[player].clear();
                    }
                    if (a.logical_tick < frame->count) {
                        return true;
                    }
                    ++a.frame_at[player];
                }
                ++a.client_phase;
                a.logical_tick = 0;
            }
            deliver(a, a.now, log);
            if (a.now == deadline) {
                server(a, a.now, delays, log);
                ++a.server_at;
                return false;
            }
        }
    }

    int action_index(const Arena& a, const Frame* frames) const {
        return upcoming(a, frames, player_at(a))->first + a.logical_tick;
    }

    void tick_remote(Arena& a, int player) {
        if (a.plan.tracker) a.tracking[player].receiver.tick();
        if (a.combat) {
            auto& c = a.combat->side[player];
            c.remote_blocking = c.pending_block;
            c.remote_hurt = std::max(0, c.remote_hurt - 1);
            c.remote_arm.tick();
        }
    }

    void dispatch(Arena& a, int player, int pick, Command& cmd, const Time* delays, bool log) {
        auto& c = a.combat->side[player];
        const int weapon = cmd.selection < 0 ? c.own_weapon : cmd.selection;
        const bool continuing = c.blocking && weapon == c.own_weapon && !c.replaced;
        const bool active = c.blocking;
        const bool sword = weapon != 0 && c.local_wear[weapon] >= 0;
        const auto packet = [&](int type, int flag = 0) { send(a, a.now, {.type=type, .player=player, .flag=flag}, delays, log); };
        const auto sync = [&](int slot) {
            if (slot != c.sent_weapon) {
                packet(Select, slot);
                c.sent_weapon = slot;
            }
        };
        sync(c.own_weapon);
        c.own_weapon = weapon;

        int starts = 0;
        bool released = false;
        if (cmd.right_presses >= 0) {
            const auto use = swordbot::use_input(c.right_delay, active, continuing, sword,
                                                cmd.right_presses, cmd.right_held);
            c.blocking = use.blocking;
            c.right_delay = use.delay;
            starts = use.starts;
            released = use.released;
        } else {
            c.right_delay = std::max(0, c.right_delay - 1);
            const bool hold = cmd.keys & Use;
            const bool release = cmd.release < 0 ? !hold : cmd.release;
            c.blocking = active ? continuing && !release : sword && hold;
            starts = c.blocking && !active;
            released = active && release;
        }
        c.own_hurt = std::max(0, c.own_hurt - 1);
        c.replaced = false;
        const auto clicks = swordbot::click_input(c.miss, pick, cmd.attack, cmd.held, active);
        c.miss = clicks.miss;
        if (released) { sync(weapon); packet(SwordUse); }
        for (int i = 0; i < clicks.swings; ++i) {
            packet(Swing);
            if (i >= clicks.attacks) continue;
            sync(weapon);
            packet(Attack);
            if (sword && !a.plan.combat_rules.unbreakable_equipment) {
                c.local_wear[weapon] = wear_sword(weapon, c.local_wear[weapon]);
                if (c.local_wear[weapon] < 0) {
                    c.blocking = false;
                    starts = 0;
                }
            }
            auto& m = a.state.local[player];
            if (m.sprinting()) {
                m.velocity[0] *= .6;
                m.velocity[2] *= .6;
                m.sprint_ticks = 0;
                m.sprint_flag = m.sprint_speed = -1;
                if (m.air_sprinting < 0) m.air_sprinting = 1;
            }
        }
        for (int i = 0; i < starts; ++i) { sync(weapon); packet(SwordUse, 1); }
        if (a.plan.combat_rules.synchronize_blocking && active && !c.blocking && !released) {
            sync(weapon);
            packet(SwordUse);
        }
        cmd.keys = (cmd.keys & ~Use) | (c.blocking ? Use : 0);
    }

    void accept(Arena& a, const Command& command, const Time* delays, bool log) {
        const int player = player_at(a);
        auto& lane = a.tracking[player];
        if (a.combat && a.combat->side[player].health <= 0) {
            tick_remote(a, player);
            ++a.logical_tick;
            return;
        }
        if (a.plan.tracker) {
            const auto& motion = a.state.local[player];
            const auto& feet = lane.receiver.view.feet;
            constexpr double radius = 0.6f / 2.;
            const float eye = motion.sneaking ? 1.62f - 0.08f : 1.62f;
            const auto& p = motion.position;
            lane.cached_pick = swordbot::pick({{p[0], p[1] + eye, p[2]},
                {feet[0]-radius, feet[1], feet[2]-radius}, {feet[0]+radius, feet[1]+1.8f, feet[2]+radius},
                a.plan.tracker == HeadYaw ? lane.yaw : command.yaw, command.pitch, a.plan.floor, 1, 1},
                a.terrain.enabled ? &a.terrain : nullptr);
            const auto& pick = lane.cached_pick;
            record(a, a.now, {-1, -1, {.feet=pick.point, .player=player, .has_position=pick.has_point,
                                      .flag=pick.kind}}, TargetPick, log);
            lane.previous = feet;
            lane.has_previous = true;
            lane.yaw = command.yaw;
            lane.pitch = command.pitch;
        }
        auto travel_command = command;
        if (a.combat) dispatch(a, player, lane.cached_pick.kind, travel_command, delays, log);
        move_client(a, player, travel_command, a.now, delays, log);
        tick_remote(a, player);
        ++a.logical_tick;
    }

    void step(Arena& a, const Frame* frames, const Command* commands, const Time* deadlines,
              const Impulse* impulses, const Time* delays, bool log) {
        while (seek_input(a, frames, deadlines, impulses, delays, log)) {
            accept(a, commands[action_index(a, frames)], delays, log);
        }
    }

    static Spatial spatial_row(const TrackingLane& lane, const Motion& local) {
        const auto& view = lane.receiver.view;
        const auto& p = local.position;
        const auto& v = local.velocity;
        const auto prior = lane.has_previous ? lane.previous : view.feet;
        const double input[]{view.feet[0]-p[0], view.feet[1]-p[1], view.feet[2]-p[2],
            v[0], v[1], v[2], view.feet[0]-prior[0], view.feet[1]-prior[1], view.feet[2]-prior[2],
            lane.yaw, view.yaw, view.head};
        Spatial row;
        swordbot_combat_spatial_v2(input, row.data(), 1);
        return row;
    }

    void observe_legacy(Arena& a, int player) {
        auto& history = a.policy->legacy[player];
        const auto& c = a.combat->side[player];
        const auto& lane = a.tracking[player];
        const auto& view = lane.receiver.view;
        const auto& m = a.state.local[player];
        const auto& v = m.velocity;
        const auto& pos = m.position;
        const auto dx = view.feet[0]-pos[0], dy = view.feet[1]-pos[1], dz = view.feet[2]-pos[2];
        const auto ddx = history.valid ? dx-history.relative[0] : 0.;
        const auto ddy = history.valid ? dy-history.relative[1] : 0.;
        const auto ddz = history.valid ? dz-history.relative[2] : 0.;
        constexpr auto rad = std::numbers::pi / 180.;
        const auto sn = std::sin(lane.yaw*rad), cs = std::cos(lane.yaw*rad);
        const auto body = (view.yaw-lane.yaw)*rad;
        const auto distance = std::hypot(dx, dz);
        const auto error = std::atan2(-dx, dz) - lane.yaw*rad;
        const auto eye = pos[1] + (m.sneaking ? 1.62f-.08f : 1.62f);
        const auto aim_y = std::clamp(eye, view.feet[1]+.4, view.feet[1]+1.5);
        const auto pitch = -std::atan2(aim_y-eye, distance)/rad - lane.pitch;
        for (double x : {distance/4, std::sin(error), std::cos(error), pitch/45,
                         (dx*cs+dz*sn)/4, dy/2, (dz*cs-dx*sn)/4, v[0]*cs+v[2]*sn, v[1], v[2]*cs-v[0]*sn,
                         ddx*cs+ddz*sn, ddy, ddz*cs-ddx*sn, c.health/20, c.own_hurt/10.,
                         double(m.grounded), double(m.sprinting()), lane.pitch/90,
                         c.remote_hurt/10., double(view.grounded), double(view.sprinting),
                         std::sin(body), std::cos(body)}) legacy.push_back(std::clamp(x, -2., 2.));
        legacy.insert(legacy.end(), history.recent.begin(), history.recent.end());
        const auto gear = [&](int slot, int weapon, bool sneak, bool block) {
            const auto& armor = a.policy->armor[slot];
            legacy.push_back(armor[0] >= 0);
            for (int w = 0; w < 6; ++w) legacy.push_back(w == weapon);
            for (int piece : armor) for (int k = 0; k < 5; ++k) legacy.push_back(armor[0] >= 0 && k == piece);
            legacy.push_back(sneak);
            legacy.push_back(block);
        };
        gear(player, c.held_local(), m.sneaking, c.blocking);
        gear(1-player, c.remote_weapon, view.sneaking, c.remote_blocking);
        legacy.insert(legacy.end(), history.expanded.begin(), history.expanded.end());
        legacy.insert(legacy.end(), history.older.begin(), history.older.end());
        legacy.push_back(0.);
        const auto other = a.combat->side[1-player].damage.health;
        critic.push_back(other/20);
        critic.push_back((c.damage.health-other)/20);
        critic.push_back((360-a.server_at)/360.);
    }

    void observe(Arena& a, int player) {
        auto& history = a.policy->lane[player];
        const auto& c = a.combat->side[player];
        const auto& lane = a.tracking[player];
        const auto& view = lane.receiver.view;
        const auto& m = a.state.local[player];
        const auto pose = spatial_row(lane, m);
        const double eye = m.position[1] + (m.sneaking ? 1.62f - .08f : 1.62f);
        const double aim_y = std::clamp(eye, view.feet[1] + .4, view.feet[1] + 1.5);
        const double aim = -std::atan2(aim_y - eye, pose[0] * 4) * (180. / std::numbers::pi) - lane.pitch;
        history.expire(a.now);
        const int cps = a.cps[player];
        const int remaining = cps ? cps - static_cast<int>(history.clicks.size()) : 0;
        for (int i = 0; i <= spec.attacks; ++i) masks.push_back(!cps || i <= remaining);

        const auto offset = observations.size();
        observations.resize(offset + spec.width(), 0.f);
        auto* row = observations.data() + offset;
        row = std::copy(pose.begin(), pose.end(), row);
        const auto add = [&](double value) { *row++ = static_cast<float>(value); };
        const auto fields = [&](auto... value) { (add(value), ...); };
        const auto age = [&](Time timestamp) {
            fields(timestamp >= 0, timestamp < 0 ? 0. : (a.now - timestamp) / double(swordbot::second));
        };
        fields(lane.has_previous, true, lane.pitch/90, view.pitch/90, aim/90, c.health/20,
               c.own_hurt/10., c.remote_hurt/10., m.grounded, view.grounded, m.sprinting(), view.sprinting,
               m.sneaking, view.sneaking, c.blocking, c.remote_blocking, m.jump_ticks/10.,
               m.grounded && m.jump_ticks <= 1, std::max(0., c.fall), c.fall >= 0., c.miss/10., c.right_delay/4.);
        const bool swing = c.remote_arm.frame >= -1;
        fields(swing, swing ? c.remote_arm.frame/6. : 0., c.swing_total - history.swing_sample);
        age(c.swing_at);
        add((c.damage_total - history.damage_sample)/20);
        age(c.damage_at);
        add(c.velocity_total - history.velocity_sample);
        age(c.velocity_at);
        row = std::copy(c.velocity.begin(), c.velocity.end(), row);
        age(view.pose_at);
        for (const double ms : a.policy->latency_ms[player]) fields(ms >= 0, std::max(0., ms)/1000.);
        const double refill = history.clicks.empty() ? 0.
            : (swordbot::second - (a.now - history.clicks.front())) / double(swordbot::second);
        fields(cps != 0, remaining, refill, cps, spec.attacks);
        const auto equipment = [&](int slot, int weapon) {
            const auto& armor = a.policy->armor[slot];
            add(armor[0] >= 0);
            for (int w = 0; w < 6; ++w) add(w == weapon);
            for (const int material : armor) {
                for (int k = 0; k < 5; ++k) add(k == material);
            }
        };
        equipment(player, c.held_local());
        equipment(1 - player, c.remote_weapon);
        history.write_history(row, a.now);

    }

    void consume_observation(Arena& a, int player) {
        auto& history = a.policy->lane[player];
        const auto& c = a.combat->side[player];
        const auto& pos = a.state.local[player].position;
        const auto& feet = a.tracking[player].receiver.view.feet;
        auto& old = a.policy->legacy[player];
        old.relative = {feet[0]-pos[0], feet[1]-pos[1], feet[2]-pos[2]};
        old.valid = true;
        history.swing_sample = c.swing_total;
        history.damage_sample = c.damage_total;
        history.velocity_sample = c.velocity_total;
    }

    void legacy_action(const Request& r, const swordbot::Choices& choices, const Time* delays, bool log) {
        auto& a = arenas[r.arena];
        const auto& rotation = a.tracking[r.player];
        const auto& [yaw, pitch, forward, strafe, jump, sprint, attack, sneak, right] = choices;
        const int yaw_count = swordbot::legacy_yaw[yaw], pitch_count = swordbot::legacy_pitch[pitch];
        const double y = static_cast<float>(rotation.yaw + yaw_count * .15);
        const double p = std::clamp<double>(static_cast<float>(rotation.pitch + pitch_count * .15), -90., 90.);
        const int keys = (forward == 1 ? Forward : forward == 2 ? Back : 0)
                       | (strafe == 1 ? Right : strafe == 2 ? Left : 0)
                       | (jump ? Jump : 0) | (sprint ? Sprint : 0) | (sneak ? Sneak : 0);
        a.policy->legacy[r.player].record(choices, yaw_count, pitch_count);
        accept(a, {y, p, keys, attack, 0, -1, right >= 2, right == 1 || right == 2, -1}, delays, log);
    }

    void policy_action(std::size_t i, const swordbot::Choices& choices, const Time* delays, bool log) {
        const auto& r = requests[i];
        auto& a = arenas[r.arena];
        auto& lane = a.policy->lane[r.player];
        const auto& rotation = a.tracking[r.player];
        const auto& [yaw, pitch, forward, strafe, jump, sprint, attack, sneak, right] = choices;
        const double y = static_cast<float>(rotation.yaw + swordbot::yaw_counts[yaw] * .15);
        const double p = std::clamp<double>(static_cast<float>(rotation.pitch + swordbot::pitch_counts[pitch] * .15),
                                            -90., 90.);
        const int keys = (forward == 1 ? Forward : forward == 2 ? Back : 0)
                       | (strafe == 1 ? Right : strafe == 2 ? Left : 0)
                       | (jump ? Jump : 0) | (sprint ? Sprint : 0) | (sneak ? Sneak : 0);
        const int press = right >= 2, held = right == 1 || right == 2;
        a.policy->legacy[r.player].record(choices, swordbot::yaw_counts[yaw], swordbot::pitch_counts[pitch]);
        lane.store(observations.data() + i * spec.width(), choices, press, held, p - rotation.pitch, a.now);
        if (a.cps[r.player]) for (int j = 0; j < attack; ++j) lane.clicks.push_back(a.now);
        accept(a, {y, p, keys, attack, 0, -1, press, held, -1}, delays, log);
    }

    void decision(Arena& a, int player, std::size_t index, int action, bool pooled) {
        const auto& lane = a.tracking[player];
        const auto& view = lane.receiver.view;
        const auto& local = a.state.local[player];
        requests.push_back({a.now, local, static_cast<int>(&a - arenas.data()), player,
                            action, view, lane.yaw, lane.pitch, lane.has_previous});
        if (pooled) routes.insert(routes.end(), {static_cast<int>(index), player});
        if (spec.attacks) {
            auto& r = requests.back();
            const auto& c = a.combat->side[player];
            r.health = c.health;
            r.head = lane.yaw;
            r.own_weapon = c.held_local();
            r.remote_weapon = c.remote_weapon;
            r.own_hurt = c.own_hurt;
            r.remote_hurt = c.remote_hurt;
            r.blocking = c.blocking;
            r.remote_blocking = c.remote_blocking;
            r.miss = c.miss;
            r.right_delay = c.right_delay;
            r.sent_sprint = c.sent_sprint;
            r.sent_sneak = c.sent_sneak;
            r.replaced = c.replaced;
            observe(a, player);
            observe_legacy(a, player);
        }
        else if (spatial.capacity()) spatial.push_back(a.plan.tracker ? spatial_row(lane, local) : Spatial{});
    }

    void ready(const Frame* frames, const Time* deadlines, const Impulse* impulses, const Time* delays,
               int server_limit, bool log, const std::uint8_t* active, const int* seats = nullptr) {
        for (std::size_t index = 0; index < arenas.size(); ++index) {
            if (active && !active[index]) continue;
            auto& a = arenas[index];
            const auto& tape = clocks.empty() ? nullptr : &clocks[index];
            const auto* arena_frames = tape && !tape->deadlines.empty() ? tape->frames.data() : frames;
            const auto* arena_deadlines = tape && !tape->deadlines.empty() ? tape->deadlines.data() : deadlines;
            while (a.running() && a.server_at < std::min(server_limit, a.plan.deadlines.count)) {
                if (!seek_input(a, arena_frames, arena_deadlines, impulses, delays, log)) continue;
                const int player = player_at(a);
                decision(a, player, index, action_index(a, arena_frames), active != nullptr);
                break;
            }
            if (seats && a.combat->outcome == -3)
                decision(a, seats[index], index, -1, true);
        }
    }

};
}

extern "C" {
int swordbot_wave_abi() { return 12; }

// Isolated recorded-boundary probes. These call the same kernels as the
// free-running wave and never feed observations into it.
swordbot::AttackInput swordbot_replay_click(int miss, int pick, int queued, int held, int active) {
    return swordbot::click_input(miss, pick, queued, held, active);
}

swordbot::UseInput swordbot_replay_use(int delay, int active, int continuing, int sword, int presses, int held) {
    return swordbot::use_input(delay, active, continuing, sword, presses, held);
}

void swordbot_replay_travel(Motion* motion, const Command* command, double floor, double slipperiness) {
    *motion = travel(*motion, *command, {false, {}, floor, slipperiness});
}

void swordbot_replay_melee(const Server* source, const Server* target, double attribute, int pvp,
                           swordbot::Damage* damage, Vec* vector, swordbot::Hit* output) {
    const auto hit = *output = swordbot::damage(*damage, pvp != 0, attribute, source->sprinting, source->grounded, source->fall);
    *vector = target->velocity;
    if (hit.kind == swordbot::Fresh || hit.sprint) {
        *vector = swordbot::knockback(source->feet, target->feet, target->velocity, source->yaw, hit,
                                     [] { return std::array{1., 0.}; });
        if (hit.kind == swordbot::Fresh) *vector = swordbot::encode_velocity(*vector);
    }
}

// Arrival-to-view diagnostic replay. The caller supplies a settled initial view
// and one frame per logical interpolation step, with its ordered receipts.
void swordbot_replay_remote(const swordbot::RemoteView* initial, const Packet* packets, const Frame* frames,
                            std::size_t count, swordbot::RemoteView* output) {
    swordbot::Remote receiver;
    receiver.wire = swordbot::wire_position(initial->feet);
    receiver.view = *initial;
    receiver.view.feet = swordbot::decode_position(receiver.wire);
    for (std::size_t i = 0; i < count; ++i) {
        for (int j = 0; j < frames[i].count; ++j) {
            apply_tracking(receiver, packets[frames[i].first + j], frames[i].time);
        }
        receiver.tick();
        output[i] = receiver.view;
    }
}

Wave* swordbot_wave_new(const State* states, const Plan* plans, const CombatSeed* seeds, const LinkRandom* links, swordbot::V2Spec spec, std::size_t size,
         const swordbot::BlockVolume* tiles, std::size_t tile_count) {
    try { return new Wave(states, plans, seeds, links, spec, size, tiles, tile_count); } catch (...) { return nullptr; }
}
void swordbot_wave_delete(Wave* wave) { delete wave; }
std::int64_t swordbot_wave_advance(Wave* wave, const Frame* frames, const Command* commands,
                                  const Time* deadlines, const Impulse* impulses, const Time* delays,
                                  int waves, int log) {
    try {
        if (!wave->requests.empty() || wave->spec.attacks) return -2;
        wave->trace.clear();
        std::int64_t count = 0;
        for (int w = 0; w < waves; ++w) {
            for (auto& arena : wave->arenas) {
                if (!arena.running() || arena.server_at == arena.plan.deadlines.count) continue;
                wave->step(arena, frames, commands, deadlines, impulses, delays, log != 0);
                ++count;
            }
        }
        return count;
    } catch (...) { return -1; }
}
std::int64_t swordbot_wave_ready(Wave* wave, const Frame* frames, const Time* deadlines, const Impulse* impulses,
                                const Time* delays, int server_limit, int log, const Request** output,
                                const Spatial** features, const float** observation, const std::uint8_t** mask) {
    try {
        if (!wave->requests.empty()) return -2;
        wave->trace.clear();
        wave->spatial.clear();
        wave->observations.clear();
        wave->legacy.clear();
        wave->critic.clear();
        wave->masks.clear();
        wave->ready(frames, deadlines, impulses, delays, server_limit, log != 0, nullptr);
        *features = wave->spatial.empty() ? nullptr : wave->spatial.data();
        *output = wave->requests.data();
        *observation = wave->observations.data();
        *mask = wave->masks.data();
        return static_cast<std::int64_t>(wave->requests.size());
    } catch (...) { return -1; }
}
int swordbot_wave_reset_slots(Wave* wave, const int* slots, const State* states, const Plan* plans,
                              const CombatSeed* seeds, const LinkRandom* links, const PoolSchedule* clocks,
                              const int* caps, std::size_t count, const swordbot::BlockVolume* tiles, std::size_t tile_count) {
    if (!wave->requests.empty() || !wave->spec.attacks || wave->link_random.empty()) return 0;
    for (std::size_t j = 0; j < count; ++j) {
        const int i = slots[j];
        const auto& plan = plans[j];
        if (i < 0 || static_cast<std::size_t>(i) >= wave->arenas.size() || !wave->arenas[i].combat ||
            !plan.combat || plan.impulses.count || plan.deadlines.count <= 0 ||
            plan.platforms.first < 0 || plan.platforms.count < 0 ||
            static_cast<std::size_t>(plan.platforms.first) + plan.platforms.count > tile_count ||
            caps[2*j] <= 0 || caps[2*j+1] <= 0) return 0;
        const auto& clock = clocks[j];
        if (clock.server_phase < 0 || clock.server_period <= 0) return 0;
        for (int p : {0, 1}) {
            const auto& client = clock.client[p];
            if (plan.outbound_delays[p].count || plan.inbound_delays[p].count || plan.swing_delays[p].count ||
                client.phase < 0 || client.period <= client.jitter || client.jitter < 0) return 0;
        }
    }
    try {
        for (std::size_t j = 0; j < count; ++j) {
            const auto& blocks = plans[j].platforms;
            wave->reset(slots[j], states[j], plans[j], seeds[j], links[j], clocks[j], caps + 2*j,
                        std::span(tiles, tile_count).subspan(blocks.first, blocks.count));
        }
        return 1;
    } catch (...) { return -1; }
}

std::int64_t swordbot_wave_ready_pool(Wave* wave, const std::uint8_t* active, const int* seats, const Request** requests, const int** routes,
                                     const float** obs, const std::uint8_t** mask) {
    try {
        if (!wave->requests.empty() || !wave->spec.attacks) return -2;
        wave->observations.clear();
        wave->legacy.clear();
        wave->critic.clear();
        wave->masks.clear();
        wave->routes.clear();
        wave->ready(nullptr, nullptr, nullptr, nullptr, 2147483647, false, active, seats);
        *requests = wave->requests.data();
        *routes = wave->routes.data();
        *obs = wave->observations.data();
        *mask = wave->masks.data();
        return static_cast<std::int64_t>(wave->requests.size());
    } catch (...) { return -1; }
}

// Independent categorical V2 heads. The caller owns the per-duel random streams.
void swordbot_wave_sample(const float* logits, const float* mask, const double* draws, int attacks,
                          std::size_t count, int* picks, float* log_prob) {
    const int sizes[]{std::size(swordbot::yaw_counts), std::size(swordbot::pitch_counts),
                      3, 3, 2, 2, attacks + 1, 2, 4};
    for (std::size_t row = 0; row < count; ++row) {
        double joint = 0.;
        for (int h = 0; h < 9; ++h) {
            const int n = sizes[h];
            const auto valid = [&](int j) { return h != 6 || mask[j] != 0.f; };
            int mode = 0;
            for (int j = 1; j < n; ++j)
                if (valid(j) && logits[j] > logits[mode]) mode = j;
            double mass[std::size(swordbot::yaw_counts)], sum = 0.;
            for (int j = 0; j < n; ++j) {
                sum += valid(j) ? std::exp(double(logits[j]) - logits[mode]) : 0.;
                mass[j] = sum;
            }
            int pick = mode;
            if (draws) {
                const double sample = *draws++ * sum;
                pick = 0;
                while (pick + 1 < n && sample > mass[pick]) ++pick;
                while (!valid(pick)) --pick;
            }
            *picks++ = pick;
            joint += double(logits[pick]) - logits[mode] - std::log(sum);
            logits += n;
        }
        *log_prob++ = static_cast<float>(joint);
        mask += attacks + 1;
    }
}

void swordbot_wave_status(const Wave* wave, int* ticks, int* outcomes) {
    for (const auto& a : wave->arenas) {
        *ticks++ = a.server_at;
        *outcomes++ = a.combat->outcome;
    }
}
bool valid_command(const Command& cmd) {
    return !(std::abs(cmd.yaw) > 1e6 || std::abs(cmd.pitch) > 90 ||
            !std::isfinite(cmd.yaw) || !std::isfinite(cmd.pitch) || (cmd.keys & ~255) ||
            cmd.attack < 0 || cmd.attack > 3 || cmd.held < 0 || cmd.held > 1 ||
            cmd.selection < -1 || cmd.selection > 5 || cmd.right_presses < -1 || cmd.right_presses > 3 ||
            cmd.right_held < 0 || cmd.right_held > 1 || cmd.release < -1 || cmd.release > 1);
}

int swordbot_wave_submit(Wave* wave, const Command* commands, const Time* delays, std::size_t count, int log) {
    if (wave->spec.attacks || count != wave->requests.size() || count == 0) return 0;
    for (std::size_t i = 0; i < count; ++i) {
        const auto& cmd = commands[i];
        if (!valid_command(cmd)) return 0;
    }
    try {
        for (std::size_t i = 0; i < count; ++i) {
            wave->accept(wave->arenas[wave->requests[i].arena], commands[i], delays, log != 0);
        }
        wave->requests.clear();
        return 1;
    } catch (...) { return -1; }
}
static int submit_v2(Wave* wave, const swordbot::Choices* choices, const Command* commands, const std::uint8_t* scripted, const Time* delays,
                            std::size_t count, int log, bool pooled) {
    const int attacks = wave->spec.attacks;
    if (!attacks || count != wave->requests.size() || !count) return 0;
    const int sizes[]{std::size(swordbot::yaw_counts), std::size(swordbot::pitch_counts),
                      3, 3, 2, 2, attacks + 1, 2, 4};
    for (std::size_t i = 0; i < count; ++i) {
        if (pooled && scripted[i] == 2) continue;
        if (pooled && wave->requests[i].action_index == -1) return 0;
        if (pooled && scripted[i] == 3) {
            constexpr int legacy_sizes[]{9, 7, 3, 3, 2, 2, 2, 2, 4};
            for (int j = 0; j < 9; ++j)
                if (choices[i][j] < 0 || choices[i][j] >= legacy_sizes[j]) return 0;
            continue;
        }
        if (scripted && scripted[i]) {
            if (!valid_command(commands[i])) return 0;
            continue;
        }
        for (int j = 0; j < 9; ++j) {
            if (choices[i][j] < 0 || choices[i][j] >= sizes[j]) return 0;
        }
        const auto& r = wave->requests[i];
        const auto& a = wave->arenas[r.arena];
        const auto& history = a.policy->lane[r.player];
        if (a.cps[r.player] && choices[i][6] + history.clicks.size() > static_cast<std::size_t>(a.cps[r.player])) return 0;
    }
    try {
        for (std::size_t i = 0; i < count; ++i) {
            if (pooled && scripted[i] == 2) continue;
            const auto& r = wave->requests[i];
            wave->consume_observation(wave->arenas[r.arena], r.player);
            if (pooled && scripted[i] == 3) wave->legacy_action(r, choices[i], delays, log != 0);
            else if (scripted && scripted[i]) wave->accept(wave->arenas[wave->requests[i].arena], commands[i], delays, log != 0);
            else wave->policy_action(i, choices[i], delays, log != 0);
        }
        wave->requests.clear();
        return 1;
    } catch (...) { return -1; }
}

int swordbot_wave_submit_v2(Wave* wave, const swordbot::Choices* choices, const Command* commands,
                            const std::uint8_t* scripted, const Time* delays, std::size_t count, int log) {
    return submit_v2(wave, choices, commands, scripted, delays, count, log, false);
}
int swordbot_wave_submit_pool(Wave* wave, const swordbot::Choices* choices, const Command* commands,
                              const std::uint8_t* dispatch, std::size_t count) {
    return submit_v2(wave, choices, commands, dispatch, nullptr, count, false, true);
}

void swordbot_wave_ppo_rows(const Wave* wave, const float** legacy, const float** critic) {
    *legacy = wave->legacy.data();
    *critic = wave->critic.data();
}

int swordbot_wave_floor_patch(const Wave* wave, int radius, float* output, std::size_t count) {
    if (radius < 0 || radius > 16 || count != wave->requests.size()) return 0;
    for (const auto& r : wave->requests) {
        const auto& world = wave->arenas[r.arena].terrain;
        const auto& p = r.local.position;
        const double x = std::floor(p[0]), z = std::floor(p[2]);
        auto* row = output;
        *output++ = p[0]-x;
        *output++ = p[2]-z;
        output += 2;
        bool found = false;
        for (int dz = -radius; dz <= radius; ++dz) {
            for (int dx = -radius; dx <= radius; ++dx) {
                const bool solid = world.solid({x+dx, world.height-1., z+dz});
                *output++ = 1.f;
                *output++ = solid;
                found |= solid;
            }
        }
        row[2] = found ? world.height-p[1] : 0.;
        row[3] = found;
    }
    return 1;
}

int swordbot_wave_voxels(const Wave* wave, int radius, float* output, std::size_t count) {
    if (radius < 0 || radius > 8 || count != wave->requests.size()) return 0;
    for (const auto& r : wave->requests) {
        const auto& world = wave->arenas[r.arena].terrain;
        const auto& p = r.local.position;
        const double x = std::floor(p[0]), y = std::floor(p[1]), z = std::floor(p[2]);
        *output++ = p[0]-x;
        *output++ = p[1]-y;
        *output++ = p[2]-z;
        for (int dy = -2; dy <= 2; ++dy)
            for (int dz = -radius; dz <= radius; ++dz)
                for (int dx = -radius; dx <= radius; ++dx) {
                    *output++ = 1.f;
                    *output++ = world.solid({x+dx, y+dy, z+dz});
                }
    }
    return 1;
}

int swordbot_wave_multiscale(const Wave* wave, float* output, std::size_t count) {
    if (count != wave->requests.size()) return 0;
    for (const auto& r : wave->requests) {
        const auto& world = wave->arenas[r.arena].terrain;
        output = swordbot::support_anchor(world, r.local.position, output);
        output = swordbot::support_anchor(world, r.remote.feet, output);
    }
    return 1;
}

void swordbot_wave_end_reasons(const Wave* wave, int* output) {
    for (const auto& a : wave->arenas) *output++ = a.combat ? a.combat->end_reason : 0;
}

void swordbot_wave_ticks(const Wave* wave, int* output) {
    for (const auto& a : wave->arenas) *output++ = a.server_at;
}

void swordbot_wave_combat_state(Wave* wave, int* outcome, swordbot::Damage* damage) {
    for (const auto& a : wave->arenas) {
        *outcome++ = a.combat ? a.combat->outcome : -2;
        for (int p : {0, 1}) *damage++ = a.combat ? a.combat->side[p].damage : swordbot::Damage{};
    }
}

void swordbot_wave_states(Wave* wave, State* states) {
    for (std::size_t i = 0; i < wave->arenas.size(); ++i) states[i] = wave->arenas[i].state;
}
const Trace* swordbot_wave_trace(Wave* wave, std::size_t* size) {
    *size = wave->trace.size();
    return wave->trace.data();
}
}

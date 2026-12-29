// Flat-ground event shard. Each arena owns its clocks, FIFO lanes and visible state.
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <new>
#include <vector>
#include "trig.hpp"
#include "resident_tracking.hpp"

extern "C" void swordbot_combat_spatial_v2(const double*, double*, std::size_t);

namespace {
using swordbot::Vec;
using Spatial = std::array<double, 16>;
using Time = std::int64_t;
enum Keys : int { Forward=1, Back=2, Left=4, Right=8, Jump=16, Sprint=32, Sneak=64, Use=128 };
enum PacketKind : int { Move=0, SprintFlag=1, SneakFlag=2, Velocity=3, TrackerPose=4, TrackerFlags=5, TrackerHead=6 };
enum TrackerMode : int { Disabled=0, HeadYaw=1, BodyYaw=2 };
enum Stage : int { Generated=0, Delivered=1, Processed=2, Applied=3, ClientTick=4, ServerTick=5, TargetPick=6 };

struct Motion {
    Vec position, velocity;
    int grounded, jump_ticks, sprint_ticks, collided, air_sprinting, sneaking;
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
    int keys;
};
struct Frame {
    Time time;
    int first, count;
};
struct Impulse {
    Time arrival;
    std::array<int, 3> wire;
    int player;
};
struct Span { int first, count; };
struct Plan {
    Span client_frames[2], deadlines, impulses, outbound_delays[2], inbound_delays[2];
    double floor, slipperiness;
    Time outbound[2], inbound[2];
    int first_player, tracker;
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

Motion travel(Motion body, const Command& command, const Plan& plan, int sprint_override = -1) {
    const auto keys = command.keys;
    const int forward = bool(keys & Forward) - bool(keys & Back);
    const int strafe = bool(keys & Left) - bool(keys & Right);
    const bool sneak = keys & Sneak, use = keys & Use, jumping = keys & Jump;
    const int old_sprint = body.sprint_ticks;
    auto& sprint = body.sprint_ticks;
    sprint = std::max(0, sprint - 1);
    if (sprint_override >= 0) sprint = sprint_override;
    else if (forward < 1 || body.collided || use || sneak) sprint = 0;
    else if ((keys & Sprint) && !sprint) sprint = 600;

    auto& v = body.velocity;
    for (double& axis : v) if (std::abs(axis) < 0.005) axis = 0;
    body.jump_ticks = jumping ? std::max(0, body.jump_ticks - 1) : 0;
    if (jumping && body.grounded && !body.jump_ticks) {
        v = jump(v, command.yaw, sprint > 0);
        body.jump_ticks = 10;
    }

    float friction = 0.91f;
    float speed;
    if (body.grounded) {
        friction *= static_cast<float>(plan.slipperiness);
        const float scale = 0.16277136f / ((friction * friction) * friction);
        const float walk = sprint ? static_cast<float>(0.1f * (1.0 + 0.3f)) : 0.1f;
        speed = walk * scale;
    } else {
        const bool air_sprinting = body.air_sprinting < 0 ? old_sprint > 0 : body.air_sprinting;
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
    auto& p = body.position;
    const bool clipped = v[1] < plan.floor - p[1];
    body.grounded = clipped && v[1] < 0;
    p[0] += v[0];
    p[1] = clipped ? plan.floor : p[1] + v[1];
    p[2] += v[2];
    v[0] *= friction;
    v[1] = ((clipped ? 0.0 : v[1]) - 0.08) * 0.98f;
    v[2] *= friction;
    body.collided = 0;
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

bool handle_move(Server& state, Server& neighbor, const Packet& report, const Plan& plan) {
    const Vec& feet = report.has_position ? report.feet : state.feet;
    const double yaw = report.has_look ? report.yaw : state.yaw;
    const double pitch = report.has_look ? report.pitch : state.pitch;
    auto motion = travel({state.feet, state.velocity, state.grounded, 0, state.sprinting, 0, -1, 0},
                         {state.yaw, state.pitch, 0}, plan, state.sprinting);
    const auto before_push = motion.velocity;
    push(motion, neighbor);
    const double dy = feet[1] - state.feet[1];
    auto velocity = motion.velocity;
    const bool jumped = motion.grounded && !report.grounded && dy > 0;
    if (jumped) velocity = jump(velocity, yaw, state.sprinting);
    if (dy < plan.floor - state.feet[1]) velocity[1] = 0;
    if (report.grounded) state.fall = 0;
    else if (dy < 0) state.fall = static_cast<float>(state.fall + static_cast<float>(-dy));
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
    bool dirty = false, has_previous = false;
    Vec previous{};
    swordbot::Pick cached_pick;
    int delay_at = 0;
    Time due = 0;
};

struct Arena {
    State state;
    Plan plan;
    Reporter reporter[2];
    TrackingLane tracking[2];

    swordbot::TrackedBody body(int player) const {
        const auto& s = state.server[player];
        return {s.feet, s.yaw, s.pitch, tracking[player].server_head,
                bool(s.grounded), bool(s.sprinting), bool(s.sneaking)};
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
    Wave(const State* states, const Plan* plans, std::size_t size) : arenas(size) {
        for (std::size_t i = 0; i < size; ++i) {
            auto& a = arenas[i];
            a.state = states[i];
            a.plan = plans[i];
            for (int player = 0; player < 2; ++player) {
                const auto& s = a.state.server[player];
                a.reporter[player] = {a.state.local[player].position,
                                      static_cast<float>(s.yaw), static_cast<float>(s.pitch), 0};
                auto& lane = a.tracking[player];
                lane.yaw = lane.server_head = s.yaw;
                lane.pitch = s.pitch;
                if (a.plan.tracker) lane.sender.reset(a.body(player));
            }
            if (a.plan.tracker) {
                for (int p = 0; p < 2; ++p) a.tracking[p].receiver.reset(a.body(1 - p));
            }
        }
        requests.reserve(size);
        if (std::any_of(arenas.begin(), arenas.end(), [](const Arena& a) { return a.plan.tracker; }))
            spatial.reserve(size);
    }
    std::vector<Arena> arenas;
    std::vector<Trace> trace;
    std::vector<Request> requests;
    std::vector<Spatial> spatial;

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
        const Time delay = span.count ? delays[span.first + a.delay_at[player]++] : a.plan.outbound[player];
        const auto due = a.lane_due[player] = std::max(now + delay, a.lane_due[player]);
        queue(a, now, due, packet, log);
    }

    void deliver(Arena& a, Time now, bool log) {
        while (!a.transit.empty() && a.transit.front().due == now) {
            std::pop_heap(a.transit.begin(), a.transit.end(), later);
            const auto entry = a.transit.back();
            a.transit.pop_back();
            if (entry.packet.type >= Velocity) a.client_inbox[entry.packet.player].push_back(entry);
            else a.server_inbox.push_back(entry);
            record(a, now, entry, Delivered, log);
        }
    }

    void move_client(Arena& a, int player, const Command& cmd, Time now, const Time* delays, bool log) {
        auto& state = a.state.local[player];
        const bool old_sprint = state.sprint_ticks > 0, old_sneak = state.sneaking;
        state = travel(state, cmd, a.plan);
        if ((state.sprint_ticks > 0) != old_sprint) {
            send(a, now, {.type=SprintFlag, .player=player, .flag=state.sprint_ticks > 0}, delays, log);
        }
        if (state.sneaking != old_sneak) send(a, now, {.type=SneakFlag, .player=player, .flag=state.sneaking}, delays, log);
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
        auto& lane = a.tracking[receiver];
        const auto send_inbound = [&](const Packet& packet) {
            const auto span = a.plan.inbound_delays[receiver];
            const auto delay = span.count ? delays[span.first + lane.delay_at++] : a.plan.inbound[receiver];
            lane.due = std::max(now + delay, lane.due);
            queue(a, now, lane.due, packet, log);
        };
        source.sender.tick(a.body(player), source.dirty,
            [&](const swordbot::Pose& p) {
                send_inbound({{static_cast<double>(p.coordinates[0]), static_cast<double>(p.coordinates[1]),
                               static_cast<double>(p.coordinates[2])}, static_cast<float>(p.look[0]),
                              static_cast<float>(p.look[1]), TrackerPose, receiver, p.grounded,
                              p.absolute, p.has_look, 0});
            },
            [&](bool sprint, bool sneak) {
                send_inbound({.type=TrackerFlags, .player=receiver, .flag=sprint | (sneak << 1)});
            },
            [&](int head) {
                send_inbound({.yaw=static_cast<float>(head), .type=TrackerHead, .player=receiver});
            });
        source.dirty = false;
    }

    void server(Arena& a, Time now, const Time* delays, bool log) {
        for (const auto& entry : a.server_inbox) {
            const auto& packet = entry.packet;
            auto& state = a.state.server[packet.player];
            auto& neighbor = a.state.server[1 - packet.player];
            if (packet.type == Move) {
                if (a.plan.tracker) {
                    auto& lane = a.tracking[packet.player];
                    auto& other = a.tracking[1 - packet.player];
                    lane.server_head = state.yaw;
                    const auto before = neighbor.velocity;
                    lane.dirty |= handle_move(state, neighbor, packet, a.plan);
                    other.dirty |= neighbor.velocity != before;
                } else {
                    handle_move(state, neighbor, packet, a.plan);
                }
            } else if (packet.type == SprintFlag) state.sprinting = packet.flag;
            else if (packet.type == SneakFlag) state.sneaking = packet.flag;
            record(a, now, entry, Processed, log);
        }
        a.server_inbox.clear();
        if (a.plan.tracker) {
            track_server(a, a.plan.first_player, now, delays, log);
            track_server(a, 1 - a.plan.first_player, now, delays, log);
        }
        record(a, now, {-1, -1, {}}, ServerTick, log);
        deliver(a, now, log);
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
                queue(a, now, now, {.feet=wire, .type=Velocity, .player=impulse->player}, log);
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
                            if (entry.packet.type == Velocity) {
                                const auto& w = entry.packet.feet;
                                a.state.local[player].velocity = {w[0] / 8000., w[1] / 8000., w[2] / 8000.};
                            } else {
                                apply_tracking(a.tracking[player].receiver, entry.packet, a.now);
                            }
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

    void accept(Arena& a, const Command& command, const Time* delays, bool log) {
        const int player = player_at(a);
        auto& lane = a.tracking[player];
        if (a.plan.tracker) {
            const auto& motion = a.state.local[player];
            const auto& feet = lane.receiver.view.feet;
            constexpr double radius = 0.6f / 2.;
            const float eye = motion.sneaking ? 1.62f - 0.08f : 1.62f;
            const auto& p = motion.position;
            lane.cached_pick = swordbot::pick({{p[0], p[1] + eye, p[2]},
                {feet[0]-radius, feet[1], feet[2]-radius}, {feet[0]+radius, feet[1]+1.8f, feet[2]+radius},
                a.plan.tracker == HeadYaw ? lane.yaw : command.yaw, command.pitch, a.plan.floor, 1, 1});
            const auto& pick = lane.cached_pick;
            record(a, a.now, {-1, -1, {.feet=pick.point, .player=player, .has_position=pick.has_point,
                                      .flag=pick.kind}}, TargetPick, log);
            lane.previous = feet;
            lane.has_previous = true;
            lane.yaw = command.yaw;
            lane.pitch = command.pitch;
        }
        move_client(a, player, command, a.now, delays, log);
        if (a.plan.tracker) lane.receiver.tick();
        ++a.logical_tick;
    }

    void step(Arena& a, const Frame* frames, const Command* commands, const Time* deadlines,
              const Impulse* impulses, const Time* delays, bool log) {
        while (seek_input(a, frames, deadlines, impulses, delays, log)) {
            accept(a, commands[action_index(a, frames)], delays, log);
        }
    }

    void ready(const Frame* frames, const Time* deadlines, const Impulse* impulses, const Time* delays,
               int server_limit, bool log) {
        for (auto& a : arenas) {
            while (a.server_at < std::min(server_limit, a.plan.deadlines.count)) {
                if (!seek_input(a, frames, deadlines, impulses, delays, log)) continue;
                const int player = player_at(a);
                const auto& lane = a.tracking[player];
                const auto& view = lane.receiver.view;
                const auto& local = a.state.local[player];
                requests.push_back({a.now, local, static_cast<int>(&a - arenas.data()), player,
                                    action_index(a, frames), view, lane.yaw, lane.pitch, lane.has_previous});
                if (spatial.capacity()) {
                    const auto& p = local.position;
                    const auto& v = local.velocity;
                    const auto prior = lane.has_previous ? lane.previous : view.feet;
                    const double input[]{view.feet[0]-p[0], view.feet[1]-p[1], view.feet[2]-p[2],
                        v[0], v[1], v[2], view.feet[0]-prior[0], view.feet[1]-prior[1], view.feet[2]-prior[2],
                        lane.yaw, view.yaw, view.head};
                    spatial.emplace_back();
                    if (a.plan.tracker) swordbot_combat_spatial_v2(input, spatial.back().data(), 1);
                }
                break;
            }
        }
    }

};
}

extern "C" {
int swordbot_wave_abi() { return 2; }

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

Wave* swordbot_wave_new(const State* states, const Plan* plans, std::size_t size) {
    try { return new Wave(states, plans, size); } catch (...) { return nullptr; }
}
void swordbot_wave_delete(Wave* wave) { delete wave; }
std::int64_t swordbot_wave_advance(Wave* wave, const Frame* frames, const Command* commands,
                                  const Time* deadlines, const Impulse* impulses, const Time* delays,
                                  int waves, int log) {
    try {
        if (!wave->requests.empty()) return -2;
        wave->trace.clear();
        std::int64_t count = 0;
        for (int w = 0; w < waves; ++w) {
            for (auto& arena : wave->arenas) {
                if (arena.server_at == arena.plan.deadlines.count) continue;
                wave->step(arena, frames, commands, deadlines, impulses, delays, log != 0);
                ++count;
            }
        }
        return count;
    } catch (...) { return -1; }
}
std::int64_t swordbot_wave_ready(Wave* wave, const Frame* frames, const Time* deadlines, const Impulse* impulses,
                                const Time* delays, int server_limit, int log, const Request** output,
                                const Spatial** features) {
    try {
        if (!wave->requests.empty()) return -2;
        wave->trace.clear();
        wave->spatial.clear();
        wave->ready(frames, deadlines, impulses, delays, server_limit, log != 0);
        *features = wave->spatial.empty() ? nullptr : wave->spatial.data();
        *output = wave->requests.data();
        return static_cast<std::int64_t>(wave->requests.size());
    } catch (...) { return -1; }
}
int swordbot_wave_submit(Wave* wave, const Command* commands, const Time* delays, std::size_t count, int log) {
    if (count != wave->requests.size() || count == 0) return 0;
    for (std::size_t i = 0; i < count; ++i) {
        const auto& cmd = commands[i];
        if (std::abs(cmd.yaw) > 1e6 || std::abs(cmd.pitch) > 90 ||
            !std::isfinite(cmd.yaw) || !std::isfinite(cmd.pitch) || (cmd.keys & ~255)) return 0;
    }
    try {
        for (std::size_t i = 0; i < count; ++i) {
            wave->accept(wave->arenas[wave->requests[i].arena], commands[i], delays, log != 0);
        }
        wave->requests.clear();
        return 1;
    } catch (...) { return -1; }
}
void swordbot_wave_states(Wave* wave, State* states) {
    for (std::size_t i = 0; i < wave->arenas.size(); ++i) states[i] = wave->arenas[i].state;
}
const Trace* swordbot_wave_trace(Wave* wave, std::size_t* size) {
    *size = wave->trace.size();
    return wave->trace.data();
}
}

#include <cmath>
#include <cstddef>
#include <numbers>

// Stable row prefix shared with flat-bedwars-v2. Inputs come from the applied
// client view and prior visible remote pose, never the authoritative array.
extern "C" void swordbot_combat_spatial_v2(const double* input, double* output, std::size_t count) {
    const double radians = std::numbers::pi_v<double> / 180.0;
    for (std::size_t row = 0; row < count; ++row, input += 12, output += 16) {
        const double dx = input[0], dy = input[1], dz = input[2], yaw = input[9];
        const double angle = yaw * radians;
        const double s = std::sin(angle), c = std::cos(angle);
        const double distance = std::sqrt(dx * dx + dz * dz);
        const double body = (input[10] - yaw) * radians, head = (input[11] - yaw) * radians;
        output[0] = distance / 4.0;
        output[1] = (dx * c + dz * s) / 4.0;
        output[2] = dy / 2.0;
        output[3] = (dz * c - dx * s) / 4.0;
        output[4] = input[3] * c + input[5] * s;
        output[5] = input[4];
        output[6] = input[5] * c - input[3] * s;
        output[7] = input[6] * c + input[8] * s;
        output[8] = input[7];
        output[9] = input[8] * c - input[6] * s;
        output[10] = distance ? (-dx * c - dz * s) / distance : 0.0;
        output[11] = distance ? (dz * c - dx * s) / distance : 1.0;
        output[12] = std::sin(body);
        output[13] = std::cos(body);
        output[14] = std::sin(head);
        output[15] = std::cos(head);
    }
}

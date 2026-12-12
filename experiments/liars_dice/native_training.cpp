// Standalone crossed chance CFR kernel. Layout and input validation live in native_training.py.
#include <algorithm>
#include <cmath>
#include <cstdint>

namespace {
template <int K>
int step(int nodes, int hands, int bids, const int32_t* starts, const int32_t* children,
         const int32_t* players, const int32_t* last, const int32_t* quantities,
         const int32_t* counts, const int32_t* deals, double average_weight,
         double* regret, double* average, double* policy, double* reach,
         double* values, double* result) {
    std::fill(reach, reach + nodes * 2 * K, 0.0);
    std::fill(reach, reach + 2 * K, 1.0);
    double max_reach = 1.0;
    for (int node = 0; node < nodes; ++node) {
        const int width = starts[node + 1] - starts[node];
        const int seat = players[node];
        double* rows = policy + starts[node] * K;
        for (int own = 0; own < K; ++own) {
            double* row = rows + own * width;
            const double* old = regret + starts[node] * hands + deals[seat * K + own] * width;
            double total = 0.0;
            for (int edge = 0; edge < width; ++edge) {
                row[edge] = std::max(0.0, old[edge]);
                total += row[edge];
            }
            if (total > 0.0) {
                for (int edge = 0; edge < width; ++edge) row[edge] /= total;
            } else {
                std::fill(row, row + width, 1.0 / width);
            }
        }

        const double* own_reach = reach + (node * 2 + seat) * K;
        const double* opp_reach = reach + (node * 2 + (1 - seat)) * K;
        for (int own = 0; own < K; ++own) {
            max_reach = std::max({max_reach, own_reach[own], opp_reach[own]});
        }
        for (int edge = 0; edge < width; ++edge) {
            const int child = children[starts[node] + edge];
            if (child < 0) continue;
            double* next_own = reach + (child * 2 + seat) * K;
            double* next_opp = reach + (child * 2 + (1 - seat)) * K;
            for (int own = 0; own < K; ++own) {
                next_own[own] += own_reach[own] * rows[own * width + edge];
                next_opp[own] += opp_reach[own];
            }
        }
    }

    for (int node = nodes - 1; node >= 0; --node) {
        const int width = starts[node + 1] - starts[node];
        const int seat = players[node];
        const int bid = last[node];
        const double* rows = policy + starts[node] * K;
        const double* own_reach = reach + (node * 2 + seat) * K;
        const double* opp_reach = reach + (node * 2 + (1 - seat)) * K;
        double terminal[K * K]{};
        if (bid >= 0) {
            for (int first = 0; first < K; ++first) {
                const int a = counts[deals[first] * bids + bid];
                for (int second = 0; second < K; ++second) {
                    const int b = counts[deals[K + second] * bids + bid];
                    const bool truth = a + b >= quantities[bid];
                    terminal[first * K + second] = (truth == (seat == 1)) ? 1.0 : -1.0;
                }
            }
        }

        double* node_values = values + node * K * K;
        std::fill(node_values, node_values + K * K, 0.0);
        for (int edge = 0; edge < width; ++edge) {
            const int child = children[starts[node] + edge];
            const double* q = child < 0 ? terminal : values + child * K * K;
            for (int first = 0; first < K; ++first) {
                for (int second = 0; second < K; ++second) {
                    const int own = seat == 0 ? first : second;
                    const int i = first * K + second;
                    node_values[i] += rows[own * width + edge] * q[i];
                }
            }
        }

        const double regret_weight = (seat == 0 ? 1.0 : -1.0) / (K * K);
        for (int own = 0; own < K; ++own) {
            const int base = starts[node] * hands + deals[seat * K + own] * width;
            const int start = seat == 0 ? own * K : own;
            const int stride = seat == 0 ? 1 : K;
            for (int edge = 0; edge < width; ++edge) {
                const int child = children[starts[node] + edge];
                const double* q = child < 0 ? terminal : values + child * K * K;
                double delta = 0.0;
                for (int opp = 0; opp < K; ++opp) {
                    const int i = start + opp * stride;
                    delta += (q[i] - node_values[i]) * opp_reach[opp];
                }
                regret[base + edge] += regret_weight * delta;
                average[base + edge] += (average_weight / K) * own_reach[own] * rows[own * width + edge];
                if (!std::isfinite(regret[base + edge]) || !std::isfinite(average[base + edge])) return 1;
            }
        }
    }
    double total = 0.0;
    for (int i = 0; i < K * K; ++i) total += values[i];
    result[0] = total / (K * K);
    result[1] = max_reach;
    return std::isfinite(result[0]) && std::isfinite(max_reach) ? 0 : 1;
}
}  // namespace

#if defined(_WIN32)
#define DICE_EXPORT __declspec(dllexport)
#else
#define DICE_EXPORT
#endif

extern "C" DICE_EXPORT int dice_cfr_step(
    int k, int nodes, int hands, int bids, const int32_t* starts, const int32_t* children,
    const int32_t* players, const int32_t* last, const int32_t* quantities, const int32_t* counts,
    const int32_t* deals, double average_weight, double* regret, double* average, double* policy,
    double* reach, double* values, double* result) {
    if (k == 1) {
        return step<1>(nodes, hands, bids, starts, children, players, last, quantities, counts,
                       deals, average_weight, regret, average, policy, reach, values, result);
    }
    if (k == 8) {
        return step<8>(nodes, hands, bids, starts, children, players, last, quantities, counts,
                       deals, average_weight, regret, average, policy, reach, values, result);
    }
    return 2;
}

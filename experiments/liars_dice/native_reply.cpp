// Freeze both seats for a crossed private-hand chance block.
#include <algorithm>
#include <cstdint>
#include <cmath>

#if defined(_WIN32)
#define DICE_EXPORT __declspec(dllexport)
#else
#define DICE_EXPORT
#endif

namespace {
constexpr int k = 8;

void strategy(const double* regret, double* row, int width) {
    double sum = 0.0;
    for (int a = 0; a < width; ++a) {
        row[a] = std::max(regret[a], 0.0);
        sum += row[a];
    }
    if (sum == 0.0) {
        std::fill(row, row + width, 1.0 / width);
    } else {
        for (int a = 0; a < width; ++a) row[a] /= sum;
    }
}
}  // namespace

extern "C" DICE_EXPORT int dice_reply_step_weighted(
    int root_actions, int hero_types, int opp_types, int outcomes, int clip, const int32_t* starts,
    const int32_t* edges, const int32_t* cutoff, const int32_t* quantities, const int32_t* counts,
    const int32_t* draws, const uint8_t* guaranteed, const double* importance, const double* table, double weight,
    double* regret0, double* regret1, double* totals0, double* totals1,
    double* strategy0, double* strategy1, double* root_values, double* sampled) {
    const int32_t* own = draws;
    const int32_t* opposing = draws + k;
    for (int out = 0; out < outcomes; ++out) {
        const int entry = cutoff[out];
        for (int i = 0; i < k; ++i) {
            for (int j = 0; j < k; ++j) {
                if (entry >= 0) {
                    const int position = (entry * hero_types + own[i]) * opp_types + opposing[j];
                    sampled[(out * k + i) * k + j] = table[position];
                } else {
                    const int bid = -entry - 1;
                    const int start = bid * (hero_types + opp_types);
                    const int a = counts[start + own[i]];
                    const int b = counts[start + hero_types + opposing[j]];
                    sampled[(out * k + i) * k + j] = a + b >= quantities[bid] ? 1.0 : -1.0;
                }
            }
        }
    }
    for (int i = 0; i < k; ++i) {
        strategy(regret0 + own[i] * root_actions, strategy0 + i * root_actions, root_actions);
        double* total = totals0 + own[i] * root_actions;
        for (int a = 0; a < root_actions; ++a) total[a] += weight / k * strategy0[i * root_actions + a];
    }
    std::fill(root_values, root_values + k * root_actions, 0.0);
    for (int a = 0; a < root_actions; ++a) {
        const int width = starts[a + 1] - starts[a];
        if (width == 1 && edges[starts[a]] < 0) {
            const int out = -edges[starts[a]] - 1;
            for (int i = 0; i < k; ++i) {
                for (int j = 0; j < k; ++j) root_values[i * root_actions + a] -= sampled[(out * k + i) * k + j] * importance[k + j] / k;
            }
            continue;
        }

        const bool only_reply = width == 1;
        const int start = starts[a] * opp_types;
        // Cache all sampled rows before scatter so duplicate draws see the same policy.
        for (int j = 0; j < k; ++j) {
            strategy(regret1 + start + opposing[j] * width, strategy1 + j * width, width);
        }
        for (int j = 0; j < k; ++j) {
            if (guaranteed[a * opp_types + opposing[j]]) {
                for (int i = 0; i < k; ++i) {
                    root_values[i * root_actions + a] -= importance[k + j] / k;
                }
                continue;
            }
            const double* row = strategy1 + j * width;
            double mixed[k]{};
            for (int b = 0; b < width; ++b) {
                const double* values = sampled + edges[starts[a] + b] * k * k + j;
                for (int i = 0; i < k; ++i) mixed[i] += row[b] * values[i * k];
            }
            for (int i = 0; i < k; ++i) root_values[i * root_actions + a] += mixed[i] * importance[k + j] / k;
            double* regret = regret1 + start + opposing[j] * width;
            double* total = totals1 + start + opposing[j] * width;
            for (int b = 0; b < width; ++b) {
                total[b] += weight / k * row[b];
                if (only_reply) continue;
                const double* values = sampled + edges[starts[a] + b] * k * k + j;
                double difference = 0.0;
                for (int i = 0; i < k; ++i) {
                    difference += importance[i] * strategy0[i * root_actions + a] * (mixed[i] - values[i * k]);
                }
                regret[b] += difference / (k * k);
            }
        }
        for (int j = 0; clip && j < k; ++j) {
            double* regret = regret1 + start + opposing[j] * width;
            for (int b = 0; b < width; ++b) regret[b] = std::max(regret[b], 0.0);
        }
    }
    for (int i = 0; i < k; ++i) {
        const double* values = root_values + i * root_actions;
        const double* row = strategy0 + i * root_actions;
        double mixed = 0.0;
        for (int a = 0; a < root_actions; ++a) mixed += row[a] * values[a];
        double* regret = regret0 + own[i] * root_actions;
        for (int a = 0; a < root_actions; ++a) regret[a] += (values[a] - mixed) / k;
    }
    for (int i = 0; clip && i < k; ++i) {
        double* regret = regret0 + own[i] * root_actions;
        for (int a = 0; a < root_actions; ++a) regret[a] = std::max(regret[a], 0.0);
    }
    return std::isfinite(totals0[own[0] * root_actions]) ? 0 : 1;
}

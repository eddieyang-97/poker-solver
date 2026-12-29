// CFR-BR on a growing perfect-recall tree. Input comes from sparse_solver.py.
#include <algorithm>
#include <array>
#include <cmath>
#include <ctime>
#include <cstdint>
#ifdef _WIN32
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#include <psapi.h>
#else
#include <sys/resource.h>
#endif
#include <fstream>
#include <iomanip>
#include <iostream>
#include <memory>
#include <numeric>
#include <stdexcept>
#include <vector>

using namespace std;
namespace {
constexpr int H = 252;
using Row = array<double, H>;
int n, bids;
Row prior;
struct Bid {
    int q, group;
    array<int, H> count;
};
vector<Bid> table;
vector<vector<int>> legal, menus; // index last+1, root at 0
int nodes = 0;
double dual_weight = 0;

void resources() {
#ifdef _WIN32
    FILETIME start, end, kernel, user;
    PROCESS_MEMORY_COUNTERS memory{};
    auto ticks = [](FILETIME t) {return (uint64_t(t.dwHighDateTime)<<32) + t.dwLowDateTime;};
    if (!GetProcessTimes(GetCurrentProcess(), &start, &end, &kernel, &user)
        || !GetProcessMemoryInfo(GetCurrentProcess(), &memory, sizeof(memory)))
        throw runtime_error("resource measurement failed");
    cout << ' ' << (ticks(kernel)+ticks(user))*1e-7 << ' ' << memory.PeakWorkingSetSize;
#else
    rusage usage{};
    if (getrusage(RUSAGE_SELF, &usage)) throw runtime_error("resource measurement failed");
    cout << ' ' << double(clock())/CLOCKS_PER_SEC << ' ' << usage.ru_maxrss
#ifdef __linux__
        *1024LL
#endif
        ;
#endif
}

void require(bool ok) {
    if (!ok) throw runtime_error("invalid game, solver state or file");
}

void read_game(istream& in) {
    in >> n >> bids;
    require(n > 0 && n <= H && bids > 0 && bids <= 168);
    for (int i=0; i<n; ++i) in >> prior[i];
    table.resize(bids);
    for (Bid& b : table) {
        in >> b.q >> b.group;
        require(b.q >= 1 && b.q <= 14 && b.group >= 0 && b.group < 12);
        for (int i=0; i<n; ++i) {
            in >> b.count[i];
            require(b.count[i] >= 0 && b.count[i] <= 7);
        }
    }
    legal.resize(bids+1);
    menus.resize(bids+1);
    for (int i=0; i<=bids; ++i) {
        for (auto rows : {&legal, &menus}) {
            int size = 0;
            in >> size;
            require(size >= 0 && size <= bids+1);
            for (int j=0; j<size; ++j) {
                int a = -2;
                in >> a;
                require(a >= -1 && a < bids && (a != -1 || i));
                (*rows)[i].push_back(a);
            }
        }
        require(!menus[i].empty() && !legal[i].empty());
    }
    require(bool(in));
    vector<int> degree(bids);
    for (int i=0; i<=bids; ++i) {
        for (int a : menus[i]) require(count(legal[i].begin(), legal[i].end(), a) == 1);
        if (i) {
            require(menus[i].front() == -1 && legal[i].front() == -1);
            for (int a : legal[i]) if (a >= 0) ++degree[a];
        }
    }
    // Reject cyclic input before any recursive traversal.
    for (int j=0; j<bids; ++j) {
        int b = int(find(degree.begin(), degree.end(), 0)-degree.begin());
        require(b < bids);
        --degree[b];
        for (int a : legal[b+1]) if (a >= 0) --degree[a];
    }
}

// Total signed payoff from the point of view of the bidder. Each
// opposing die count falls into one of eight possible contribution bins.
Row truth(int id, const Row& mass) {
    const Bid& b = table[id];
    double bins[8] = {}, value[8];
    for (int i=0; i<n; ++i) bins[b.count[i]] += mass[i];
    double sum = accumulate(bins, bins+8, 0.);
    double win = 0;
    for (int k=0; k<8; ++k) {
        int threshold = b.q-k;
        if (k == 0 && threshold < 8)
            for (int j=threshold+1; j<8; ++j) win += bins[j];
        if (threshold >= 0 && threshold < 8) win += bins[threshold];
        value[k] = 2*win-sum;
    }
    Row out{};
    for (int i=0; i<n; ++i) out[i] = value[b.count[i]];
    return out;
}

struct Attack;
struct Growth {
    double score;
    Attack* branch;
    int bid;
};
vector<Growth> candidates;
struct Defense;
struct Attack {
    int last;
    vector<int> missing;
    vector<pair<int, unique_ptr<Defense>>> expanded;
    array<int,H> chosen{};
    Row gain{}, terminal{};
    Row minimum() const;
    explicit Attack(int bid): last(bid) { refresh(); }
    void refresh();
    Row evaluate(const Row& reach, bool average, int step);
    Row update(const vector<int>& hands);
};
struct Defense {
    int last;
    vector<Row> regret, total;
    Row minimum() const;
    vector<Attack> next;
    explicit Defense(int bid): last(bid), regret(menus[bid+1].size()), total(regret.size()) {
        ++nodes;
        for (int a : menus[bid+1]) next.emplace_back(a);
    }
    Row evaluate(const Row& reach, bool average, int step);
    Row update(const vector<int>& hands);
};

void Attack::refresh() {
    // For a missing bid the response is always challenge. Only the
    // smallest missing quantity per face/mode can improve a maximum.
    int first[12];
    fill(first, first+12, -1);
    for (int a : legal[last+1]) {
        if (a < 0 || any_of(expanded.begin(), expanded.end(),
                [a](const auto& item){return item.first == a;})) continue;
        int& b = first[table[a].group];
        if (b < 0 || table[a].q < table[b].q) b = a;
    }
    missing.clear();
    for (int a : first) if (a >= 0) missing.push_back(a);
}

Row Attack::evaluate(const Row& reach, bool average, int step) {
    Row best{};
    chosen.fill(-1);
    if (last >= 0 && none_of(reach.begin(), reach.begin()+n, [](double x){return x > 0;})) {
        gain.fill(0);
        return best; // Any response is optimal. Choose challenge at zero reach.
    }
    if (last < 0) best.fill(-2);
    else {
        best = truth(last, reach);
        for (int h=0; h<n; ++h) best[h] = -best[h];
    }
    auto consider = [&](int a, const Row& score) {
        for (int h=0; h<n; ++h) {
            if (score[h] > best[h]) {
                best[h] = score[h];
                chosen[h] = a;
            }
        }
    };
    for (auto& edge : expanded) consider(edge.first, edge.second->evaluate(reach, average, step));
    gain = best;
    for (int a : missing) consider(a, truth(a, reach));
    for (int h=0; h<n; ++h) gain[h] = best[h]-gain[h];
    return best;
}

Row Defense::evaluate(const Row& reach, bool average, int step) {
    const auto& source = average ? total : regret;
    Row norm{}, result{};
    for (const Row& r : source)
        for (int h=0; h<n; ++h) norm[h] += r[h];
    for (size_t k=0; k<next.size(); ++k) {
        Row branch{};
        for (int h=0; h<n; ++h) {
            double prob = norm[h] > 0 ? source[k][h]/norm[h] : 1./next.size();
            branch[h] = reach[h]*prob;
            if (!average) total[k][h] += step*branch[h];
        }
        Row pay = next[k].last < 0 ? truth(last, branch) : next[k].evaluate(branch, average, step);
        for (int h=0; h<n; ++h) result[h] += pay[h];
    }
    return result;
}

Row Attack::update(const vector<int>& hands) {
    // The chosen plan depends on the attacker's hand and public history.
    // Propagate only hands consistent with its own previous actions.
    Row result{}, calls{};
    vector<vector<int>> groups(bids);
    for (int h : hands) {
        if (chosen[h] == -1) calls[h] = prior[h];
        else groups[chosen[h]].push_back(h);
    }
    if (last >= 0) {
        result = truth(last, calls);
        for (int h=0; h<n; ++h) result[h] = -result[h];
    }
    for (int a : missing) {
        if (groups[a].empty()) continue;
        Row weights{};
        double score = 0;
        for (int h : groups[a]) {
            weights[h] = prior[h];
            score += prior[h]*gain[h];
        }
        if (score > 0 && menus[a+1].size() > 1) candidates.push_back({score, this, a});
        Row pay = truth(a, weights);
        for (int h=0; h<n; ++h) result[h] += pay[h];
    }
    if (dual_weight)
        for (int h=0; h<n; ++h) terminal[h] += dual_weight*result[h];
    for (auto& edge : expanded) {
        auto& selected = groups[edge.first];
        if (selected.empty()) continue;
        Row pay = edge.second->update(selected);
        for (int h=0; h<n; ++h) result[h] += pay[h];
    }
    return result;
}

// Price one mixture of complete attack plans against the best defense
// representable by the frozen tree. Only terminal payoffs accumulate.
Row Attack::minimum() const {
    Row value = terminal;
    for (const auto& edge : expanded) {
        Row pay = edge.second->minimum();
        for (int h=0; h<n; ++h) value[h] += pay[h];
    }
    return value;
}

Row Defense::minimum() const {
    Row value{};
    value.fill(1e100);
    for (const auto& child : next) {
        Row pay = child.minimum();
        for (int h=0; h<n; ++h) value[h] = min(value[h], pay[h]);
    }
    return value;
}

Row Defense::update(const vector<int>& hands) {
    vector<Row> cost(next.size());
    Row norm{}, mean{}, uniform{};
    for (size_t k=0; k<next.size(); ++k) {
        if (next[k].last < 0) {
            Row weights{};
            for (int h : hands) weights[h] = prior[h];
            cost[k] = truth(last, weights);
            if (dual_weight)
                for (int h=0; h<n; ++h) next[k].terminal[h] += dual_weight*cost[k][h];
        } else cost[k] = next[k].update(hands);
        for (int h=0; h<n; ++h) {
            norm[h] += regret[k][h];
            mean[h] += regret[k][h]*cost[k][h];
            uniform[h] += cost[k][h];
        }
    }
    for (int h=0; h<n; ++h) mean[h] = norm[h] > 0 ? mean[h]/norm[h] : uniform[h]/next.size();
    for (size_t k=0; k<next.size(); ++k)
        for (int h=0; h<n; ++h) regret[k][h] = max(0., regret[k][h]+mean[h]-cost[k][h]);
    return mean;
}

void save(ostream& out, const Attack& node, vector<int>& history, bool average);
void save(ostream& out, const Defense& node, vector<int>& history, bool average) {
    const auto& source = average ? node.total : node.regret;
    int length = int(history.size());
    out.write(reinterpret_cast<const char*>(&length), sizeof(int));
    out.write(reinterpret_cast<const char*>(history.data()), length*sizeof(int));
    Row norm{};
    for (const Row& r : source)
        for (int h=0; h<n; ++h) norm[h] += r[h];
    for (const Row& r : source) {
        Row prob{};
        for (int h=0; h<n; ++h) prob[h] = norm[h] > 0 ? r[h]/norm[h] : 1./source.size();
        out.write(reinterpret_cast<const char*>(prob.data()), n*sizeof(double));
    }
    for (const auto& child : node.next) if (child.last >= 0) {
        history.push_back(child.last);
        save(out, child, history, average);
        history.pop_back();
    }
}
void save(ostream& out, const Attack& node, vector<int>& history, bool average) {
    for (const auto& edge : node.expanded) {
        history.push_back(edge.first);
        save(out, *edge.second, history, average);
        history.pop_back();
    }
}

template<class Root>
void solve(Root& root, int steps, int budget, int growth, const char* path) {
    vector<int> hands(n);
    iota(hands.begin(), hands.end(), 0);
    double best = 2., weight_sum = 0.;
    auto expected = [](const Row& r){return inner_product(prior.begin(), prior.end(), r.begin(), 0.);};
    for (int step=1; step<=steps; ++step) {
        bool check = !(step & (step-1)) || step == steps;
        // Stop growing by the halfway point, even on tiny games.
        bool frozen = nodes >= budget || step > steps/2;
        dual_weight = frozen ? step : 0;
        auto record = [&](bool average) {
            double score = expected(root.evaluate(prior, average, step));
            require(isfinite(score) && abs(score) <= 1.00000000001);
            if (check) {
                if (score < best) {
                    best = score;
                    ofstream out(path, ios::binary);
                    vector<int> history;
                    save(out, root, history, average);
                    out.close();
                    require(bool(out));
                }
                cout << step << ' ' << nodes << ' ' << average << ' ' << score << ' '
                     << best << ' ' << (weight_sum ? expected(root.minimum())/weight_sum : -1.);
                resources();
                cout << endl;
            }
            return score;
        };
        double score = record(false);
        candidates.clear();
        double replay = expected(root.update(hands));
        require(abs(score-replay) < 1e-10);
        weight_sum += dual_weight;
        if (check) record(true);
        if (frozen) continue;
        stable_sort(candidates.begin(), candidates.end(), [](const Growth& x, const Growth& y) {
            return x.score > y.score;
        });
        int added = 0;
        for (auto item : candidates) {
            if (nodes >= budget || added >= growth) break;
            item.branch->expanded.emplace_back(item.bid, make_unique<Defense>(item.bid));
            item.branch->refresh();
            ++added;
        }
    }
}
} // namespace

int main(int argc, char** argv) {
    try {
        require(argc == 6);
        int seat = stoi(argv[1]), steps = stoi(argv[2]), budget = stoi(argv[3]), growth = stoi(argv[4]);
        require((seat == 0 || seat == 1) && steps > 0 && budget > 0 && growth > 0);
        read_game(cin);
        cout << setprecision(17);
        if (seat == 0) {
            Defense root(-1);
            solve(root, steps, budget, growth, argv[5]);
        } else {
            Attack root(-1);
            solve(root, steps, budget, growth, argv[5]);
        }
    } catch (const exception& e) {
        cerr << e.what() << endl;
        return 1;
    }
}

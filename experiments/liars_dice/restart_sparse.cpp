// Keep the #81 trainer and its source receipt intact, like audit_baseline.cpp.
#define main archived_sparse_main
#include "sparse_solver.cpp"
#undef main

namespace {
struct Restart {
    istream& input;
    double strength;
    int budget;
    bool taper;

    void load(Defense& node) {
        Row sum{};
        for (auto& row : node.regret) {
            input.read(reinterpret_cast<char*>(row.data()), n*sizeof(double));
            require(bool(input));
            for (int h=0; h<n; ++h) {
                require(row[h] >= 0 && row[h] <= 1.);
                sum[h] += row[h];
                row[h] *= strength;
            }
        }
        for (int h=0; h<n; ++h) require(abs(sum[h]-1.) < 1e-11);
        // One level per prior decision of this defender. Opposing bids
        // alone do not change the regularization scale.
        double next = taper ? max(.1, strength*.15) : strength;
        for (auto& child : node.next)
            if (child.last >= 0) Restart{input, next, budget, taper}.load(child);
    }

    int integer() {
        int32_t value;
        input.read(reinterpret_cast<char*>(&value), sizeof(value));
        require(bool(input));
        return value;
    }

    void load(Attack& node) {
        int size = integer();
        require(size >= 0 && size <= bids);
        vector<bool> seen(bids);
        for (int i=0; i<size; ++i) {
            int a = integer();
            auto& allowed = legal[node.last+1];
            require(a >= 0 && a < bids && !seen[a] && nodes < budget);
            require(count(allowed.begin(), allowed.end(), a) == 1);
            seen[a] = true;
            node.expanded.emplace_back(a, make_unique<Defense>(a));
            load(*node.expanded.back().second);
        }
        node.refresh();
    }
};

// solve() expands a subset of its current missing-bid candidates after
// recording each step. Initialize precisely those fresh defenses before
// their first evaluation. No previously expanded edge is a candidate.
template<class Root>
struct Seeded {
    Root& root;
    double challenge;
    Row evaluate(const Row& reach, bool average, int step) {
        if (!average && step > 1 && challenge > 0) {
            for (const Growth& item : candidates) {
                for (auto& edge : item.branch->expanded) {
                    if (edge.first == item.bid) edge.second->regret[0].fill(challenge);
                }
            }
        }
        return root.evaluate(reach, average, step);
    }
    Row update(const vector<int>& hands) { return root.update(hands); }
    Row minimum() const { return root.minimum(); }
};

template<class Root>
void save(ostream& out, const Seeded<Root>& model, vector<int>& history, bool average) {
    save(out, model.root, history, average);
}

template<class Root>
void train(Root& root, char** argv) {
    int steps = stoi(argv[2]), budget = stoi(argv[3]), growth = stoi(argv[4]);
    double strength = stod(argv[7]), challenge = stod(argv[8]);
    require(steps > 0 && budget > 0 && growth > 0);
    require(isfinite(strength) && strength > 0. && isfinite(challenge) && challenge >= 0.);
    ifstream file(argv[6], ios::binary);
    require(bool(file));
    int taper = stoi(argv[9]);
    require(taper == 0 || taper == 1);
    Restart{file, strength, budget, bool(taper)}.load(root);
    require(file.peek() == char_traits<char>::eof() && !file.bad());
    Seeded<Root> model{root, challenge};
    solve(model, steps, budget, growth, argv[5]);
}
}

int main(int argc, char** argv) {
    try {
        require(argc == 10);
        int seat = stoi(argv[1]);
        require(seat == 0 || seat == 1);
        read_game(cin);
        cout << setprecision(17);
        if (seat == 0) {
            Defense root(-1);
            train(root, argv);
        } else {
            Attack root(-1);
            train(root, argv);
        }
    } catch (const exception& e) {
        cerr << e.what() << endl;
        return 1;
    }
}

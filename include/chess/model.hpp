#pragma once

#include "chess/position.hpp"

#include <array>
#include <cstddef>
#include <cstdint>
#include <iosfwd>
#include <vector>
#include <string_view>

namespace chess {

enum class Outcome { win, draw, loss };

// Probabilities are from the side-to-move perspective.
struct Wdl {
    double win;
    double draw;
    double loss;
    bool operator==(const Wdl&) const = default;
};

class WdlModel {
public:
    class Inference;
    [[nodiscard]] static WdlModel initialize(std::uint64_t seed, std::string_view architecture = "16");
    [[nodiscard]] static WdlModel load(std::istream& input);
    void save(std::ostream& output) const;

    [[nodiscard]] std::uint64_t seed() const { return seed_; }
    [[nodiscard]] std::uint64_t training_steps() const { return training_steps_; }
    [[nodiscard]] Wdl predict(const Position& position) const;
    [[nodiscard]] int search_score(const Position& position) const;
    [[nodiscard]] double cross_entropy(const Position& position, Outcome target) const;

    // One SGD update with cross-entropy and a side-to-move outcome label.
    // Returns the loss before the update. A failed update leaves the model intact.
    double train_sample(const Position& position, Outcome target, double learning_rate);

private:
    static constexpr std::size_t input_size = 64 * 12 + 1 + 4 + 64 + 1;
    static constexpr std::size_t output_size = 3;
    std::size_t hidden_size;
    std::size_t second_size;
    std::size_t output_start;

    using Input = std::array<double, input_size>;
    using Hidden = std::array<double, 64>;
    using Output = std::array<double, output_size>;

    struct ForwardPass {
        Hidden hidden;
        Hidden second;
        Output logits;
        Output probabilities;
        double max_logit;
        double exp_sum;

        [[nodiscard]] double cross_entropy(std::size_t target) const;
    };

    WdlModel(std::uint64_t seed, std::size_t first, std::size_t second);
    [[nodiscard]] static Input encode(const Position& position);
    [[nodiscard]] ForwardPass forward(const Input& input) const;
    static void finish(ForwardPass& pass, const double* tail, std::size_t first, std::size_t second);

    std::uint64_t seed_;
    std::uint64_t training_steps_ = 0;
    std::vector<double> parameters_;
};

// Immutable weight snapshot, mutable prefix sums. Use one per search worker.
class WdlModel::Inference {
public:
    explicit Inference(const WdlModel& model);
    [[nodiscard]] Wdl predict(const Position& position);
    [[nodiscard]] int operator()(const Position& position);

private:
    std::vector<Hidden> weights_;
    std::size_t hidden_size, second_size;
    std::vector<double> tail_;
    std::array<std::uint64_t, 12> previous_{};
    std::array<Hidden, 13> prefix_;
};

} // namespace chess

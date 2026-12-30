#pragma once

#include "chess/model.hpp"

#include <array>
#include <cstddef>
#include <cstdint>
#include <iosfwd>
#include <set>
#include <string>
#include <vector>

namespace chess {

struct TrainingOptions {
    std::size_t epochs;
    double learning_rate;
    std::uint64_t shuffle_seed;
    bool compare_recipes = false;
    bool balanced = false;
};

struct ValidationFold {
    std::size_t fold;
    std::size_t games;
    std::size_t examples;
    double baseline_loss;
    double uniform_loss;
    double balanced_loss;
};

struct TrainingReport {
    std::size_t games = 0;
    std::size_t examples = 0;
    std::array<std::size_t, 3> outcomes{};
    std::set<std::string> position_keys;
    std::vector<double> epoch_losses;
    std::size_t updates_per_epoch = 0;
    std::size_t unique_archive_positions = 0;
    bool balanced = false;
    std::vector<ValidationFold> validation;
};

// Printable form of the repetition key, independent of the move counters.
[[nodiscard]] std::string encoded_position_key(const Position& position);

// Replay without fitting weights. Optionally report the position after the opening.
void validate_games(std::istream& input, std::ostream& output, std::size_t opening_plies);

// Read a validated archive export, replay each game, then train on pre-move positions.
[[nodiscard]] TrainingReport train_games(WdlModel& model, std::istream& input, const TrainingOptions& options);

} // namespace chess

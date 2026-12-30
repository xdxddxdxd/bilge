#include "chess/training.hpp"

#include "chess/game.hpp"
#include "chess/notation.hpp"
#include <algorithm>

#include <charconv>
#include <cmath>
#include <istream>
#include <limits>
#include <numeric>
#include <random>
#include <sstream>
#include <stdexcept>
#include <string_view>
#include <utility>

namespace chess {
namespace {

struct Example {
    Position position;
    Outcome outcome;
    std::string key;
};

using TrainingGame = std::vector<Example>;
using GameSelection = std::vector<const TrainingGame*>;

struct Sample {
    Position position;
    Outcome outcome;
    double weight;
};

constexpr std::string_view file_header = "bilge-training-games-v1";
using GameFields = std::array<std::string_view, 7>;

GameFields split_game(std::string_view line) {
    GameFields fields{};
    for (std::size_t i = 0; i + 1 < fields.size(); ++i) {
        const auto tab = line.find('\t');
        if (tab == std::string_view::npos) {
            throw std::invalid_argument("expected seven tab-separated game fields");
        }
        fields[i] = line.substr(0, tab);
        line.remove_prefix(tab + 1);
    }
    if (line.find('\t') != std::string_view::npos) {
        throw std::invalid_argument("unexpected extra game field");
    }
    fields.back() = line;
    return fields;
}

std::size_t parse_budget(std::string_view input) {
    std::size_t value = 0;
    const auto [end, error] = std::from_chars(input.data(), input.data() + input.size(), value);
    if (error != std::errc{} || end != input.data() + input.size()) {
        throw std::invalid_argument("invalid rule budget");
    }
    return value;
}

std::optional<Color> parse_result(std::string_view result) {
    if (result == "1-0") {
        return Color::white;
    }
    if (result == "0-1") {
        return Color::black;
    }
    if (result == "1/2-1/2") {
        return std::nullopt;
    }
    throw std::invalid_argument("expected a completed game result");
}

TrainingGame read_game(std::string_view line, TrainingReport& report) {
    const auto [initial_fen, result, termination, dead_budget, witness_budget, intended, move_text] =
        split_game(line);
    const auto winner = parse_result(result);
    const auto dead = dead_budget == "material" ? material_only_dead_check : parse_budget(dead_budget);
    const auto witness = parse_budget(witness_budget);
    Game game(Position::from_fen(initial_fen));
    TrainingGame examples;
    std::istringstream input{std::string(move_text)};
    for (std::string text; input >> text;) {
        const auto move = parse_coordinate(text);
        const auto current = game.position();
        if (!move || game.status(dead, witness).termination != Termination::ongoing || !game.replay(*move)) {
            throw std::invalid_argument("illegal move or unresolved game history at " + text);
        }
        const auto outcome = winner ? (*winner == current.turn() ? Outcome::win : Outcome::loss) : Outcome::draw;
        ++report.outcomes[static_cast<std::size_t>(outcome)];
        auto key = encoded_position_key(current);
        report.position_keys.insert(key);
        examples.push_back({current, outcome, std::move(key)});
    }
    if (examples.empty()) {
        throw std::invalid_argument("training game must contain a move");
    }

    if (termination == "claimed_threefold" || termination == "claimed_fifty_moves") {
        const auto claim = termination == "claimed_threefold" ? Claim::threefold : Claim::fifty_moves;
        const auto announced = intended == "-" ? std::nullopt : parse_coordinate(intended);
        if ((intended != "-" && !announced) || !game.claim_draw(claim, announced, dead, witness)) {
            throw std::invalid_argument("invalid draw claim in training game");
        }
    } else if (intended != "-") {
        throw std::invalid_argument("intended move without a draw claim");
    }
    const auto final = game.status(dead, witness);
    if (!final.terminal() || termination_name(final.termination) != termination || final.winner != winner) {
        throw std::invalid_argument("training result does not match the replayed game");
    }
    ++report.games;
    report.examples += examples.size();
    return examples;
}

std::vector<Sample> training_samples(const GameSelection& games, bool balanced) {
    const auto count = std::accumulate(games.begin(), games.end(), std::size_t{0},
        [](auto total, const auto* game) { return total + game->size(); });
    const auto variants = balanced ? std::size_t{2} : std::size_t{1};
    std::vector<Sample> samples;
    if (count > samples.max_size() / variants) {
        throw std::length_error("training sample limit exceeded");
    }
    samples.reserve(count * variants);
    for (const auto* game : games) {
        const auto weight = balanced ? static_cast<double>(count) /
            (2.0 * static_cast<double>(games.size()) * static_cast<double>(game->size())) : 1.0;
        for (const auto& example : *game) {
            samples.push_back({example.position, example.outcome, weight});
            if (balanced) {
                // The mover and eventual winner both change color.
                samples.push_back({example.position.flipped_colors(), example.outcome, weight});
            }
        }
    }
    return samples;
}

std::vector<double> fit(WdlModel& model, const std::vector<Sample>& samples, const TrainingOptions& options) {
    if (options.epochs > (std::numeric_limits<std::uint64_t>::max() - model.training_steps()) / samples.size()) {
        throw std::invalid_argument("training step limit exceeded");
    }
    const auto weight = std::accumulate(samples.begin(), samples.end(), 0.0,
        [](double total, const auto& sample) { return total + sample.weight; });
    std::mt19937_64 random(options.shuffle_seed);
    std::vector<std::size_t> order(samples.size());
    std::vector<double> losses;
    std::iota(order.begin(), order.end(), std::size_t{0});
    for (std::size_t epoch = 0; epoch < options.epochs; ++epoch) {
        for (std::size_t left = order.size(); left > 1; --left) {
            const auto count = static_cast<std::uint64_t>(left);
            const auto threshold = (std::uint64_t{0} - count) % count;
            auto selected = random();
            while (selected < threshold) {
                selected = random();
            }
            std::swap(order[left - 1], order[static_cast<std::size_t>(selected % count)]);
        }
        double total = 0.0;
        for (const auto index : order) {
            const auto& sample = samples[index];
            total += sample.weight * model.train_sample(sample.position, sample.outcome, options.learning_rate * sample.weight);
        }
        if (!std::isfinite(total)) {
            throw std::runtime_error("non-finite training loss");
        }
        losses.push_back(total / weight);
    }
    return losses;
}

void validate_recipes(const WdlModel& baseline, const GameSelection& games, const TrainingOptions& options,
    TrainingReport& report) {
    const auto folds = std::min(games.size(), std::size_t{3});
    if (folds < 2) {
        return;
    }
    double uniform_total = 0.0;
    double balanced_total = 0.0;
    for (std::size_t index = 0; index < folds; ++index) {
        GameSelection training, held_out;
        for (std::size_t game = 0; game < games.size(); ++game) {
            (game % folds == index ? held_out : training).push_back(games[game]);
        }
        const auto balanced_samples = training_samples(training, true);
        std::set<std::string> used;
        for (const auto& sample : balanced_samples) {
            used.insert(encoded_position_key(sample.position));
        }
        std::vector<std::vector<const Example*>> unseen;
        std::size_t examples = 0;
        for (const auto* game : held_out) {
            std::vector<const Example*> positions;
            for (const auto& example : *game) {
                if (!used.contains(example.key)) {
                    positions.push_back(&example);
                }
            }
            if (!positions.empty()) {
                examples += positions.size();
                unseen.push_back(std::move(positions));
            }
        }
        if (unseen.empty()) {
            continue;
        }
        auto uniform = baseline;
        auto balanced = baseline;
        (void)fit(uniform, training_samples(training, false), options);
        (void)fit(balanced, balanced_samples, options);
        const auto mean_by_game = [&unseen](const WdlModel& model) {
            double total = 0.0;
            for (const auto& game : unseen) {
                double loss = 0.0;
                for (const auto* example : game) {
                    loss += model.cross_entropy(example->position, example->outcome);
                }
                total += loss / static_cast<double>(game.size());
            }
            if (!std::isfinite(total)) {
                throw std::runtime_error("non-finite validation loss");
            }
            return total / static_cast<double>(unseen.size());
        };
        const auto uniform_loss = mean_by_game(uniform);
        const auto balanced_loss = mean_by_game(balanced);
        report.validation.push_back({index + 1, unseen.size(), examples, mean_by_game(baseline), uniform_loss, balanced_loss});
        uniform_total += uniform_loss * static_cast<double>(unseen.size());
        balanced_total += balanced_loss * static_cast<double>(unseen.size());
    }
    report.balanced = report.validation.size() >= 2 && balanced_total < uniform_total;
}

} // namespace

std::string encoded_position_key(const Position& position) {
    constexpr std::string_view digits = "0123456789abcdef";
    const auto key = position.repetition_key();
    std::string encoded;
    encoded.reserve(2 * key.size());
    for (const char value : key) {
        const auto byte = static_cast<unsigned char>(value);
        encoded += digits[byte >> 4U];
        encoded += digits[byte & 15U];
    }
    return encoded;
}

namespace {
template<class Consume>
void read_games(std::istream& input, TrainingReport& report, Consume consume) {
    std::string line;
    if (!std::getline(input, line) || line != file_header) {
        throw std::invalid_argument("unsupported training game export header");
    }
    while (std::getline(input, line)) {
        try {
            consume(read_game(line, report));
        } catch (const std::invalid_argument& error) {
            throw std::invalid_argument("training game " + std::to_string(report.games + 1) + ": " + error.what());
        }
    }
    if (!input.eof() || input.bad() || report.games == 0) {
        throw std::invalid_argument("training game export is empty or unreadable");
    }
}
} // namespace

void validate_games(std::istream& input, std::ostream& output, std::size_t opening_plies) {
    TrainingReport report;
    read_games(input, report, [&](const TrainingGame& game) {
        if (opening_plies != 0) {
            if (opening_plies >= game.size()) {
                throw std::runtime_error("no play after opening");
            }
            const auto& first = game[opening_plies];
            output << first.key << '\t' << first.position.fen() << '\n';
        }
        report.position_keys.clear();
    });
    output << "games=" << report.games << "\nexamples=" << report.examples << '\n';
}

TrainingReport train_games(WdlModel& model, std::istream& input, const TrainingOptions& options) {
    if (options.epochs == 0 || !std::isfinite(options.learning_rate) || options.learning_rate <= 0.0) {
        throw std::invalid_argument("training requires a positive epoch count and finite learning rate");
    }
    TrainingReport report;
    std::vector<TrainingGame> games;
    read_games(input, report, [&](TrainingGame game) { games.push_back(std::move(game)); });
    GameSelection all;
    for (const auto& game : games) {
        all.push_back(&game);
    }
    report.unique_archive_positions = report.position_keys.size();
    report.balanced = options.balanced;
    if (options.compare_recipes) {
        validate_recipes(model, all, options, report);
    }
    if (options.compare_recipes || options.balanced) {
        for (const auto& game : games) {
            for (const auto& example : game) {
                report.position_keys.insert(encoded_position_key(example.position.flipped_colors()));
            }
        }
    }
    const auto samples = training_samples(all, report.balanced);
    report.updates_per_epoch = samples.size();
    auto candidate = model;
    report.epoch_losses = fit(candidate, samples, options);
    model = std::move(candidate);
    return report;
}

} // namespace chess

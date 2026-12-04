#include "chess/training.hpp"

#include "chess/game.hpp"
#include "chess/notation.hpp"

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

void read_game(std::string_view line, std::vector<Example>& examples, TrainingReport& report) {
    const auto [initial_fen, result, termination, dead_budget, witness_budget, intended, move_text] =
        split_game(line);
    const auto winner = parse_result(result);
    const auto dead = parse_budget(dead_budget);
    const auto witness = parse_budget(witness_budget);
    Game game(Position::from_fen(initial_fen));
    const auto first_example = examples.size();
    std::istringstream input{std::string(move_text)};
    for (std::string text; input >> text;) {
        const auto move = parse_coordinate(text);
        const auto current = game.position();
        if (!move || game.status(dead, witness).termination != Termination::ongoing || !game.replay(*move)) {
            throw std::invalid_argument("illegal move or unresolved game history at " + text);
        }
        const auto outcome = winner ? (*winner == current.turn() ? Outcome::win : Outcome::loss) : Outcome::draw;
        ++report.outcomes[static_cast<std::size_t>(outcome)];
        report.position_keys.insert(encoded_position_key(current));
        examples.push_back({current, outcome});
    }
    if (examples.size() == first_example) {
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

TrainingReport train_games(WdlModel& model, std::istream& input, const TrainingOptions& options) {
    if (options.epochs == 0 || !std::isfinite(options.learning_rate) || options.learning_rate <= 0.0) {
        throw std::invalid_argument("training requires a positive epoch count and finite learning rate");
    }
    std::string line;
    if (!std::getline(input, line) || line != file_header) {
        throw std::invalid_argument("unsupported training game export header");
    }
    TrainingReport report;
    std::vector<Example> examples;
    while (std::getline(input, line)) {
        try {
            read_game(line, examples, report);
        } catch (const std::invalid_argument& error) {
            throw std::invalid_argument("training game " + std::to_string(report.games + 1) + ": " + error.what());
        }
    }
    if (!input.eof() || input.bad() || examples.empty()) {
        throw std::invalid_argument("training game export is empty or unreadable");
    }
    report.examples = examples.size();
    if (options.epochs > (std::numeric_limits<std::uint64_t>::max() - model.training_steps()) / report.examples) {
        throw std::invalid_argument("training step limit exceeded");
    }
    auto candidate = model;
    std::mt19937_64 random(options.shuffle_seed);
    std::vector<std::size_t> order(examples.size());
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
            const auto& example = examples[index];
            total += candidate.train_sample(example.position, example.outcome, options.learning_rate);
        }
        if (!std::isfinite(total)) {
            throw std::runtime_error("non-finite training loss");
        }
        report.epoch_losses.push_back(total / static_cast<double>(examples.size()));
    }
    model = std::move(candidate);
    return report;
}

} // namespace chess

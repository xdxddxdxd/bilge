#pragma once

#include "chess/game.hpp"

#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace chess {

[[nodiscard]] std::optional<Move> parse_coordinate(std::string_view text);
[[nodiscard]] std::string coordinate(Move move);
[[nodiscard]] std::optional<Move> parse_san(const Position& position, std::string_view text);
[[nodiscard]] std::string san(const Position& position, Move move);

struct PgnElement {
    enum class Kind { move, comment, nag, variation };
    Kind kind;
    Move move{};
    std::string text;
    std::vector<PgnElement> variation;
};

struct PgnGame {
    std::vector<std::pair<std::string, std::string>> tags;
    std::string start_fen{initial_fen};
    std::vector<PgnElement> movetext;
    std::string result = "*";
    std::vector<std::string> unresolved_fens;

    [[nodiscard]] bool undetermined() const { return !unresolved_fens.empty(); }
};

[[nodiscard]] std::vector<PgnGame> parse_pgn(
    std::string_view text, std::size_t dead_budget = default_dead_budget);
[[nodiscard]] std::string write_pgn(const PgnGame& game);

} // namespace chess

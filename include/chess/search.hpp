#pragma once

#include "chess/game.hpp"

#include <cstddef>
#include <functional>
#include <optional>
#include <stop_token>
#include <string>
#include <variant>

namespace chess {

inline constexpr unsigned search_depth = 3;
inline constexpr int search_mate_score = 1'000'000;

// Scores are from the side-to-move perspective. Mate scores are reserved.
// An empty evaluator assigns zero to ongoing positions at the depth limit.
using Evaluator = std::function<int(const Position&)>;

struct DrawClaimAction {
    Claim claim;
    std::optional<Move> intended;
    bool operator==(const DrawClaimAction&) const = default;
};

using SearchAction = std::variant<Move, DrawClaimAction>;

struct SearchResult {
    std::optional<int> score;
    std::optional<SearchAction> action;
    std::size_t nodes;
    std::optional<std::string> unresolved_fen;
};

// The copied game retains repetition history. An unresolved result has no
// score or action and includes the FEN of the first inconclusive node. A
// stopped search also has no score or action and leaves the FEN empty.
[[nodiscard]] SearchResult search(Game game, const Evaluator& evaluate = {},
    std::size_t dead_budget = default_dead_budget, std::stop_token stop = {}, std::size_t witness_retry_budget = 0);

} // namespace chess

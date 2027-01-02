#pragma once

#include "chess/game.hpp"

#include <chrono>
#include <cstddef>
#include <functional>
#include <optional>
#include <stop_token>
#include <string>
#include <variant>

namespace chess {

inline constexpr unsigned search_depth = 3;
inline constexpr unsigned max_search_depth = 5;
constexpr bool valid_depth(unsigned depth) {
    return depth >= search_depth && depth <= max_search_depth;
}
inline constexpr int search_mate_score = 1'000'000;

// Scores are from the side-to-move perspective. Mate scores are reserved.
// A cached evaluator must give the same score for equal positions within a search.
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

struct SearchOptions {
    unsigned quiescence = 0;
    bool transpositions = false;
    bool iterative = false;
};

struct SearchTiming {
    std::size_t tt_hits = 0;
    std::size_t qnodes = 0;
    std::chrono::steady_clock::duration rules{};
    std::chrono::steady_clock::duration model{};
    RuleTiming rule_breakdown;
    std::size_t rule_cache_hits = 0;
    std::size_t leaf_cache_hits = 0;

    bool operator==(const SearchTiming&) const = default;
};

// The copied game retains repetition history. An unresolved result has no
// score or action and includes an inconclusive FEN. A proven cutoff or move
// whose score cannot be improved by an inconclusive node can still be used. A
// stopped search also has no score or action and leaves the FEN empty.
// If provided, timing accumulates checks and evaluator work, even on a stop.
[[nodiscard]] SearchResult search(Game game, const Evaluator& evaluate = {},
    std::size_t dead_budget = default_dead_budget, std::stop_token stop = {}, std::size_t witness_retry_budget = 0,
    SearchTiming* timing = nullptr, bool cache_leaves = true, unsigned depth = search_depth,
    SearchOptions options = {});

} // namespace chess

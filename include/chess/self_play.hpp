#pragma once

#include "chess/search.hpp"

#include <cstddef>
#include <cstdint>
#include <optional>
#include <stop_token>
#include <string>
#include <vector>

namespace chess {

enum class SelfPlayEnd { complete, ply_limit, interrupted, undetermined };

struct SelfPlayOptions {
    std::uint64_t seed;
    std::size_t max_plies;
    double epsilon;
    std::size_t dead_budget = default_dead_budget;
    std::size_t witness_retry_budget = 0;
};

struct SelfPlayMove {
    Move move;
    bool explored;
    std::optional<std::size_t> search_nodes;
    bool operator==(const SelfPlayMove&) const = default;
};

struct SelfPlayResult {
    SelfPlayEnd end;
    std::vector<SelfPlayMove> moves;
    std::optional<GameStatus> final_status;
    std::optional<DrawClaimAction> claim;
    std::optional<std::string> unresolved_fen;
};

// Stop requests are handled between half-moves. Only complete games have a final status.
[[nodiscard]] SelfPlayResult play_self_game(Position initial, const Evaluator& white,
    const Evaluator& black, const SelfPlayOptions& options, std::stop_token stop = {});

} // namespace chess

#pragma once

#include "chess/search.hpp"

#include <cstddef>
#include <cstdint>
#include <functional>
#include <optional>
#include <span>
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
    bool profile_timing = false;
    unsigned white_depth = search_depth;
    unsigned black_depth = search_depth;
    SearchOptions white_search{};
    SearchOptions black_search{};
};

struct SelfPlayTiming {
    std::chrono::steady_clock::duration elapsed{};
    std::chrono::steady_clock::duration search{};
    SearchTiming components;

    bool operator==(const SelfPlayTiming&) const = default;
};

struct SelfPlayMove {
    Move move;
    bool explored;
    std::optional<std::size_t> search_nodes;
    std::optional<SelfPlayTiming> timing;
    bool operator==(const SelfPlayMove&) const = default;
};

struct SelfPlayResult {
    SelfPlayEnd end;
    std::vector<SelfPlayMove> moves;
    std::optional<GameStatus> final_status;
    std::optional<DrawClaimAction> claim;
    std::optional<std::string> unresolved_fen;
    std::optional<SelfPlayTiming> final_turn_timing;
};

using SelfPlayProgress = std::function<void(std::size_t, Move)>;

// A prefix restores the game and its exploration stream. The limit, returned
// moves and progress callback apply to the new part of the game.
// Only complete games have a final status.
[[nodiscard]] SelfPlayResult play_self_game(Position initial, const Evaluator& white,
    const Evaluator& black, const SelfPlayOptions& options, std::stop_token stop = {},
    std::span<const Move> prefix = {}, const SelfPlayProgress& progress = {});

} // namespace chess

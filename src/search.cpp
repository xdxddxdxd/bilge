#include "chess/search.hpp"
#include "timing.hpp"

#include <algorithm>
#include <stdexcept>
#include <unordered_map>
#include <utility>

namespace chess {
namespace {

constexpr int infinity = search_mate_score + 1;
constexpr int lowest_mate_score = search_mate_score - static_cast<int>(search_depth);

std::optional<DrawClaimAction> draw_action(DrawClaims available, std::optional<Move> intended) {
    if (available.threefold) {
        return DrawClaimAction{Claim::threefold, intended};
    }
    if (available.fifty_moves) {
        return DrawClaimAction{Claim::fifty_moves, intended};
    }
    return std::nullopt;
}

bool can_announce_draw(const Game& game) {
    // The third occurrence needs two cycles of at least four plies each.
    const auto halfmove = game.position().halfmove_clock();
    return halfmove >= 99 || (halfmove >= 7 && game.ply_count() >= 7);
}

std::optional<DrawClaimAction> find_draw(const Game& game, DrawClaims available,
    const std::vector<Move>& moves, RuleTiming* timing) {
    if (auto claim = draw_action(available, std::nullopt)) {
        return claim;
    }
    if (!can_announce_draw(game)) {
        return std::nullopt;
    }
    // The caller already established that the game is ongoing.
    for (const auto move : moves) {
        if (auto claim = draw_action(game.draw_claims_after(move, 0, timing), move)) {
            return claim;
        }
    }
    return std::nullopt;
}

struct NodeResult {
    std::optional<int> score;
    std::optional<SearchAction> action;
    std::optional<std::string> unresolved_fen = std::nullopt;
};

struct Search {
    const Evaluator& evaluate;
    std::size_t dead_budget;
    std::size_t witness_retry_budget;
    std::stop_token stop;
    SearchTiming* timing;
    std::size_t nodes = 0;
    std::unordered_map<std::string, GameStatus> verified_statuses;

    GameStatus position_status(const Game& game, std::size_t budget, RuleTiming* rule_timing) {
        if (budget == 0 || budget == material_only_dead_check || game.position().halfmove_clock() != 0) {
            return game.status(budget, witness_retry_budget, rule_timing);
        }

        // At halfmove zero, positions before the last pawn move or capture
        // cannot recur. The same FEN therefore has the same rule state.
        auto key = game.position().fen();
        if (const auto found = verified_statuses.find(key); found != verified_statuses.end()) {
            if (timing) {
                ++timing->rule_cache_hits;
            }
            return found->second;
        }
        const auto status = game.status(budget, witness_retry_budget, rule_timing);
        if (status.termination != Termination::undetermined) {
            verified_statuses.emplace(std::move(key), status);
        }
        return status;
    }

    NodeResult visit(Game& game, unsigned depth, int alpha, int beta) {
        if (stop.stop_requested()) {
            return {};
        }
        ++nodes;
        const bool zero_leaf = depth == 0 && !evaluate;
        auto* rules = timing ? &timing->rules : nullptr;
        auto* rule_timing = timing ? &timing->rule_breakdown : nullptr;
        // At a zero-valued leaf, a dead position and an ongoing position
        // have the same score. Immediate rules still detect mate and draws.
        const auto status = detail::measure(rules, [&] {
            return position_status(game, zero_leaf ? 0 : dead_budget, rule_timing);
        });
        const auto ply = static_cast<int>(search_depth - depth);
        if (status.winner) {
            return {-search_mate_score + ply, std::nullopt};
        }
        if (status.terminal() || zero_leaf) {
            return {0, std::nullopt};
        }
        if (status.termination == Termination::undetermined) {
            return {std::nullopt, std::nullopt, game.position().fen()};
        }

        if (depth == 0) {
            const auto score = detail::measure(timing ? &timing->model : nullptr, [&] {
                return evaluate(game.position());
            });
            if (score <= -lowest_mate_score || score >= lowest_mate_score) {
                throw std::invalid_argument("evaluation score is in the reserved mate range");
            }
            if (score < 0 && (status.claims.threefold || status.claims.fifty_moves ||
                (can_announce_draw(game) && detail::measure(rules, [&] {
                    return find_draw(game, status.claims, game.position().legal_moves(), rule_timing);
                })))) {
                return {0, std::nullopt};
            }
            return {score, std::nullopt};
        }

        const auto moves = game.position().legal_moves();
        const auto draw = detail::measure(rules, [&] { return find_draw(game, status.claims, moves, rule_timing); });
        NodeResult best{-infinity, std::nullopt};
        if (draw) {
            best = {0, *draw};
            alpha = std::max(alpha, 0);
            if (alpha >= beta) {
                return best;
            }
        }

        std::optional<std::string> unresolved_child;
        for (const auto move : moves) {
            if (!game.replay(move)) {
                throw std::logic_error("search could not apply a generated legal move");
            }
            auto child = visit(game, depth - 1, -beta, -alpha);
            if (!game.undo_move()) {
                throw std::logic_error("search could not undo a generated legal move");
            }
            if (!child.score) {
                if (stop.stop_requested()) {
                    return {};
                }
                if (!unresolved_child) {
                    unresolved_child = std::move(child.unresolved_fen);
                }
                continue;
            }

            const auto score = -*child.score;
            if (score > *best.score) {
                best = {score, move};
            }
            alpha = std::max(alpha, score);
            // Mate on the next move is the highest possible score here.
            if (alpha >= beta || score == search_mate_score - ply - 1) {
                return best;
            }
        }
        // An inconclusive child was neither checkmate nor a completed draw.
        // A later win through that child can mate no earlier than ply + 3.
        // Only return a score if it meets the upper bound of every such move.
        const auto unknown_upper_bound = std::max(lowest_mate_score - 1, search_mate_score - ply - 3);
        if (unresolved_child && *best.score < unknown_upper_bound) {
            return {std::nullopt, std::nullopt, std::move(unresolved_child)};
        }
        return best;
    }
};

} // namespace

SearchResult search(Game game, const Evaluator& evaluate, std::size_t dead_budget, std::stop_token stop,
    std::size_t witness_retry_budget, SearchTiming* timing) {
    Search state{evaluate, dead_budget, witness_retry_budget, stop, timing, 0, {}};
    auto result = state.visit(game, search_depth, -infinity, infinity);
    if (stop.stop_requested()) {
        return {std::nullopt, std::nullopt, state.nodes, std::nullopt};
    }
    return {result.score, std::move(result.action), state.nodes, std::move(result.unresolved_fen)};
}

} // namespace chess

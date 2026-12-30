#include "chess/search.hpp"
#include "timing.hpp"

#include <algorithm>
#include <array>
#include <stdexcept>
#include <unordered_map>
#include <utility>
#include <vector>

namespace chess {
namespace detail {

// Only for search nodes whose status has already been established as ongoing.
struct SearchAccess {
    static std::size_t leaf_index(const Game& game) {
        // Reuse the key already built by apply_move. It only selects a slot.
        const auto& key = game.history_.empty() ? game.initial_key_ : game.history_.back().key;
        return std::hash<std::string>{}(key);
    }

    // Only the moves generated at this node enter these two paths.
    static void apply(Game& game, Move move) {
        auto next = game.position_;
        const auto undo = next.make_generated_move(move);
        game.record_move(next, undo);
    }

    static DrawClaims claims(const Game& game, Move move, RuleTiming* timing) {
        auto next = game.position_;
        (void)next.make_generated_move(move);
        return game.claims_for(next, timing);
    }

    static bool can_announce_draw(const Game& game) {
        const auto clock = game.position_.halfmove_clock();
        if (clock >= 99) {
            return true;
        }
        const auto count = game.history_.size();
        if (clock < 7 || count < 7) {
            return false;
        }
        // Two earlier occurrences must have the next side to move. Each
        // return takes at least four plies, including the proposed return.
        const auto first = game.first_repetition_ply();
        const auto key = [&](std::size_t ply) -> const std::string& {
            return ply == 0 ? game.initial_key_ : game.history_[ply - 1].key;
        };
        for (auto later = count - 3; later >= first + 4; later -= 2) {
            for (auto earlier = later; earlier >= first + 4; earlier -= 2) {
                if (key(earlier - 4) == key(later)) {
                    return true;
                }
            }
        }
        return false;
    }
};

} // namespace detail
namespace {

constexpr int infinity = search_mate_score + 1;

std::optional<DrawClaimAction> draw_action(DrawClaims available, std::optional<Move> intended) {
    if (available.threefold) {
        return DrawClaimAction{Claim::threefold, intended};
    }
    if (available.fifty_moves) {
        return DrawClaimAction{Claim::fifty_moves, intended};
    }
    return std::nullopt;
}

std::optional<DrawClaimAction> find_draw(const Game& game, DrawClaims available,
    const std::vector<Move>* moves, RuleTiming* timing) {
    if (auto claim = draw_action(available, std::nullopt)) {
        return claim;
    }
    if (!detail::SearchAccess::can_announce_draw(game)) {
        return std::nullopt;
    }
    const auto generated = moves ? std::vector<Move>{} : game.position().legal_moves();
    for (const auto move : moves ? *moves : generated) {
        if (auto claim = draw_action(detail::SearchAccess::claims(game, move, timing), move)) {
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

// Direct-mapped, local to one root and evaluator. Only exact raw evaluations
// are stored, never a draw adjustment, mate distance or alpha-beta bound.
struct LeafEntry {
    Position position;
    int score;
};

constexpr std::size_t leaf_slots = 512;
using LeafTable = std::vector<std::optional<LeafEntry>>;

// Reuse successful replies across siblings, without assigning piece values.
// A hint is only played if present in this node's complete legal move list.
struct ReplyOrder {
    std::array<Move, 2> recent{};

    void remember(Move move) {
        if (move != recent[0]) {
            recent[1] = recent[0];
            recent[0] = move;
        }
    }

    void prioritize(std::vector<Move>& moves) const {
        auto first = moves.begin();
        for (const auto hint : recent) {
            if (hint.from == no_square) {
                break;
            }
            const auto found = std::find(first, moves.end(), hint);
            if (found != moves.end()) {
                std::rotate(first, found, found + 1);
                ++first;
            }
        }
    }
};

struct Search {
    const Evaluator& evaluate;
    std::size_t dead_budget;
    std::size_t witness_retry_budget;
    std::stop_token stop;
    SearchTiming* timing;
    std::size_t nodes = 0;
    std::unordered_map<std::string, GameStatus> verified_statuses;
    LeafTable leaves;
    unsigned root_depth;
    int lowest_mate_score = search_mate_score - static_cast<int>(root_depth);
    std::array<ReplyOrder, max_search_depth> replies{};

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
        std::optional<LeafEntry>* slot = nullptr;
        bool hit = false;
        if (depth == 0 && !leaves.empty()) {
            slot = &leaves[detail::SearchAccess::leaf_index(game) % leaf_slots];
            hit = slot->has_value() && (*slot)->position == game.position();
            if (hit) {
                if (timing) {
                    ++timing->leaf_cache_hits;
                }
                // In material mode a previously evaluated position is ongoing
                // unless the history now permits a draw. Even a prospective
                // third occurrence needs seven reversible plies.
                if (dead_budget == material_only_dead_check && game.position().halfmove_clock() < 7) {
                    return {(*slot)->score, std::nullopt};
                }
            }
        }
        const bool zero_leaf = depth == 0 && !evaluate;
        auto* rules = timing ? &timing->rules : nullptr;
        auto* rule_timing = timing ? &timing->rule_breakdown : nullptr;
        // At a zero-valued leaf, a dead position and an ongoing position
        // have the same score. Immediate rules still detect mate and draws.
        const auto status = detail::measure(rules, [&] {
            return position_status(game, zero_leaf ? 0 : dead_budget, rule_timing);
        });
        const auto ply = static_cast<int>(root_depth - depth);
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
            const auto score = hit ? (*slot)->score : detail::measure(timing ? &timing->model : nullptr, [&] {
                return evaluate(game.position());
            });
            if (score <= -lowest_mate_score || score >= lowest_mate_score) {
                throw std::invalid_argument("evaluation score is in the reserved mate range");
            }
            if (slot && !hit) {
                slot->emplace(game.position(), score);
            }
            if (score < 0 && detail::measure(rules, [&] {
                    return find_draw(game, status.claims, nullptr, rule_timing);
                })) {
                return {0, std::nullopt};
            }
            return {score, std::nullopt};
        }

        auto moves = game.position().legal_moves();
        const auto draw = detail::measure(rules, [&] { return find_draw(game, status.claims, &moves, rule_timing); });
        NodeResult best{-infinity, std::nullopt};
        if (draw) {
            best = {0, *draw};
            alpha = std::max(alpha, 0);
            if (alpha >= beta) {
                return best;
            }
        }

        // Preserve root tie-breaking and the full proof mode's unresolved paths.
        auto* order = depth < root_depth && dead_budget == material_only_dead_check && evaluate
            ? &replies[depth] : nullptr;
        if (order) {
            order->prioritize(moves);
        }
        std::optional<std::string> unresolved_child;
        for (const auto move : moves) {
            detail::SearchAccess::apply(game, move);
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
                if (order) {
                    order->remember(move);
                }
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
        if (order && best.action) {
            if (const auto* move = std::get_if<Move>(&*best.action)) {
                order->remember(*move);
            }
        }
        return best;
    }
};

} // namespace

SearchResult search(Game game, const Evaluator& evaluate, std::size_t dead_budget, std::stop_token stop,
    std::size_t witness_retry_budget, SearchTiming* timing, bool cache_leaves, unsigned depth) {
    if (!valid_depth(depth)) {
        throw std::invalid_argument("search depth must be 3, 4 or 5");
    }
    Search state{evaluate, dead_budget, witness_retry_budget, stop, timing, 0, {},
        LeafTable(cache_leaves && evaluate ? leaf_slots : 0), depth};
    auto result = state.visit(game, depth, -infinity, infinity);
    if (stop.stop_requested()) {
        return {std::nullopt, std::nullopt, state.nodes, std::nullopt};
    }
    return {result.score, std::move(result.action), state.nodes, std::move(result.unresolved_fen)};
}

} // namespace chess

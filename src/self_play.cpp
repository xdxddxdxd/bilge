#include "chess/self_play.hpp"

#include <cmath>
#include <random>
#include <stdexcept>
#include <utility>

namespace chess {
namespace {

Move explore_move(const Position& position, std::mt19937_64& random) {
    const auto moves = position.legal_moves();
    if (moves.empty()) {
        throw std::logic_error("an ongoing game must have a legal move");
    }
    const auto count = static_cast<std::uint64_t>(moves.size());
    // Rejection sampling keeps the choice uniform and independent of the standard library's distributions.
    const auto threshold = (std::uint64_t{0} - count) % count;
    auto value = random();
    while (value < threshold) {
        value = random();
    }
    return moves[static_cast<std::size_t>(value % count)];
}

} // namespace

SelfPlayResult play_self_game(Position initial, const Evaluator& white, const Evaluator& black,
    const SelfPlayOptions& options, std::stop_token stop) {
    if (!std::isfinite(options.epsilon) || options.epsilon < 0.0 || options.epsilon > 1.0) {
        throw std::invalid_argument("self-play epsilon must be between zero and one");
    }

    Game game(std::move(initial));
    std::mt19937_64 random(options.seed);
    std::vector<SelfPlayMove> moves;
    for (;;) {
        const auto status = game.status(options.dead_budget, options.witness_retry_budget);
        if (status.terminal()) {
            return {SelfPlayEnd::complete, std::move(moves), status, std::nullopt, std::nullopt};
        }
        if (stop.stop_requested()) {
            return {SelfPlayEnd::interrupted, std::move(moves), std::nullopt, std::nullopt, std::nullopt};
        }
        if (status.termination == Termination::undetermined) {
            return {SelfPlayEnd::undetermined, std::move(moves), std::nullopt, std::nullopt, game.position().fen()};
        }
        if (moves.size() == options.max_plies) {
            return {SelfPlayEnd::ply_limit, std::move(moves), std::nullopt, std::nullopt, std::nullopt};
        }

        const bool explore = static_cast<double>(random() >> 11) * 0x1p-53 < options.epsilon;
        Move move;
        std::optional<std::size_t> search_nodes;
        if (explore) {
            move = explore_move(game.position(), random);
        } else {
            const auto& evaluate = game.position().turn() == Color::white ? white : black;
            const auto result = search(game, evaluate, options.dead_budget, stop, options.witness_retry_budget);
            if (stop.stop_requested()) {
                return {SelfPlayEnd::interrupted, std::move(moves), std::nullopt, std::nullopt, std::nullopt};
            }
            if (!result.score) {
                return {SelfPlayEnd::undetermined, std::move(moves), std::nullopt, std::nullopt, result.unresolved_fen};
            }
            if (!result.action) {
                throw std::logic_error("search returned no action for an ongoing game");
            }
            if (const auto* claim = std::get_if<DrawClaimAction>(&*result.action)) {
                if (!game.claim_draw(claim->claim, claim->intended, options.dead_budget, options.witness_retry_budget)) {
                    throw std::logic_error("search returned an invalid draw claim");
                }
                return {SelfPlayEnd::complete, std::move(moves), game.status(0), *claim, std::nullopt};
            }
            move = std::get<Move>(*result.action);
            search_nodes = result.nodes;
        }

        // The current position was proven ongoing before selecting its move.
        if (!game.replay(move)) {
            throw std::logic_error("self-play could not apply its selected move");
        }
        moves.push_back({move, explore, search_nodes});
    }
}

} // namespace chess

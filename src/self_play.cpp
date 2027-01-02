#include "chess/self_play.hpp"
#include "timing.hpp"

#include <cmath>
#include <random>
#include <stdexcept>
#include <utility>

namespace chess {
namespace {

bool should_explore(std::mt19937_64& random, double epsilon) {
    return static_cast<double>(random() >> 11) * 0x1p-53 < epsilon;
}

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
    const SelfPlayOptions& options, std::stop_token stop, std::span<const Move> prefix,
    const SelfPlayProgress& progress) {
    if (!std::isfinite(options.epsilon) || options.epsilon < 0.0 || options.epsilon > 1.0) {
        throw std::invalid_argument("self-play epsilon must be between zero and one");
    }

    if (!valid_depth(options.white_depth) || !valid_depth(options.black_depth)) {
        throw std::invalid_argument("self-play depth must be 3, 4 or 5");
    }
    Game game(std::move(initial));
    std::mt19937_64 random(options.seed);
    for (const auto move : prefix) {
        if (game.status(options.dead_budget, options.witness_retry_budget).termination != Termination::ongoing) {
            throw std::invalid_argument("cannot resume self-play after an ended or unresolved position");
        }
        if (should_explore(random, options.epsilon) && explore_move(game.position(), random) != move) {
            throw std::invalid_argument("self-play history does not match its exploration seed and policy");
        }
        if (!game.replay(move)) {
            throw std::invalid_argument("illegal move in self-play history");
        }
    }
    std::vector<SelfPlayMove> moves;
    for (;;) {
        const auto started = options.profile_timing ? detail::Clock::now() : detail::Clock::time_point{};
        auto timing = options.profile_timing ? std::optional{SelfPlayTiming{}} : std::nullopt;
        const auto finish_timing = [&] {
            if (timing) {
                timing->elapsed = detail::Clock::now() - started;
            }
            return timing;
        };
        auto* rules = timing ? &timing->components.rules : nullptr;
        auto* rule_timing = timing ? &timing->components.rule_breakdown : nullptr;
        const auto status = detail::measure(rules, [&] {
            return game.status(options.dead_budget, options.witness_retry_budget, rule_timing);
        });
        if (status.terminal()) {
            return {SelfPlayEnd::complete, std::move(moves), status, std::nullopt, std::nullopt, finish_timing()};
        }
        if (stop.stop_requested()) {
            return {SelfPlayEnd::interrupted, std::move(moves), std::nullopt, std::nullopt, std::nullopt, finish_timing()};
        }
        if (status.termination == Termination::undetermined) {
            return {SelfPlayEnd::undetermined, std::move(moves), std::nullopt, std::nullopt, game.position().fen(),
                finish_timing()};
        }
        if (moves.size() == options.max_plies) {
            return {SelfPlayEnd::ply_limit, std::move(moves), std::nullopt, std::nullopt, std::nullopt, finish_timing()};
        }

        const bool explore = should_explore(random, options.epsilon);
        Move move;
        std::optional<std::size_t> search_nodes;
        if (explore) {
            move = explore_move(game.position(), random);
        } else {
            const bool whites_turn = game.position().turn() == Color::white;
            const auto& evaluate = whites_turn ? white : black;
            const auto result = detail::measure(timing ? &timing->search : nullptr, [&] {
                return search(game, evaluate, options.dead_budget, stop, options.witness_retry_budget,
                    timing ? &timing->components : nullptr, true,
                    whites_turn ? options.white_depth : options.black_depth,
                    whites_turn ? options.white_search : options.black_search);
            });
            if (stop.stop_requested()) {
                return {SelfPlayEnd::interrupted, std::move(moves), std::nullopt, std::nullopt, std::nullopt,
                    finish_timing()};
            }
            if (!result.score) {
                return {SelfPlayEnd::undetermined, std::move(moves), std::nullopt, std::nullopt, result.unresolved_fen,
                    finish_timing()};
            }
            if (!result.action) {
                throw std::logic_error("search returned no action for an ongoing game");
            }
            if (const auto* claim = std::get_if<DrawClaimAction>(&*result.action)) {
                const auto claimed = detail::measure(rules, [&] {
                    return game.claim_draw(claim->claim, claim->intended, options.dead_budget,
                        options.witness_retry_budget, rule_timing);
                });
                if (!claimed) {
                    throw std::logic_error("search returned an invalid draw claim");
                }
                return {SelfPlayEnd::complete, std::move(moves), game.status(0), *claim, std::nullopt, finish_timing()};
            }
            move = std::get<Move>(*result.action);
            search_nodes = result.nodes;
        }

        // The current position was proven ongoing before selecting its move.
        if (!game.replay(move)) {
            throw std::logic_error("self-play could not apply its selected move");
        }
        moves.push_back({move, explore, search_nodes, finish_timing()});
        if (progress) {
            progress(moves.size(), move);
        }
    }
}

} // namespace chess

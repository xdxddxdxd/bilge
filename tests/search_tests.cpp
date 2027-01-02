#include "chess/notation.hpp"
#include "chess/search.hpp"

#include <algorithm>
#include <iostream>
#include <stdexcept>
#include <string_view>

namespace {

using namespace chess;

void require(bool condition, std::string_view message) {
    if (!condition) {
        throw std::runtime_error(std::string(message));
    }
}

bool any_claim(DrawClaims claims) {
    return claims.threefold || claims.fifty_moves;
}

struct Reference {
    const Evaluator& evaluate;
    std::size_t nodes = 0;
    std::size_t budget = default_dead_budget;
    unsigned depth = search_depth;

    // Simple Minimax with white as the maximizer and no pruning.
    int minimax(const Game& game, unsigned ply) {
        ++nodes;
        const bool at_limit = ply == depth;
        const auto status = game.status(at_limit && !evaluate ? 0 : budget);
        if (status.winner) {
            const auto mate = search_mate_score - static_cast<int>(ply);
            return *status.winner == Color::white ? mate : -mate;
        }
        if (status.terminal() || (at_limit && !evaluate)) {
            return 0;
        }
        require(status.termination == Termination::ongoing, "reference position must be resolved");

        const auto legal = game.position().legal_moves();
        const bool claim = any_claim(status.claims) || std::ranges::any_of(legal, [&](Move move) {
            return any_claim(game.draw_claims_after(move, 0));
        });
        const bool maximize = game.position().turn() == Color::white;
        const auto select = [maximize](int first, int second) {
            return maximize ? std::max(first, second) : std::min(first, second);
        };
        if (at_limit) {
            const auto evaluation = evaluate(game.position());
            const auto white_score = maximize ? evaluation : -evaluation;
            return claim ? select(white_score, 0) : white_score;
        }

        int best = claim ? 0 : (maximize ? -search_mate_score : search_mate_score);
        for (const auto move : legal) {
            auto child = game;
            require(child.replay(move), "reference must apply legal move");
            best = select(best, minimax(child, ply + 1));
        }
        return best;
    }
};

SearchResult compare_with_minimax(const Game& game, const Evaluator& evaluate = {},
    std::size_t budget = default_dead_budget, unsigned depth = search_depth) {
    Reference reference{evaluate, 0, budget, depth};
    const auto white_score = reference.minimax(game, 0);
    const auto expected = game.position().turn() == Color::white ? white_score : -white_score;
    const auto actual = search(game, evaluate, budget, {}, 0, nullptr, true, depth);
    const auto repeated = search(game, evaluate, budget, {}, 0, nullptr, true, depth);
    require(actual.score == expected && !actual.unresolved_fen, "Negamax and Minimax scores must agree");
    require(actual.action == repeated.action && actual.score == repeated.score &&
        actual.nodes == repeated.nodes, "search must repeat action, score and node count");
    require(actual.nodes <= reference.nodes, "pruning must not visit more nodes than Minimax");
    std::cout << "Minimax nodes=" << reference.nodes << " alpha-beta nodes=" << actual.nodes << '\n';
    return actual;
}

void terminal_positions() {
    const Game mate(Position::from_fen("7k/6Q1/5K2/8/8/8/8/8 b - - 150 1"));
    const auto mate_result = search(mate);
    require(mate_result.score == -search_mate_score && !mate_result.action && mate_result.nodes == 1,
        "checkmate must take precedence over the automatic move limit");

    for (const auto fen : {"7k/5K2/6Q1/8/8/8/8/8 b - - 0 1",
        "7k/8/8/8/8/8/8/K7 w - - 0 1", "7k/8/8/8/8/8/Q7/K7 w - - 150 1"}) {
        const auto draw = search(Game(Position::from_fen(fen)));
        require(draw.score == 0 && !draw.action && draw.nodes == 1, "automatic draw must end search");
    }

    const Game can_mate(Position::from_fen("7k/8/5KQ1/8/8/8/8/8 w - - 149 1"));
    const auto result = compare_with_minimax(can_mate);
    require(result.score == search_mate_score - 1 && result.action == SearchAction{*parse_coordinate("g6g7")},
        "mate must beat an available draw claim");

    const Game mate_in_two(Position::from_fen("7k/8/5K2/8/8/8/8/Q7 w - - 0 1"));
    require(compare_with_minimax(mate_in_two).score == search_mate_score - 3,
        "a forced mate on the third ply must be detected at the depth limit");
}

void draw_claims_and_history() {
    const Game can_announce(Position::from_fen("7k/8/8/8/8/8/Q7/K7 w - - 99 1"));
    const auto fifty = search(can_announce);
    require(fifty.score == 0 && fifty.action.has_value(), "fifty-move draw must have value zero");
    const auto* claim = std::get_if<DrawClaimAction>(&*fifty.action);
    require(claim && claim->claim == Claim::fifty_moves && claim->intended,
        "fifty-move draw must carry its intended move");
    auto adjudicated = can_announce;
    require(adjudicated.claim_draw(claim->claim, claim->intended) &&
        adjudicated.position() == can_announce.position(), "a draw claim must not play its intended move");

    Game repetition(Position::from_fen("7k/8/8/8/8/8/Q7/K7 w - - 0 1"));
    for (const auto move : {"a2b2", "h8g8", "b2a2", "g8h8", "a2b2", "h8g8", "b2a2"}) {
        require(repetition.replay(*parse_coordinate(move)), "repetition fixture must replay");
    }
    const auto before = repetition.position();
    const auto before_count = repetition.repetition_count();
    const auto threefold_move = *parse_coordinate("g8h8");
    const auto prospective = search(repetition);
    require(prospective.score == 0 &&
        prospective.action == SearchAction{DrawClaimAction{Claim::threefold, threefold_move}},
        "search must find a threefold draw claim based on the complete move history");
    require(repetition.position() == before && repetition.ply_count() == 7 &&
        repetition.repetition_count() == before_count, "search must preserve the caller's game");

    require(repetition.replay(threefold_move), "the announced move is also legal to play");
    const auto current = search(repetition);
    require(current.score == 0 && current.action == SearchAction{DrawClaimAction{Claim::threefold, std::nullopt}},
        "an existing threefold claim needs no intended move");

    // The first matching position is after a pawn move, with six plies
    // between occurrences and a different side to move at the root.
    Game longer(Position::from_fen("7k/8/8/8/8/8/R3P3/K7 w - - 0 1"));
    for (const auto move : {"e2e3", "h8g8", "a2b2", "g8g7", "b2c2", "g7h8",
                            "c2a2", "h8g8", "a2b2", "g8g7", "b2c2", "g7h8"}) {
        require(longer.replay(*parse_coordinate(move)), "six-ply repetition fixture must replay");
    }
    const auto intended = *parse_coordinate("c2a2");
    require(longer.draw_claims_after(intended).threefold, "third occurrence after pawn move");
    require(search(longer).action == SearchAction{DrawClaimAction{Claim::threefold, intended}},
        "search must find a six-ply repetition after an irreversible move");
}

void evaluator_and_unknown() {
    const Game black_to_move(Position::from_fen("4Q2k/5K2/8/8/8/8/8/8 b - - 0 1"));
    const auto zero = compare_with_minimax(black_to_move);
    require(zero.score == 0 && zero.action && std::holds_alternative<Move>(*zero.action),
        "the zero evaluator must choose a legal move in an ongoing game");

    const Evaluator advantage = [](const Position& position) {
        return position.turn() == Color::white ? 37 : -37;
    };
    require(compare_with_minimax(black_to_move, advantage).score == -37,
        "an advantage for white must be scored from black's perspective at the root");

    const auto unknown = search(black_to_move, {}, 0);
    require(!unknown.score && !unknown.action && unknown.nodes == 1 &&
        unknown.unresolved_fen == black_to_move.position().fen(),
        "inconclusive rules must propagate as an unresolved search");
}

void reply_ordering() {
    const Evaluator varied = [](const Position& position) {
        int value = 0;
        for (const auto c : position.repetition_key()) {
            value = (value * 31 + static_cast<unsigned char>(c)) % 997;
        }
        return value - 498;
    };
    compare_with_minimax(Game{}, varied, material_only_dead_check);
    for (unsigned depth : {3U, 4U, 5U}) {
        compare_with_minimax(Game(Position::from_fen("7k/7p/8/8/8/8/P7/K7 w - - 0 1")),
            varied, material_only_dead_check, depth);
        const Game mate(Position::from_fen("7k/8/5KQ1/8/8/8/8/8 w - - 149 1"));
        const auto win = search(mate, varied, material_only_dead_check, {}, 0, nullptr, true, depth);
        require(win.score == search_mate_score - 1, "mate distance must be relative to requested depth");
    }
    compare_with_minimax(Game(Position::from_fen("7k/8/8/8/8/8/R7/K7 w - - 98 1")),
        varied, material_only_dead_check);
    const Game initial;
    const auto tie = search(initial, [](const Position&) { return 0; }, material_only_dead_check);
    require(tie.score == 0 && tie.action == SearchAction{initial.position().legal_moves().front()},
        "reply ordering must preserve the first equal-scoring root move");
}

void leaf_transpositions() {
    std::size_t calls = 0;
    const Evaluator score = [&](const Position& p) {
        ++calls;
        return -100 + static_cast<int>(p.halfmove_clock()) + static_cast<int>(p.en_passant());
    };
    std::size_t hits = 0;
    const auto compare = [&](const Game& game) {
        calls = 0;
        const auto reference = search(game, score, material_only_dead_check, {}, 0, nullptr, false);
        const auto uncached = calls;
        calls = 0;
        SearchTiming timing;
        const auto cached = search(game, score, material_only_dead_check, {}, 0, &timing);
        require(cached.score == reference.score && cached.action == reference.action &&
            cached.nodes == reference.nodes && cached.unresolved_fen == reference.unresolved_fen,
            "leaf table changed search results");
        require(calls + timing.leaf_cache_hits == uncached, "leaf hit must save a model call");
        hits += timing.leaf_cache_hits;
    };
    compare(Game{});
    compare(Game(Position::from_fen("7k/8/8/8/8/8/R7/K7 w - - 96 1")));
    Game history;
    for (const auto move : {"g1f3", "g8f6", "f3g1", "f6g8", "b1c3", "b8c6"}) {
        require(history.replay(*parse_coordinate(move)), "cache history fixture must replay");
    }
    compare(history);
    require(hits > 0, "expected repeated leaves");
    std::cout << "Leaf cache hits=" << hits << '\n';
}

void p17_search() {
    const Evaluator eval = [](const Position& p) { return p.turn() == Color::white ? 30 : -30; };
    Game game;
    for (const auto move : {"g1f3", "g8f6", "f3g1", "f6g8", "g1f3", "g8f6", "f3g1"}) {
        require(game.replay(*parse_coordinate(move)), "history");
    }
    for (auto q : {0U, 2U}) {
        SearchTiming stats;
        const auto base = search(game, eval, material_only_dead_check, {}, 0, nullptr, false, 3, {q});
        const auto opt = search(game, eval, material_only_dead_check, {}, 0, &stats, true, 3, {q,true,true});
        require(opt.action == base.action && opt.score == base.score && opt.score == 0,
                "prospective draw survives iterative deepening and TT");
        require(!q || stats.qnodes > 0, "extended search visits tactical moves");
    }
    const Game mate(Position::from_fen("k7/8/1K6/5Q2/8/8/8/8 w - - 0 1"));
    require(search(mate, eval, material_only_dead_check, {}, 0, nullptr, true, 3,
                   {2,true,true}).score == search_mate_score - 1, "mate distance");
}

void proven_mate_after_unknown_move() {
    const Game game(Position::from_fen("k7/8/1K6/5Q2/8/8/8/8 w - - 0 1"));
    constexpr std::size_t budget = 20;
    auto alternative = game;
    require(alternative.replay(*parse_coordinate("f5g5")) &&
        alternative.status(budget).termination == Termination::undetermined,
        "an earlier move must have inconclusive rules at this budget");

    const auto result = search(game, {}, budget);
    require(result.score == search_mate_score - 1 && result.action == SearchAction{*parse_coordinate("f5f8")} &&
        !result.unresolved_fen, "an inconclusive alternative must not hide a proven mate in one");
}

} // namespace

int main() {
    try {
        p17_search();
        terminal_positions();
        draw_claims_and_history();
        evaluator_and_unknown();
        leaf_transpositions();
        reply_ordering();
        proven_mate_after_unknown_move();
        return 0;
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}

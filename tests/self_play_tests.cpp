#include "chess/notation.hpp"
#include "chess/self_play.hpp"

#include <array>
#include <iostream>
#include <limits>
#include <stdexcept>

namespace {

using namespace chess;

void require(bool condition, const char* message) {
    if (!condition) {
        throw std::runtime_error(message);
    }
}

void mate_and_exploration() {
    const auto initial = Position::from_fen("7k/8/5KQ1/8/8/8/8/8 w - - 149 1");
    const auto decisive = play_self_game(initial, {}, {}, {1, 1, 0.0});
    require(decisive.end == SelfPlayEnd::complete && decisive.final_status &&
        decisive.final_status->termination == Termination::checkmate &&
        decisive.final_status->winner == Color::white, "mate must finish before the ply limit");
    require(decisive.moves.size() == 1 && decisive.moves[0].move == *parse_coordinate("g6g7") &&
        !decisive.moves[0].explored && decisive.moves[0].search_nodes.value_or(0) > 0,
        "mate must record the action and search node count");

    const auto explored = play_self_game(initial, {}, {}, {5, 1, 1.0});
    const auto repeated = play_self_game(initial, {}, {}, {5, 1, 1.0});
    require(explored.moves == repeated.moves && explored.moves.size() == 1 && explored.moves[0].explored &&
        !explored.moves[0].search_nodes, "a fixed seed must repeat the exploratory action");
    Game replay(initial);
    require(replay.replay(explored.moves[0].move) && replay.status().terminal(),
        "an exploratory move must be legal and replayable");
}

void intended_draw() {
    const auto initial = Position::from_fen("7k/8/8/8/8/8/Q7/K7 w - - 99 1");
    const auto draw = play_self_game(initial, {}, {}, {1, 1, 0.0});
    require(draw.end == SelfPlayEnd::complete && draw.final_status &&
        draw.final_status->termination == Termination::claimed_fifty_moves && !draw.final_status->winner,
        "search must be able to end the game with a claim");
    require(draw.moves.empty() && draw.claim && draw.claim->intended && draw.claim->claim == Claim::fifty_moves,
        "the intended move must be recorded only as part of the claim");
    Game replay(initial);
    require(replay.claim_draw(draw.claim->claim, draw.claim->intended) && replay.ply_count() == 0,
        "the recorded claim must be replayable without a move");
}

void incomplete_game() {
    const auto initial = Position::from_fen("4Q2k/5K2/8/8/8/8/8/8 b - - 0 1");
    const auto bounded = play_self_game(initial, {}, {}, {1, 1, 0.0});
    require(bounded.end == SelfPlayEnd::ply_limit && !bounded.final_status && bounded.moves.size() == 1 &&
        bounded.moves[0].move == *parse_coordinate("h8h7"), "the ply limit must preserve moves without a result");

    std::stop_source stop;
    int evaluations = 0;
    const Evaluator black = [&](const Position&) {
        ++evaluations;
        stop.request_stop();
        return 0;
    };
    const auto interrupted = play_self_game(initial, {}, black,
        {1, 2, 0.0, default_dead_budget, 0, true}, stop.get_token());
    require(interrupted.end == SelfPlayEnd::interrupted && !interrupted.final_status &&
        interrupted.moves.empty() && evaluations == 1, "an interrupted search must stop visiting leaves without playing its action");
    require(interrupted.final_turn_timing.has_value(), "an interrupted search must keep the final turn timing");
    const auto& timing = *interrupted.final_turn_timing;
    require(timing.components.model <= timing.search && timing.search <= timing.elapsed &&
        timing.components.rules + timing.components.model <= timing.elapsed,
        "the recorded work must fit within the elapsed turn time");
    const auto& rules = timing.components.rule_breakdown;
    require(rules.legality + rules.repetition + rules.dead_position <= timing.components.rules,
        "rule components must fit within the total rule time on an interrupted turn");

    const auto uncertain = play_self_game(initial, {}, {}, {1, 1, 0.0, 0});
    require(uncertain.end == SelfPlayEnd::undetermined && !uncertain.final_status &&
        uncertain.moves.empty() && uncertain.unresolved_fen == initial.fen(),
        "an unresolved position must stay resultless");

    bool rejected = false;
    try {
        (void)play_self_game(initial, {}, {}, {1, 1, std::numeric_limits<double>::quiet_NaN()});
    } catch (const std::invalid_argument&) {
        rejected = true;
    }
    require(rejected, "invalid exploration probability must be rejected");
}

void retry_mate_witness() {
    constexpr std::size_t retry_budget = 32'768;
    Game opening;
    for (const auto move : {"h2h4", "g7g5", "e2e4"}) {
        require(opening.replay(*parse_coordinate(move)), "pilot opening move must be legal");
    }
    require(opening.status(1).termination == Termination::undetermined,
        "a small initial budget must leave the pilot opening inconclusive");
    require(opening.status(1, retry_budget).termination == Termination::ongoing,
        "an additional legal mate witness must resolve the pilot opening");

    const Game dead(Position::from_fen("7k/8/8/8/8/8/8/K7 w - - 0 1"));
    require(dead.status(1, retry_budget).termination == Termination::dead_position,
        "an additional mate search must preserve proven dead positions");
}

void resume_game() {
    const auto initial = Position::from_fen("k7/8/8/8/8/8/8/1Q5K w - - 0 1");
    const auto full = play_self_game(initial, {}, {}, {43, 4, 1.0});
    const auto first = play_self_game(initial, {}, {}, {43, 2, 1.0});
    require(full.moves.size() == 4 && first.moves.size() == 2, "fixture must support two self-play segments");
    std::array prefix{first.moves[0].move, first.moves[1].move};
    const auto second = play_self_game(initial, {}, {}, {43, 2, 1.0}, {}, prefix);
    require(second.end == full.end && second.moves.size() == 2 && second.moves[0] == full.moves[2] &&
        second.moves[1] == full.moves[3], "resume must restore the game and the exploration stream");

    const auto legal = initial.legal_moves();
    prefix[0] = legal[0] == prefix[0] ? legal[1] : legal[0];
    bool rejected = false;
    try {
        (void)play_self_game(initial, {}, {}, {43, 2, 1.0}, {}, prefix);
    } catch (const std::invalid_argument&) {
        rejected = true;
    }
    require(rejected, "a different exploration history must be rejected");

    const auto repeated = Position::from_fen("7k/8/8/8/8/8/Q7/K7 w - - 0 1");
    const std::array repetition{*parse_coordinate("a2b2"), *parse_coordinate("h8g8"),
        *parse_coordinate("b2a2"), *parse_coordinate("g8h8"), *parse_coordinate("a2b2"),
        *parse_coordinate("h8g8"), *parse_coordinate("b2a2")};
    const auto draw = play_self_game(repeated, {}, {}, {1, 1, 0.0}, {}, repetition);
    require(draw.end == SelfPlayEnd::complete && draw.moves.empty() && draw.claim &&
        draw.claim->claim == Claim::threefold && draw.claim->intended == parse_coordinate("g8h8"),
        "the resumed game must keep the full history for draw claims");
}

} // namespace

int main() {
    try {
        mate_and_exploration();
        intended_draw();
        incomplete_game();
        retry_mate_witness();
        resume_game();
        std::cout << "Synthetic self-play checks passed\n";
        return 0;
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}

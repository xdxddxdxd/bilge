#include "chess/notation.hpp"

#include <algorithm>
#include <array>
#include <cstdint>
#include <iostream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <vector>

namespace {

using namespace chess;

void require(bool condition, std::string_view detail) {
    if (!condition) {
        throw std::runtime_error(std::string(detail));
    }
}

template <class Function>
void rejects(Function&& operation, std::string_view detail) {
    try {
        operation();
    } catch (const std::invalid_argument&) {
        return;
    }
    throw std::runtime_error(std::string(detail));
}

Move move(std::string_view text) {
    if (const auto parsed = parse_coordinate(text)) {
        return *parsed;
    }
    throw std::runtime_error("invalid test move: " + std::string(text));
}

bool legal(const Position& position, std::string_view input) {
    const auto moves = position.legal_moves();
    return std::find(moves.begin(), moves.end(), move(input)) != moves.end();
}

struct PerftReference {
    std::string_view fen;
    std::array<std::uint64_t, 5> counts;
};
constexpr std::array<PerftReference, 6> perft_references{{
    {initial_fen, {20, 400, 8902, 197281, 4865609}},
    {"r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1",
        {48, 2039, 97862, 4085603, 0}},
    {"8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1", {14, 191, 2812, 43238, 674624}},
    {"r3k2r/Pppp1ppp/1b3nbN/nP6/BBP1P3/q4N2/Pp1P2PP/R2Q1RK1 w kq - 0 1",
        {6, 264, 9467, 422333, 0}},
    {"rnbq1k1r/pp1Pbppp/2p5/8/2B5/8/PPP1NnPP/RNBQK2R w KQ - 1 8", {44, 1486, 62379, 2103487, 0}},
    {"r4rk1/1pp1qppp/p1np1n2/2b1p1B1/2B1P1b1/P1NP1N2/1PP1QPPP/R4RK1 w - - 0 10",
        {46, 2079, 89890, 3894594, 0}}
}};

void check_perft(const Position& position, unsigned depth, std::uint64_t expected) {
    const auto actual = perft(position, depth);
    if (actual != expected) {
        throw std::runtime_error("Perft " + std::to_string(depth) + " for " + position.fen() +
            ": expected " + std::to_string(expected) + ", got " + std::to_string(actual));
    }
}

void perft_suite() {
    for (const auto& reference : perft_references) {
        const auto position = Position::from_fen(reference.fen);
        require(position.fen() == reference.fen, "reference FEN round-trip");
        require(perft(position, 0) == 1, "depth zero counts the root position");
        for (unsigned depth = 1; depth <= reference.counts.size(); ++depth) {
            const auto expected = reference.counts[depth - 1];
            if (expected == 0) {
                break;
            }
            check_perft(position, depth, expected);
        }
    }
}

void deep_perft_test(std::string_view suite) {
    struct Reference {
        std::string_view suite;
        std::string_view fen;
        unsigned depth;
        std::uint64_t nodes;
    };
    constexpr std::array<Reference, 4> references{{
        {"perft_deep_start", initial_fen, 6, 119'060'324},
        {"perft_deep_kiwipete", perft_references[1].fen, 5, 193'690'690},
        {"perft_deep_endgame", perft_references[2].fen, 6, 11'030'083},
        {"perft_deep_promotion", perft_references[3].fen, 5, 15'833'292},
    }};
    const auto reference = std::find_if(references.begin(), references.end(), [&](const auto& entry) {
        return entry.suite == suite;
    });
    if (reference == references.end()) {
        throw std::invalid_argument("unknown deep Perft reference");
    }

    check_perft(Position::from_fen(reference->fen), reference->depth, reference->nodes);
}

void verify_one_ply_undo(Position position) {
    const auto before = position;
    const auto key = position.repetition_key();
    for (const auto legal_move : before.legal_moves()) {
        const auto undo = position.make_generated_move(legal_move);
        require(Position::from_fen(position.fen()) == position, "child FEN round-trip");
        position.unmake_move(undo);
        require(position == before && position.repetition_key() == key, "one ply undo restores all fields");
    }
}

void fen_and_moves() {
    const auto initial = Position::from_fen();
    require(initial.fen() == initial_fen && initial.legal_moves().size() == 20, "initial board");
    rejects([] { (void)Position::from_fen("8/8/8/8/8/8/8/8 w - - 0 1"); }, "missing kings accepted");
    rejects([] { (void)Position::from_fen("7k/8/8/8/8/8/8/K7 w K - 0 1"); }, "invalid castle rights accepted");
    rejects([] { (void)Position::from_fen("7k/8/8/8/8/8/8/K7 w - a6 0 1"); }, "invalid en passant accepted");
    rejects([] { (void)Position::from_fen("7k/8/8/8/8/8/8/K7 w - - 0 0"); }, "fullmove zero accepted");
    rejects([] { (void)Position::from_fen("7k/8/8/8/8/8/8/K7 w - - 0 1 trailing"); }, "extra FEN fields accepted");
    rejects([] { (void)Position::from_fen("7k/8/8/8/8/8/8/K6R w - - 0 1"); }, "previous side in check accepted");

    auto castle = Position::from_fen("r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1");
    require(legal(castle, "e1g1") && legal(castle, "e1c1"), "both castles are legal");
    verify_one_ply_undo(castle);
    require(castle.make_move(move("a1a8")).has_value(), "rook captures opposite rook");
    require(castle.fen() == "R3k2r/8/8/8/8/8/8/4K2R b Kk - 0 1", "rook moves and captures remove rights");
    const auto attacked_castle = Position::from_fen("4kr2/8/8/8/8/8/8/R3K2R w KQ - 0 1");
    require(!legal(attacked_castle, "e1g1") && legal(attacked_castle, "e1c1"), "castling through check");
    const auto attacked_destination = Position::from_fen("4k1r1/8/8/8/8/8/8/R3K2R w KQ - 0 1");
    require(!legal(attacked_destination, "e1g1"), "castling into check");
    const auto pinned_attacker = Position::from_fen("4k3/4n3/8/8/4R3/4K3/8/8 w - - 0 1");
    require(pinned_attacker.attacked(square_at(6, 5), Color::black) &&
        pinned_attacker.attacked(square_at(5, 4), Color::black), "pinned knight still attacks its targets");

    auto ep = Position::from_fen("4k3/8/8/3pP3/8/8/8/4K3 w - d6 0 17");
    require(ep.repetition_key() != Position::from_fen("4k3/8/8/3pP3/8/8/8/4K3 w - - 0 17").repetition_key(),
        "legal EP changes repetition identity");
    verify_one_ply_undo(ep);
    require(ep.make_move(move("e5d6")).has_value() && ep.piece_at(square_at(3, 4)).type == PieceType::none,
        "en passant removes the bypassed pawn");
    const auto pinned_ep = Position::from_fen("k7/8/8/r4pPK/8/8/8/8 w - f6 0 20");
    require(!legal(pinned_ep, "g5f6"), "en passant cannot expose king");
    const auto diagonal_ep = Position::from_fen("7k/8/2b5/3pP3/8/5K2/8/8 w - d6 0 2");
    require(legal(diagonal_ep, "e5e6") && !legal(diagonal_ep, "e5d6"),
        "en passant can expose a diagonal even when the moving pawn is off the king ray");
    auto sampled = diagonal_ep;
    for (std::uint32_t selection = 0; selection < 32; ++selection) {
        const auto undo = sampled.make_sampled_move(selection);
        require(undo && legal(diagonal_ep, coordinate(undo->move)), "a sampled move must be legal");
        sampled.unmake_move(*undo);
        require(sampled == diagonal_ep, "sampling and undo must restore all position fields");
    }
    require(pinned_ep.repetition_key() ==
        Position::from_fen("k7/8/8/r4pPK/8/8/8/8 w - - 0 20").repetition_key(),
        "illegal EP does not change repetition identity");

    const auto raised = Position::from_fen("1r5k/P7/8/8/8/8/8/K7 w - - 0 1");
    for (const char choice : {'q', 'r', 'b', 'n'}) {
        require(legal(raised, std::string("a7a8") + choice), "all quiet promotions");
        require(legal(raised, std::string("a7b8") + choice), "all capture promotions");
    }
    require(!legal(raised, "a7a8"), "promotion piece is required");
    verify_one_ply_undo(raised);

    auto position = initial;
    std::vector<Undo> trail;
    std::uint32_t seed = 29837;
    for (unsigned i = 0; i < 192; ++i) {
        const auto moves = position.legal_moves();
        require(position.has_legal_move() == !moves.empty(), "early legal move check disagrees with move list");
        if (moves.empty()) {
            break;
        }
        seed = seed * 1664525U + 1013904223U;
        trail.push_back(position.make_generated_move(moves[seed % moves.size()]));
        require(Position::from_fen(position.fen()) == position, "long sequence FEN board invariant");
    }
    require(trail.size() >= 100, "long sequence coverage");
    for (auto it = trail.rbegin(); it != trail.rend(); ++it) {
        position.unmake_move(*it);
    }
    require(position == initial, "long sequence restores full board");
}

void game_rules() {
    Game game;
    require(game.status().termination == Termination::ongoing, "initial live position");
    Game open_game;
    for (const auto input : {"e2e4", "e7e5", "g1f3", "b8c6", "f1b5"}) {
        require(open_game.replay(move(input)), "known legal opening sequence");
    }
    require(open_game.status().termination == Termination::ongoing,
        "a longer legal mating witness can establish a normal opening position");

    constexpr std::array<std::string_view, 4> cycle{"g1f3", "g8f6", "f3g1", "f6g8"};
    for (unsigned i = 0; i < 16; ++i) {
        if (i == 7) {
            require(game.repetition_count() == 2 && !game.status(0).claims.threefold,
                "third repetition requires one more move");
            require(game.draw_claims_after(move(cycle[i % cycle.size()]), 0).threefold,
                "prospective third repetition may be declared");
        }
        require(game.replay(move(cycle[i % cycle.size()])), "replay legal repetition ply");
        if (i == 7) {
            require(game.repetition_count() == 3 && game.status(0).claims.threefold &&
                !game.status(0).terminal(), "threefold claim is not automatic");
            auto declared = game;
            require(declared.claim_draw(Claim::threefold) &&
                declared.status().termination == Termination::claimed_threefold,
                "a valid third occurrence can be declared");
            auto reset = game;
            require(reset.replay(move("e2e4")) && reset.repetition_count() == 1 &&
                !reset.status(0).claims.threefold, "a pawn move starts a fresh repetition history");
            for (const auto input : {"g8f6", "g1f3", "f6g8", "f3g1"}) {
                require(reset.replay(move(input)), "legal repetition moves after a pawn move");
            }
            require(reset.repetition_count() == 2, "the position after the pawn move must count");
            for (unsigned ply = 0; ply < 5; ++ply) {
                require(reset.undo_move(), "undo the pawn move and its successors");
            }
            require(reset.repetition_count() == 3 && reset.status(0).claims.threefold,
                "undo restores the prior repetition history");
        }
    }
    require(game.status(0).termination == Termination::fivefold_repetition, "fivefold is automatic");
    require(!game.replay(move("g1f3")), "recorded moves after auto draw rejected");
    for (unsigned i = 0; i < 16; ++i) {
        require(game.undo_move(), "undo game history");
    }
    require(!game.undo_move() && game.repetition_count() == 1 && game.position().fen() == initial_fen,
        "undo resets game and history");

    Game fifty(Position::from_fen("7k/8/5KQ1/8/8/8/8/8 w - - 99 50"));
    require(!fifty.status().claims.fifty_moves, "current fifty claim is premature");
    require(fifty.draw_claims_after(move("g6g7")).fifty_moves, "intended legal move reaches fifty");
    require(fifty.claim_draw(Claim::fifty_moves, move("g6g7")), "legal intended fifty claim");
    require(fifty.status().termination == Termination::claimed_fifty_moves &&
        fifty.position().halfmove_clock() == 99 && fifty.ply_count() == 0, "intended move not played");

    const Game direct_fifty(Position::from_fen("7k/8/5KQ1/8/8/8/8/8 w - - 100 50"));
    require(direct_fifty.status().claims.fifty_moves && !direct_fifty.status().terminal(),
        "fifty moves are claimable rather than automatic");
    Game quiet(Position::from_fen("7k/8/5KQ1/8/8/8/8/8 w - - 149 80"));
    require(quiet.play(move("g6h6")), "non-mating legal move at ply 150");
    require(quiet.status().termination == Termination::seventy_five_moves, "75 moves are automatic");
    Game mate(Position::from_fen("7k/8/5KQ1/8/8/8/8/8 w - - 149 80"));
    require(mate.play(move("g6g7")), "legal mating move at ply 150");
    require(mate.status().termination == Termination::checkmate && mate.status().winner == Color::white,
        "mate takes precedence over the 75-move rule");
    auto checkmated = mate.position();
    require(!checkmated.make_sampled_move(0) && checkmated == mate.position(),
        "sampling at checkmate must leave the position unchanged");

    const Game stalemate(Position::from_fen("7k/5K2/6Q1/8/8/8/8/8 b - - 0 1"));
    require(stalemate.status().termination == Termination::stalemate, "stalemate");
    const Game minor(Position::from_fen("7k/8/8/8/8/8/2B5/K7 w - - 0 1"));
    require(minor.status(0).termination == Termination::dead_position, "bare king versus bishop");
    const Game bishops(Position::from_fen("6k1/8/3b4/8/8/8/1B6/K7 w - - 0 1"));
    require(bishops.status(0).termination == Termination::dead_position, "same-color bishops");
    const Game wall(Position::from_fen("4k3/8/8/p1p1p1p1/PpPpPpPp/1P1P1P1P/8/4K3 w - - 0 1"));
    require(wall.position().has_legal_move() && wall.status().termination == Termination::dead_position,
        "closed pawn wall is dead despite remaining material");
    require(wall.status(0).termination == Termination::undetermined, "unexplored wall remains explicit");

    const Game two_bishop_wall(Position::from_fen("4k3/b7/8/p1p1p1p1/PpPpPpPp/1P1P1P1P/B7/4K3 w - - 0 1"));
    require(two_bishop_wall.status().termination == Termination::dead_position,
        "both bishops remain separated by the same uncapturable pawn wall");
    const auto pawn_capture_wall = Position::from_fen(
        "4k3/8/8/p1p1p1p1/PpPpPpPp/RP1P1P1P/8/4K3 b - - 0 1");
    require(legal(pawn_capture_wall, "b4a3") && !pawn_capture_wall.fixed_pawns_prevent_check(),
        "a pawn wall can open by capturing a movable piece");
    auto undecided = wall;
    require(!undecided.play(move("e1f1"), 0) && undecided.ply_count() == 0,
        "live play waits for an unresolved position to be proven ongoing");
    Game lone_pawn(Position::from_fen("7k/8/8/8/8/8/P7/K7 b - - 0 1"));
    require(lone_pawn.status().termination == Termination::ongoing,
        "a distant pawn can promote and allow a legal checkmate");
    constexpr std::array<std::string_view, 28> promotion_witness{
        "h8h7", "a2a4", "h7h8", "a4a5", "h8h7", "a5a6", "h7h8", "a6a7",
        "h8h7", "a7a8q", "h7g7", "a1b2", "g7h7", "b2c3", "h7g7", "c3d4",
        "g7h7", "d4e5", "h7g7", "e5f5", "g7h7", "f5f6", "h7h6", "a8b8",
        "h6h7", "b8b7", "h7h8", "b7g7"
    };
    for (const auto input : promotion_witness) {
        require(lone_pawn.replay(move(input)), "single-pawn mating witness is legal");
    }
    const auto promoted_mate = lone_pawn.status(0);
    require(promoted_mate.termination == Termination::checkmate && promoted_mate.winner == Color::white,
        "the single-pawn witness finishes with a white checkmate");

    const Game pawn_before_deadline(Position::from_fen("7k/8/8/8/8/8/P7/K7 b - - 148 75"));
    require(pawn_before_deadline.status().termination == Termination::ongoing,
        "advancing the pawn in time resets the halfmove clock");
    const Game pawn_after_deadline(Position::from_fen("7k/8/8/8/8/8/P7/K7 b - - 149 76"));
    require(pawn_after_deadline.status().termination == Termination::dead_position,
        "the automatic draw comes before the pawn can move");

    const Game capture_with_pawn(Position::from_fen("8/8/8/1r6/K7/p7/1k6/8 w - - 11 180"));
    const Game capture_without_pawn(Position::from_fen("8/8/8/1r6/K7/8/1k6/8 w - - 11 180"));
    const std::vector only_capture{move("a4b5")};
    require(capture_with_pawn.position().legal_moves() == only_capture &&
        capture_without_pawn.position().legal_moves() == only_capture, "both fixtures force the rook capture");
    require(capture_with_pawn.status().termination == Termination::ongoing,
        "a pawn can still promote after the forced rook capture");
    require(capture_without_pawn.status().termination == Termination::dead_position,
        "a forced capture leaving bare kings proves the original position dead");

    Game archived_branch(Position::from_fen("8/1p5k/3p4/4p2p/4P1n1/1PP3Pp/P5N1/B3K1N1 b - - 23 66"));
    for (const auto input : {"h5h4", "g2h4", "g4f6"}) {
        require(archived_branch.replay(move(input)), "the archived search branch must be legal");
    }
    require(archived_branch.status(default_dead_budget, 65'536).termination == Termination::ongoing,
        "a mixed pawn and minor-piece position can reach mate after promotion");

    Game archived_knight_endgame(Position::from_fen("8/6k1/7n/7p/1P2N3/6P1/P3K3/8 w - - 8 145"));
    for (const auto input : {"e4c5", "g7h7", "e2f2"}) {
        require(archived_knight_endgame.replay(move(input)), "the archived knight endgame branch must be legal");
    }
    require(archived_knight_endgame.status(default_dead_budget, 65'536).termination == Termination::ongoing,
        "a larger knight and pawn endgame can reach mate by advancing a pawn");

    const auto promotion_endings = {
        "k7/8/8/8/8/8/7P/7K b - - 0 1",
        "k7/p7/8/8/8/8/8/7K w - - 0 1",
        "7k/7p/8/8/8/8/P7/K7 w - - 0 1",
        "7k/8/7p/8/8/P7/8/K7 w - - 0 1",
        "6rk/8/8/8/8/8/8/KR6 w - - 0 1",
        "6bk/8/8/8/8/8/8/KR6 w - - 0 1"
    };
    for (const auto fen : promotion_endings) {
        require(Game(Position::from_fen(fen)).status().termination == Termination::ongoing, fen);
    }

    const auto castling_endgame = Position::from_fen("6k1/8/8/8/8/8/8/4K2R w K - 0 1");
    require(legal(castling_endgame, "e1g1") &&
        Game(castling_endgame).status().termination == Termination::ongoing,
        "a rook endgame remains live when castling is available");

    const Game two_knights(Position::from_fen("7k/5K2/5N2/4N3/8/8/8/8 w - - 0 1"));
    require(two_knights.status().termination == Termination::ongoing, "two knights can deliver a cooperative mate");

    Game opposed_knights(Position::from_fen("6nk/8/8/8/8/8/8/KN6 w - - 0 1"));
    require(opposed_knights.status().termination == Termination::ongoing,
        "opposed knights can be resolved from the starting position");

    const Game opposite_turn(Position::from_fen("6nk/8/8/8/8/8/8/KN6 b - - 0 1"));
    require(opposite_turn.status().termination == Termination::ongoing,
        "opposed knights are resolved when the other side starts");
    const Game deadline(Position::from_fen("6nk/8/8/8/8/8/8/KN6 w - - 149 76"));
    require(deadline.status().termination == Termination::dead_position,
        "a mating witness cannot extend past an automatic draw");

    const auto other_minor_endings = {
        "5b1k/8/8/8/8/8/8/KN6 w - - 0 1",
        "5b1k/8/8/8/8/8/8/KN6 b - - 0 1",
        "6nk/8/8/8/8/8/8/KB6 w - - 0 1",
        "7k/8/8/8/8/8/8/KNN5 w - - 0 1",
        "7k/8/8/8/8/8/8/KBN5 w - - 0 1",
        "5b1k/8/8/8/8/8/8/KBN5 w - - 0 1",
        "5b1k/8/8/8/8/8/8/KBN5 b - - 0 1",
        "6nk/8/8/8/8/8/8/KBN5 w - - 0 1",
        "7k/8/8/8/8/8/8/KBBB4 w - - 0 1",
        "7k/8/8/8/8/8/8/KNNN4 w - - 0 1",
        "5nnk/8/8/8/8/8/8/KNN5 w - - 0 1",
        "5nnk/8/8/8/8/8/8/KNN5 b - - 0 1",
        "5bnk/8/8/8/8/8/8/KBN5 w - - 0 1",
        "7k/8/8/8/8/8/8/KNNNN3 w - - 0 1",
        "4nnnk/8/8/8/8/8/8/KNN5 w - - 0 1",
        "4nnnk/8/8/8/8/8/8/KNN5 b - - 0 1",
        "5bnk/8/8/8/8/8/8/KBNN4 w - - 0 1",
        "5bnk/8/8/8/8/8/8/KBNN4 b - - 0 1",
        "3nnnnk/8/8/8/8/8/8/KNN5 w - - 0 1",
        "2k5/8/K7/8/n7/8/n4n2/nn2n1n1 b - - 0 1",
        "k7/4K3/1n5n/8/N3n3/4NN1N/Nnnn2nn/NNN2N1N b - - 0 1",
        "2b3BN/1n6/6n1/6B1/5n2/1N1k4/K7/3b4 w - - 0 1",
        "8/3K2N1/1k6/8/8/2B4p/7P/8 w - - 0 1",
        "8/7p/7P/7b/8/2K5/8/2k1n3 b - - 0 1"
    };
    for (const auto fen : other_minor_endings) {
        require(Game(Position::from_fen(fen)).status().termination == Termination::ongoing, fen);
    }

    const Game three_minor_deadline(Position::from_fen("5b1k/8/8/8/8/8/8/KBN5 w - - 149 76"));
    require(three_minor_deadline.status().termination == Termination::dead_position,
        "a three-minor witness cannot extend past an automatic draw");
    const Game four_minor_deadline(Position::from_fen("5nnk/8/8/8/8/8/8/KNN5 w - - 149 76"));
    require(four_minor_deadline.status().termination == Termination::dead_position,
        "a four-minor witness cannot extend past an automatic draw");

    const Game five_minor_deadline(Position::from_fen("4nnnk/8/8/8/8/8/8/KNN5 w - - 149 76"));
    require(five_minor_deadline.status().termination == Termination::dead_position,
        "a five-minor witness cannot extend past an automatic draw");

    const Game six_knight_deadline(Position::from_fen("3nnnnk/8/8/8/8/8/8/KNN5 w - - 149 76"));
    require(six_knight_deadline.status().termination == Termination::dead_position,
        "a crowded-knight witness cannot extend past an automatic draw");

    const Game blocked_pawn_deadline(Position::from_fen("8/3K2N1/1k6/8/8/2B4p/7P/8 w - - 149 76"));
    require(blocked_pawn_deadline.status().termination == Termination::dead_position,
        "a witness with blocked pawns cannot extend past an automatic draw");

    const Game same_color_bishops(Position::from_fen("7k/8/8/1B6/8/1B6/8/KB6 w - - 0 1"));
    require(same_color_bishops.status().termination == Termination::dead_position,
        "three bishops restricted to the same square color are dead");

    constexpr std::array<std::string_view, 27> mating_witness{
        "a1a2", "g8f6", "a2a3", "f6d7", "a3a4", "h8g8", "a4a5", "g8f8", "b1c3",
        "f8e8", "c3d5", "e8d8", "d5b6", "d8c7", "a5b5", "c7b8", "b5c6", "b8a7",
        "c6c7", "d7b8", "b6c8", "a7a8", "c8d6", "b8c6", "d6c4", "c6a7", "c4b6"
    };
    for (const auto input : mating_witness) {
        require(opposed_knights.replay(move(input)), "opposed knights mating witness is legal");
    }
    const auto opposed_result = opposed_knights.status(0);
    require(opposed_result.termination == Termination::checkmate && opposed_result.winner == Color::white,
        "a knight on each side can allow a cooperative mate");
}

void notation_suite() {
    const auto pieces = Position::from_fen("7k/8/8/1N6/8/1N3N2/8/K7 w - - 0 1");
    require(san(pieces, move("b3d4")) == "Nb3d4", "SAN file and rank disambiguation");
    require(san(pieces, move("b5d4")) == "N5d4", "SAN rank disambiguation");
    require(san(pieces, move("f3d4")) == "Nfd4", "SAN file disambiguation");
    require(!parse_san(pieces, "Nd4") && !parse_san(pieces, "Nfd4#"), "reject ambiguous and false check SAN");

    const auto ep = Position::from_fen("4k3/8/8/3pP3/8/8/8/4K3 w - d6 0 17");
    require(san(ep, move("e5d6")) == "exd6", "en passant SAN");
    const auto castling = Position::from_fen("r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1");
    require(parse_san(castling, "0-0") == move("e1g1") && san(castling, move("e1c1")) == "O-O-O",
        "castling notation");
    const auto promotion = Position::from_fen("1r5k/P7/8/8/8/8/8/K7 w - - 0 1");
    require(san(promotion, move("a7b8q")) == "axb8=Q+", "promotion check notation");
    require(coordinate(move("a7b8n")) == "a7b8n", "coordinate promotion round-trip");

    const auto games = parse_pgn(R"PGN([Event "Quote \" and backslash \\ change"]
[Result "0-1"]
{opening} 1.f3?! (1.f4 e5 (1...e6 2.g4 Qh4#) 2.g4 Qh4#)
1...e5 2.g4 $2 ;white weakens } its king
2...Qh4# 0-1
[SetUp "1"]
[FEN "7k/8/5KQ1/8/8/8/8/8 w - - 149 42"]
[Result "1-0"]
42.Qg7# 1-0
)PGN");
    require(games.size() == 2 && !games[0].undetermined() && !games[1].undetermined(), "validated PGN collection");
    for (const auto& game : games) {
        const auto output = write_pgn(game);
        const auto normalized = parse_pgn(output);
        require(normalized.size() == 1 && !normalized[0].undetermined() && write_pgn(normalized[0]) == output,
            "PGN comments, nested branches and FEN round-trip");
    }
    rejects([] { (void)parse_pgn("1. e5 *"); }, "illegal SAN accepted");
    rejects([] { (void)parse_pgn("1. f3 (1. f5) e5 2. g4 Qh4# 0-1"); }, "illegal side branch accepted");
    rejects([] { (void)parse_pgn("[Result \"1-0\"] 1. f3 e5 2. g4 Qh4# 0-1"); }, "wrong result tag accepted");
    rejects([] { (void)parse_pgn("1. f3 e5 2. g4 Qh4# 1-0"); }, "wrong board result accepted");
    rejects([] { (void)parse_pgn("1. f3 e5 2. g4 Qh4# 3. a3 0-1"); }, "moves after mate accepted");
    rejects([] { (void)parse_pgn("2.e4 *"); }, "incorrect move number accepted");
    require(parse_pgn("").empty(), "an empty PGN collection is valid");
    require(!parse_pgn("1 ... f3 e5 2. g4 Qh4#*")[0].undetermined(),
        "imported move numbers and an adjacent unknown-result marker");
    const auto pending = parse_pgn("1. e4 *", 0);
    require(pending.size() == 1 && pending[0].undetermined() &&
        pending[0].unresolved_fens.front() ==
            "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq e3 0 1",
        "PGN reports the unverified position");
}

} // namespace

int main(int argc, char** argv) {
    try {
        const auto suite = argc == 2 ? std::string_view(argv[1]) : "";
        if (suite == "perft") {
            perft_suite();
        } else if (suite.starts_with("perft_deep_")) {
            deep_perft_test(suite);
        } else if (suite == "rules") {
            fen_and_moves();
            game_rules();
        } else if (suite == "notation") {
            notation_suite();
        } else {
            throw std::invalid_argument("expected perft, perft_deep_<position>, rules or notation");
        }
        return 0;
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}

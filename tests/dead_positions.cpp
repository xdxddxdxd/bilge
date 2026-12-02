#include "quiet_mate_fixtures.hpp"

#include "chess/notation.hpp"

#include <array>
#include <cstdint>
#include <iostream>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <unordered_set>
#include <utility>
#include <vector>

namespace {

using namespace chess;
using namespace test_fixtures;

struct Coverage {
    std::size_t examples = 0;
    std::size_t resolved = 0;
    std::size_t undetermined = 0;

    void check(const Position& position, Termination expected, bool classify) {
        ++examples;
        if (!classify) {
            return;
        }
        const auto result = Game(position).status().termination;
        if (result == expected) {
            ++resolved;
        } else if (result == Termination::undetermined) {
            ++undetermined;
            std::cout << "undetermined (expected " << termination_name(expected) << "): "
                << position.fen() << '\n';
        } else {
            throw std::runtime_error("Expected " + std::string(termination_name(expected)) + ", got " +
                std::string(termination_name(result)) + " for " + position.fen());
        }
    }

    void report(std::string_view group, bool classify) const {
        std::cout << group << ": " << examples << " validated fixtures";
        if (classify) {
            std::cout << ", " << resolved << " resolved, " << undetermined
                << " undetermined (budget " << default_dead_budget << ')';
        }
        std::cout << '\n';
    }
};

Square transform_square(Square square, bool mirror, bool swap_colors) {
    const int file = mirror ? 7 - file_of(square) : file_of(square);
    const int rank = swap_colors ? 7 - rank_of(square) : rank_of(square);
    return square_at(file, rank);
}

Board transformed_board(const Position& position, bool mirror, bool swap_colors) {
    Board board{};
    constexpr std::array<std::string_view, 2> symbols{" PNBRQK", " pnbrqk"};
    for (Square square = 0; square < no_square; ++square) {
        const auto piece = position.piece_at(square);
        if (piece.type != PieceType::none) {
            const auto color = swap_colors ? opponent(piece.color) : piece.color;
            const auto target = transform_square(square, mirror, swap_colors);
            board[target] = symbols[static_cast<std::size_t>(color)][static_cast<std::size_t>(piece.type)];
        }
    }
    return board;
}

void check_mating_layouts(const auto& layouts, std::uint32_t seed, Coverage& coverage,
    bool classify, bool smoke) {
    const std::size_t witness_length = smoke ? 3 : 13;
    for (const auto layout : layouts) {
        for (const bool swap_colors : {false, true}) {
            const auto defender = swap_colors ? Color::white : Color::black;
            const auto board = transformed_board(Position::from_fen(layout), false, swap_colors);
            const auto steps = make_quiet_witness(board, defender, seed++, witness_length);
            for (const auto length : {witness_length - 1, witness_length}) {
                const auto& position = verify_mate(steps, length);
                coverage.check(position, Termination::ongoing, classify);
            }
            if (smoke) {
                return;
            }
        }
    }
}

Board pawn_wall(int shift, bool mirror, int white_file, int black_file) {
    Board board{};
    for (int file = 0; file < 8; ++file) {
        const bool even = file % 2 == 0;
        const int column = mirror ? 7 - file : file;
        board[square_at(column, (even ? 3 : 2) + shift)] = 'P';
        board[square_at(column, (even ? 4 : 3) + shift)] = 'p';
    }
    board[square_at(white_file, 0)] = 'K';
    board[square_at(black_file, 7)] = 'k';
    return board;
}

// Check that every reachable position leaves the pawns fixed and admits no mate.
void verify_closed_wall(const Position& start, bool allow_bishop = false) {
    if (!start.has_legal_move()) {
        throw std::runtime_error("Pawn wall starts in a terminal position: " + start.fen());
    }
    std::unordered_set<std::string> visited{start.repetition_key()};
    std::vector<Position> pending{start};
    while (!pending.empty()) {
        auto position = std::move(pending.back());
        pending.pop_back();
        const auto moves = position.legal_moves();
        if (moves.empty() && position.in_check(position.turn())) {
            throw std::runtime_error("Pawn wall admits checkmate: " + start.fen());
        }
        for (const auto move : moves) {
            const auto type = position.piece_at(move.from).type;
            const bool allowed = type == PieceType::king || (allow_bishop && type == PieceType::bishop);
            if (!allowed || position.is_capture(move)) {
                throw std::runtime_error("Pawn wall is not fixed: " + start.fen());
            }
            auto next = position;
            (void)next.make_generated_move(move);
            if (visited.insert(next.repetition_key()).second) {
                pending.push_back(std::move(next));
            }
        }
    }
}

void check_pawn_walls(Coverage& coverage, bool classify, bool smoke) {
    constexpr std::array<std::array<int, 2>, 2> king_files{{{4, 4}, {1, 6}}};
    for (const int shift : {-1, 0, 1}) {
        for (const bool mirror : {false, true}) {
            for (const auto& files : king_files) {
                const auto board = pawn_wall(shift, mirror, files[0], files[1]);
                for (const auto turn : {Color::white, Color::black}) {
                    const auto position = Position::from_fen(fen(board, turn));
                    verify_closed_wall(position);
                    coverage.check(position, Termination::dead_position, classify);
                    if (smoke) {
                        return;
                    }
                }
            }
        }
    }
}

struct PawnMateFixture {
    std::string_view start;
    std::string_view moves;
};

void check_pawn_breaks(Coverage& coverage, bool classify, bool smoke) {
    constexpr std::array fixtures{
        PawnMateFixture{"8/pp6/P1K5/k7/8/7p/7P/8 w - - 0 1",
            "a6b7 a5a6 b7b8q a6a5 b8b5"},
        PawnMateFixture{"8/pp6/PPK5/k1B5/8/7p/7P/8 w - - 0 1",
            "a6b7 a5a6 b7b8q a6a5 b8a7"},
        PawnMateFixture{"8/k7/2K5/Pp6/8/7p/7P/8 w - b6 0 2",
            "a5b6 a7a8 b6b7 a8a7 b7b8q a7a6 b8a8"},
        PawnMateFixture{"k7/p1K5/P6p/4P3/8/7p/7P/8 w - - 0 1",
            "e5e6 h6h5 e6e7 h5h4 e7e8r"}
    };

    for (const auto& fixture : fixtures) {
        const auto original = Position::from_fen(fixture.start);
        for (const bool mirror : {false, true}) {
            for (const bool swap_colors : {false, true}) {
                const auto side = swap_colors ? opponent(original.turn()) : original.turn();
                const auto en_passant = original.en_passant() == no_square ? no_square :
                    transform_square(original.en_passant(), mirror, swap_colors);
                const auto start = Position::from_fen(
                    fen(transformed_board(original, mirror, swap_colors), side, en_passant));
                Game game(start);
                std::istringstream moves{std::string(fixture.moves)};
                for (std::string text; moves >> text;) {
                    const auto parsed = parse_coordinate(text);
                    if (!parsed) {
                        throw std::runtime_error("Invalid pawn witness move: " + text);
                    }
                    const Move move{transform_square(parsed->from, mirror, swap_colors),
                        transform_square(parsed->to, mirror, swap_colors), parsed->promotion};
                    if (!game.replay(move)) {
                        throw std::runtime_error("Illegal pawn witness move " + coordinate(move) +
                            " in " + game.position().fen());
                    }
                }
                const auto mate = game.status(0);
                if (mate.termination != Termination::checkmate || mate.winner != side) {
                    throw std::runtime_error("Pawn witness did not reach the expected mate: " + start.fen());
                }
                coverage.check(start, Termination::ongoing, classify);
                if (smoke) {
                    return;
                }
            }
        }
    }
}

void check_bishop_walls(Coverage& coverage, bool classify, bool smoke) {
    for (const bool mirror : {false, true}) {
        auto board = pawn_wall(0, mirror, 4, 4);
        board[square_at(mirror ? 7 : 0, 1)] = 'B';
        for (const auto turn : {Color::white, Color::black}) {
            const auto position = Position::from_fen(fen(board, turn));
            verify_closed_wall(position, true);
            coverage.check(position, Termination::dead_position, classify);
            if (smoke) {
                return;
            }
        }
    }
}

void check_two_bishop_walls(Coverage& coverage, bool classify, bool smoke) {
    for (const int shift : {0, -1, 1}) {
        for (const bool mirror : {false, true}) {
            auto board = pawn_wall(shift, mirror, 4, 4);
            const int file = mirror ? 7 : 0;
            board[square_at(file, shift == 0 ? 1 : 0)] = 'B';
            board[square_at(file, shift == 0 ? 6 : 7)] = 'b';
            for (const auto turn : {Color::white, Color::black}) {
                const auto position = Position::from_fen(fen(board, turn));
                verify_closed_wall(position, true);
                coverage.check(position, Termination::dead_position, classify);
                if (smoke) {
                    return;
                }
            }
        }
    }
}

} // namespace

int main(int argc, char** argv) {
    try {
        const std::string_view mode = argc == 2 ? argv[1] : "";
        if (argc > 2 || (!mode.empty() && mode != "--fixtures-only" && mode != "--smoke")) {
            throw std::invalid_argument("expected --fixtures-only, --smoke, or no argument");
        }
        const bool smoke = mode == "--smoke";
        const bool classify = mode != "--fixtures-only";
        constexpr std::array mixed{
            "k1N5/1BK5/8/8/8/8/8/8 b - - 0 1",
            "k1K5/2N5/1B6/8/8/8/8/8 b - - 0 1",
            "k1N5/1BK5/8/8/8/8/3n4/2b5 b - - 0 1",
            "k1K5/2N5/1B6/8/8/8/3b4/8 b - - 0 1",
            "k1N5/1BK5/8/8/8/8/1n1N1b2/6B1 b - - 0 1",
            "k1K5/2N5/1B6/8/8/8/1N1n1b2/2B2n2 b - - 0 1",
            "k1N5/1BK5/8/8/8/6n1/1N1b1N2/1B2bn2 b - - 0 1",
            "k1K5/2N5/1B6/8/8/5bN1/1N1n1n2/2B3b1 b - - 0 1"
        };
        constexpr std::array live_pawns{
            "k1K5/2N5/1B6/8/8/7p/7P/8 b - - 0 1",
            "k1N5/1BK5/8/8/5p1p/5P1P/8/8 b - - 0 1",
            "k1K5/2N5/1B6/6p1/6P1/6p1/6P1/8 b - - 0 1",
            "k1N5/1BK5/8/8/1n3p1p/5P1P/3N4/8 b - - 0 1"
        };

        Coverage minor_coverage;
        check_mating_layouts(mixed, 0x907d'e4b1U, minor_coverage, classify, smoke);
        minor_coverage.report("Mixed knight/bishop endgames", classify);
        Coverage wall_coverage;
        check_pawn_walls(wall_coverage, classify, smoke);
        wall_coverage.report("Dead pawn walls", classify);
        Coverage pawn_coverage;
        check_mating_layouts(live_pawns, 0x6952'ef82U, pawn_coverage, classify, smoke);
        pawn_coverage.report("Mating positions with blocked pawns", classify);
        Coverage break_coverage;
        check_pawn_breaks(break_coverage, classify, smoke);
        break_coverage.report("Mates after pawn moves and promotions", classify);
        Coverage bishop_wall_coverage;
        check_bishop_walls(bishop_wall_coverage, classify, smoke);
        bishop_wall_coverage.report("Dead pawn walls with a bishop", classify);
        Coverage two_bishop_coverage;
        check_two_bishop_walls(two_bishop_coverage, classify, smoke);
        two_bishop_coverage.report("Dead pawn walls with bishops on both sides", classify);
        const auto undetermined = minor_coverage.undetermined + wall_coverage.undetermined +
            pawn_coverage.undetermined + break_coverage.undetermined + bishop_wall_coverage.undetermined +
            two_bishop_coverage.undetermined;
        return undetermined == 0 ? 0 : 2;
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}

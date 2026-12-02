#include "quiet_mate_fixtures.hpp"

#include <array>
#include <cstdint>
#include <iostream>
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

Board mating_board(std::string_view mating_fen, bool swap_colors) {
    const auto position = Position::from_fen(mating_fen);
    Board board{};
    constexpr std::array<std::string_view, 2> symbols{" PNBRQK", " pnbrqk"};
    for (Square square = 0; square < no_square; ++square) {
        const auto piece = position.piece_at(square);
        if (piece.type != PieceType::none) {
            const auto color = swap_colors ? opponent(piece.color) : piece.color;
            const auto target = swap_colors ? square_at(file_of(square), 7 - rank_of(square)) : square;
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
            const auto steps = make_quiet_witness(mating_board(layout, swap_colors), defender,
                seed++, witness_length);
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

// The proof explores only the two kings. It checks that every reachable
// position leaves the pawns fixed and that none ends in mate.
void verify_closed_wall(const Position& start) {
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
            if (position.piece_at(move.from).type != PieceType::king || position.is_capture(move)) {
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
        return minor_coverage.undetermined + wall_coverage.undetermined + pawn_coverage.undetermined == 0 ? 0 : 2;
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}

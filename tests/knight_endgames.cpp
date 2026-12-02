#include "quiet_mate_fixtures.hpp"

#include <array>
#include <iostream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <vector>

namespace {

using namespace chess;
using namespace test_fixtures;
using Counts = std::array<unsigned, 2>;

constexpr unsigned maximum_knights = 10;
constexpr std::size_t witness_length = 13;

std::size_t color_index(Color color) {
    return color == Color::white ? 0U : 1U;
}

char knight_symbol(Color color) {
    return color == Color::white ? 'N' : 'n';
}

char king_symbol(Color color) {
    return color == Color::white ? 'K' : 'k';
}

Board mating_layout(Counts counts, Color attacker) {
    const auto defender = opponent(attacker);
    Board board{};
    board[square_at(0, 7)] = king_symbol(defender);
    board[square_at(2, 6)] = king_symbol(attacker);
    board[square_at(1, 5)] = knight_symbol(attacker);
    --counts[color_index(attacker)];

    if (counts[color_index(defender)] != 0) {
        board[square_at(0, 6)] = knight_symbol(defender);
        --counts[color_index(defender)];
    } else {
        board[square_at(2, 5)] = knight_symbol(attacker);
        --counts[color_index(attacker)];
    }

    // The remaining knights stay out of reach of both kings and the
    // checking knight. The production rules verify the assembled mate.
    Square reserve_square = 0;
    for (const auto color : {Color::white, Color::black}) {
        for (unsigned i = 0; i < counts[color_index(color)]; ++i) {
            board[reserve_square++] = knight_symbol(color);
        }
    }
    return board;
}

std::vector<WitnessStep> make_witness(Counts counts) {
    const auto attacker = counts[0] == 0 ? Color::black : Color::white;
    return make_quiet_witness(mating_layout(counts, attacker), opponent(attacker),
        0x574c'02a1U + counts[0] * 11U + counts[1], witness_length);
}

struct Coverage {
    std::size_t examples = 0;
    std::size_t resolved = 0;
    std::size_t undetermined = 0;
};

void check_fixture(const Position& position, Termination expected, bool classify, Coverage& coverage) {
    ++coverage.examples;
    if (!classify) {
        return;
    }
    const auto status = Game(position).status().termination;
    if (status == expected) {
        ++coverage.resolved;
    } else if (expected == Termination::ongoing && status == Termination::undetermined) {
        ++coverage.undetermined;
        std::cout << "undetermined: " << position.fen() << '\n';
    } else {
        throw std::runtime_error("Expected " + std::string(termination_name(expected)) + ", got " +
            std::string(termination_name(status)) + " for " + position.fen());
    }
}

void check_material(Counts counts, bool classify, Coverage& coverage) {
    if (counts[0] + counts[1] < 2) {
        Board board{};
        board[square_at(0, 0)] = 'K';
        board[square_at(7, 7)] = 'k';
        if (counts[0] != 0) {
            board[square_at(1, 0)] = 'N';
        }
        if (counts[1] != 0) {
            board[square_at(6, 7)] = 'n';
        }
        for (const auto turn : {Color::white, Color::black}) {
            check_fixture(Position::from_fen(fen(board, turn)), Termination::dead_position,
                classify, coverage);
        }
        return;
    }

    const auto steps = make_witness(counts);
    for (const auto length : {witness_length - 1, witness_length}) {
        const auto& position = verify_mate(steps, length);
        check_fixture(position, Termination::ongoing, classify, coverage);
    }
}

} // namespace

int main(int argc, char** argv) {
    try {
        const std::string_view mode = argc == 2 ? argv[1] : "";
        if (argc > 2 || (!mode.empty() && mode != "--fixtures-only" && mode != "--smoke")) {
            throw std::invalid_argument("expected --fixtures-only, --smoke, or no argument");
        }
        const bool classify = mode != "--fixtures-only";
        const auto limit = mode == "--smoke" ? 2U : maximum_knights;
        Coverage coverage;
        for (unsigned white = 0; white <= limit; ++white) {
            for (unsigned black = 0; black <= limit; ++black) {
                check_material({white, black}, classify, coverage);
            }
        }

        std::cout << "Knight endgames: " << coverage.examples << " validated fixtures";
        if (classify) {
            std::cout << ", " << coverage.resolved << " resolved, " << coverage.undetermined
                      << " undetermined (budget " << default_dead_budget << ')';
        }
        std::cout << '\n';
        if (mode.empty()) {
            constexpr auto previously_open = "3nnnnk/8/8/8/8/8/8/KNN5 w - - 0 1";
            const auto status = Game(Position::from_fen(previously_open)).status().termination;
            std::cout << "Earlier six-knight example: " << termination_name(status)
                      << " (" << previously_open << ")\n";
        }
        return coverage.undetermined == 0 ? 0 : 2;
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}

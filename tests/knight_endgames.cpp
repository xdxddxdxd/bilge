#include "chess/game.hpp"

#include <array>
#include <cstdlib>
#include <iostream>
#include <optional>
#include <random>
#include <stdexcept>
#include <string>
#include <string_view>
#include <unordered_set>
#include <vector>

namespace {

using namespace chess;
using Board = std::array<char, no_square>;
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

std::string fen(const Board& board, Color turn) {
    std::string result;
    for (int rank = 7; rank >= 0; --rank) {
        int empty = 0;
        for (int file = 0; file < 8; ++file) {
            const char piece = board[square_at(file, rank)];
            if (piece == '\0') {
                ++empty;
            } else {
                if (empty != 0) {
                    result += static_cast<char>('0' + empty);
                    empty = 0;
                }
                result += piece;
            }
        }
        if (empty != 0) {
            result += static_cast<char>('0' + empty);
        }
        if (rank != 0) {
            result += '/';
        }
    }
    return result + (turn == Color::white ? " w - - 0 1" : " b - - 0 1");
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

struct Predecessor {
    Board board;
    Position position;
    Move move;
};

std::optional<Predecessor> find_predecessor(const Board& board, const Position& current,
    const std::unordered_set<std::string>& later, std::mt19937& random) {
    const auto mover = opponent(current.turn());
    std::vector<Move> candidates;
    for (Square to = 0; to < no_square; ++to) {
        const bool king = board[to] == king_symbol(mover);
        if (!king && board[to] != knight_symbol(mover)) {
            continue;
        }
        for (Square from = 0; from < no_square; ++from) {
            if (board[from] != '\0') {
                continue;
            }
            const int df = std::abs(file_of(from) - file_of(to));
            const int dr = std::abs(rank_of(from) - rank_of(to));
            if (king ? df <= 1 && dr <= 1 : df * dr == 2) {
                candidates.push_back({from, to});
            }
        }
    }
    if (candidates.empty()) {
        return std::nullopt;
    }

    const auto offset = random() % candidates.size();
    const auto current_key = current.repetition_key();
    for (std::size_t i = 0; i < candidates.size(); ++i) {
        const auto move = candidates[(offset + i) % candidates.size()];
        auto earlier = board;
        earlier[move.from] = earlier[move.to];
        earlier[move.to] = '\0';
        try {
            const auto position = Position::from_fen(fen(earlier, mover));
            if (later.contains(position.repetition_key())) {
                continue;
            }
            auto replay = position;
            if (replay.make_move(move) && replay.repetition_key() == current_key) {
                return Predecessor{earlier, position, move};
            }
        } catch (const std::invalid_argument&) {
            // A candidate predecessor can leave its non-moving king in check.
        }
    }
    return std::nullopt;
}

struct WitnessStep {
    Position start;
    Move move;
};

std::vector<WitnessStep> make_witness(Counts counts) {
    const auto attacker = counts[0] == 0 ? Color::black : Color::white;
    const auto goal = mating_layout(counts, attacker);
    const auto mate = Position::from_fen(fen(goal, opponent(attacker)));
    if (Game(mate).status(0).termination != Termination::checkmate) {
        throw std::runtime_error("Knight fixture did not produce checkmate");
    }

    std::mt19937 random(0x574c'02a1U + counts[0] * 11U + counts[1]);
    for (unsigned attempt = 0; attempt < 8; ++attempt) {
        auto board = goal;
        auto current = mate;
        std::vector<WitnessStep> steps;
        std::unordered_set<std::string> keys{current.repetition_key()};
        while (steps.size() < witness_length) {
            const auto previous = find_predecessor(board, current, keys, random);
            if (!previous) {
                break;
            }
            board = previous->board;
            current = previous->position;
            keys.insert(current.repetition_key());
            steps.push_back({current, previous->move});
        }
        if (steps.size() == witness_length) {
            return steps;
        }
    }
    throw std::runtime_error("Could not generate a knight mating witness for " +
        std::to_string(counts[0]) + " vs " + std::to_string(counts[1]));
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
        const auto& position = steps[length - 1].start;
        Game replay(position);
        for (std::size_t i = length; i != 0; --i) {
            if (!replay.replay(steps[i - 1].move)) {
                throw std::runtime_error("Invalid knight witness for " + position.fen());
            }
        }
        if (replay.status(0).termination != Termination::checkmate) {
            throw std::runtime_error("Knight witness did not reach checkmate for " + position.fen());
        }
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

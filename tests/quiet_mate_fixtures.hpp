#pragma once

#include "chess/game.hpp"

#include <array>
#include <cstdint>
#include <cstdlib>
#include <optional>
#include <random>
#include <stdexcept>
#include <string>
#include <unordered_set>
#include <utility>
#include <vector>

namespace test_fixtures {

using namespace chess;
using Board = std::array<char, no_square>;

inline std::string fen(const Board& board, Color turn, Square en_passant = no_square) {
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
    result += turn == Color::white ? " w - " : " b - ";
    result += en_passant == no_square ? "-" : square_name(en_passant);
    return result + " 0 1";
}

struct Predecessor {
    Board board;
    Position position;
    Move move;
};

inline std::optional<Predecessor> find_predecessor(const Board& board, const Position& current,
    const std::unordered_set<std::string>& later, std::mt19937& random) {
    const auto mover = opponent(current.turn());
    std::vector<Move> candidates;
    for (Square to = 0; to < no_square; ++to) {
        const auto piece = current.piece_at(to);
        if (piece.color != mover || (piece.type != PieceType::king &&
            piece.type != PieceType::knight && piece.type != PieceType::bishop)) {
            continue;
        }
        for (Square from = 0; from < no_square; ++from) {
            if (board[from] != '\0') {
                continue;
            }
            const int df = std::abs(file_of(from) - file_of(to));
            const int dr = std::abs(rank_of(from) - rank_of(to));
            const bool matches = piece.type == PieceType::king ? df <= 1 && dr <= 1 :
                piece.type == PieceType::knight ? df * dr == 2 : df == dr;
            if (matches) {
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

inline std::vector<WitnessStep> make_quiet_witness(const Board& goal, Color defender,
    std::uint32_t seed, std::size_t length) {
    const auto mate = Position::from_fen(fen(goal, defender));
    if (Game(mate).status(0).termination != Termination::checkmate) {
        throw std::runtime_error("Fixture did not produce checkmate: " + mate.fen());
    }

    std::mt19937 random(seed);
    for (unsigned attempt = 0; attempt < 32; ++attempt) {
        auto board = goal;
        auto current = mate;
        std::vector<WitnessStep> steps;
        std::unordered_set<std::string> keys{current.repetition_key()};
        while (steps.size() < length) {
            const auto previous = find_predecessor(board, current, keys, random);
            if (!previous) {
                break;
            }
            board = previous->board;
            current = previous->position;
            keys.insert(current.repetition_key());
            steps.push_back({current, previous->move});
        }
        if (steps.size() == length) {
            return steps;
        }
    }
    throw std::runtime_error("Could not generate a mating witness for " + mate.fen());
}

inline const Position& verify_mate(const std::vector<WitnessStep>& steps, std::size_t length) {
    const auto& position = steps.at(length - 1).start;
    Game replay(position);
    for (std::size_t i = length; i != 0; --i) {
        if (!replay.replay(steps[i - 1].move)) {
            throw std::runtime_error("Invalid mating witness for " + position.fen());
        }
    }
    if (replay.status(0).termination != Termination::checkmate) {
        throw std::runtime_error("Witness did not reach checkmate for " + position.fen());
    }
    return position;
}

} // namespace test_fixtures

#pragma once

#include <array>
#include <cstdint>
#include <optional>
#include <string>
#include <string_view>
#include <vector>

namespace chess {

enum class Color : std::uint8_t { white, black };
enum class PieceType : std::uint8_t { none, pawn, knight, bishop, rook, queen, king };

constexpr Color opponent(Color color) {
    return color == Color::white ? Color::black : Color::white;
}

using Square = std::uint8_t;
inline constexpr Square no_square = 64;
inline constexpr std::string_view initial_fen =
    "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";

constexpr Square square_at(int file, int rank) {
    return static_cast<Square>(rank * 8 + file);
}

constexpr int file_of(Square square) { return square % 8; }
constexpr int rank_of(Square square) { return square / 8; }

struct Piece {
    PieceType type = PieceType::none;
    Color color = Color::white;
    bool operator==(const Piece&) const = default;
};

struct Move {
    Square from = no_square;
    Square to = no_square;
    PieceType promotion = PieceType::none;
    bool operator==(const Move&) const = default;
};

struct Undo {
    Move move;
    Piece moved;
    Piece captured;
    Square captured_at;
    std::uint8_t rights;
    Square en_passant;
    std::uint64_t halfmove;
    std::uint64_t fullmove;
};

class Position {
public:
    static Position from_fen(std::string_view fen = initial_fen);
    [[nodiscard]] std::string fen() const;
    [[nodiscard]] Position flipped_colors() const;

    [[nodiscard]] Color turn() const { return turn_; }
    [[nodiscard]] Piece piece_at(Square square) const { return board_.at(square); }
    [[nodiscard]] bool has_castling_right(Color color, bool king_side) const;
    [[nodiscard]] Square en_passant() const { return en_passant_; }
    [[nodiscard]] std::uint64_t halfmove_clock() const { return halfmove_; }
    [[nodiscard]] std::uint64_t fullmove_number() const { return fullmove_; }

    [[nodiscard]] bool attacked(Square square, Color by) const;
    [[nodiscard]] bool in_check(Color color) const;
    // A sufficient geometric proof of an immutable pawn barrier and absence of check.
    [[nodiscard]] bool fixed_pawns_prevent_check() const;
    [[nodiscard]] bool is_capture(Move move) const;
    [[nodiscard]] std::vector<Move> legal_moves() const;
    [[nodiscard]] bool has_legal_move() const;

    // Checked entry point for user-provided moves.
    [[nodiscard]] std::optional<Undo> make_move(Move move);
    // Starting at the selected index, apply the first legal candidate in cyclic order.
    [[nodiscard]] std::optional<Undo> make_sampled_move(std::uint32_t selection);
    // The move must come from this position's current legal move list.
    [[nodiscard]] Undo make_generated_move(Move move);
    // Undo records belong to this position and must be used in reverse order.
    void unmake_move(const Undo& undo);

    [[nodiscard]] std::string repetition_key() const;
    bool operator==(const Position&) const = default;

private:
    Position() = default;
    void append_targets(Square from, std::vector<Move>& moves) const;
    [[nodiscard]] std::vector<Move> pseudo_moves() const;
    [[nodiscard]] bool has_legal_en_passant() const;

    std::array<Piece, 64> board_{};
    std::array<Square, 2> kings_{no_square, no_square};
    Color turn_ = Color::white;
    std::uint8_t rights_ = 0;
    Square en_passant_ = no_square;
    std::uint64_t halfmove_ = 0;
    std::uint64_t fullmove_ = 1;
};

[[nodiscard]] std::optional<Square> parse_square(std::string_view text);
[[nodiscard]] std::string square_name(Square square);
[[nodiscard]] std::uint64_t perft(Position position, unsigned depth);

} // namespace chess

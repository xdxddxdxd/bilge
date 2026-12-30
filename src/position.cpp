#include "chess/position.hpp"

#include <algorithm>
#include <bit>
#include <charconv>
#include <cstdlib>
#include <limits>
#include <sstream>
#include <stdexcept>
#include <system_error>
#include <utility>

namespace chess {
namespace {

using Step = std::pair<int, int>;
constexpr std::array<Step, 8> knight_steps{{
    {1, 2}, {2, 1}, {2, -1}, {1, -2}, {-1, -2}, {-2, -1}, {-2, 1}, {-1, 2}
}};
constexpr std::array<Step, 8> rays{{
    {1, 0}, {0, 1}, {-1, 0}, {0, -1}, {1, 1}, {-1, 1}, {-1, -1}, {1, -1}
}};
constexpr std::array<PieceType, 4> promotions{
    PieceType::queen, PieceType::rook, PieceType::bishop, PieceType::knight
};
constexpr std::uint8_t white_short = 1;
constexpr std::uint8_t white_long = 2;
constexpr std::uint8_t black_short = 4;
constexpr std::uint8_t black_long = 8;
constexpr std::array<std::uint8_t, 4> rights_bits{white_short, white_long, black_short, black_long};
constexpr std::string_view rights_chars = "KQkq";
constexpr std::string_view white_pieces = " PNBRQK";
constexpr std::string_view black_pieces = " pnbrqk";

constexpr std::size_t index(Color color) { return static_cast<std::size_t>(color); }
constexpr bool on_board(int file, int rank) {
    return file >= 0 && file < 8 && rank >= 0 && rank < 8;
}
constexpr int pawn_step(Color color) { return color == Color::white ? 1 : -1; }

constexpr std::uint64_t bit(Square square) { return std::uint64_t{1} << square; }

template <class Target>
void visit_piece_targets(PieceType type, int file, int rank, const Target& target) {
    if (type == PieceType::knight) {
        for (const auto& [df, dr] : knight_steps) {
            target(file + df, rank + dr);
        }
    } else if (type == PieceType::king) {
        for (const auto& [df, dr] : rays) {
            target(file + df, rank + dr);
        }
    } else {
        const std::size_t first = type == PieceType::bishop ? 4 : 0;
        const std::size_t last = type == PieceType::rook ? 4 : rays.size();
        for (std::size_t direction = first; direction < last; ++direction) {
            const auto [df, dr] = rays[direction];
            for (int f = file + df, r = rank + dr; target(f, r); f += df, r += dr) {
            }
        }
    }
}

char piece_letter(Piece piece) {
    const auto alphabet = piece.color == Color::white ? white_pieces : black_pieces;
    return alphabet[static_cast<std::size_t>(piece.type)];
}

Piece read_piece(char symbol) {
    const auto white = white_pieces.find(symbol, 1);
    if (white != std::string_view::npos) {
        return {static_cast<PieceType>(white), Color::white};
    }
    const auto black = black_pieces.find(symbol, 1);
    if (black != std::string_view::npos) {
        return {static_cast<PieceType>(black), Color::black};
    }
    throw std::invalid_argument("FEN: invalid piece");
}

std::uint64_t counter(std::string_view field) {
    std::uint64_t value = 0;
    const auto [end, error] = std::from_chars(field.data(), field.data() + field.size(), value);
    if (error != std::errc{} || end != field.data() + field.size()) {
        throw std::invalid_argument("FEN: invalid move counter");
    }
    return value;
}

void increment(std::uint64_t& value) {
    if (value != std::numeric_limits<std::uint64_t>::max()) {
        ++value;
    }
}

std::uint8_t rook_right(Square square) {
    switch (square) {
    case 0: return white_long;
    case 7: return white_short;
    case 56: return black_long;
    case 63: return black_short;
    default: return 0;
    }
}

bool castling(Move move, Piece moved) {
    return moved.type == PieceType::king && std::abs(file_of(move.from) - file_of(move.to)) == 2;
}

std::uint64_t count_nodes(Position& position, unsigned depth) {
    if (depth == 0) {
        return 1;
    }
    const auto moves = position.legal_moves();
    if (depth == 1) {
        return moves.size();
    }
    std::uint64_t nodes = 0;
    for (const auto move : moves) {
        const auto undo = position.make_generated_move(move);
        const auto descendants = count_nodes(position, depth - 1);
        position.unmake_move(undo);
        if (descendants > std::numeric_limits<std::uint64_t>::max() - nodes) {
            throw std::overflow_error("Perft node count exceeds 64 bits");
        }
        nodes += descendants;
    }
    return nodes;
}

} // namespace

Position Position::from_fen(std::string_view fen) {
    std::istringstream input{std::string(fen)};
    std::array<std::string, 6> fields;
    std::string extra;
    for (auto& field : fields) {
        if (!(input >> field)) {
            throw std::invalid_argument("FEN: expected six fields");
        }
    }
    if (input >> extra) {
        throw std::invalid_argument("FEN: expected six fields");
    }

    Position position;
    int rank = 7;
    int file = 0;
    bool last_was_digit = false;
    std::array<int, 2> pawns{};
    std::array<int, 2> pieces{};
    for (const char symbol : fields[0]) {
        if (symbol == '/') {
            if (file != 8 || rank == 0) {
                throw std::invalid_argument("FEN: invalid board ranks");
            }
            --rank;
            file = 0;
            last_was_digit = false;
            continue;
        }
        if (symbol >= '1' && symbol <= '8') {
            if (last_was_digit) {
                throw std::invalid_argument("FEN: consecutive empty-square counts");
            }
            file += symbol - '0';
            if (file > 8) {
                throw std::invalid_argument("FEN: rank exceeds eight squares");
            }
            last_was_digit = true;
            continue;
        }
        if (file >= 8) {
            throw std::invalid_argument("FEN: rank exceeds eight squares");
        }
        const auto piece = read_piece(symbol);
        const auto square = square_at(file, rank);
        const auto side = index(piece.color);
        ++pieces[side];
        if (piece.type == PieceType::king) {
            if (position.kings_[side] != no_square) {
                throw std::invalid_argument("FEN: more than one king for a side");
            }
            position.kings_[side] = square;
        }
        if (piece.type == PieceType::pawn) {
            if (rank == 0 || rank == 7) {
                throw std::invalid_argument("FEN: pawn on a promotion rank");
            }
            ++pawns[side];
        }
        position.board_[square] = piece;
        ++file;
        last_was_digit = false;
    }
    if (rank != 0 || file != 8 || position.kings_[0] == no_square || position.kings_[1] == no_square) {
        throw std::invalid_argument("FEN: incomplete board or missing king");
    }
    if (pawns[0] > 8 || pawns[1] > 8 || pieces[0] > 16 || pieces[1] > 16) {
        throw std::invalid_argument("FEN: too many pieces for a side");
    }

    if (fields[1] == "b") {
        position.turn_ = Color::black;
    } else if (fields[1] != "w") {
        throw std::invalid_argument("FEN: invalid side to move");
    }
    if (fields[2] != "-") {
        std::size_t next_right = 0;
        for (const char symbol : fields[2]) {
            const auto right = rights_chars.find(symbol, next_right);
            if (right == std::string_view::npos) {
                throw std::invalid_argument("FEN: invalid castling rights");
            }
            const auto color = right < 2 ? Color::white : Color::black;
            const int home_rank = color == Color::white ? 0 : 7;
            const int rook_file = right % 2 == 0 ? 7 : 0;
            if (position.board_[square_at(4, home_rank)] != Piece{PieceType::king, color} ||
                position.board_[square_at(rook_file, home_rank)] != Piece{PieceType::rook, color}) {
                throw std::invalid_argument("FEN: castling right without its king and rook");
            }
            position.rights_ |= rights_bits[right];
            next_right = right + 1;
        }
    }

    position.halfmove_ = counter(fields[4]);
    position.fullmove_ = counter(fields[5]);
    if (position.fullmove_ == 0) {
        throw std::invalid_argument("FEN: fullmove number must be positive");
    }
    if (fields[3] != "-") {
        const auto target = parse_square(fields[3]);
        const int target_rank = position.turn_ == Color::white ? 5 : 2;
        const auto last_mover = opponent(position.turn_);
        if (!target || rank_of(*target) != target_rank || position.halfmove_ != 0 ||
            position.board_[*target].type != PieceType::none ||
            position.board_[square_at(file_of(*target), target_rank + pawn_step(last_mover))] !=
                Piece{PieceType::pawn, last_mover} ||
            position.board_[square_at(file_of(*target), target_rank - pawn_step(last_mover))].type !=
                PieceType::none) {
            throw std::invalid_argument("FEN: inconsistent en passant target");
        }
        position.en_passant_ = *target;
    }
    if (position.in_check(opponent(position.turn_))) {
        throw std::invalid_argument("FEN: the side that just moved is in check");
    }
    return position;
}

bool Position::has_castling_right(Color color, bool king_side) const {
    const auto offset = index(color) * 2 + (king_side ? 0U : 1U);
    return (rights_ & rights_bits[offset]) != 0;
}

Position Position::flipped_colors() const {
    const auto flip_rank = [](Square square) { return square_at(file_of(square), 7 - rank_of(square)); };
    auto flipped = *this;
    for (Square square = 0; square < no_square; ++square) {
        auto piece = board_[square];
        if (piece.type != PieceType::none) {
            piece.color = opponent(piece.color);
        }
        flipped.board_[flip_rank(square)] = piece;
    }
    flipped.kings_ = {flip_rank(kings_[1]), flip_rank(kings_[0])};
    flipped.turn_ = opponent(turn_);
    flipped.rights_ = static_cast<std::uint8_t>(((rights_ & (white_short | white_long)) << 2) |
        ((rights_ & (black_short | black_long)) >> 2));
    flipped.en_passant_ = en_passant_ == no_square ? no_square : flip_rank(en_passant_);
    return flipped;
}

std::string Position::fen() const {
    std::string result;
    for (int rank = 7; rank >= 0; --rank) {
        int empty = 0;
        for (int file = 0; file < 8; ++file) {
            const auto piece = board_[square_at(file, rank)];
            if (piece.type == PieceType::none) {
                ++empty;
                continue;
            }
            if (empty != 0) {
                result += static_cast<char>('0' + empty);
                empty = 0;
            }
            result += piece_letter(piece);
        }
        if (empty != 0) {
            result += static_cast<char>('0' + empty);
        }
        if (rank != 0) {
            result += '/';
        }
    }
    result += turn_ == Color::white ? " w " : " b ";
    if (rights_ == 0) {
        result += '-';
    }
    for (std::size_t i = 0; i < rights_bits.size(); ++i) {
        if ((rights_ & rights_bits[i]) != 0) {
            result += rights_chars[i];
        }
    }
    result += ' ';
    result += en_passant_ == no_square ? "-" : square_name(en_passant_);
    result += ' ';
    result += std::to_string(halfmove_);
    result += ' ';
    result += std::to_string(fullmove_);
    return result;
}

bool Position::attacked(Square square, Color by) const {
    const int file = file_of(square);
    const int rank = rank_of(square);
    const auto matches = [&](int f, int r, PieceType type) {
        return on_board(f, r) && board_[square_at(f, r)] == Piece{type, by};
    };
    const int pawn_rank = rank - pawn_step(by);
    if (matches(file - 1, pawn_rank, PieceType::pawn) ||
        matches(file + 1, pawn_rank, PieceType::pawn)) {
        return true;
    }
    for (const auto& [df, dr] : knight_steps) {
        if (matches(file + df, rank + dr, PieceType::knight)) {
            return true;
        }
    }
    for (std::size_t direction = 0; direction < rays.size(); ++direction) {
        const auto [df, dr] = rays[direction];
        const auto slider = direction < 4 ? PieceType::rook : PieceType::bishop;
        int distance = 1;
        for (int f = file + df, r = rank + dr; on_board(f, r); f += df, r += dr, ++distance) {
            const auto piece = board_[square_at(f, r)];
            if (piece.type != PieceType::none) {
                if (piece.color == by && (piece.type == slider || piece.type == PieceType::queen ||
                    (distance == 1 && piece.type == PieceType::king))) {
                    return true;
                }
                break;
            }
        }
    }
    return false;
}

bool Position::in_check(Color color) const {
    return attacked(kings_[index(color)], opponent(color));
}

bool Position::is_capture(Move move) const {
    const auto moved = board_.at(move.from);
    return board_.at(move.to).type != PieceType::none ||
        (moved.type == PieceType::pawn && file_of(move.from) != file_of(move.to) && move.to == en_passant_);
}

std::vector<Move> Position::pseudo_moves() const {
    std::vector<Move> moves;
    moves.reserve(64);
    for (Square from = 0; from < no_square; ++from) {
        const auto piece = board_[from];
        if (piece.type == PieceType::none || piece.color != turn_) {
            continue;
        }
        append_targets(from, moves);
    }
    return moves;
}

// The caller selects a non-empty square belonging to the side to move.
void Position::append_targets(Square from, std::vector<Move>& moves) const {
    const auto piece = board_[from];
    const int file = file_of(from);
    const int rank = rank_of(from);
    const auto add_target = [&](int f, int r) {
        if (!on_board(f, r)) {
            return false;
        }
        const auto to = square_at(f, r);
        const auto target = board_[to];
        if (target.type == PieceType::none ||
            (target.color != turn_ && target.type != PieceType::king)) {
            moves.push_back({from, to});
        }
        return target.type == PieceType::none;
    };

    if (piece.type == PieceType::pawn) {
        const int step = pawn_step(turn_);
        const int next_rank = rank + step;
        const auto add_pawn = [&](Square to) {
            if (next_rank == 0 || next_rank == 7) {
                for (const auto type : promotions) {
                    moves.push_back({from, to, type});
                }
            } else {
                moves.push_back({from, to});
            }
        };
        const auto straight = square_at(file, next_rank);
        if (board_[straight].type == PieceType::none) {
            add_pawn(straight);
            const int home = turn_ == Color::white ? 1 : 6;
            if (rank == home) {
                const auto twice = square_at(file, rank + step * 2);
                if (board_[twice].type == PieceType::none) {
                    moves.push_back({from, twice});
                }
            }
        }
        for (const int df : {-1, 1}) {
            if (!on_board(file + df, next_rank)) {
                continue;
            }
            const auto to = square_at(file + df, next_rank);
            const auto target = board_[to];
            if (to == en_passant_ || (target.type != PieceType::none &&
                target.type != PieceType::king && target.color != turn_)) {
                add_pawn(to);
            }
        }
        return;
    }

    visit_piece_targets(piece.type, file, rank, add_target);
    if (piece.type == PieceType::king) {
        const auto short_bit = turn_ == Color::white ? white_short : black_short;
        const auto long_bit = turn_ == Color::white ? white_long : black_long;
        if ((rights_ & (short_bit | long_bit)) != 0 && !in_check(turn_)) {
            const auto empty = [&](int f) {
                return board_[square_at(f, rank)].type == PieceType::none;
            };
            const auto enemy = opponent(turn_);
            if ((rights_ & short_bit) != 0 && empty(5) && empty(6) &&
                !attacked(square_at(5, rank), enemy)) {
                moves.push_back({from, square_at(6, rank)});
            }
            if ((rights_ & long_bit) != 0 && empty(1) && empty(2) && empty(3) &&
                !attacked(square_at(3, rank), enemy)) {
                moves.push_back({from, square_at(2, rank)});
            }
        }
    }
}

bool Position::fixed_pawns_prevent_check() const {
    if (rights_ != 0 || en_passant_ != no_square) {
        return false;
    }

    std::array<std::uint64_t, 2> pawn_squares{};
    std::array<std::uint64_t, 2> pawn_attacks{};
    for (Square square = 0; square < no_square; ++square) {
        const auto piece = board_[square];
        if (piece.type != PieceType::pawn) {
            continue;
        }
        const int file = file_of(square);
        const int next_rank = rank_of(square) + pawn_step(piece.color);
        if (board_[square_at(file, next_rank)] != Piece{PieceType::pawn, opponent(piece.color)}) {
            return false;
        }
        pawn_squares[index(piece.color)] |= bit(square);
        for (const int df : {-1, 1}) {
            if (on_board(file + df, next_rank)) {
                pawn_attacks[index(piece.color)] |= bit(square_at(file + df, next_rank));
            }
        }
    }
    if (pawn_squares[0] == 0 || (pawn_attacks[0] & pawn_squares[1]) != 0 ||
        (pawn_attacks[1] & pawn_squares[0]) != 0) {
        return false;
    }

    // Remove movable blockers for this reachability calculation. It can admit
    // extra moves, so failure to find a pawn capture or a check proves safety.
    const auto fixed = pawn_squares[0] | pawn_squares[1];
    std::array<std::uint64_t, 2> king_reach{};
    std::array<std::uint64_t, 2> attacks{};
    for (Square origin = 0; origin < no_square; ++origin) {
        const auto piece = board_[origin];
        if (piece.type == PieceType::none || piece.type == PieceType::pawn) {
            continue;
        }

        const auto side = index(piece.color);
        const auto enemy = index(opponent(piece.color));
        const bool king = piece.type == PieceType::king;
        auto reached = bit(origin);
        auto pending = reached;
        bool can_capture_pawn = false;
        while (pending != 0) {
            const auto from = static_cast<Square>(std::countr_zero(pending));
            pending &= pending - 1;
            visit_piece_targets(piece.type, file_of(from), rank_of(from), [&](int file, int rank) {
                if (!on_board(file, rank)) {
                    return false;
                }
                const auto target = bit(square_at(file, rank));
                attacks[side] |= target;
                const bool occupied = (fixed & target) != 0;
                // A king cannot capture a pawn guarded by another fixed pawn.
                if (king && (pawn_attacks[enemy] & target) != 0) {
                    return false;
                }
                if ((pawn_squares[enemy] & target) != 0) {
                    can_capture_pawn = true;
                }
                if (!occupied && (reached & target) == 0) {
                    reached |= target;
                    pending |= target;
                }
                return !occupied;
            });
        }
        if (can_capture_pawn || (reached & pawn_attacks[enemy]) != 0) {
            return false;
        }
        if (king) {
            king_reach[side] = reached;
        }
    }
    return (attacks[0] & king_reach[1]) == 0 && (attacks[1] & king_reach[0]) == 0;
}

std::vector<Move> Position::legal_moves() const {
    auto moves = pseudo_moves();
    auto copy = *this;
    const auto king = kings_[index(turn_)];
    const bool checked = in_check(turn_);
    std::erase_if(moves, [&](Move move) {
        const auto file_distance = file_of(move.from) - file_of(king);
        const auto rank_distance = rank_of(move.from) - rank_of(king);
        const bool on_king_ray = file_distance == 0 || rank_distance == 0 ||
            std::abs(file_distance) == std::abs(rank_distance);
        const bool en_passant = move.to == en_passant_ && board_[move.from].type == PieceType::pawn;
        // Moving a piece off the king's rays cannot uncover a sliding check.
        // A king move lies on the ray origin. En passant removes a second piece.
        if (!checked && !on_king_ray && !en_passant) {
            return false;
        }
        const auto undo = copy.make_generated_move(move);
        const bool illegal = copy.in_check(turn_);
        copy.unmake_move(undo);
        return illegal;
    });
    return moves;
}

bool Position::has_legal_move() const {
    auto copy = *this;
    // Most positions need only the first mobile piece to prove play can continue.
    std::vector<Move> moves;
    moves.reserve(28);
    for (Square from = 0; from < no_square; ++from) {
        if (board_[from].type == PieceType::none || board_[from].color != turn_) {
            continue;
        }
        moves.clear();
        append_targets(from, moves);
        for (const auto move : moves) {
            const auto undo = copy.make_generated_move(move);
            if (!copy.in_check(turn_)) {
                return true;
            }
            copy.unmake_move(undo);
        }
    }
    return false;
}

std::optional<Undo> Position::make_sampled_move(std::uint32_t selection) {
    const auto moves = pseudo_moves();
    if (moves.empty()) {
        return std::nullopt;
    }
    auto index = selection % moves.size();
    const auto mover = turn_;
    for (std::size_t tried = 0; tried < moves.size(); ++tried) {
        const auto undo = make_generated_move(moves[index]);
        if (!in_check(mover)) {
            return undo;
        }
        unmake_move(undo);
        if (++index == moves.size()) {
            index = 0;
        }
    }
    return std::nullopt;
}

std::optional<Undo> Position::make_move(Move move) {
    const auto moves = legal_moves();
    if (std::find(moves.begin(), moves.end(), move) == moves.end()) {
        return std::nullopt;
    }
    return make_generated_move(move);
}

Undo Position::make_generated_move(Move move) {
    const auto moved = board_[move.from];
    auto captured_at = move.to;
    if (moved.type == PieceType::pawn && move.to == en_passant_ &&
        file_of(move.from) != file_of(move.to)) {
        captured_at = square_at(file_of(move.to), rank_of(move.from));
    }
    const auto captured = board_[captured_at];
    const Undo undo{move, moved, captured, captured_at, rights_, en_passant_, halfmove_, fullmove_};

    board_[move.from] = {};
    board_[captured_at] = {};
    board_[move.to] = move.promotion == PieceType::none ? moved : Piece{move.promotion, turn_};
    if (moved.type == PieceType::king) {
        kings_[index(turn_)] = move.to;
        const int mask = turn_ == Color::white ? white_short | white_long : black_short | black_long;
        rights_ &= static_cast<std::uint8_t>(~mask);
        if (castling(move, moved)) {
            const bool short_side = file_of(move.to) == 6;
            const int rank = rank_of(move.from);
            const auto rook_from = square_at(short_side ? 7 : 0, rank);
            const auto rook_to = square_at(short_side ? 5 : 3, rank);
            board_[rook_to] = board_[rook_from];
            board_[rook_from] = {};
        }
    }
    if (moved.type == PieceType::rook) {
        rights_ &= static_cast<std::uint8_t>(~rook_right(move.from));
    }
    if (captured.type == PieceType::rook) {
        rights_ &= static_cast<std::uint8_t>(~rook_right(captured_at));
    }

    en_passant_ = no_square;
    if (moved.type == PieceType::pawn && std::abs(rank_of(move.from) - rank_of(move.to)) == 2) {
        en_passant_ = square_at(file_of(move.from), (rank_of(move.from) + rank_of(move.to)) / 2);
    }
    if (moved.type == PieceType::pawn || captured.type != PieceType::none) {
        halfmove_ = 0;
    } else {
        increment(halfmove_);
    }
    if (turn_ == Color::black) {
        increment(fullmove_);
    }
    turn_ = opponent(turn_);
    return undo;
}

void Position::unmake_move(const Undo& undo) {
    turn_ = opponent(turn_);
    const auto move = undo.move;
    if (castling(move, undo.moved)) {
        const bool short_side = file_of(move.to) == 6;
        const int rank = rank_of(move.from);
        const auto rook_from = square_at(short_side ? 7 : 0, rank);
        const auto rook_to = square_at(short_side ? 5 : 3, rank);
        board_[rook_from] = board_[rook_to];
        board_[rook_to] = {};
    }
    if (undo.moved.type == PieceType::king) {
        kings_[index(turn_)] = move.from;
    }
    board_[move.from] = undo.moved;
    board_[move.to] = {};
    board_[undo.captured_at] = undo.captured;
    rights_ = undo.rights;
    en_passant_ = undo.en_passant;
    halfmove_ = undo.halfmove;
    fullmove_ = undo.fullmove;
}

bool Position::has_legal_en_passant() const {
    if (en_passant_ == no_square) {
        return false;
    }
    const int target_file = file_of(en_passant_);
    const int from_rank = rank_of(en_passant_) - pawn_step(turn_);
    for (const int df : {-1, 1}) {
        if (!on_board(target_file + df, from_rank)) {
            continue;
        }
        const auto from = square_at(target_file + df, from_rank);
        if (board_[from] == Piece{PieceType::pawn, turn_}) {
            auto copy = *this;
            (void)copy.make_generated_move({from, en_passant_});
            if (!copy.in_check(turn_)) {
                return true;
            }
        }
    }
    return false;
}

std::string Position::repetition_key() const {
    std::string key;
    key.reserve(67);
    for (const auto piece : board_) {
        key += piece_letter(piece);
    }
    key += static_cast<char>(turn_);
    key += static_cast<char>(rights_);
    key += static_cast<char>(has_legal_en_passant() ? en_passant_ : no_square);
    return key;
}

std::optional<Square> parse_square(std::string_view text) {
    if (text.size() != 2 || text[0] < 'a' || text[0] > 'h' || text[1] < '1' || text[1] > '8') {
        return std::nullopt;
    }
    return square_at(text[0] - 'a', text[1] - '1');
}

std::string square_name(Square square) {
    if (square >= no_square) {
        throw std::invalid_argument("invalid square");
    }
    return {static_cast<char>('a' + file_of(square)), static_cast<char>('1' + rank_of(square))};
}

std::uint64_t perft(Position position, unsigned depth) {
    return count_nodes(position, depth);
}

} // namespace chess

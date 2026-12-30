#include "chess/game.hpp"
#include "timing.hpp"

#include <algorithm>
#include <array>
#include <bit>
#include <cstdint>
#include <cstdlib>
#include <limits>
#include <queue>
#include <random>
#include <stdexcept>
#include <tuple>
#include <unordered_map>
#include <unordered_set>
#include <utility>

namespace chess {
namespace {

enum class MateReachability { possible, impossible, undetermined };
using Repetitions = std::unordered_map<std::string, std::size_t>;

bool material_proves_dead(const Position& position) {
    int minors = 0;
    int bishop_color = -1;
    bool only_same_color_bishops = true;
    for (Square square = 0; square < no_square; ++square) {
        switch (position.piece_at(square).type) {
        case PieceType::none:
        case PieceType::king:
            break;
        case PieceType::bishop: {
            ++minors;
            const int color = (file_of(square) + rank_of(square)) % 2;
            if (bishop_color != -1 && bishop_color != color) {
                only_same_color_bishops = false;
            }
            bishop_color = color;
            break;
        }
        case PieceType::knight:
            ++minors;
            only_same_color_bishops = false;
            break;
        case PieceType::pawn:
        case PieceType::rook:
        case PieceType::queen:
            return false;
        }
    }
    return minors <= 1 || only_same_color_bishops;
}

void remove_occurrence(Repetitions& repetitions, const std::string& key) {
    const auto entry = repetitions.find(key);
    if (--entry->second == 0) {
        repetitions.erase(entry);
    }
}

// A shallow witness is cheap for common positions. Exhausting this depth says
// nothing about whether a longer mating sequence exists.
bool shallow_mate(Position& position, Repetitions& repetitions, unsigned depth, std::size_t& budget,
    bool pawn_first = false) {
    if (budget == 0) {
        return false;
    }
    --budget;
    const bool checked = position.in_check(position.turn());
    if (depth == 0) {
        return checked && !position.has_legal_move();
    }

    const auto key = position.repetition_key();
    if (position.halfmove_clock() >= 150 || repetitions.at(key) >= 5) {
        return checked && !position.has_legal_move();
    }
    const auto moves = position.legal_moves();
    if (moves.empty()) {
        return checked;
    }
    for (const auto move : moves) {
        if (pawn_first && position.piece_at(move.from).type != PieceType::pawn) {
            continue;
        }
        const auto undo = position.make_generated_move(move);
        bool found = false;
        if (depth == 1) {
            found = shallow_mate(position, repetitions, 0, budget);
        } else {
            const auto child_key = position.repetition_key();
            ++repetitions[child_key];
            found = shallow_mate(position, repetitions, depth - 1, budget);
            remove_occurrence(repetitions, child_key);
        }
        position.unmake_move(undo);
        if (found || budget == 0) {
            return found;
        }
    }
    return false;
}

enum class WitnessSampling { full_move_list, first_legal_candidate, favor_promotion, favor_tactics };

bool play_tactical_witness_move(Position& position, std::mt19937& random, const std::vector<Move>& moves) {
    unsigned total = 0;
    std::vector<unsigned> weights;
    weights.reserve(moves.size());
    for (const auto move : moves) {
        const bool capture = position.is_capture(move);
        const auto undo = position.make_generated_move(move);
        const bool check = position.in_check(position.turn());
        if (check && !position.has_legal_move()) {
            return true;
        }
        position.unmake_move(undo);
        const auto weight = 1U + (capture ? 8U : 0U) + (check ? 6U : 0U) +
            (move.promotion == PieceType::queen ? 24U : 0U);
        weights.push_back(weight);
        total += weight;
    }
    auto choice = random() % total;
    for (std::size_t index = 0; index < moves.size(); ++index) {
        if (choice < weights[index]) {
            (void)position.make_generated_move(moves[index]);
            return true;
        }
        choice -= weights[index];
    }
    throw std::logic_error("tactical mate witness did not choose a legal move");
}

bool play_sampled_move(Position& position, std::mt19937& random, WitnessSampling sampling) {
    if (sampling == WitnessSampling::first_legal_candidate) {
        return position.make_sampled_move(static_cast<std::uint32_t>(random())).has_value();
    }
    const auto moves = position.legal_moves();
    if (moves.empty()) {
        return false;
    }
    if (sampling == WitnessSampling::full_move_list) {
        (void)position.make_generated_move(moves[random() % moves.size()]);
        return true;
    }
    if (sampling == WitnessSampling::favor_tactics) {
        return play_tactical_witness_move(position, random, moves);
    }
    // Keep advances and promotions in these legal walks instead of letting
    // the many quiet moves in a mixed endgame dominate the sample.
    const auto weight = [&](Move move) {
        const auto pawn = position.piece_at(move.from).type == PieceType::pawn;
        const auto queen_promotion = move.promotion == PieceType::queen;
        return 1U + (pawn ? 3U : 0U) + (position.is_capture(move) ? 2U : 0U) + (queen_promotion ? 24U : 0U);
    };
    unsigned total = 0;
    for (const auto move : moves) {
        total += weight(move);
    }
    auto choice = random() % total;
    for (const auto move : moves) {
        const auto move_weight = weight(move);
        if (choice < move_weight) {
            (void)position.make_generated_move(move);
            return true;
        }
        choice -= move_weight;
    }
    throw std::logic_error("weighted mate witness did not choose a legal move");
}

// Reproducible legal walks can find witnesses outside the shallow tree.
// Failure to find a mate here is never used to classify a position as dead.
bool sampled_mate(const Position& start, const Repetitions& initial, std::size_t& budget,
    std::uint32_t seed = 0x2f5e'98b1U, WitnessSampling sampling = WitnessSampling::full_move_list) {
    std::mt19937 random(seed);
    const auto start_count = initial.at(start.repetition_key());
    for (unsigned attempt = 0; attempt < 64 && budget != 0; ++attempt) {
        auto position = start;
        auto repetitions = initial;
        auto count = start_count;
        for (unsigned ply = 0; ply < 512 && budget != 0; ++ply) {
            --budget;
            if (position.halfmove_clock() >= 150 || count >= 5 || material_proves_dead(position)) {
                // Checkmate on the move reaching a draw limit still has priority.
                if (position.in_check(position.turn()) && !position.has_legal_move()) {
                    return true;
                }
                break;
            }
            if (!play_sampled_move(position, random, sampling)) {
                if (position.in_check(position.turn())) {
                    return true;
                }
                break;
            }
            count = ++repetitions[position.repetition_key()];
        }
    }
    return false;
}

// The first two slots are the white and black kings. The other
// slots track each minor piece throughout a witness.
constexpr std::size_t king_slots = 2;
constexpr std::size_t max_minor_pieces = 5;
constexpr std::size_t max_layout_size = king_slots + max_minor_pieces;
using MinorLayout = std::array<Square, max_layout_size>;

struct MinorSetup {
    MinorSetup() { squares.fill(no_square); }

    MinorLayout squares;
    std::array<Piece, max_layout_size> pieces{{{PieceType::king, Color::white},
        {PieceType::king, Color::black}}};
    std::size_t piece_count = king_slots;
};

std::size_t king_slot(Color color) {
    return color == Color::white ? 0U : 1U;
}

bool opposed_pawn_ahead(const Position& position, Square square, Color color) {
    const int forward = color == Color::white ? 1 : -1;
    const auto ahead = square_at(file_of(square), rank_of(square) + forward);
    return position.piece_at(ahead) == Piece{PieceType::pawn, opponent(color)};
}

std::optional<MinorSetup> sparse_minor_setup(const Position& position) {
    MinorSetup setup;
    for (Square square = 0; square < no_square; ++square) {
        const auto piece = position.piece_at(square);
        if (piece.type == PieceType::none) {
            continue;
        }
        if (piece.type == PieceType::pawn) {
            if (!opposed_pawn_ahead(position, square, piece.color)) {
                return std::nullopt;
            }
            continue;
        }
        if (piece.type == PieceType::king) {
            setup.squares[king_slot(piece.color)] = square;
            continue;
        }
        if ((piece.type != PieceType::knight && piece.type != PieceType::bishop) ||
            setup.piece_count == setup.squares.size()) {
            return std::nullopt;
        }
        setup.squares[setup.piece_count] = square;
        setup.pieces[setup.piece_count] = piece;
        ++setup.piece_count;
    }
    if (setup.piece_count < king_slots + 2) {
        return std::nullopt;
    }
    return setup;
}

bool bishop_square_matches(const MinorSetup& setup, std::size_t slot, Square square) {
    if (setup.pieces[slot].type != PieceType::bishop) {
        return true;
    }
    const auto original = setup.squares[slot];
    return (rank_of(original) + file_of(original)) % 2 == (rank_of(square) + file_of(square)) % 2;
}

int king_distance(Square from, Square to) {
    return std::max(std::abs(file_of(from) - file_of(to)), std::abs(rank_of(from) - rank_of(to)));
}

std::string minor_layout_fen(const MinorSetup& setup, const MinorLayout& layout, Color defender) {
    constexpr std::string_view white_symbols = " PNBRQK";
    constexpr std::string_view black_symbols = " pnbrqk";
    std::string fen;
    for (int rank = 7; rank >= 0; --rank) {
        int empty = 0;
        for (int file = 0; file < 8; ++file) {
            const auto slot = std::find(layout.begin(), layout.end(), square_at(file, rank));
            if (slot == layout.end()) {
                ++empty;
                continue;
            }
            if (empty != 0) {
                fen += static_cast<char>('0' + empty);
                empty = 0;
            }
            const auto piece = setup.pieces[static_cast<std::size_t>(slot - layout.begin())];
            const auto symbols = piece.color == Color::white ? white_symbols : black_symbols;
            fen += symbols[static_cast<std::size_t>(piece.type)];
        }
        if (empty != 0) {
            fen += static_cast<char>('0' + empty);
        }
        if (rank != 0) {
            fen += '/';
        }
    }
    return fen + (defender == Color::white ? " w - - 0 1" : " b - - 0 1");
}

int piece_distance(PieceType type, Square from, Square to) {
    if (type == PieceType::king) {
        return king_distance(from, to);
    }
    const int df = std::abs(file_of(from) - file_of(to));
    const int dr = std::abs(rank_of(from) - rank_of(to));
    if (type == PieceType::bishop) {
        return from == to ? 0 : (df == dr ? 1 : 2);
    }
    return (df + dr + 2) / 3;
}

// Distance only orders the witness search. Positive results still come
// from a sequence of legal moves ending at a verified checkmate.
int layout_distance(const MinorSetup& setup, const MinorLayout& board, const MinorLayout& target) {
    int distance = 0;
    for (std::size_t slot = 0; slot < setup.piece_count; ++slot) {
        distance += piece_distance(setup.pieces[slot].type, board[slot], target[slot]);
    }
    return distance;
}

bool is_mate_layout(const MinorSetup& setup, const MinorLayout& layout, Color defender) {
    try {
        const auto position = Position::from_fen(minor_layout_fen(setup, layout, defender));
        return position.in_check(defender) && !position.has_legal_move();
    } catch (const std::invalid_argument&) {
        // A generated layout can leave the side that just moved in check.
        return false;
    }
}

struct MateTarget {
    std::optional<MinorLayout> layout;
    int distance = std::numeric_limits<int>::max();
};

void place_minor_pieces(const MinorSetup& setup, const std::array<Square, 9>& vicinity,
    Color defender, MinorLayout& layout, std::size_t slot, int distance, MateTarget& target) {
    if (distance >= target.distance) {
        return;
    }
    if (slot >= std::min(setup.piece_count, layout.size())) {
        if (is_mate_layout(setup, layout, defender)) {
            target = {layout, distance};
        }
        return;
    }

    for (const auto square : vicinity) {
        if (std::find(layout.begin(), layout.end(), square) != layout.end() ||
            !bishop_square_matches(setup, slot, square)) {
            continue;
        }
        layout[slot] = square;
        const auto step = piece_distance(setup.pieces[slot].type, setup.squares[slot], square);
        place_minor_pieces(setup, vicinity, defender, layout, slot + 1, distance + step, target);
        layout[slot] = no_square;
    }
}

constexpr std::array<Square, 4> corners{
    square_at(0, 0), square_at(0, 7), square_at(7, 0), square_at(7, 7)
};

void search_corner_layout(const MinorSetup& setup, Square corner, Color defender, MateTarget& target) {
    std::array<Square, 9> vicinity{};
    for (std::size_t i = 0; i < vicinity.size(); ++i) {
        const int df = static_cast<int>(i % 3);
        const int dr = static_cast<int>(i / 3);
        vicinity[i] = square_at(file_of(corner) == 0 ? df : 7 - df,
            rank_of(corner) == 0 ? dr : 7 - dr);
    }

    const auto defending_slot = king_slot(defender);
    const auto attacking_slot = king_slot(opponent(defender));
    const int defender_distance = king_distance(setup.squares[defending_slot], corner);
    MinorLayout layout;
    layout.fill(no_square);
    layout[defending_slot] = corner;
    for (const auto king : vicinity) {
        if (king_distance(king, corner) < 2) {
            continue;
        }
        layout[attacking_slot] = king;
        const int distance = defender_distance + king_distance(setup.squares[attacking_slot], king);
        place_minor_pieces(setup, vicinity, defender, layout, king_slots, distance, target);
    }
}

std::optional<MinorLayout> nearest_minor_mate(const MinorSetup& setup) {
    MateTarget target;
    for (const auto corner : corners) {
        for (const auto defender : {Color::white, Color::black}) {
            search_corner_layout(setup, corner, defender, target);
        }
    }
    return target.layout;
}

enum class WitnessMoves { keep_pawns_fixed, allow_pawn_advances };

// The layout and score choose which legal line to visit first. The move
// generator and the game's automatic endings determine whether it is a proof.
template <class Layout, class Estimate, class Update>
bool guided_mate(const Position& start, const Repetitions& history, std::size_t& budget,
    const Layout& initial, const Estimate& estimate, const Update& update,
    WitnessMoves witness_moves = WitnessMoves::keep_pawns_fixed) {
    struct Candidate {
        Position position;
        Layout layout;
        int depth;
        int score;
        std::size_t order;
    };
    const auto lower_priority = [](const Candidate& left, const Candidate& right) {
        return std::tie(left.score, left.order) > std::tie(right.score, right.order);
    };
    std::priority_queue<Candidate, std::vector<Candidate>, decltype(lower_priority)>
        frontier(lower_priority);
    std::unordered_set<std::string> seen{start.repetition_key()};
    std::size_t order = 0;
    frontier.push({start, initial, 0, estimate(initial), order++});

    while (budget != 0 && !frontier.empty()) {
        const auto current = frontier.top();
        frontier.pop();
        --budget;
        const auto& position = current.position;
        const auto moves = position.legal_moves();
        if (moves.empty()) {
            if (position.in_check(position.turn())) {
                return true;
            }
            continue;
        }

        // Every explored path has distinct position keys. A repeat limit
        // can therefore only come from occurrences before this search.
        const auto prior = history.find(position.repetition_key());
        if (position.halfmove_clock() >= 150 ||
            (current.order != 0 && prior != history.end() && prior->second >= 4)) {
            continue;
        }
        for (const auto move : moves) {
            const auto piece = position.piece_at(move.from);
            if (position.is_capture(move) ||
                (piece.type == PieceType::pawn && witness_moves == WitnessMoves::keep_pawns_fixed)) {
                continue;
            }
            auto next = position;
            (void)next.make_generated_move(move);
            if (!seen.insert(next.repetition_key()).second) {
                continue;
            }
            auto layout = current.layout;
            update(layout, move, piece);
            const auto depth = current.depth + 1;
            const auto score = depth + 4 * estimate(layout);
            frontier.push({std::move(next), std::move(layout), depth, score, order++});
        }
    }
    return false;
}

bool guided_minor_layout(const Position& start, const Repetitions& history, std::size_t& budget,
    const MinorSetup& setup, const MinorLayout& target) {
    return guided_mate(start, history, budget, setup.squares, [&](const MinorLayout& layout) {
        return layout_distance(setup, layout, target);
    }, [](MinorLayout& layout, Move move, Piece) {
        const auto piece = std::find(layout.begin(), layout.end(), move.from);
        if (piece != layout.end()) {
            *piece = move.to;
        }
    });
}

bool sparse_minor_mate(const Position& start, const Repetitions& history, std::size_t& budget) {
    if (budget == 0) {
        return false;
    }
    const auto setup = sparse_minor_setup(start);
    if (!setup) {
        return false;
    }
    const auto target = nearest_minor_mate(*setup);
    if (!target) {
        return false;
    }
    return guided_minor_layout(start, history, budget, *setup, *target);
}

constexpr std::uint64_t square_bit(Square square) { return std::uint64_t{1} << square; }

struct KnightGeometry {
    std::array<std::uint64_t, no_square> attacks{};
    std::array<std::array<int, no_square>, no_square> distances{};
};

const KnightGeometry& knight_geometry() {
    static const auto geometry = [] {
        KnightGeometry result;
        for (Square from = 0; from < no_square; ++from) {
            for (Square to = 0; to < no_square; ++to) {
                const int df = std::abs(file_of(from) - file_of(to));
                const int dr = std::abs(rank_of(from) - rank_of(to));
                if (df * dr == 2) {
                    result.attacks[from] |= square_bit(to);
                }
            }
        }
        for (Square from = 0; from < no_square; ++from) {
            auto reached = square_bit(from);
            auto frontier = reached;
            int distance = 0;
            while (frontier != 0) {
                std::uint64_t next = 0;
                while (frontier != 0) {
                    const auto square = static_cast<Square>(std::countr_zero(frontier));
                    frontier &= frontier - 1;
                    result.distances[from][square] = distance;
                    next |= result.attacks[square];
                }
                frontier = next & ~reached;
                reached |= frontier;
                ++distance;
            }
        }
        return result;
    }();
    return geometry;
}

struct KnightLayout {
    std::array<Square, 2> kings{};
    std::array<std::uint64_t, 2> knights{};
};

std::optional<KnightLayout> crowded_knight_layout(const Position& position) {
    KnightLayout layout;
    for (Square square = 0; square < no_square; ++square) {
        const auto piece = position.piece_at(square);
        const auto side = king_slot(piece.color);
        switch (piece.type) {
        case PieceType::none: break;
        case PieceType::king: layout.kings[side] = square; break;
        case PieceType::knight: layout.knights[side] |= square_bit(square); break;
        default: return std::nullopt;
        }
    }
    const auto count = std::popcount(layout.knights[0] | layout.knights[1]);
    if (count <= static_cast<int>(max_minor_pieces)) {
        return std::nullopt;
    }
    return layout;
}

struct NearestKnight {
    Square square = no_square;
    int distance = 64;
};

NearestKnight nearest_knight(std::uint64_t knights, Square target, const KnightGeometry& geometry) {
    NearestKnight result;
    while (knights != 0) {
        const auto knight = static_cast<Square>(std::countr_zero(knights));
        knights &= knights - 1;
        if (geometry.distances[target][knight] < result.distance) {
            result = {knight, geometry.distances[target][knight]};
        }
    }
    return result;
}

struct KnightGoal {
    MinorLayout layout;
    Color attacker;
    Color support;
    std::uint64_t defender_threats;
};

int knight_goal_distance(const KnightLayout& board, const KnightGoal& goal,
    const KnightGeometry& geometry) {
    const auto attacker = king_slot(goal.attacker);
    const auto support = king_slot(goal.support);
    const auto other_support = king_slot(opponent(goal.support));
    const auto defender = king_slot(opponent(goal.attacker));
    const auto first = nearest_knight(board.knights[attacker], goal.layout[2], geometry);
    const auto second = nearest_knight(board.knights[support], goal.layout[3], geometry);

    int knight_distance = first.distance + second.distance;
    if (attacker == support && first.square == second.square) {
        const auto alternatives = board.knights[attacker] & ~square_bit(first.square);
        knight_distance = std::min(
            first.distance + nearest_knight(alternatives, goal.layout[3], geometry).distance,
            second.distance + nearest_knight(alternatives, goal.layout[2], geometry).distance);
    }
    const int king_steps = king_distance(board.kings[0], goal.layout[0]) +
        king_distance(board.kings[1], goal.layout[1]);
    const int threats = std::popcount(board.knights[defender] & goal.defender_threats);
    const auto occupied = board.knights[0] | board.knights[1];
    const auto king_targets = square_bit(goal.layout[0]) | square_bit(goal.layout[1]);
    const int blocked = std::popcount(occupied & king_targets) +
        std::popcount(board.knights[defender] & square_bit(goal.layout[2])) +
        std::popcount(board.knights[other_support] & square_bit(goal.layout[3]));
    return 2 * king_steps + knight_distance + 2 * threats + 2 * blocked;
}

std::vector<KnightGoal> knight_goals(const KnightLayout& board, const KnightGeometry& geometry) {
    std::vector<KnightGoal> goals;
    for (const auto corner : corners) {
        for (const auto attacker : {Color::white, Color::black}) {
            const auto defender = opponent(attacker);
            auto attackers = board.knights[king_slot(attacker)];
            const auto first = nearest_knight(attackers, corner, geometry);
            if (first.square == no_square) {
                continue;
            }
            attackers &= ~square_bit(first.square);
            for (const auto support : {attacker, defender}) {
                const auto support_knights = support == attacker ? attackers : board.knights[king_slot(support)];
                const auto second = nearest_knight(support_knights, corner, geometry);
                if (second.square == no_square) {
                    continue;
                }

                MinorSetup setup;
                setup.squares[0] = board.kings[0];
                setup.squares[1] = board.kings[1];
                setup.squares[2] = first.square;
                setup.squares[3] = second.square;
                setup.pieces[2] = {PieceType::knight, attacker};
                setup.pieces[3] = {PieceType::knight, support};
                setup.piece_count = 4;
                MateTarget target;
                search_corner_layout(setup, corner, defender, target);
                if (target.layout) {
                    const auto& layout = *target.layout;
                    auto threats = geometry.attacks[layout[king_slot(attacker)]];
                    if ((geometry.attacks[layout[2]] & square_bit(corner)) != 0) {
                        threats |= geometry.attacks[layout[2]];
                    }
                    if (support == attacker && (geometry.attacks[layout[3]] & square_bit(corner)) != 0) {
                        threats |= geometry.attacks[layout[3]];
                    }
                    goals.push_back({layout, attacker, support, threats});
                }
            }
        }
    }
    std::stable_sort(goals.begin(), goals.end(), [&](const KnightGoal& left, const KnightGoal& right) {
        return knight_goal_distance(board, left, geometry) < knight_goal_distance(board, right, geometry);
    });
    constexpr std::size_t goal_limit = 4;
    if (goals.size() > goal_limit) {
        goals.erase(goals.begin() + goal_limit, goals.end());
    }
    return goals;
}

bool crowded_knight_mate(const Position& start, const Repetitions& history, std::size_t& budget) {
    if (budget == 0) {
        return false;
    }
    const auto initial = crowded_knight_layout(start);
    if (!initial) {
        return false;
    }
    const auto& geometry = knight_geometry();
    const auto goals = knight_goals(*initial, geometry);
    if (goals.empty()) {
        return false;
    }

    // Prioritize the kings and two knights needed for a mating shape.
    // Surplus knights matter when they block a target square or can defend.
    return guided_mate(start, history, budget, *initial, [&](const KnightLayout& layout) {
        int distance = std::numeric_limits<int>::max();
        for (const auto& goal : goals) {
            distance = std::min(distance, knight_goal_distance(layout, goal, geometry));
        }
        return distance;
    }, [](KnightLayout& layout, Move move, Piece piece) {
        const auto side = king_slot(piece.color);
        if (piece.type == PieceType::king) {
            layout.kings[side] = move.to;
        } else {
            layout.knights[side] ^= square_bit(move.from) | square_bit(move.to);
        }
    });
}

struct MinorPairGoal {
    MinorSetup setup;
    MateTarget target;
};

bool crowded_mixed_mate(const Position& start, const Repetitions& history, std::size_t& budget) {
    if (budget == 0) {
        return false;
    }
    // Each side has a knight group and one bishop group for each square color.
    std::array<std::vector<Square>, 6> groups;
    std::array<Square, 2> kings{};
    std::size_t minor_count = 0;
    bool has_bishop = false;
    for (Square square = 0; square < no_square; ++square) {
        const auto piece = start.piece_at(square);
        const auto side = king_slot(piece.color);
        switch (piece.type) {
        case PieceType::none: continue;
        case PieceType::king:
            kings[side] = square;
            continue;
        case PieceType::knight:
            groups[side * 3].push_back(square);
            break;
        case PieceType::bishop: {
            const auto color = static_cast<std::size_t>((file_of(square) + rank_of(square)) % 2);
            groups[side * 3 + 1 + color].push_back(square);
            has_bishop = true;
            break;
        }
        default: return false;
        }
        ++minor_count;
    }
    if (!has_bishop || minor_count <= max_minor_pieces) {
        return false;
    }

    std::vector<MinorPairGoal> goals;
    for (const auto corner : corners) {
        for (auto& group : groups) {
            std::sort(group.begin(), group.end(), [&](Square left, Square right) {
                return std::pair{king_distance(left, corner), left} <
                    std::pair{king_distance(right, corner), right};
            });
        }
        for (const auto defender : {Color::white, Color::black}) {
            MinorPairGoal best;
            for (std::size_t first = 0; first < groups.size(); ++first) {
                for (std::size_t second = first; second < groups.size(); ++second) {
                    const std::size_t second_index = first == second ? 1 : 0;
                    if (groups[first].empty() || groups[second].size() <= second_index) {
                        continue;
                    }

                    MinorSetup setup;
                    setup.squares[0] = kings[0];
                    setup.squares[1] = kings[1];
                    setup.squares[2] = groups[first][0];
                    setup.squares[3] = groups[second][second_index];
                    setup.pieces[2] = start.piece_at(setup.squares[2]);
                    setup.pieces[3] = start.piece_at(setup.squares[3]);
                    setup.piece_count = 4;
                    if (setup.pieces[2].color == defender && setup.pieces[3].color == defender) {
                        continue;
                    }

                    MateTarget target;
                    target.distance = best.target.distance;
                    search_corner_layout(setup, corner, defender, target);
                    if (target.layout) {
                        best = {setup, target};
                    }
                }
            }
            if (best.target.layout) {
                goals.push_back(std::move(best));
            }
        }
    }
    std::stable_sort(goals.begin(), goals.end(), [](const auto& left, const auto& right) {
        return left.target.distance < right.target.distance;
    });

    const auto count = std::min(goals.size(), std::size_t{4});
    for (std::size_t i = 0; i < count && budget != 0; ++i) {
        // Leave room for a different corner when the first target is blocked.
        const auto grant = budget / (count - i);
        auto remaining = grant;
        const auto& goal = goals[i];
        const bool found = guided_minor_layout(start, history, remaining, goal.setup, *goal.target.layout);
        budget -= grant - remaining;
        if (found) {
            return true;
        }
    }
    return false;
}

struct EndgamePiece {
    Piece piece;
    Square square = no_square;
};

struct SmallEndgame {
    std::array<Square, 2> kings{};
    std::array<EndgamePiece, 7> pieces{};
    bool has_minor = false;
};

std::optional<SmallEndgame> small_endgame(const Position& position) {
    SmallEndgame layout;
    std::size_t count = 0;
    bool has_pawn_or_major = false;
    for (Square square = 0; square < no_square; ++square) {
        const auto piece = position.piece_at(square);
        if (piece.type == PieceType::none) {
            continue;
        }
        if (piece.type == PieceType::king) {
            layout.kings[king_slot(piece.color)] = square;
            continue;
        }
        if (count == layout.pieces.size()) {
            return std::nullopt;
        }
        layout.pieces[count++] = {piece, square};
        has_pawn_or_major = has_pawn_or_major || piece.type == PieceType::pawn ||
            piece.type == PieceType::queen || piece.type == PieceType::rook;
        layout.has_minor = layout.has_minor || piece.type == PieceType::knight || piece.type == PieceType::bishop;
    }
    if (!has_pawn_or_major) {
        return std::nullopt;
    }
    return layout;
}

int major_piece_distance(PieceType type, Square from, Square to) {
    if (from == to) {
        return 0;
    }
    const int files = std::abs(file_of(from) - file_of(to));
    const int ranks = std::abs(rank_of(from) - rank_of(to));
    return files == 0 || ranks == 0 || (type == PieceType::queen && files == ranks) ? 1 : 2;
}

int major_mate_distance(const SmallEndgame& layout, EndgamePiece major) {
    const auto attacking_king = layout.kings[king_slot(major.piece.color)];
    const auto defending_king = layout.kings[king_slot(opponent(major.piece.color))];
    int distance = 64;
    for (const auto corner : corners) {
        const auto inward = [corner](int file, int rank) {
            return square_at(file_of(corner) == 0 ? file : 7 - file,
                rank_of(corner) == 0 ? rank : 7 - rank);
        };
        const auto candidate = [&](Square king, Square piece) {
            return 2 * (king_distance(attacking_king, king) + king_distance(defending_king, corner)) +
                major_piece_distance(major.piece.type, major.square, piece);
        };
        if (major.piece.type == PieceType::queen) {
            const auto target = inward(1, 1);
            distance = std::min({distance, candidate(inward(2, 1), target),
                candidate(inward(1, 2), target), candidate(inward(2, 2), target)});
        } else {
            distance = std::min({distance, candidate(inward(1, 2), inward(4, 0)),
                candidate(inward(2, 1), inward(0, 4))});
        }
    }
    return distance;
}

int small_endgame_distance(const SmallEndgame& layout) {
    int distance = 64;
    for (const auto piece : layout.pieces) {
        if (piece.piece.type == PieceType::pawn) {
            const int rank = rank_of(piece.square);
            const int steps = piece.piece.color == Color::white ? 7 - rank : rank;
            // Promoting is preferred to waiting on a pawn target. After
            // promotion the estimate follows the king and major piece.
            distance = std::min(distance, 40 + 2 * steps);
        } else if (piece.piece.type == PieceType::queen || piece.piece.type == PieceType::rook) {
            distance = std::min(distance, major_mate_distance(layout, piece));
        }
    }
    return distance;
}

bool small_endgame_mate(const Position& start, const Repetitions& history, std::size_t& budget,
    const SmallEndgame& initial) {
    return guided_mate(start, history, budget, initial, small_endgame_distance,
        [](SmallEndgame& layout, Move move, Piece piece) {
            auto from = move.from;
            auto to = move.to;
            if (piece.type == PieceType::king) {
                layout.kings[king_slot(piece.color)] = to;
                const int files = file_of(to) - file_of(from);
                if (std::abs(files) != 2) {
                    return;
                }
                const int rank = rank_of(from);
                from = square_at(files > 0 ? 7 : 0, rank);
                to = square_at(files > 0 ? 5 : 3, rank);
            }
            const auto tracked = std::find_if(layout.pieces.begin(), layout.pieces.end(),
                [from](const EndgamePiece& entry) { return entry.square == from; });
            tracked->square = to;
            if (move.promotion != PieceType::none) {
                tracked->piece.type = move.promotion;
            }
        }, WitnessMoves::allow_pawn_advances);
}

struct Frame {
    Undo via;
    std::string key;
    std::vector<Move> remaining;
};

// The relaxed graph omits history-dependent draws. Exhausting this larger
// graph proves absence of mate. A mate there is only a hint for exact search.
MateReachability explore(Position position, Repetitions repetitions, std::size_t budget, bool relaxed) {
    if (budget == 0) {
        return MateReachability::undetermined;
    }
    const auto root_key = position.repetition_key();
    std::unordered_set<std::string> visited;
    if (relaxed) {
        visited.insert(root_key);
    }
    std::vector<Frame> stack;
    stack.push_back({{}, root_key, position.legal_moves()});

    while (!stack.empty()) {
        auto& frame = stack.back();
        if (frame.remaining.empty()) {
            if (stack.size() > 1) {
                position.unmake_move(frame.via);
                if (!relaxed) {
                    remove_occurrence(repetitions, frame.key);
                }
            }
            stack.pop_back();
            continue;
        }
        if (budget == 0) {
            return MateReachability::undetermined;
        }

        const auto move = frame.remaining.back();
        frame.remaining.pop_back();
        --budget;
        const auto undo = position.make_generated_move(move);
        auto key = position.repetition_key();
        if (relaxed && !visited.insert(key).second) {
            position.unmake_move(undo);
            continue;
        }
        auto moves = position.legal_moves();
        if (moves.empty() && position.in_check(position.turn())) {
            return relaxed ? MateReachability::undetermined : MateReachability::possible;
        }
        if (moves.empty() || material_proves_dead(position)) {
            position.unmake_move(undo);
            continue;
        }
        if (!relaxed) {
            if (position.halfmove_clock() >= 150 || ++repetitions[key] >= 5) {
                if (position.halfmove_clock() < 150) {
                    remove_occurrence(repetitions, key);
                }
                position.unmake_move(undo);
                continue;
            }
        }
        stack.push_back({undo, std::move(key), std::move(moves)});
    }
    return MateReachability::impossible;
}

struct PawnStructure {
    bool pawns_present = false;
    bool pushes_blocked = true;
    bool kings_and_pawns_only = true;
};

PawnStructure inspect_pawns(const Position& position) {
    PawnStructure structure;
    for (Square square = 0; square < no_square; ++square) {
        const auto piece = position.piece_at(square);
        switch (piece.type) {
        case PieceType::none:
        case PieceType::king:
            break;
        case PieceType::pawn:
            structure.pawns_present = true;
            structure.pushes_blocked = structure.pushes_blocked &&
                opposed_pawn_ahead(position, square, piece.color);
            break;
        default:
            structure.kings_and_pawns_only = false;
            break;
        }
    }
    return structure;
}

MateReachability classify(Position position, const Repetitions& repetitions, std::size_t budget,
    std::size_t witness_retry_budget) {
    const auto pawns = inspect_pawns(position);
    if (pawns.pawns_present && pawns.pushes_blocked && position.fixed_pawns_prevent_check()) {
        return MateReachability::impossible;
    }
    const auto endgame = small_endgame(position);
    const bool larger_mixed_endgame = endgame && endgame->has_minor && endgame->pieces[4].square != no_square;
    if (endgame && !larger_mixed_endgame) {
        const auto moves = position.legal_moves();
        if (moves.size() == 1 && position.is_capture(moves.front())) {
            // Every possible mate must follow this capture. It resets the
            // clock and makes all preceding positions unreachable.
            (void)position.make_generated_move(moves.front());
            if (!position.has_legal_move()) {
                return position.in_check(position.turn()) ? MateReachability::possible : MateReachability::impossible;
            }
            if (material_proves_dead(position)) {
                return MateReachability::impossible;
            }
            if (budget <= 1) {
                return MateReachability::undetermined;
            }
            return classify(position, {{position.repetition_key(), 1}}, budget - 1, witness_retry_budget);
        }
    }
    // A locked pawn structure can leave a larger closed graph when a minor
    // piece can still move. Let the relaxed proof use more of the same budget.
    const auto proof_budget = pawns.pawns_present && pawns.pushes_blocked ? budget / 4 : budget / 8;
    const auto remaining_budget = budget - proof_budget;
    const auto reserved_for_exact = remaining_budget / 4;
    constexpr std::size_t guided_limit = 8'192;
    constexpr std::size_t sample_limit = 16'384;

    // In open positions, try the legal walks first. Only reorder them when
    // the reserved fallback guarantees the same sampling grant as before.
    const bool sample_first = pawns.pawns_present && !pawns.pushes_blocked &&
        reserved_for_exact >= guided_limit + 2 * sample_limit;
    if (sample_first && witness_retry_budget != 0) {
        // A short legal walk that favors checks and captures can end quickly
        // in a crowded position. The existing proof receives its full budget.
        auto tactical_budget = std::min(witness_retry_budget, std::size_t{384});
        if (sampled_mate(position, repetitions, tactical_budget, 0x7639'aa21U, WitnessSampling::favor_tactics)) {
            return MateReachability::possible;
        }
        auto quick_budget = std::min(witness_retry_budget, std::size_t{4'096});
        if (sampled_mate(position, repetitions, quick_budget, 0x7c46'9a23U,
                WitnessSampling::first_legal_candidate)) {
            return MateReachability::possible;
        }
    }
    // The exact reserve guarantees a full guided grant at the later stage.
    // Try it earlier for the larger pawn and major-piece endgames.
    const bool guide_first = endgame && !endgame->has_minor && endgame->pieces[4].square != no_square &&
        reserved_for_exact >= 4 * guided_limit;
    auto early_guided_budget = guide_first ? guided_limit : 0;
    if (guide_first && small_endgame_mate(position, repetitions, early_guided_budget, *endgame)) {
        return MateReachability::possible;
    }
    const auto early_guided_used = guide_first ? guided_limit - early_guided_budget : 0;
    auto early_sample_budget = sample_first ? sample_limit : 0;
    if (sample_first && sampled_mate(position, repetitions, early_sample_budget)) {
        return MateReachability::possible;
    }
    if (explore(position, repetitions, proof_budget, true) == MateReachability::impossible) {
        return MateReachability::impossible;
    }
    auto witness_budget = remaining_budget - reserved_for_exact;
    auto counts = repetitions;
    if (shallow_mate(position, counts, 4, witness_budget)) {
        return MateReachability::possible;
    }
    if (pawns.pawns_present && pawns.kings_and_pawns_only) {
        // A pawn move can break a lock or promote, enabling a mate that the
        // short unrestricted pass cannot reach.
        const auto grant = std::min(witness_budget, std::size_t{16'384});
        auto pawn_budget = grant;
        if (shallow_mate(position, counts, 5, pawn_budget, true)) {
            return MateReachability::possible;
        }
        witness_budget -= grant - pawn_budget;
    }
    const auto remaining = reserved_for_exact + witness_budget - early_guided_used;
    auto guided_budget = std::min(remaining / 4, guided_limit - early_guided_used);
    const auto initial_guided_budget = guided_budget;
    if (sparse_minor_mate(position, repetitions, guided_budget) ||
        crowded_knight_mate(position, repetitions, guided_budget) ||
        crowded_mixed_mate(position, repetitions, guided_budget) ||
        (!guide_first && endgame && !larger_mixed_endgame && guided_budget != 0 &&
            small_endgame_mate(position, repetitions, guided_budget, *endgame))) {
        return MateReachability::possible;
    }
    auto exact_budget = remaining - initial_guided_budget + guided_budget;
    if (sample_first) {
        exact_budget -= sample_limit - early_sample_budget;
    } else {
        const auto grant = std::min(exact_budget / 2, sample_limit);
        auto sample_budget = grant;
        if (sampled_mate(position, repetitions, sample_budget)) {
            return MateReachability::possible;
        }
        exact_budget -= grant - sample_budget;
    }
    // The optional walks look for a legal mate with different paths. They
    // leave the exact proof's budget intact when they find no witness.
    if (witness_retry_budget != 0) {
        auto first = witness_retry_budget / 2;
        auto second = witness_retry_budget - first;
        if (sampled_mate(position, repetitions, first, 0x89c3'17d2U) ||
            sampled_mate(position, repetitions, second, 0xb766'4a09U)) {
            return MateReachability::possible;
        }
        if (pawns.pawns_present) {
            auto promotion_budget = std::min(witness_retry_budget, sample_limit);
            if (sampled_mate(position, repetitions, promotion_budget, 0x8e1f'3a6dU,
                    WitnessSampling::favor_promotion)) {
                return MateReachability::possible;
            }
        }
        if (larger_mixed_endgame) {
            // Extra promotion witnesses must not eat into the exact search
            // budget that already resolves smaller and blocked endgames.
            auto mixed_budget = std::min(witness_retry_budget, guided_limit);
            if (small_endgame_mate(position, repetitions, mixed_budget, *endgame)) {
                return MateReachability::possible;
            }
        }
    }
    return explore(position, repetitions, exact_budget, false);
}

} // namespace

Game::Game(Position position)
    : position_(std::move(position)), initial_key_(position_.repetition_key()) {}

std::size_t Game::first_repetition_ply() const {
    // No future position can restore a captured piece or reverse a pawn move.
    const auto reversible_plies = std::min<std::uint64_t>(position_.halfmove_clock(), history_.size());
    return history_.size() - static_cast<std::size_t>(reversible_plies);
}

std::size_t Game::occurrences(const std::string& key) const {
    const auto first = first_repetition_ply();
    std::size_t matches = first == 0 && initial_key_ == key ? 1 : 0;
    for (auto ply = std::max(first, std::size_t{1}); ply <= history_.size(); ++ply) {
        matches += history_[ply - 1].key == key ? 1U : 0U;
    }
    return matches;
}

std::size_t Game::repetition_count() const {
    return occurrences(history_.empty() ? initial_key_ : history_.back().key);
}

GameStatus Game::status(std::size_t dead_budget, std::size_t witness_retry_budget, RuleTiming* timing) const {
    if (claimed_) {
        const auto reason = *claimed_ == Claim::threefold ? Termination::claimed_threefold :
            Termination::claimed_fifty_moves;
        return {reason, std::nullopt, {}};
    }

    const auto turn = position_.turn();
    auto* legality = timing ? &timing->legality : nullptr;
    if (!detail::measure(legality, [&] { return position_.has_legal_move(); })) {
        if (detail::measure(legality, [&] { return position_.in_check(turn); })) {
            return {Termination::checkmate, opponent(turn), {}};
        }
        return {Termination::stalemate, std::nullopt, {}};
    }
    auto* repetition = timing ? &timing->repetition : nullptr;
    const auto repetitions = detail::measure(repetition, [&] { return repetition_count(); });
    if (repetitions >= 5) {
        return {Termination::fivefold_repetition, std::nullopt, {}};
    }
    if (position_.halfmove_clock() >= 150) {
        return {Termination::seventy_five_moves, std::nullopt, {}};
    }
    auto* dead_position = timing ? &timing->dead_position : nullptr;
    if (detail::measure(dead_position, [&] { return material_proves_dead(position_); })) {
        return {Termination::dead_position, std::nullopt, {}};
    }
    const DrawClaims claims{repetitions >= 3, position_.halfmove_clock() >= 100};
    if (dead_budget == 0) {
        return {Termination::undetermined, std::nullopt, claims};
    }
    if (dead_budget == material_only_dead_check) {
        return {Termination::ongoing, std::nullopt, claims};
    }
    const auto counts = detail::measure(repetition, [&] {
        Repetitions result;
        const auto first = first_repetition_ply();
        if (first == 0) {
            result.emplace(initial_key_, 1);
        }
        for (auto ply = std::max(first, std::size_t{1}); ply <= history_.size(); ++ply) {
            ++result[history_[ply - 1].key];
        }
        return result;
    });
    const auto reachability = detail::measure(dead_position, [&] {
        return classify(position_, counts, dead_budget, witness_retry_budget);
    });
    switch (reachability) {
    case MateReachability::possible:
        return {Termination::ongoing, std::nullopt, claims};
    case MateReachability::impossible:
        return {Termination::dead_position, std::nullopt, {}};
    case MateReachability::undetermined:
        return {Termination::undetermined, std::nullopt, claims};
    }
    return {Termination::undetermined, std::nullopt, claims};
}

DrawClaims Game::prospective_claims(Move intended, RuleTiming* timing) const {
    auto next = position_;
    if (!detail::measure(timing ? &timing->legality : nullptr, [&] { return next.make_move(intended); })) {
        return {};
    }
    return claims_for(next, timing);
}

DrawClaims Game::claims_for(const Position& next, RuleTiming* timing) const {
    const auto repetitions = detail::measure(timing ? &timing->repetition : nullptr, [&] {
        return occurrences(next.repetition_key());
    });
    return {repetitions >= 2, next.halfmove_clock() >= 100};
}

DrawClaims Game::draw_claims_after(Move intended, std::size_t dead_budget, RuleTiming* timing) const {
    const auto before = status(dead_budget, 0, timing);
    return before.terminal() ? DrawClaims{} : prospective_claims(intended, timing);
}

bool Game::claim_draw(Claim claim, std::optional<Move> intended, std::size_t dead_budget,
    std::size_t witness_retry_budget, RuleTiming* timing) {
    const auto before = status(dead_budget, witness_retry_budget, timing);
    if (before.termination != Termination::ongoing) {
        return false;
    }
    const auto claims = intended ? prospective_claims(*intended, timing) : before.claims;
    if (!(claim == Claim::threefold ? claims.threefold : claims.fifty_moves)) {
        return false;
    }
    claimed_ = claim;
    return true;
}

bool Game::play(Move move, std::size_t dead_budget) {
    return status(dead_budget).termination == Termination::ongoing && apply_move(move);
}

bool Game::replay(Move move) {
    return !status(0).terminal() && apply_move(move);
}

bool Game::apply_move(Move move) {
    auto next = position_;
    const auto undo = next.make_move(move);
    if (!undo) {
        return false;
    }
    record_move(next, *undo);
    return true;
}

void Game::record_move(const Position& next, const Undo& undo) {
    history_.push_back({undo, next.repetition_key()});
    position_ = next;
}

bool Game::undo_move() {
    if (history_.empty()) {
        return false;
    }
    position_.unmake_move(history_.back().undo);
    history_.pop_back();
    claimed_.reset();
    return true;
}

std::string_view termination_name(Termination termination) {
    switch (termination) {
    case Termination::ongoing: return "ongoing";
    case Termination::undetermined: return "undetermined";
    case Termination::checkmate: return "checkmate";
    case Termination::stalemate: return "stalemate";
    case Termination::dead_position: return "dead_position";
    case Termination::fivefold_repetition: return "fivefold_repetition";
    case Termination::seventy_five_moves: return "seventy_five_moves";
    case Termination::claimed_threefold: return "claimed_threefold";
    case Termination::claimed_fifty_moves: return "claimed_fifty_moves";
    }
    return "undetermined";
}

} // namespace chess

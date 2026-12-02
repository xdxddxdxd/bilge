#include "chess/game.hpp"

#include <algorithm>
#include <array>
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
bool shallow_mate(Position& position, Repetitions& repetitions, unsigned depth, std::size_t& budget) {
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

// Reproducible legal walks can find witnesses outside the shallow tree.
// Failure to find a mate here is never used to classify a position as dead.
bool sampled_mate(const Position& start, const Repetitions& initial, std::size_t& budget) {
    std::mt19937 random(0x2f5e'98b1U);
    for (unsigned attempt = 0; attempt < 64 && budget != 0; ++attempt) {
        auto position = start;
        auto repetitions = initial;
        for (unsigned ply = 0; ply < 512 && budget != 0; ++ply) {
            --budget;
            const auto moves = position.legal_moves();
            if (moves.empty()) {
                if (position.in_check(position.turn())) {
                    return true;
                }
                break;
            }
            if (position.halfmove_clock() >= 150 || repetitions.at(position.repetition_key()) >= 5 ||
                material_proves_dead(position)) {
                break;
            }
            (void)position.make_generated_move(moves[random() % moves.size()]);
            ++repetitions[position.repetition_key()];
        }
    }
    return false;
}

// The first two slots are the white and black kings. The other
// slots track each minor piece throughout a witness.
constexpr std::size_t king_slots = 2;
constexpr std::size_t max_minor_pieces = 4;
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

std::optional<MinorSetup> sparse_minor_setup(const Position& position) {
    MinorSetup setup;
    for (Square square = 0; square < no_square; ++square) {
        const auto piece = position.piece_at(square);
        if (piece.type == PieceType::none) {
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

std::optional<MinorLayout> nearest_minor_mate(const MinorSetup& setup) {
    MateTarget target;
    for (const int corner_file : {0, 7}) {
        for (const int corner_rank : {0, 7}) {
            const auto corner = square_at(corner_file, corner_rank);
            std::array<Square, 9> vicinity{};
            for (std::size_t i = 0; i < vicinity.size(); ++i) {
                const int df = static_cast<int>(i % 3);
                const int dr = static_cast<int>(i / 3);
                vicinity[i] = square_at(corner_file == 0 ? df : 7 - df,
                    corner_rank == 0 ? dr : 7 - dr);
            }

            for (const auto defender : {Color::white, Color::black}) {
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
        }
    }
    return target.layout;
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

    struct Candidate {
        Position position;
        MinorLayout squares;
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
    frontier.push({start, setup->squares, layout_distance(*setup, setup->squares, *target), order++});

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

        // The visited set makes each witness path repetition-free. Only
        // occurrences from before the search can cause a fivefold draw.
        const auto prior = history.find(position.repetition_key());
        if (position.halfmove_clock() >= 150 ||
            (current.order != 0 && prior != history.end() && prior->second >= 4)) {
            continue;
        }
        const int depth = static_cast<int>(position.halfmove_clock() - start.halfmove_clock());
        for (const auto move : moves) {
            if (position.is_capture(move)) {
                continue;
            }
            auto next = position;
            (void)next.make_generated_move(move);
            if (!seen.insert(next.repetition_key()).second) {
                continue;
            }
            auto next_squares = current.squares;
            *std::find(next_squares.begin(), next_squares.end(), move.from) = move.to;
            const auto score = depth + 1 + 4 * layout_distance(*setup, next_squares, *target);
            frontier.push({std::move(next), next_squares, score, order++});
        }
    }
    return false;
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

MateReachability classify(Position position, const Repetitions& repetitions, std::size_t budget) {
    // The first pass handles small closed graphs, including locked pawn walls.
    const auto proof_budget = budget / 8;
    if (explore(position, repetitions, proof_budget, true) == MateReachability::impossible) {
        return MateReachability::impossible;
    }
    const auto remaining_budget = budget - proof_budget;
    const auto reserved_for_exact = remaining_budget / 4;
    auto witness_budget = remaining_budget - reserved_for_exact;
    auto counts = repetitions;
    if (shallow_mate(position, counts, 4, witness_budget)) {
        return MateReachability::possible;
    }
    const auto remaining = reserved_for_exact + witness_budget;
    auto minor_budget = std::min(remaining / 4, std::size_t{8'192});
    const auto initial_minor_budget = minor_budget;
    if (sparse_minor_mate(position, repetitions, minor_budget)) {
        return MateReachability::possible;
    }
    const auto deep_budget = remaining - initial_minor_budget + minor_budget;
    auto sample_budget = std::min(deep_budget / 2, std::size_t{16'384});
    const auto exact_budget = deep_budget - sample_budget;
    if (sampled_mate(position, repetitions, sample_budget)) {
        return MateReachability::possible;
    }
    return explore(position, repetitions, exact_budget + sample_budget, false);
}

} // namespace

Game::Game(Position position)
    : position_(std::move(position)), initial_key_(position_.repetition_key()) {}

std::size_t Game::occurrences(const std::string& key) const {
    const auto matches = std::count_if(history_.begin(), history_.end(), [&](const Entry& entry) {
        return entry.key == key;
    });
    return static_cast<std::size_t>(matches) + (initial_key_ == key ? 1U : 0U);
}

std::size_t Game::repetition_count() const {
    return occurrences(history_.empty() ? initial_key_ : history_.back().key);
}

GameStatus Game::status(std::size_t dead_budget) const {
    if (claimed_) {
        const auto reason = *claimed_ == Claim::threefold ? Termination::claimed_threefold :
            Termination::claimed_fifty_moves;
        return {reason, std::nullopt, {}};
    }

    const auto turn = position_.turn();
    if (!position_.has_legal_move()) {
        if (position_.in_check(turn)) {
            return {Termination::checkmate, opponent(turn), {}};
        }
        return {Termination::stalemate, std::nullopt, {}};
    }
    const auto repetitions = repetition_count();
    if (repetitions >= 5) {
        return {Termination::fivefold_repetition, std::nullopt, {}};
    }
    if (position_.halfmove_clock() >= 150) {
        return {Termination::seventy_five_moves, std::nullopt, {}};
    }
    if (material_proves_dead(position_)) {
        return {Termination::dead_position, std::nullopt, {}};
    }
    const DrawClaims claims{repetitions >= 3, position_.halfmove_clock() >= 100};
    if (dead_budget == 0) {
        return {Termination::undetermined, std::nullopt, claims};
    }
    Repetitions counts{{initial_key_, 1}};
    for (const auto& entry : history_) {
        ++counts[entry.key];
    }
    switch (classify(position_, counts, dead_budget)) {
    case MateReachability::possible:
        return {Termination::ongoing, std::nullopt, claims};
    case MateReachability::impossible:
        return {Termination::dead_position, std::nullopt, {}};
    case MateReachability::undetermined:
        return {Termination::undetermined, std::nullopt, claims};
    }
    return {Termination::undetermined, std::nullopt, claims};
}

DrawClaims Game::prospective_claims(Move intended) const {
    auto next = position_;
    if (!next.make_move(intended)) {
        return {};
    }
    return {occurrences(next.repetition_key()) >= 2, next.halfmove_clock() >= 100};
}

DrawClaims Game::draw_claims_after(Move intended, std::size_t dead_budget) const {
    const auto before = status(dead_budget);
    return before.terminal() ? DrawClaims{} : prospective_claims(intended);
}

bool Game::claim_draw(Claim claim, std::optional<Move> intended, std::size_t dead_budget) {
    const auto before = status(dead_budget);
    if (before.termination != Termination::ongoing) {
        return false;
    }
    const auto claims = intended ? prospective_claims(*intended) : before.claims;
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
    history_.push_back({*undo, next.repetition_key()});
    position_ = next;
    return true;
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

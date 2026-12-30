#pragma once

#include "chess/position.hpp"

#include <chrono>
#include <cstddef>
#include <limits>
#include <optional>
#include <string_view>
#include <vector>

namespace chess {

inline constexpr std::size_t default_dead_budget = 250'000;
// Passed as a dead budget to skip the mate reachability proof. Only insufficient
// material ends a game as a dead position; every other ending rule still applies.
inline constexpr std::size_t material_only_dead_check = std::numeric_limits<std::size_t>::max();

enum class Termination {
    ongoing,
    undetermined,
    checkmate,
    stalemate,
    dead_position,
    fivefold_repetition,
    seventy_five_moves,
    claimed_threefold,
    claimed_fifty_moves
};

enum class Claim { threefold, fifty_moves };

struct DrawClaims {
    bool threefold = false;
    bool fifty_moves = false;
    bool operator==(const DrawClaims&) const = default;
};

struct GameStatus {
    Termination termination = Termination::ongoing;
    std::optional<Color> winner;
    DrawClaims claims;

    [[nodiscard]] bool terminal() const {
        return termination != Termination::ongoing && termination != Termination::undetermined;
    }
};

struct RuleTiming {
    std::chrono::steady_clock::duration legality{};
    std::chrono::steady_clock::duration repetition{};
    std::chrono::steady_clock::duration dead_position{};

    bool operator==(const RuleTiming&) const = default;
};

namespace detail { struct SearchAccess; }

class Game {
public:
    explicit Game(Position position = Position::from_fen());

    [[nodiscard]] const Position& position() const { return position_; }
    [[nodiscard]] std::size_t ply_count() const { return history_.size(); }
    [[nodiscard]] std::size_t repetition_count() const;
    [[nodiscard]] GameStatus status(std::size_t dead_budget = default_dead_budget,
        std::size_t witness_retry_budget = 0, RuleTiming* timing = nullptr) const;

    // Prospective claims use a legal intended move without playing it.
    [[nodiscard]] DrawClaims draw_claims_after(
        Move intended, std::size_t dead_budget = default_dead_budget, RuleTiming* timing = nullptr) const;
    [[nodiscard]] bool claim_draw(Claim claim, std::optional<Move> intended = std::nullopt,
        std::size_t dead_budget = default_dead_budget, std::size_t witness_retry_budget = 0,
        RuleTiming* timing = nullptr);

    // Playing requires a position proven to be ongoing.
    [[nodiscard]] bool play(Move move, std::size_t dead_budget = default_dead_budget);
    // Replay checks immediate rules. An unresolved dead position must be
    // ruled out before certifying the recorded game.
    [[nodiscard]] bool replay(Move move);
    [[nodiscard]] bool undo_move();

private:
    friend struct detail::SearchAccess;
    struct Entry {
        Undo undo;
        std::string key;
    };

    [[nodiscard]] std::size_t first_repetition_ply() const;
    [[nodiscard]] std::size_t occurrences(const std::string& key) const;
    [[nodiscard]] DrawClaims prospective_claims(Move intended, RuleTiming* timing) const;
    [[nodiscard]] bool apply_move(Move move);
    void record_move(const Position& next, const Undo& undo);
    [[nodiscard]] DrawClaims claims_for(const Position& next, RuleTiming* timing) const;

    Position position_;
    std::string initial_key_;
    std::vector<Entry> history_;
    std::optional<Claim> claimed_;
};

[[nodiscard]] std::string_view termination_name(Termination termination);

} // namespace chess

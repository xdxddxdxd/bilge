#include "chess/notation.hpp"
#include "chess/search.hpp"

#include <charconv>
#include <fstream>
#include <iostream>
#include <iterator>
#include <stdexcept>
#include <string_view>
#include <vector>

namespace {

using namespace chess;

template <class Integer>
Integer read_number(std::string_view input, std::string_view field) {
    Integer value{};
    const auto [end, error] = std::from_chars(input.data(), input.data() + input.size(), value);
    if (error != std::errc{} || end != input.data() + input.size()) {
        throw std::invalid_argument("invalid " + std::string(field));
    }
    return value;
}

Move read_move(std::string_view text) {
    if (const auto move = parse_coordinate(text)) {
        return *move;
    }
    throw std::invalid_argument("invalid coordinate move " + std::string(text));
}

struct Options {
    std::string_view fen = initial_fen;
    std::size_t dead_budget = default_dead_budget;
    std::vector<Move> moves;
    std::optional<Move> intended;
};

Options parse_options(int argc, char** argv, int first, std::string_view command) {
    Options options;
    for (int i = first; i < argc; ++i) {
        const std::string_view arg = argv[i];
        const auto value = [&] {
            if (i + 1 == argc) {
                throw std::invalid_argument("missing value for " + std::string(arg));
            }
            return std::string_view(argv[++i]);
        };
        if (arg == "--fen" && command != "pgn") {
            options.fen = value();
        } else if (arg == "--dead-budget" &&
            (command == "status" || command == "pgn" || command == "search")) {
            options.dead_budget = read_number<std::size_t>(value(), "dead-position budget");
        } else if (arg == "--intended" && command == "status") {
            options.intended = read_move(value());
        } else if (arg == "--moves" && (command == "status" || command == "search")) {
            const auto previous = options.moves.size();
            while (i + 1 < argc && !std::string_view(argv[i + 1]).starts_with("--")) {
                options.moves.push_back(read_move(argv[++i]));
            }
            if (options.moves.size() == previous) {
                throw std::invalid_argument("--moves requires at least one move");
            }
        } else {
            throw std::invalid_argument("unknown option " + std::string(arg));
        }
    }
    return options;
}

void print_claims(std::string_view prefix, DrawClaims claims) {
    std::cout << prefix << "threefold=" << (claims.threefold ? "yes" : "no") << '\n';
    std::cout << prefix << "fifty_moves=" << (claims.fifty_moves ? "yes" : "no") << '\n';
}

int show_status(Position position, const Options& options) {
    Game game(position);
    for (const auto move : options.moves) {
        if (!game.replay(move)) {
            throw std::invalid_argument("illegal move or game already finished: " + coordinate(move));
        }
    }
    const auto status = game.status(options.dead_budget);
    bool uncertain_history = false;
    if (status.terminal() && !status.winner && game.ply_count() != 0) {
        auto before = game;
        (void)before.undo_move();
        const auto previous = before.status(options.dead_budget);
        uncertain_history = previous.termination == Termination::undetermined;
    }
    std::optional<DrawClaims> intended_claims;
    if (options.intended) {
        position = game.position();
        if (!position.make_move(*options.intended)) {
            throw std::invalid_argument("illegal intended move: " + coordinate(*options.intended));
        }
        intended_claims = game.draw_claims_after(*options.intended, options.dead_budget);
    }
    std::cout << "status=" << termination_name(status.termination) << '\n';
    std::cout << "fen=" << game.position().fen() << '\n';
    if (status.winner) {
        std::cout << "winner=" << (*status.winner == Color::white ? "white" : "black") << '\n';
    }
    print_claims("claim_", status.claims);
    if (intended_claims) {
        print_claims("intended_claim_", *intended_claims);
    }
    if (uncertain_history) {
        std::cout << "history=undetermined\n";
    }
    return status.termination == Termination::undetermined || uncertain_history ? 2 : 0;
}

int show_search(Position position, const Options& options) {
    Game game(position);
    for (const auto move : options.moves) {
        const auto status = game.status(options.dead_budget);
        if (status.termination == Termination::undetermined) {
            std::cout << "search=undetermined\nfen=" << game.position().fen() << '\n';
            return 2;
        }
        if (status.terminal() || !game.replay(move)) {
            throw std::invalid_argument("illegal move or game already finished: " + coordinate(move));
        }
    }

    const auto result = search(game, {}, options.dead_budget);
    std::cout << "depth=" << search_depth << '\n';
    std::cout << "nodes=" << result.nodes << '\n';
    if (!result.score) {
        std::cout << "search=undetermined\nfen=" << *result.unresolved_fen << '\n';
        return 2;
    }

    std::cout << "score=" << *result.score << '\n';
    if (!result.action) {
        std::cout << "action=none\n";
    } else if (const auto* move = std::get_if<Move>(&*result.action)) {
        std::cout << "action=move\nbestmove=" << coordinate(*move) << '\n';
    } else {
        const auto& claim = std::get<DrawClaimAction>(*result.action);
        std::cout << "action=claim_draw\nclaim=";
        std::cout << (claim.claim == Claim::threefold ? "threefold" : "fifty_moves") << '\n';
        if (claim.intended) {
            std::cout << "intended=" << coordinate(*claim.intended) << '\n';
        }
    }
    return 0;
}

int pgn_command(std::string_view action, const char* path, std::size_t budget) {
    if (action != "validate" && action != "normalize") {
        throw std::invalid_argument("PGN command must be validate or normalize");
    }
    std::ifstream file(path, std::ios::binary);
    if (!file) {
        throw std::invalid_argument("cannot open PGN file");
    }
    const std::string contents{std::istreambuf_iterator<char>(file), std::istreambuf_iterator<char>()};
    const auto games = parse_pgn(contents, budget);
    std::size_t undetermined = 0;
    for (std::size_t index = 0; index < games.size(); ++index) {
        const auto& game = games[index];
        if (game.undetermined()) {
            ++undetermined;
            for (const auto& fen : game.unresolved_fens) {
                std::cerr << "PGN game " << index + 1 << ": dead position undetermined: " << fen << '\n';
            }
        }
        if (action == "normalize") {
            std::cout << write_pgn(game);
        }
    }
    if (action == "validate") {
        std::cout << "games=" << games.size() << " undetermined=" << undetermined << '\n';
    }
    if (undetermined != 0) {
        std::cerr << "PGN: dead-position check was inconclusive for " << undetermined << " game(s)\n";
        return 2;
    }
    return 0;
}

void usage() {
    std::cout
        << "chess_cli perft DEPTH [--fen FEN]\n"
        << "chess_cli legal [--fen FEN]\n"
        << "chess_cli fen [--fen FEN]\n"
        << "chess_cli status [--fen FEN] [--moves MOVE ...] [--intended MOVE] [--dead-budget N]\n"
        << "chess_cli search [--fen FEN] [--moves MOVE ...] [--dead-budget N]\n"
        << "chess_cli pgn validate|normalize FILE [--dead-budget N]\n";
}

} // namespace

int main(int argc, char** argv) {
    try {
        if (argc == 1 || std::string_view(argv[1]) == "--help") {
            usage();
            return 0;
        }
        const std::string_view command = argv[1];
        if (command == "pgn") {
            if (argc < 4) {
                throw std::invalid_argument("PGN action and file are required");
            }
            return pgn_command(argv[2], argv[3], parse_options(argc, argv, 4, command).dead_budget);
        }
        if (command == "perft") {
            if (argc < 3) {
                throw std::invalid_argument("Perft depth is required");
            }
            const auto depth = read_number<unsigned>(argv[2], "Perft depth");
            const auto options = parse_options(argc, argv, 3, command);
            std::cout << perft(Position::from_fen(options.fen), depth) << '\n';
            return 0;
        }

        const auto options = parse_options(argc, argv, 2, command);
        const auto position = Position::from_fen(options.fen);
        if (command == "status") {
            return show_status(position, options);
        }
        if (command == "search") {
            return show_search(position, options);
        }
        if (command == "legal") {
            for (const auto move : position.legal_moves()) {
                std::cout << coordinate(move) << '\t' << san(position, move) << '\n';
            }
            return 0;
        }
        if (command == "fen") {
            std::cout << position.fen() << '\n';
            return 0;
        }
        throw std::invalid_argument("unknown command " + std::string(command));
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}

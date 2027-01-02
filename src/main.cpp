#include "chess/model.hpp"
#include "chess/notation.hpp"
#include "chess/search.hpp"
#include "chess/self_play.hpp"
#include "chess/training.hpp"

#include <charconv>
#include <chrono>
#include <condition_variable>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <iterator>
#include <limits>
#include <mutex>
#include <random>
#include <sstream>
#include <stdexcept>
#include <string_view>
#include <thread>
#include <vector>

namespace {

using namespace chess;

template <class Number>
Number read_number(std::string_view input, std::string_view field) {
    Number value{};
    const auto [end, error] = std::from_chars(input.data(), input.data() + input.size(), value);
    if (error != std::errc{} || end != input.data() + input.size()) {
        throw std::invalid_argument("invalid " + std::string(field));
    }
    return value;
}

template <>
double read_number<double>(std::string_view input, std::string_view field) {
    std::istringstream stream{std::string(input)};
    stream.imbue(std::locale::classic());
    double value{};
    if (!(stream >> std::noskipws >> value) || !stream.eof()) {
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
    SearchOptions engine{};
    bool black_legacy = false;
    bool white_legacy = false;
    std::string_view fen = initial_fen;
    std::size_t dead_budget = default_dead_budget;
    std::size_t witness_retry_budget = 0;
    bool verify_history = false;
    bool show_position_key = false;
    std::vector<Move> moves;
    std::optional<Move> intended;
    std::optional<std::string_view> model;
    std::optional<std::string_view> black_model;
    std::uint64_t seed = 1;
    std::size_t max_plies = 4;
    unsigned seconds = 60;
    unsigned exploration_percent = 10;
    unsigned depth = search_depth;
    std::optional<unsigned> black_depth;
    bool profile_timing = false;
    std::size_t progress_every = 0;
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
        if ((command == "search" || command == "self-play") && arg == "--qdepth") {
            options.engine.quiescence = read_number<unsigned>(value(), "quiescence depth");
        } else if ((command == "search" || command == "self-play") && arg == "--tt") {
            options.engine.transpositions = true;
        } else if ((command == "search" || command == "self-play") && arg == "--iterative") {
            options.engine.iterative = true;
        } else if (command == "self-play" && arg == "--black-legacy") {
            options.black_legacy = true;
        } else if (command == "self-play" && arg == "--white-legacy") {
            options.white_legacy = true;
        } else if (arg == "--fen" && command != "pgn") {
            options.fen = value();
        } else if (arg == "--dead-budget" &&
            (command == "status" || command == "pgn" || command == "search" || command == "self-play")) {
            options.dead_budget = read_number<std::size_t>(value(), "dead-position budget");
        } else if (arg == "--dead-check" &&
            (command == "status" || command == "search" || command == "self-play")) {
            const auto mode = value();
            if (mode != "full" && mode != "material") {
                throw std::invalid_argument("dead-position check must be full or material");
            }
            if (mode == "material") {
                options.dead_budget = material_only_dead_check;
            }
        } else if (arg == "--witness-retry" &&
            (command == "status" || command == "search" || command == "self-play")) {
            options.witness_retry_budget = read_number<std::size_t>(value(), "extra mate-witness budget");
        } else if (arg == "--intended" && command == "status") {
            options.intended = read_move(value());
        } else if (arg == "--verify-history" && command == "status") {
            options.verify_history = true;
        } else if (arg == "--position-key" && command == "status") {
            options.show_position_key = true;
        } else if (arg == "--model" && (command == "search" || command == "self-play")) {
            options.model = value();
        } else if (arg == "--black-model" && command == "self-play") {
            options.black_model = value();
        } else if ((arg == "--depth" && (command == "search" || command == "self-play")) ||
                   (arg == "--black-depth" && command == "self-play")) {
            const auto depth = read_number<unsigned>(value(), "search depth");
            if (!valid_depth(depth)) {
                throw std::invalid_argument("search depth must be 3, 4 or 5");
            }
            if (arg == "--depth") options.depth = depth;
            else options.black_depth = depth;
        } else if (arg == "--seed" && command == "self-play") {
            options.seed = read_number<std::uint64_t>(value(), "seed");
        } else if (arg == "--max-plies" && command == "self-play") {
            options.max_plies = read_number<std::size_t>(value(), "maximum ply count");
        } else if (arg == "--seconds" && command == "self-play") {
            options.seconds = read_number<unsigned>(value(), "time limit");
        } else if (arg == "--exploration-percent" && command == "self-play") {
            options.exploration_percent = read_number<unsigned>(value(), "exploration percentage");
        } else if (arg == "--profile-timing" && (command == "self-play" || command == "search")) {
            options.profile_timing = true;
        } else if (arg == "--progress-every" && command == "self-play") {
            options.progress_every = read_number<std::size_t>(value(), "progress interval");
        } else if (arg == "--moves" && (command == "status" || command == "search" || command == "self-play")) {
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
        if (options.verify_history) {
            const auto before = game.status(options.dead_budget, options.witness_retry_budget);
            if (before.termination == Termination::undetermined) {
                std::cout << "history=undetermined\nfen=" << game.position().fen() << '\n';
                return 2;
            }
            if (before.terminal()) {
                throw std::invalid_argument("move after game finished: " + coordinate(move));
            }
        }
        if (!game.replay(move)) {
            throw std::invalid_argument("illegal move or game already finished: " + coordinate(move));
        }
    }
    const auto status = game.status(options.dead_budget, options.witness_retry_budget);
    bool uncertain_history = false;
    if (!options.verify_history && status.terminal() && !status.winner && game.ply_count() != 0) {
        auto before = game;
        (void)before.undo_move();
        const auto previous = before.status(options.dead_budget, options.witness_retry_budget);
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
    if (options.show_position_key) {
        std::cout << "position_key=" << encoded_position_key(game.position()) << '\n';
    }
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

WdlModel read_model(const std::filesystem::path& path) {
    std::ifstream input(path, std::ios::binary);
    if (!input) {
        throw std::invalid_argument("cannot open model checkpoint");
    }
    return WdlModel::load(input);
}

class CheckpointStaging {
public:
    explicit CheckpointStaging(const std::filesystem::path& target) {
        std::random_device random;
        for (int attempt = 0; attempt < 8; ++attempt) {
            directory_ = target;
            directory_ += ".tmp-" + std::to_string(random());
            file_ = directory_ / "checkpoint";
            if (std::filesystem::create_directory(directory_)) {
                return;
            }
        }
        throw std::runtime_error("could not create a model checkpoint staging directory");
    }

    CheckpointStaging(const CheckpointStaging&) = delete;
    CheckpointStaging& operator=(const CheckpointStaging&) = delete;

    ~CheckpointStaging() {
        std::error_code ignored;
        std::filesystem::remove(file_, ignored);
        std::filesystem::remove(directory_, ignored);
    }

    [[nodiscard]] const std::filesystem::path& file() const { return file_; }

private:
    std::filesystem::path directory_;
    std::filesystem::path file_;
};

void publish_model(const WdlModel& model, const std::filesystem::path& target) {
    const CheckpointStaging staging(target);
    const auto staged_file = staging.file();
    std::ofstream output(staged_file, std::ios::binary);
    model.save(output);
    output.close();
    if (!output) {
        throw std::runtime_error("could not close model checkpoint");
    }
    // Publish the complete file only if the destination does not exist.
    std::filesystem::create_hard_link(staged_file, target);
}

void initialize_model(std::uint64_t seed, const std::filesystem::path& target, std::string_view architecture) {
    const auto model = WdlModel::initialize(seed, architecture);
    publish_model(model, target);
    std::cout << "seed=" << model.seed() << "\ntraining_steps=" << model.training_steps() << '\n';
}

int train_model(const std::filesystem::path& baseline, const std::filesystem::path& games,
    const std::filesystem::path& target, const TrainingOptions& options) {
    auto model = read_model(baseline);
    std::ifstream input(games);
    if (!input) {
        throw std::invalid_argument("cannot open training game export");
    }
    const auto report = train_games(model, input, options);
    publish_model(model, target);
    std::cout << "games=" << report.games << "\nexamples=" << report.examples
              << "\nwin_examples=" << report.outcomes[static_cast<std::size_t>(Outcome::win)]
              << "\ndraw_examples=" << report.outcomes[static_cast<std::size_t>(Outcome::draw)]
              << "\nloss_examples=" << report.outcomes[static_cast<std::size_t>(Outcome::loss)]
              << "\ntraining_steps=" << model.training_steps() << '\n'
              << std::setprecision(std::numeric_limits<double>::max_digits10);
    if (options.compare_recipes || options.balanced) {
        std::cout << "recipe=" << (report.balanced ? "game_balanced_color_flip" : "uniform")
                  << "\nupdates_per_epoch=" << report.updates_per_epoch
                  << "\nunique_archive_positions=" << report.unique_archive_positions << '\n';
        for (const auto& fold : report.validation) {
            std::cout << "validation_fold=" << fold.fold << ',' << fold.games << ',' << fold.examples << ','
                      << fold.baseline_loss << ',' << fold.uniform_loss << ',' << fold.balanced_loss << '\n';
        }
    }
    for (const auto loss : report.epoch_losses) {
        std::cout << "epoch_loss=" << loss << '\n';
    }
    for (const auto& key : report.position_keys) {
        std::cout << "position_key=" << key << '\n';
    }
    return 0;
}

int model_command(int argc, char** argv) {
    if ((argc == 4 || argc == 5) && std::string_view(argv[2]) == "validate") {
        std::ifstream input(argv[3]);
        if (!input) throw std::invalid_argument("cannot open game export");
        validate_games(input, std::cout, argc == 5 ? read_number<std::size_t>(argv[4], "opening plies") : 0);
        return 0;
    }
    if (argc >= 4 && std::string_view(argv[2]) == "predict") {
        const auto options = parse_options(argc, argv, 4, "model");
        const auto position = Position::from_fen(options.fen);
        const auto model = read_model(argv[3]);
        const auto prediction = model.predict(position);
        std::cout << std::setprecision(std::numeric_limits<double>::max_digits10)
                  << "perspective=" << (position.turn() == Color::white ? "white" : "black") << '\n'
                  << "win=" << prediction.win << '\n'
                  << "draw=" << prediction.draw << '\n'
                  << "loss=" << prediction.loss << '\n';
        return 0;
    }
    if ((argc == 5 || argc == 6) && std::string_view(argv[2]) == "init") {
        initialize_model(read_number<std::uint64_t>(argv[3], "model seed"), argv[4], argc == 6 ? argv[5] : "16");
        return 0;
    }
    const bool compare_recipes = argc == 10 && std::string_view(argv[9]) == "--compare-recipes";
    const bool balanced = argc == 10 && std::string_view(argv[9]) == "--balanced";
    if ((argc == 9 || compare_recipes || balanced) && std::string_view(argv[2]) == "train") {
        return train_model(argv[3], argv[4], argv[5], {read_number<std::size_t>(argv[6], "epoch count"),
            read_number<double>(argv[7], "learning rate"), read_number<std::uint64_t>(argv[8], "shuffle seed"),
            compare_recipes, balanced});
    }
    throw std::invalid_argument("see chess_cli --help for model init, predict and train");
}

int show_search(Position position, const Options& options) {
    Game game(position);
    for (const auto move : options.moves) {
        const auto status = game.status(options.dead_budget, options.witness_retry_budget);
        if (status.termination == Termination::undetermined) {
            std::cout << "search=undetermined\nfen=" << game.position().fen() << '\n';
            return 2;
        }
        if (status.terminal() || !game.replay(move)) {
            throw std::invalid_argument("illegal move or game already finished: " + coordinate(move));
        }
    }

    Evaluator evaluate;
    if (options.model) {
        evaluate = WdlModel::Inference(read_model(*options.model));
    }
    const auto start = std::chrono::steady_clock::now();
    SearchTiming timing;
    const auto result = search(game, evaluate, options.dead_budget, {}, options.witness_retry_budget,
        options.profile_timing ? &timing : nullptr, true, options.depth, options.engine);
    const auto elapsed = std::chrono::steady_clock::now() - start;
    std::cout << "depth=" << options.depth << '\n';
    if (options.profile_timing) {
        std::cout << "tt_hits=" << timing.tt_hits << "\nqnodes=" << timing.qnodes << '\n';
        std::cout << "search_ns=" << std::chrono::duration_cast<std::chrono::nanoseconds>(elapsed).count() << '\n';
    }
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

void write_timing(const SelfPlayTiming& timing) {
    const auto nanoseconds = [](auto duration) {
        return std::chrono::duration_cast<std::chrono::nanoseconds>(duration).count();
    };
    std::cout << "{\"elapsed_ns\":" << nanoseconds(timing.elapsed)
              << ",\"search_ns\":" << nanoseconds(timing.search)
              << ",\"rules_ns\":" << nanoseconds(timing.components.rules)
              << ",\"model_ns\":" << nanoseconds(timing.components.model)
              << ",\"legality_ns\":" << nanoseconds(timing.components.rule_breakdown.legality)
              << ",\"repetition_ns\":" << nanoseconds(timing.components.rule_breakdown.repetition)
              << ",\"dead_position_ns\":" << nanoseconds(timing.components.rule_breakdown.dead_position)
              << ",\"rule_cache_hits\":" << timing.components.rule_cache_hits << '}';
}

int show_self_play(Position position, const Options& options) {
    if (!options.model || options.max_plies == 0 || options.exploration_percent > 100) {
        throw std::invalid_argument("self-play requires a model, a positive ply limit, and 0 to 100 percent exploration");
    }
    const Evaluator evaluate_white = WdlModel::Inference(read_model(*options.model));
    Evaluator evaluate_black;
    if (options.black_model) {
        evaluate_black = WdlModel::Inference(read_model(*options.black_model));
    }
    std::stop_source timelimit;
    std::jthread timer;
    if (options.seconds != 0) {
        const auto deadline = std::chrono::steady_clock::now() + std::chrono::seconds(options.seconds);
        timer = std::jthread([&timelimit, deadline](std::stop_token stop) {
            std::mutex mutex;
            std::unique_lock guard(mutex);
            std::condition_variable_any condition;
            condition.wait_until(guard, stop, deadline, [] { return false; });
            if (!stop.stop_requested()) {
                timelimit.request_stop();
            }
        });
    }
    SelfPlayProgress progress;
    if (options.progress_every != 0) {
        progress = [&options](std::size_t ply, Move move) {
            if (ply % options.progress_every == 0) {
                std::cerr << "Self-play progress: " << ply << '/' << options.max_plies
                          << " new plies, last move " << coordinate(move) << '\n';
            }
        };
    }
    const auto epsilon = static_cast<double>(options.exploration_percent) / 100.0;
    const auto black_depth = options.black_depth.value_or(options.depth);
    const bool first_white = (position.turn() == Color::white) == (options.moves.size() % 2 == 0);
    const auto result = play_self_game(std::move(position), evaluate_white,
        evaluate_black ? evaluate_black : evaluate_white,
        {options.seed, options.max_plies, epsilon, options.dead_budget, options.witness_retry_budget,
            options.profile_timing, options.depth, black_depth,
            options.white_legacy ? SearchOptions{} : options.engine,
            options.black_legacy ? SearchOptions{} : options.engine},
        timelimit.get_token(), options.moves, progress);
    timer.request_stop();

    std::cout << "{\"status\":\"";
    if (result.final_status) {
        const auto& status = *result.final_status;
        std::cout << "complete\",\"termination\":\"" << termination_name(status.termination) << "\",\"result\":\""
                  << (status.winner ? (*status.winner == Color::white ? "1-0" : "0-1") : "1/2-1/2") << '\"';
    } else if (result.end == SelfPlayEnd::interrupted) {
        std::cout << "interrupted\",\"termination\":\"time_limit\",\"result\":null";
    } else {
        std::cout << "aborted\",\"termination\":\"" << (result.end == SelfPlayEnd::ply_limit ? "ply_limit" : "rule_undetermined")
                  << "\",\"result\":null";
    }
    if (result.claim) {
        std::cout << ",\"draw_claim\":{\"kind\":\""
                  << (result.claim->claim == Claim::threefold ? "threefold" : "fifty_moves") << '"';
        if (result.claim->intended) {
            std::cout << ",\"intended\":\"" << coordinate(*result.claim->intended) << '"';
        }
        std::cout << '}';
    }
    if (result.unresolved_fen) {
        std::cout << ",\"unresolved_fen\":" << std::quoted(*result.unresolved_fen);
    }
    if (result.final_turn_timing) {
        std::cout << ",\"final_turn_timing\":";
        write_timing(*result.final_turn_timing);
    }
    std::cout << ",\"moves\":[";
    for (std::size_t index = 0; index < result.moves.size(); ++index) {
        const auto& move = result.moves[index];
        if (index != 0) {
            std::cout << ',';
        }
        std::cout << "{\"uci\":\"" << coordinate(move.move) << "\",\"exploration\":{\"policy\":\"epsilon_greedy\",\"epsilon\":"
                  << epsilon << ",\"explored\":" << (move.explored ? "true" : "false") << '}';
        if (move.search_nodes) {
            const auto depth = first_white == (index % 2 == 0) ? options.depth : black_depth;
            std::cout << ",\"search\":{\"depth\":" << depth << ",\"nodes\":" << *move.search_nodes << '}';
        }
        if (move.timing) {
            std::cout << ",\"timing\":";
            write_timing(*move.timing);
        }
        std::cout << '}';
    }
    std::cout << "]}\n";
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
        << "chess_cli status [--fen FEN] [--moves MOVE ...] [--intended MOVE]\n"
        << "                 [--dead-budget N] [--witness-retry N] [--verify-history]\n"
        << "                 [--dead-check full|material]  (status, search and self-play)\n"
        << "chess_cli search [--fen FEN] [--moves MOVE ...] [--dead-budget N] [--witness-retry N] [--model FILE]\n"
        << "                 [--depth 3|4|5] [--profile-timing] [--tt] [--iterative] [--qdepth 0..4]\n"
        << "chess_cli model init SEED FILE [16|32|64|64x32]\n"
        << "chess_cli model validate GAMES.tsv [OPENING_PLIES]\n"
        << "chess_cli model predict FILE [--fen FEN]\n"
        << "chess_cli model train BASELINE GAMES.tsv CANDIDATE EPOCHS RATE SHUFFLE_SEED [--compare-recipes|--balanced]\n"
        << "chess_cli self-play --model FILE [--black-model FILE] [--fen FEN] [--seed N] [--max-plies N] [--seconds N]\n"
        << "                    [--depth 3|4|5] [--black-depth 3|4|5] [--tt] [--iterative] [--qdepth 0..4] [--white-legacy|--black-legacy]\n"
        << "                    [--moves MOVE ...]  (max plies counts only new moves)\n"
        << "                    [--exploration-percent N] [--dead-budget N] [--witness-retry N] [--profile-timing] [--tt] [--iterative] [--qdepth 0..4]\n"
        << "                    [--progress-every N]  (prints progress to stderr; --seconds 0 disables the timer)\n"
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
        if (command == "model") {
            return model_command(argc, argv);
        }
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
        if (command == "self-play") {
            return show_self_play(position, options);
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

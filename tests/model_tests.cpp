#include "chess/model.hpp"
#include "chess/notation.hpp"
#include "chess/search.hpp"

#include <algorithm>
#include <bit>
#include <cmath>
#include <iostream>
#include <limits>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>

namespace {

using namespace chess;

constexpr std::size_t header_size = 9 + 2 * 8;
constexpr std::size_t output_start = 16 * (838 + 1);

void require(bool condition, std::string_view message) {
    if (!condition) {
        throw std::runtime_error(std::string(message));
    }
}

std::string checkpoint(const WdlModel& model) {
    std::ostringstream stream(std::ios::binary);
    model.save(stream);
    return stream.str();
}

WdlModel read(std::string_view bytes) {
    std::istringstream stream(std::string(bytes), std::ios::binary);
    return WdlModel::load(stream);
}

void set_parameter(std::string& bytes, std::size_t index, double value) {
    auto word = std::bit_cast<std::uint64_t>(value);
    for (std::size_t byte = 0; byte < 8; ++byte) {
        bytes.at(header_size + (bytes[8] == 2 ? 2U : 0U) + index * 8 + byte) = static_cast<char>(static_cast<unsigned char>(word));
        word >>= 8;
    }
}

double parameter(const std::string& bytes, std::size_t index) {
    std::uint64_t word = 0;
    for (std::size_t byte = 8; byte > 0; --byte) {
        word = (word << 8) | static_cast<unsigned char>(bytes.at(header_size + (bytes[8] == 2 ? 2U : 0U) + index * 8 + byte - 1));
    }
    return std::bit_cast<double>(word);
}

std::string zero_checkpoint() {
    auto bytes = checkpoint(WdlModel::initialize(1));
    std::fill(bytes.begin() + header_size, bytes.end(), '\0');
    return bytes;
}

template <typename Function>
void require_rejection(Function action, std::string_view message) {
    try {
        action();
    } catch (const std::exception&) {
        return;
    }
    throw std::runtime_error(std::string(message));
}

void deterministic_checkpoint() {
    constexpr auto seed = std::numeric_limits<std::uint64_t>::max();
    const auto model = WdlModel::initialize(seed);
    const auto bytes = checkpoint(model);
    require(bytes.size() == header_size + 13'475 * 8, "version 1 checkpoint size changed");
    require(bytes == checkpoint(WdlModel::initialize(seed)), "same seed must initialize identical parameters");
    const auto other_seed = checkpoint(WdlModel::initialize(1));
    require(bytes.substr(header_size) != other_seed.substr(header_size), "different seeds must change parameters");
    const auto restored = read(bytes);
    const auto position = Position::from_fen();
    const auto wdl = model.predict(position);
    require(wdl.win >= 0.0 && wdl.draw >= 0.0 && wdl.loss >= 0.0 &&
        std::abs(wdl.win + wdl.draw + wdl.loss - 1.0) < 1e-14, "expected normalized WDL probabilities");
    require(restored.seed() == seed && restored.training_steps() == 0 && checkpoint(restored) == bytes &&
        restored.predict(position) == wdl, "checkpoint must preserve metadata, parameters and prediction");
    require(model.search_score(position) == static_cast<int>(std::lround(1000.0 * (wdl.win - wdl.loss))),
        "incorrect WDL search score");
}

void architecture_checks() {
    const auto position = Position::from_fen();
    for (auto arch : {"32", "64", "64x32"}) {
        auto model = WdlModel::initialize(17, arch);
        const auto original = checkpoint(model);
        const auto before = model.cross_entropy(position, Outcome::win);
        (void)model.train_sample(position, Outcome::win, 0.001);
        const auto bytes = checkpoint(model);
        const auto restored = read(bytes);
        require(restored.training_steps() == 1 && checkpoint(restored) == bytes &&
                restored.cross_entropy(position, Outcome::win) < before, "wide training and reload");
        require(WdlModel::Inference(restored).predict(position) == model.predict(position),
                "wide incremental prediction");
        if (std::string_view(arch) == "64x32") {
            for (const auto index : {192U, 839U * 64, 839U * 64 + 65U * 32}) {
                auto plus = original, minus = original;
                const double weight = parameter(original, index);
                set_parameter(plus, index, weight + 1e-5);
                set_parameter(minus, index, weight - 1e-5);
                const double gradient = (read(plus).cross_entropy(position, Outcome::win) -
                    read(minus).cross_entropy(position, Outcome::win)) / 2e-5;
                require(std::abs(gradient - (weight - parameter(bytes, index)) / 0.001) < 1e-8,
                        "two-layer gradient differs from finite difference");
            }
        }
        auto bad = bytes;
        bad[25] = 127;
        require_rejection([&] { (void)read(bad); }, "invalid architecture accepted");
    }
}

void invalid_checkpoints() {
    const auto bytes = zero_checkpoint();
    require_rejection([&] { (void)read(bytes.substr(0, bytes.size() - 1)); }, "truncated checkpoint accepted");
    require_rejection([&] { (void)read(bytes + ' '); }, "checkpoint with trailing bytes accepted");
    auto bad = bytes;
    bad[8] = '\x02';
    require_rejection([&] { (void)read(bad); }, "unknown checkpoint version accepted");
    bad = bytes;
    set_parameter(bad, 0, std::numeric_limits<double>::quiet_NaN());
    require_rejection([&] { (void)read(bad); }, "non-finite parameter accepted");
}

void input_features() {
    const auto verify = [](std::size_t feature, std::string_view active_fen, std::string_view inactive_fen) {
        auto bytes = zero_checkpoint();
        set_parameter(bytes, feature, 1.0);
        set_parameter(bytes, output_start, 1.0);
        const auto model = read(bytes);
        const auto active = model.predict(Position::from_fen(active_fen));
        const auto inactive = model.predict(Position::from_fen(inactive_fen));
        require(active.win > inactive.win && inactive == Wdl{1.0 / 3, 1.0 / 3, 1.0 / 3},
            "encoded feature must uniquely affect its synthetic weight");
    };
    verify(3 * 64, "4k3/8/8/8/8/8/8/R3K3 w - - 0 1", "4k3/8/8/8/8/8/8/1R2K3 w - - 0 1");
    verify(9 * 64 + 56, "r3k3/8/8/8/8/8/8/4K3 b - - 0 1", "1r2k3/8/8/8/8/8/8/4K3 b - - 0 1");
    verify(768, "4k3/8/8/8/8/8/8/4K3 w - - 0 1", "4k3/8/8/8/8/8/8/4K3 b - - 0 1");
    constexpr std::string_view no_rights = "r3k2r/8/8/8/8/8/8/R3K2R w - - 0 1";
    verify(769, "r3k2r/8/8/8/8/8/8/R3K2R w K - 0 1", no_rights);
    verify(770, "r3k2r/8/8/8/8/8/8/R3K2R w Q - 0 1", no_rights);
    verify(771, "r3k2r/8/8/8/8/8/8/R3K2R w k - 0 1", no_rights);
    verify(772, "r3k2r/8/8/8/8/8/8/R3K2R w q - 0 1", no_rights);
    verify(773 + square_at(3, 5), "4k3/8/8/3pP3/8/8/8/4K3 w - d6 0 2",
        "4k3/8/8/3pP3/8/8/8/4K3 w - - 0 2");
    verify(837, "4k3/8/8/8/8/8/8/4K3 w - - 149 1", "4k3/8/8/8/8/8/8/4K3 w - - 0 1");

    const auto original = Position::from_fen("r3k2r/8/8/3pP3/8/8/8/R3K2R w Kq d6 0 2");
    const auto flipped = original.flipped_colors();
    require(flipped.fen() == "r3k2r/8/8/8/3Pp3/8/8/R3K2R b Qk d3 0 2" &&
        flipped.flipped_colors() == original, "color flip must preserve en passant, castling and counters");
}

void numerical_update() {
    const auto position = Position::from_fen();
    auto extreme = zero_checkpoint();
    set_parameter(extreme, output_start + 16, 1000.0);
    set_parameter(extreme, output_start + 33, -1000.0);
    const auto sharp = read(extreme);
    require(sharp.predict(position) == Wdl{1.0, 0.0, 0.0}, "softmax must handle large logits");
    require(sharp.cross_entropy(position, Outcome::draw) == 2000.0,
        "validation loss must stay finite when the target probability underflows");

    auto model = WdlModel::initialize(1);
    const auto before = checkpoint(model);
    constexpr double rate = 0.05;
    constexpr double perturbation = 1e-5;
    const auto loss = model.train_sample(position, Outcome::win, rate);
    require(std::abs(loss + std::log(read(before).predict(position).win)) < 1e-14,
        "cross-entropy loss must match the probability of the target");
    const auto updated = checkpoint(model);
    for (const auto index : {std::size_t{192}, std::size_t{838}, output_start, output_start + 16}) {
        auto positive = before;
        auto negative = before;
        const auto original = parameter(before, index);
        set_parameter(positive, index, original + perturbation);
        set_parameter(negative, index, original - perturbation);
        const auto finite_difference = (std::log(read(negative).predict(position).win) -
            std::log(read(positive).predict(position).win)) / (2 * perturbation);
        const auto measured = (original - parameter(updated, index)) / rate;
        require(std::abs(finite_difference - measured) < 1e-8, "gradient differs from finite difference");
    }
    require(-std::log(model.predict(position).win) < loss, "synthetic update must reduce target loss");
    auto restored = read(updated);
    require(restored.training_steps() == 1, "checkpoint must retain the training step");
    require(model.train_sample(position, Outcome::draw, rate) == restored.train_sample(position, Outcome::draw, rate) &&
        checkpoint(model) == checkpoint(restored), "restored model must resume the same SGD update");

    const auto saved = checkpoint(model);
    require_rejection([&] { (void)model.train_sample(position, Outcome::loss, 0.0); }, "invalid rate accepted");
    require(checkpoint(model) == saved, "rejected update must preserve the model");
}

void incremental_inference() {
    auto model = WdlModel::initialize(17);
    WdlModel::Inference fast(model);
    std::size_t checked = 0;
    const auto verify = [&](const Position& p) {
        require(fast.predict(p) == model.predict(p), "incremental WDL mismatch");
        require(fast(p) == model.search_score(p), "incremental score mismatch");
        ++checked;
    };
    for (const auto fen : {initial_fen, std::string_view("r3k2r/8/8/3pP3/8/8/8/R3K2R w KQkq d6 0 8"),
             std::string_view("r3k2r/8/8/3pP3/8/8/8/R3K2R b - - 149 82"),
             std::string_view("7k/P7/8/8/8/8/1p6/7K w - - 0 1")}) {
        auto p = Position::from_fen(fen);
        verify(p);
        for (auto move : p.legal_moves()) {
            const auto undo = p.make_generated_move(move);
            verify(p);
            for (auto reply : p.legal_moves()) {
                const auto second = p.make_generated_move(reply);
                verify(p);
                p.unmake_move(second);
            }
            p.unmake_move(undo);
            verify(p);
        }
    }
    const auto p = Position::from_fen();
    const auto original = fast.predict(p);
    model.train_sample(p, Outcome::win, 0.01);
    require(fast.predict(p) == original && WdlModel::Inference(model).predict(p) == model.predict(p),
        "inference must use its own frozen weights");
    std::cout << "Incremental WDL comparisons=" << checked << '\n';
}

void model_search() {
    const auto model = WdlModel::initialize(1);
    std::size_t evaluations = 0;
    const Evaluator evaluate = [&](const Position& position) {
        ++evaluations;
        return model.search_score(position);
    };
    const Game game(Position::from_fen("4Q2k/5K2/8/8/8/8/8/8 b - - 0 1"));
    const auto result = search(game, evaluate);
    require(result.score && result.action == SearchAction{*parse_coordinate("h8h7")} && evaluations > 0,
        "three-ply search must use the WDL evaluator and choose the legal response");

    evaluations = 0;
    const Game mate(Position::from_fen("7k/6Q1/5K2/8/8/8/8/8 b - - 150 1"));
    require(search(mate, evaluate).score == -search_mate_score && evaluations == 0,
        "rules must provide the score at a terminal position");
}

} // namespace

int main(int argc, char** argv) {
    try {
        deterministic_checkpoint();
        if (argc == 2 && std::string_view(argv[1]) == "--smoke") {
            std::cout << "Model smoke test passed\n";
            return 0;
        }
        require(argc == 1, "unknown model test argument");
        architecture_checks();
        invalid_checkpoints();
        input_features();
        numerical_update();
        incremental_inference();
        model_search();
        std::cout << "Model initialization, WDL, gradients, checkpoint and search passed\n";
        return 0;
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}

#include "chess/model.hpp"

#include <algorithm>
#include <array>
#include <bit>
#include <cmath>
#include <istream>
#include <limits>
#include <numeric>
#include <ostream>
#include <random>
#include <stdexcept>
#include <string_view>

namespace chess {
namespace {

constexpr std::string_view checkpoint_header = "BILGEWDL\x01";
static_assert(sizeof(double) == sizeof(std::uint64_t) && std::numeric_limits<double>::is_iec559);

void write_word(std::ostream& output, std::uint64_t value) {
    std::array<unsigned char, 8> bytes{};
    for (auto& byte : bytes) {
        byte = static_cast<unsigned char>(value);
        value >>= 8;
    }
    output.write(reinterpret_cast<const char*>(bytes.data()), static_cast<std::streamsize>(bytes.size()));
}

std::uint64_t read_word(std::istream& input) {
    std::array<unsigned char, 8> bytes{};
    if (!input.read(reinterpret_cast<char*>(bytes.data()), static_cast<std::streamsize>(bytes.size()))) {
        throw std::runtime_error("truncated model checkpoint");
    }
    std::uint64_t value = 0;
    for (auto byte = bytes.rbegin(); byte != bytes.rend(); ++byte) {
        value = (value << 8) | *byte;
    }
    return value;
}

std::size_t plane_of(Piece piece) {
    return 6 * static_cast<std::size_t>(piece.color) + static_cast<std::size_t>(piece.type) - 1;
}

template<class Add>
void state_features(const Position& position, Add add) {
    constexpr std::size_t state = 64 * 12;
    if (position.turn() == Color::white) add(state);
    if (position.has_castling_right(Color::white, true)) add(state + 1);
    if (position.has_castling_right(Color::white, false)) add(state + 2);
    if (position.has_castling_right(Color::black, true)) add(state + 3);
    if (position.has_castling_right(Color::black, false)) add(state + 4);
    if (position.en_passant() != no_square) add(state + 5 + position.en_passant());
}

double clock_feature(const Position& position) {
    return static_cast<double>(std::min(position.halfmove_clock(), std::uint64_t{150})) / 150.0;
}

int score_of(Wdl wdl) {
    return static_cast<int>(std::lround(1000.0 * (wdl.win - wdl.loss)));
}

} // namespace

WdlModel::WdlModel(std::uint64_t seed, std::size_t first, std::size_t second)
    : hidden_size(first), second_size(second),
      output_start(first * (input_size + 1) + second * (first + 1)), seed_(seed),
      parameters_(output_start + output_size * ((second ? second : first) + 1)) {}

WdlModel WdlModel::initialize(std::uint64_t seed, std::string_view architecture) {
    if (architecture != "16" && architecture != "32" && architecture != "64" && architecture != "64x32")
        throw std::invalid_argument("expected architecture 16, 32, 64 or 64x32");
    WdlModel model(seed, architecture == "16" ? 16 : architecture == "32" ? 32 : 64,
                   architecture == "64x32" ? 32 : 0);
    std::mt19937_64 generator(seed);
    const auto initialize_layer = [&](std::size_t start, std::size_t inputs, std::size_t neurons) {
        const auto limit = std::sqrt(6.0 / static_cast<double>(inputs + neurons));
        for (std::size_t neuron = 0; neuron < neurons; ++neuron) {
            const auto offset = start + neuron * (inputs + 1);
            for (std::size_t i = 0; i < inputs; ++i) {
                const auto unit = static_cast<double>(generator() >> 11) * 0x1p-53;
                model.parameters_[offset + i] = (2.0 * unit - 1.0) * limit;
            }
        }
    };
    initialize_layer(0, input_size, model.hidden_size);
    if (model.second_size)
        initialize_layer(model.hidden_size * (input_size + 1), model.hidden_size, model.second_size);
    initialize_layer(model.output_start, model.second_size ? model.second_size : model.hidden_size, output_size);
    return model;
}

WdlModel::Input WdlModel::encode(const Position& position) {
    Input input{};
    for (Square square = 0; square < no_square; ++square) {
        const auto piece = position.piece_at(square);
        if (piece.type != PieceType::none) {
            input[plane_of(piece) * 64 + square] = 1.0;
        }
    }

    state_features(position, [&](std::size_t i) { input[i] = 1.0; });
    input.back() = clock_feature(position);
    return input;
}

WdlModel::ForwardPass WdlModel::forward(const Input& input) const {
    ForwardPass pass{};
    // Keep the dense dot product's addition order, including the fractional clock.
    // Checkpoint and training validation guarantee finite weights.
    std::array<std::size_t, input_size> active;
    std::size_t count = 0;
    for (std::size_t i = 0; i < input_size; ++i) {
        if (input[i] != 0.0) {
            active[count++] = i;
        }
    }
    for (std::size_t neuron = 0; neuron < hidden_size; ++neuron) {
        const auto offset = neuron * (input_size + 1);
        auto sum = parameters_[offset + input_size];
        for (std::size_t j = 0; j < count; ++j) {
            const auto i = active[j];
            sum += input[i] * parameters_[offset + i];
        }
        if (!std::isfinite(sum)) {
            throw std::runtime_error("non-finite model activation");
        }
        pass.hidden[neuron] = std::tanh(sum);
    }
    finish(pass, parameters_.data() + hidden_size * (input_size + 1), hidden_size, second_size);
    return pass;
}

void WdlModel::finish(ForwardPass& pass, const double* tail, std::size_t first, std::size_t second) {
    for (std::size_t n = 0; n < second; ++n) {
        const double sum = std::inner_product(pass.hidden.data(), pass.hidden.data() + first, tail, tail[first]);
        if (!std::isfinite(sum)) throw std::runtime_error("non-finite second layer");
        pass.second[n] = std::tanh(sum);
        tail += first + 1;
    }
    const auto* last = second ? pass.second.data() : pass.hidden.data();
    const auto width = second ? second : first;
    for (std::size_t outcome = 0; outcome < output_size; ++outcome) {
        pass.logits[outcome] = std::inner_product(last, last + width, tail, tail[width]);
        tail += width + 1;
        if (!std::isfinite(pass.logits[outcome])) {
            throw std::runtime_error("non-finite model logit");
        }
    }
    pass.max_logit = *std::ranges::max_element(pass.logits);
    for (std::size_t outcome = 0; outcome < output_size; ++outcome) {
        const auto probability = std::exp(pass.logits[outcome] - pass.max_logit);
        pass.probabilities[outcome] = probability;
        pass.exp_sum += probability;
    }
    for (auto& probability : pass.probabilities) {
        probability /= pass.exp_sum;
    }
}

Wdl WdlModel::predict(const Position& position) const {
    const auto probabilities = forward(encode(position)).probabilities;
    return {probabilities[0], probabilities[1], probabilities[2]};
}

int WdlModel::search_score(const Position& position) const {
    return score_of(predict(position));
}

WdlModel::Inference::Inference(const WdlModel& model) : weights_(input_size),
    hidden_size(model.hidden_size), second_size(model.second_size),
    tail_(model.parameters_.data() + hidden_size * (input_size + 1),
          model.parameters_.data() + model.parameters_.size()), prefix_{} {
    // Place all weights for an active feature next to each other.
    for (std::size_t n = 0; n < hidden_size; ++n) {
        const auto offset = n * (input_size + 1);
        for (std::size_t i = 0; i < input_size; ++i) {
            weights_[i][n] = model.parameters_[offset + i];
        }
        prefix_[0][n] = model.parameters_[offset + input_size];
    }
    std::fill(prefix_.begin() + 1, prefix_.end(), prefix_[0]);

}

Wdl WdlModel::Inference::predict(const Position& position) {
    std::array<std::uint64_t, 12> planes{};
    for (Square square = 0; square < no_square; ++square) {
        const auto piece = position.piece_at(square);
        if (piece.type != PieceType::none) {
            planes[plane_of(piece)] |= std::uint64_t{1} << square;
        }
    }
    // Reuse only the unchanged prefix. Replaying the suffix in feature order
    // avoids floating-point drift, even when search jumps between branches.
    std::size_t plane = 0;
    while (plane < planes.size() && planes[plane] == previous_[plane]) ++plane;
    auto sums = prefix_[plane];
    const auto add = [&](std::size_t i) {
        for (std::size_t n = 0; n < hidden_size; ++n) sums[n] += weights_[i][n];
    };
    for (; plane < planes.size(); ++plane) {
        for (auto bits = planes[plane]; bits; bits &= bits - 1) {
            add(plane * 64 + static_cast<std::size_t>(std::countr_zero(bits)));
        }
        prefix_[plane + 1] = sums;
    }
    previous_ = planes;
    state_features(position, add);
    const auto clock = clock_feature(position);
    ForwardPass pass{};
    for (std::size_t n = 0; n < hidden_size; ++n) {
        auto sum = sums[n];
        if (clock != 0.0) sum += clock * weights_.back()[n];
        if (!std::isfinite(sum)) throw std::runtime_error("non-finite model activation");
        pass.hidden[n] = std::tanh(sum);
    }
    finish(pass, tail_.data(), hidden_size, second_size);
    return {pass.probabilities[0], pass.probabilities[1], pass.probabilities[2]};
}

int WdlModel::Inference::operator()(const Position& position) {
    return score_of(predict(position));
}

double WdlModel::ForwardPass::cross_entropy(std::size_t target) const {
    return (max_logit - logits[target]) + std::log(exp_sum);
}

double WdlModel::cross_entropy(const Position& position, Outcome target) const {
    const auto index = static_cast<std::size_t>(target);
    if (index >= output_size) {
        throw std::invalid_argument("cross-entropy requires a valid outcome");
    }
    return forward(encode(position)).cross_entropy(index);
}

double WdlModel::train_sample(const Position& position, Outcome target, double learning_rate) {
    const auto target_index = static_cast<std::size_t>(target);
    if (target_index >= output_size || !std::isfinite(learning_rate) || learning_rate <= 0.0) {
        throw std::invalid_argument("training requires a valid outcome and a positive finite learning rate");
    }
    if (training_steps_ == std::numeric_limits<std::uint64_t>::max()) {
        throw std::overflow_error("model training step limit exceeded");
    }

    const auto input = encode(position);
    const auto pass = forward(input);
    auto output_gradient = pass.probabilities;
    output_gradient[target_index] -= 1.0;
    Hidden hidden_gradient{};
    const auto width = second_size ? second_size : hidden_size;
    const auto& last = second_size ? pass.second : pass.hidden;
    auto updated = parameters_;
    for (std::size_t outcome = 0; outcome < output_size; ++outcome) {
        const auto offset = output_start + outcome * (width + 1);
        for (std::size_t neuron = 0; neuron < width; ++neuron) {
            hidden_gradient[neuron] += parameters_[offset + neuron] * output_gradient[outcome];
            updated[offset + neuron] -= learning_rate * (output_gradient[outcome] * last[neuron]);
        }
        updated[offset + width] -= learning_rate * output_gradient[outcome];
    }
    if (second_size) {
        Hidden first_gradient{};
        for (std::size_t n = 0; n < second_size; ++n) {
            const auto offset = hidden_size * (input_size + 1) + n * (hidden_size + 1);
            const auto delta = hidden_gradient[n] * (1.0 - pass.second[n] * pass.second[n]);
            for (std::size_t j = 0; j < hidden_size; ++j) {
                first_gradient[j] += parameters_[offset + j] * delta;
                updated[offset + j] -= learning_rate * delta * pass.hidden[j];
            }
            updated[offset + hidden_size] -= learning_rate * delta;
        }
        hidden_gradient = first_gradient;
    }
    for (std::size_t neuron = 0; neuron < hidden_size; ++neuron) {
        const auto offset = neuron * (input_size + 1);
        const auto derivative = 1.0 - pass.hidden[neuron] * pass.hidden[neuron];
        const auto gradient = hidden_gradient[neuron] * derivative;
        for (std::size_t i = 0; i < input_size; ++i) {
            updated[offset + i] -= learning_rate * (gradient * input[i]);
        }
        updated[offset + input_size] -= learning_rate * gradient;
    }

    const auto loss = pass.cross_entropy(target_index);
    if (!std::isfinite(loss) || !std::ranges::all_of(updated, [](double value) { return std::isfinite(value); })) {
        throw std::runtime_error("non-finite model update");
    }
    parameters_.swap(updated);
    ++training_steps_;
    return loss;
}

void WdlModel::save(std::ostream& output) const {
    output.write(checkpoint_header.data(), 8);
    output.put(hidden_size == 16 ? 1 : 2);
    write_word(output, seed_);
    write_word(output, training_steps_);
    if (hidden_size != 16) {
        output.put(static_cast<char>(hidden_size));
        output.put(static_cast<char>(second_size));
    }
    for (const auto parameter : parameters_) {
        write_word(output, std::bit_cast<std::uint64_t>(parameter));
    }
    if (!output) {
        throw std::runtime_error("could not write model checkpoint");
    }
}

WdlModel WdlModel::load(std::istream& input) {
    std::array<char, checkpoint_header.size()> header{};
    input.read(header.data(), static_cast<std::streamsize>(header.size()));
    if (std::string_view(header.data(), 8) != checkpoint_header.substr(0, 8) ||
        (header[8] != 1 && header[8] != 2)) {
        throw std::runtime_error("unsupported model checkpoint header or version");
    }

    const auto seed = read_word(input);
    const auto steps = read_word(input);
    const auto first = header[8] == 1 ? 16 : input.get();
    const auto second = header[8] == 1 ? 0 : input.get();
    if (header[8] == 2 && !((first == 32 && second == 0) ||
        (first == 64 && (second == 0 || second == 32)))) {
        throw std::runtime_error("unsupported model architecture");
    }
    WdlModel model(seed, static_cast<std::size_t>(first), static_cast<std::size_t>(second));
    model.training_steps_ = steps;
    for (auto& parameter : model.parameters_) {
        parameter = std::bit_cast<double>(read_word(input));
        if (!std::isfinite(parameter)) {
            throw std::runtime_error("non-finite model checkpoint parameter");
        }
    }
    if (input.peek() != std::char_traits<char>::eof() || input.bad()) {
        throw std::runtime_error("unexpected data after model checkpoint");
    }
    return model;
}

} // namespace chess

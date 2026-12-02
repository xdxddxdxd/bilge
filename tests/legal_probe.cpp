#include "chess/notation.hpp"
#include "chess/position.hpp"

#include <exception>
#include <iostream>
#include <stdexcept>
#include <string>

namespace {

void report_moves(const std::string& request) {
    const auto separator = request.find('\t');
    const auto mode = request.substr(0, separator);
    if (separator == std::string::npos || (mode != "moves" && mode != "state")) {
        throw std::invalid_argument("Expected a moves or state request followed by a FEN");
    }
    const bool verify_state = mode == "state";
    auto position = chess::Position::from_fen(request.substr(separator + 1));
    const auto moves = position.legal_moves();
    std::string response = position.fen();
    response += position.in_check(position.turn()) ? "\tcheck" : "\tclear";
    if (verify_state && position.has_legal_move() != !moves.empty()) {
        throw std::runtime_error("Legal-move existence disagrees with legal-move generation");
    }

    const auto start = position;
    for (const auto move : moves) {
        response += '\t';
        response += chess::coordinate(move);
        if (verify_state) {
            const auto undo = position.make_generated_move(move);
            response += '\t';
            response += position.fen();
            position.unmake_move(undo);
            if (position != start) {
                throw std::runtime_error("Undo did not restore the position after " + chess::coordinate(move));
            }
        }
    }
    std::cout << response << '\n' << std::flush;
}

} // namespace

int main() {
    std::string request;
    while (std::getline(std::cin, request)) {
        try {
            report_moves(request);
        } catch (const std::exception& error) {
            std::cerr << error.what() << " [" << request << "]\n";
            return 1;
        }
    }
    return std::cin.bad() ? 1 : 0;
}

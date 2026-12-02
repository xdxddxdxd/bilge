#include "chess/notation.hpp"

#include <algorithm>
#include <array>
#include <charconv>
#include <cctype>
#include <stdexcept>

namespace chess {
namespace {

constexpr std::string_view piece_letters = " PNBRQK";
constexpr std::string_view promotion_letters = " nbrq";
constexpr std::array<std::string_view, 7> roster{"Event", "Site", "Date", "Round", "White", "Black", "Result"};

char letter(PieceType type) { return piece_letters[static_cast<std::size_t>(type)]; }

std::string san_base(const Position& position, Move move, const std::vector<Move>& legal) {
    const auto type = position.piece_at(move.from).type;
    if (type == PieceType::king && file_of(move.from) == 4) {
        if (file_of(move.to) == 6) {
            return "O-O";
        }
        if (file_of(move.to) == 2) {
            return "O-O-O";
        }
    }
    std::string result;
    const bool capture = position.is_capture(move);
    if (type == PieceType::pawn) {
        if (capture) {
            result += static_cast<char>('a' + file_of(move.from));
        }
    } else {
        result += letter(type);
        bool ambiguous = false;
        bool same_file = false;
        bool same_rank = false;
        for (const auto other : legal) {
            if (other.from != move.from && other.to == move.to && position.piece_at(other.from).type == type) {
                ambiguous = true;
                same_file |= file_of(other.from) == file_of(move.from);
                same_rank |= rank_of(other.from) == rank_of(move.from);
            }
        }
        if (ambiguous) {
            if (!same_file || same_rank) {
                result += static_cast<char>('a' + file_of(move.from));
            }
            if (same_file) {
                result += static_cast<char>('1' + rank_of(move.from));
            }
        }
    }
    if (capture) {
        result += 'x';
    }
    result += square_name(move.to);
    if (move.promotion != PieceType::none) {
        result += '=';
        result += letter(move.promotion);
    }
    return result;
}

char check_suffix(Position position, Move move) {
    (void)position.make_generated_move(move);
    if (!position.in_check(position.turn())) {
        return '\0';
    }
    return position.has_legal_move() ? '+' : '#';
}

enum class TokenKind { symbol, string, comment, nag, periods, punctuation, end };

struct Token {
    TokenKind kind;
    std::string text;
    std::size_t offset;
};

bool whitespace(char ch) { return std::isspace(static_cast<unsigned char>(ch)) != 0; }

bool digit(char ch) { return ch >= '0' && ch <= '9'; }

bool result_marker(std::string_view word) {
    return word == "1-0" || word == "0-1" || word == "1/2-1/2" || word == "*";
}

class Lexer {
public:
    explicit Lexer(std::string_view text) : text_(text) {
        if (text_.starts_with("\xef\xbb\xbf")) {
            cursor_ = 3;
        }
    }

    [[noreturn]] void fail(std::size_t offset, std::string_view message) const {
        std::size_t line = 1;
        std::size_t column = 1;
        for (std::size_t i = 0; i < offset; ++i) {
            if (text_[i] == '\n') {
                ++line;
                column = 1;
            } else {
                ++column;
            }
        }
        throw std::invalid_argument("PGN " + std::to_string(line) + ":" +
            std::to_string(column) + ": " + std::string(message));
    }

    Token next() {
        skip_whitespace();
        const auto start = cursor_;
        if (cursor_ == text_.size()) {
            return {TokenKind::end, {}, start};
        }
        const char first = text_[cursor_++];
        if (first == '{') {
            const auto close = text_.find('}', cursor_);
            if (close == std::string_view::npos) {
                fail(start, "unterminated brace comment");
            }
            return take(TokenKind::comment, start, close + 1, cursor_, close);
        }
        if (first == ';') {
            const auto end = text_.find_first_of("\r\n", cursor_);
            const auto limit = end == std::string_view::npos ? text_.size() : end;
            return take(TokenKind::comment, start, limit, cursor_, limit);
        }
        if (first == '"') {
            return quoted(start);
        }
        if (first == '$') {
            const auto digits_start = cursor_;
            while (cursor_ < text_.size() && digit(text_[cursor_])) {
                ++cursor_;
            }
            if (cursor_ == digits_start) {
                fail(start, "expected a numeric annotation glyph");
            }
            return take(TokenKind::nag, start, cursor_, digits_start, cursor_);
        }
        if (first == '.') {
            while (cursor_ < text_.size() && text_[cursor_] == '.') {
                ++cursor_;
            }
            return take(TokenKind::periods, start, cursor_, start, cursor_);
        }
        if (first == '*') {
            return {TokenKind::symbol, "*", start};
        }
        if (std::string_view("[]()}").find(first) != std::string_view::npos) {
            return {TokenKind::punctuation, std::string(1, first), start};
        }
        while (cursor_ < text_.size() && !whitespace(text_[cursor_]) &&
            std::string_view("[](){};\"$.*").find(text_[cursor_]) == std::string_view::npos) {
            ++cursor_;
        }
        return take(TokenKind::symbol, start, cursor_, start, cursor_);
    }

private:
    Token take(TokenKind kind, std::size_t start, std::size_t next, std::size_t begin, std::size_t end) {
        cursor_ = next;
        return {kind, std::string(text_.substr(begin, end - begin)), start};
    }

    Token quoted(std::size_t start) {
        std::string value;
        while (cursor_ < text_.size()) {
            const char ch = text_[cursor_++];
            if (ch == '"') {
                return {TokenKind::string, std::move(value), start};
            }
            if (ch == '\\') {
                if (cursor_ == text_.size() || (text_[cursor_] != '\\' && text_[cursor_] != '"')) {
                    fail(start, "invalid escape in a tag value");
                }
                value += text_[cursor_++];
            } else {
                if (static_cast<unsigned char>(ch) < 32 || ch == 127) {
                    fail(start, "control character in a tag value");
                }
                value += ch;
            }
        }
        fail(start, "unterminated tag value");
    }

    void skip_whitespace() {
        while (cursor_ < text_.size()) {
            if (whitespace(text_[cursor_])) {
                ++cursor_;
            } else if (text_[cursor_] == '%' && (cursor_ == 0 ||
                (cursor_ == 3 && text_.starts_with("\xef\xbb\xbf")) ||
                text_[cursor_ - 1] == '\n' || text_[cursor_ - 1] == '\r')) {
                const auto end = text_.find_first_of("\r\n", cursor_);
                cursor_ = end == std::string_view::npos ? text_.size() : end;
            } else {
                break;
            }
        }
    }

    std::string_view text_;
    std::size_t cursor_ = 0;
};

using Elements = std::vector<PgnElement>;
using Kind = PgnElement::Kind;

const std::string* tag_value(const PgnGame& game, std::string_view tag) {
    const auto it = std::find_if(game.tags.begin(), game.tags.end(), [&](const auto& entry) {
        return entry.first == tag;
    });
    return it == game.tags.end() ? nullptr : &it->second;
}

std::optional<std::string_view> forced_result(const GameStatus& status) {
    if (!status.terminal()) {
        return std::nullopt;
    }
    if (status.winner) {
        return *status.winner == Color::white ? "1-0" : "0-1";
    }
    return "1/2-1/2";
}

std::string_view annotation_number(std::string_view suffix) {
    constexpr std::array<std::string_view, 6> suffixes{"!", "?", "!!", "??", "!?", "?!"};
    constexpr std::array<std::string_view, 6> numbers{"1", "2", "3", "4", "5", "6"};
    const auto found = std::find(suffixes.begin(), suffixes.end(), suffix);
    return found == suffixes.end() ? std::string_view{} :
        numbers[static_cast<std::size_t>(found - suffixes.begin())];
}

class PgnParser {
public:
    PgnParser(std::string_view text, std::size_t dead_budget)
        : lexer_(text), token_(lexer_.next()), dead_budget_(dead_budget) {}

    std::vector<PgnGame> read() {
        std::vector<PgnGame> games;
        while (token_.kind != TokenKind::end) {
            PgnGame game;
            while (token_.kind == TokenKind::comment || punctuation("[")) {
                if (token_.kind == TokenKind::comment) {
                    append_comment(game.movetext);
                } else {
                    read_tag(game);
                }
            }
            if (token_.kind == TokenKind::end && game.tags.empty()) {
                if (!games.empty()) {
                    auto& prior = games.back().movetext;
                    for (auto& comment : game.movetext) {
                        prior.push_back(std::move(comment));
                    }
                }
                break;
            }
            read_start(game);
            Game position(Position::from_fen(game.start_fen));
            read_line(game, game.movetext, position, 0);
            games.push_back(std::move(game));
        }
        return games;
    }

private:
    void advance() { token_ = lexer_.next(); }

    bool punctuation(std::string_view expected) const {
        return token_.kind == TokenKind::punctuation && token_.text == expected;
    }

    [[noreturn]] void fail(std::string_view message) const { lexer_.fail(token_.offset, message); }

    void append_comment(Elements& line) {
        line.push_back({Kind::comment, {}, std::move(token_.text), {}});
        advance();
    }

    void read_tag(PgnGame& game) {
        advance();
        if (token_.kind != TokenKind::symbol || token_.text.empty() ||
            !std::all_of(token_.text.begin(), token_.text.end(), [](char ch) {
                return digit(ch) || (ch >= 'A' && ch <= 'Z') || (ch >= 'a' && ch <= 'z') || ch == '_';
            })) {
            fail("invalid tag name");
        }
        auto name = token_.text;
        if (tag_value(game, name) != nullptr) {
            fail("duplicate tag");
        }
        advance();
        if (token_.kind != TokenKind::string) {
            fail("expected quoted tag value");
        }
        auto value = std::move(token_.text);
        advance();
        if (!punctuation("]")) {
            fail("expected closing tag bracket");
        }
        advance();
        game.tags.emplace_back(std::move(name), std::move(value));
    }

    void read_start(PgnGame& game) {
        const auto setup = tag_value(game, "SetUp");
        const auto fen = tag_value(game, "FEN");
        if (setup != nullptr && *setup != "0" && *setup != "1") {
            fail("SetUp must be 0 or 1");
        }
        if (setup != nullptr && ((*setup == "1") != (fen != nullptr))) {
            fail("SetUp does not match the presence of a FEN tag");
        }
        if (fen != nullptr) {
            try {
                game.start_fen = Position::from_fen(*fen).fen();
            } catch (const std::invalid_argument& error) {
                fail(error.what());
            }
        }
    }

    void read_number(const Game& game) {
        const auto number = std::move(token_);
        advance();
        std::uint64_t value = 0;
        const auto [end, error] = std::from_chars(number.text.data(),
            number.text.data() + number.text.size(), value);
        if (error != std::errc{} || end != number.text.data() + number.text.size() ||
            value != game.position().fullmove_number()) {
            lexer_.fail(number.offset, "incorrect move number");
        }
        while (token_.kind == TokenKind::periods) {
            advance();
        }
    }

    void read_nag(Elements& line, std::string_view nag) {
        unsigned value = 0;
        const auto [end, error] = std::from_chars(nag.data(), nag.data() + nag.size(), value);
        if (error != std::errc{} || end != nag.data() + nag.size() || value > 255) {
            fail("annotation glyph must be in the range 0 through 255");
        }
        line.push_back({Kind::nag, {}, std::to_string(value), {}});
    }

    void verify_line(PgnGame& record, const Game& game, std::size_t moves_in_line, bool main) {
        const auto leaf = game.status(dead_budget_);
        if (main) {
            if (const auto result = forced_result(leaf); result && record.result != "*" && *result != record.result) {
                fail("result conflicts with the final board position");
            }
        }
        if (leaf.termination == Termination::undetermined) {
            record.unresolved_fens.push_back(game.position().fen());
        }
        if (leaf.terminal() && leaf.termination != Termination::checkmate && moves_in_line != 0) {
            auto before = game;
            (void)before.undo_move();
            const auto prior = before.status(dead_budget_);
            if (prior.terminal()) {
                fail("a move follows an automatic game ending");
            }
            if (prior.termination == Termination::undetermined) {
                record.unresolved_fens.push_back(before.position().fen());
            }
        }
    }

    void read_line(PgnGame& record, Elements& line, Game& game, unsigned depth) {
        if (depth > 128) {
            fail("variation nesting exceeds 128 levels");
        }
        std::size_t plies = 0;
        while (token_.kind != TokenKind::end) {
            if (token_.kind == TokenKind::comment) {
                append_comment(line);
                continue;
            }
            if (token_.kind == TokenKind::nag) {
                if (plies == 0) {
                    fail("annotation has no preceding move");
                }
                read_nag(line, token_.text);
                advance();
                continue;
            }
            if (punctuation("(")) {
                if (plies == 0) {
                    fail("variation has no move to replace");
                }
                auto branch = game;
                (void)branch.undo_move();
                advance();
                PgnElement variation{Kind::variation, {}, {}, {}};
                read_line(record, variation.variation, branch, depth + 1);
                line.push_back(std::move(variation));
                continue;
            }
            if (punctuation(")") && depth != 0) {
                if (plies == 0) {
                    fail("empty variation");
                }
                verify_line(record, game, plies, false);
                advance();
                return;
            }
            if (token_.kind != TokenKind::symbol) {
                fail("expected a legal SAN move or game result");
            }
            if (result_marker(token_.text)) {
                if (depth != 0) {
                    fail("unexpected game result inside a variation");
                }
                record.result = token_.text;
                if (const auto tag = tag_value(record, "Result"); tag != nullptr && *tag != record.result) {
                    fail("Result tag does not match movetext");
                }
                verify_line(record, game, plies, true);
                advance();
                return;
            }
            if (!token_.text.empty() && std::all_of(token_.text.begin(), token_.text.end(), digit)) {
                read_number(game);
                continue;
            }

            const auto suffix = token_.text.find_first_of("!?");
            const auto word = std::string_view(token_.text);
            const auto move = parse_san(game.position(), word.substr(0, suffix));
            if (!move || !game.replay(*move)) {
                fail("illegal SAN move " + token_.text);
            }
            line.push_back({Kind::move, *move, {}, {}});
            ++plies;
            if (suffix != std::string::npos) {
                const auto nag = annotation_number(word.substr(suffix));
                if (nag.empty()) {
                    fail("invalid SAN suffix annotation");
                }
                read_nag(line, nag);
            }
            advance();
        }
        fail(depth == 0 ? "missing game result" : "unterminated variation");
    }

    Lexer lexer_;
    Token token_;
    std::size_t dead_budget_;
};

std::string tag_line(std::string_view name, std::string_view value) {
    std::string escaped;
    for (const char ch : value) {
        if (ch == '"' || ch == '\\') {
            escaped += '\\';
        }
        escaped += ch;
    }
    return "[" + std::string(name) + " \"" + escaped + "\"]\n";
}

class PgnWriter {
public:
    void line(const Elements& elements, Position position) {
        auto before = position;
        bool number_next = true;
        for (const auto& element : elements) {
            switch (element.kind) {
            case Kind::move: {
                if (position.turn() == Color::white || number_next) {
                    token(std::to_string(position.fullmove_number()) +
                        (position.turn() == Color::white ? "." : "..."));
                }
                token(san(position, element.move));
                before = position;
                (void)position.make_generated_move(element.move);
                number_next = false;
                break;
            }
            case Kind::comment:
                if (element.text.find('}') == std::string::npos) {
                    token("{" + element.text + "}");
                } else {
                    token(";" + element.text);
                    finish_line();
                }
                number_next = true;
                break;
            case Kind::nag:
                token("$" + element.text);
                break;
            case Kind::variation:
                token("(");
                line(element.variation, before);
                token(")");
                number_next = true;
                break;
            }
        }
    }

    void token(std::string_view value) {
        if (column_ != 0 && column_ + 1 + value.size() > 79) {
            finish_line();
        }
        if (column_ != 0) {
            output += ' ';
            ++column_;
        }
        output += value;
        const auto newline = value.find_last_of('\n');
        column_ = newline == std::string_view::npos ? column_ + value.size() : value.size() - newline - 1;
    }

    void finish_line() {
        output += '\n';
        column_ = 0;
    }

    std::string output;

private:
    std::size_t column_ = 0;
};

} // namespace

std::optional<Move> parse_coordinate(std::string_view text) {
    if (text.size() != 4 && text.size() != 5) {
        return std::nullopt;
    }
    const auto from = parse_square(text.substr(0, 2));
    const auto to = parse_square(text.substr(2, 2));
    if (!from || !to || *from == *to) {
        return std::nullopt;
    }
    auto promotion = PieceType::none;
    if (text.size() == 5) {
        const auto lower = static_cast<char>(std::tolower(static_cast<unsigned char>(text[4])));
        const auto type = promotion_letters.find(lower, 1);
        if (type == std::string_view::npos) {
            return std::nullopt;
        }
        promotion = static_cast<PieceType>(type + 1);
    }
    return Move{*from, *to, promotion};
}

std::string coordinate(Move move) {
    auto result = square_name(move.from) + square_name(move.to);
    if (move.promotion != PieceType::none) {
        const auto type = static_cast<std::size_t>(move.promotion);
        if (type <= static_cast<std::size_t>(PieceType::pawn) ||
            type >= static_cast<std::size_t>(PieceType::king)) {
            throw std::invalid_argument("invalid promotion piece");
        }
        result += promotion_letters[type - 1];
    }
    return result;
}

std::optional<Move> parse_san(const Position& position, std::string_view text) {
    if (text.empty()) {
        return std::nullopt;
    }
    char suffix = '\0';
    if (text.back() == '+' || text.back() == '#') {
        suffix = text.back();
        text.remove_suffix(1);
    }
    if (text == "0-0") {
        text = "O-O";
    } else if (text == "0-0-0") {
        text = "O-O-O";
    }
    const auto moves = position.legal_moves();
    for (const auto move : moves) {
        if (san_base(position, move, moves) == text &&
            (suffix == '\0' || check_suffix(position, move) == suffix)) {
            return move;
        }
    }
    return std::nullopt;
}

std::string san(const Position& position, Move move) {
    const auto moves = position.legal_moves();
    if (std::find(moves.begin(), moves.end(), move) == moves.end()) {
        throw std::invalid_argument("cannot format an illegal move as SAN");
    }
    auto result = san_base(position, move, moves);
    if (const auto suffix = check_suffix(position, move); suffix != '\0') {
        result += suffix;
    }
    return result;
}

std::vector<PgnGame> parse_pgn(std::string_view text, std::size_t dead_budget) {
    return PgnParser(text, dead_budget).read();
}

std::string write_pgn(const PgnGame& game) {
    PgnWriter writer;
    for (const auto name : roster) {
        const auto value = tag_value(game, name);
        const auto fallback = name == "Date" ? "????.??.??" : "?";
        writer.output += tag_line(name, name == "Result" ? game.result : (value != nullptr ? *value : fallback));
    }
    std::vector<std::pair<std::string, std::string>> supplemental;
    if (game.start_fen != initial_fen) {
        supplemental.emplace_back("SetUp", "1");
        supplemental.emplace_back("FEN", game.start_fen);
    }
    for (const auto& entry : game.tags) {
        const auto& name = entry.first;
        if (std::find(roster.begin(), roster.end(), name) == roster.end() && name != "FEN" && name != "SetUp") {
            supplemental.push_back(entry);
        }
    }
    std::sort(supplemental.begin(), supplemental.end());
    for (const auto& [name, value] : supplemental) {
        writer.output += tag_line(name, value);
    }
    writer.finish_line();
    writer.line(game.movetext, Position::from_fen(game.start_fen));
    writer.token(game.result);
    writer.finish_line();
    writer.finish_line();
    return writer.output;
}

} // namespace chess

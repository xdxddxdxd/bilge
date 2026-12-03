#pragma once

#include <chrono>

namespace chess::detail {

using Clock = std::chrono::steady_clock;

template <class Function>
auto measure(Clock::duration* elapsed, Function&& function) {
    if (!elapsed) {
        return function();
    }
    const auto start = Clock::now();
    auto result = function();
    *elapsed += Clock::now() - start;
    return result;
}

} // namespace chess::detail

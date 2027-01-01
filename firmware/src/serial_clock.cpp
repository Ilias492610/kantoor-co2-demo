#include "serial_clock.h"

#include <Arduino.h>
#include <esp_timer.h>
#include <sys/time.h>

#include <atomic>
#include <cstdlib>
#include <cstring>

namespace {
std::atomic<std::uint32_t> revision{0};
constexpr std::uint64_t minEpochSeconds = 1'704'067'200;
constexpr std::uint64_t maxEpochSeconds = 4'102'444'800;  // 2100-01-01 UTC

bool setClock(const char* line) {
    constexpr char prefix[] = "TIME ";
    if (std::strncmp(line, prefix, sizeof(prefix) - 1) != 0) {
        return false;
    }
    const char* digits = line + sizeof(prefix) - 1;
    const std::size_t length = std::strlen(digits);
    if (length != 10 || std::strspn(digits, "0123456789") != length) {
        return false;
    }
    const auto epoch = std::strtoull(digits, nullptr, 10);
    if (epoch < minEpochSeconds || epoch >= maxEpochSeconds) {
        return false;
    }
    const timeval now{static_cast<time_t>(epoch), 0};
    if (settimeofday(&now, nullptr) != 0) {
        return false;
    }
    ++revision;
    return true;
}
}

std::uint64_t monotonicMs() {
    return static_cast<std::uint64_t>(esp_timer_get_time()) / 1000;
}

std::uint32_t clockVersion() {
    return revision.load();
}

bool readSerialClock() {
    static char line[24]{};
    static std::size_t length = 0;
    static bool overflow = false;
    bool changed = false;
    for (unsigned count = 0; count < 64 && Serial.available() > 0; ++count) {
        const char byte = static_cast<char>(Serial.read());
        if (byte == '\r') {
            continue;
        }
        if (byte == '\n') {
            line[length] = '\0';
            const bool valid = !overflow && setClock(line);
            Serial.println(valid ? "UTC ingesteld" : "Gebruik TIME gevolgd door Unix-seconden");
            changed = changed || valid;
            length = 0;
            overflow = false;
        } else if (length < sizeof(line) - 1 && byte != '\0') {
            line[length++] = byte;
        } else {
            overflow = true;
        }
    }
    return changed;
}

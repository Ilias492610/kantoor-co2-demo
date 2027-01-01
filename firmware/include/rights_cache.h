#pragma once

#include <cstdint>

class RightsCache {
public:
    static constexpr std::uint64_t ttlMs = 600'000;

    void updateFromServer(bool enabled, std::uint64_t receivedAt) {
        allowed_ = enabled;
        freshForConnection_ = true;
        grantedAt_ = receivedAt;
    }

    void connectionLost() {
        freshForConnection_ = false;
    }

    void revoke() {
        allowed_ = false;
        freshForConnection_ = false;
    }

    bool mayMeasure(std::uint64_t now) const {
        return allowed_ && now >= grantedAt_ && now - grantedAt_ < ttlMs;
    }

    std::uint64_t remainingMs(std::uint64_t now) const {
        return mayMeasure(now) ? ttlMs - (now - grantedAt_) : 0;
    }

    bool maySend(std::uint64_t now) const {
        return freshForConnection_ && mayMeasure(now);
    }
private:
    bool allowed_ = false;
    bool freshForConnection_ = false;
    std::uint64_t grantedAt_ = 0;
};

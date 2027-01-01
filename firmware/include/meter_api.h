#pragma once

#include <cstdint>
#include <ctime>

constexpr int staleConnection = -101;

struct Measurement {
    const char* error = "READ_FAILED";
    std::uint16_t co2Ppm = 0;
    float temperatureC = 0;
};

enum class RequestKind { config, measurement };

struct NetworkRequest {
    RequestKind kind = RequestKind::config;
    std::uint32_t wifiEpoch = 0;
    std::uint32_t clockRevision = 0;
    std::uint64_t rightsExpireAt = 0;
    std::uint32_t sequence = 0;
    std::time_t measuredAt = 0;
    char bootId[37]{};
    Measurement measurement;
};

struct NetworkResponse {
    int status = staleConnection;
    std::uint64_t receivedAt = 0;
    std::uint64_t configVersion = 0;
    bool enabled = false;
};

bool provisionedSettings();
bool startNetworkWorker();
void connectWifi();

std::uint32_t connectionVersion();
bool sameConnection(std::uint32_t version);
bool requestStillCurrent(const NetworkRequest& request);

bool sendNetworkRequest(const NetworkRequest& request);
bool takeNetworkResponse(NetworkResponse& response);

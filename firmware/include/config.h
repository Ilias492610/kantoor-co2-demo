#pragma once

#include <cstdint>

namespace config {
constexpr int sdaPin = 6;
constexpr int sclPin = 7;
constexpr std::uint32_t i2cFrequency = 100'000;
constexpr std::uint32_t sampleIntervalSeconds = 10;
constexpr std::uint32_t rightsTtlSeconds = 600;
constexpr std::uint64_t configRefreshMs = 30'000;
constexpr std::uint64_t configRetryMs = 5'000;
constexpr char configPath[] = "/api/v1/device/config";
constexpr char measurementsPath[] = "/api/v1/device/measurements";
}

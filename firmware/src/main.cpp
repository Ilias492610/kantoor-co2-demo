#include <Arduino.h>
#include <HTTPClient.h>
#include <SensirionI2cScd4x.h>
#include <WiFi.h>
#include <Wire.h>
#include <esp_random.h>

#include <cmath>
#include <cstring>
#include <ctime>

#include "config.h"
#include "meter_api.h"
#include "serial_clock.h"
#include "rights_cache.h"

namespace {
static_assert(RightsCache::ttlMs == config::rightsTtlSeconds * 1000);

constexpr std::uint64_t sampleIntervalMs = config::sampleIntervalSeconds * 1000;
SensirionI2cScd4x sensor;
RightsCache rights;
std::uint32_t observedWifiEpoch = 0;
NetworkRequest pendingRequest;
bool requestPending = false;
std::uint64_t nextConfigAt = 0;
std::uint64_t nextSampleAt = 0;
std::uint64_t nextSensorStopAt = 0;
std::uint32_t sequence = 0;
char bootId[37]{};
bool clockReady = false;
bool provisioned = false;
bool i2cReady = false;
bool sensorRunning = false;
bool sensorKnownStopped = false;
bool couldMeasureLastLoop = false;
bool discardOfflineSample = false;

void stopSensor(std::uint64_t now) {
    sensorRunning = false;
    if (sensorKnownStopped || !i2cReady || now < nextSensorStopAt) {
        return;
    }
    sensorKnownStopped = sensor.stopPeriodicMeasurement() == 0;
    nextSensorStopAt = monotonicMs() + 1000;
    if (!sensorKnownStopped) {
        Serial.println("Sensor kon niet worden gestopt. Nieuwe poging volgt.");
    }
}

Measurement readSensor() {
    Measurement measurement;
    bool dataReady = false;
    float humidity = 0;
    if (!i2cReady || sensor.getDataReadyStatus(dataReady) != 0 || !dataReady ||
        sensor.readMeasurement(measurement.co2Ppm, measurement.temperatureC, humidity) != 0) {
        return measurement;
    }
    if (measurement.co2Ppm == 0 || measurement.co2Ppm > 40'000 ||
        !std::isfinite(measurement.temperatureC) || measurement.temperatureC < -40 ||
        measurement.temperatureC > 85) {
        measurement.error = "OUT_OF_RANGE";
    } else {
        measurement.error = nullptr;
    }
    return measurement;
}

}

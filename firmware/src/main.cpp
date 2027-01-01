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

void observeConnection() {
    const auto current = connectionVersion();
    if (observedWifiEpoch != current) {
        observedWifiEpoch = current;
        rights.connectionLost();
        nextConfigAt = 0;
    }
    if (WiFi.status() != WL_CONNECTED) {
        rights.connectionLost();
    }
}

bool queueRequest(const NetworkRequest& request) {
    if (requestPending || !sendNetworkRequest(request)) {
        return false;
    }
    pendingRequest = request;
    requestPending = true;
    return true;
}

void refreshRights(std::uint64_t now) {
    if (!provisioned || !clockReady || now < nextConfigAt || !sameConnection(observedWifiEpoch)) {
        return;
    }
    NetworkRequest request;
    request.wifiEpoch = observedWifiEpoch;
    request.clockRevision = clockVersion();
    queueRequest(request);
}

void applyNetworkResponse() {
    NetworkResponse response;
    if (!requestPending || !takeNetworkResponse(response)) {
        return;
    }
    requestPending = false;
    const auto now = monotonicMs();
    const bool denied = response.status == HTTP_CODE_UNAUTHORIZED || response.status == HTTP_CODE_FORBIDDEN;
    if (denied) {
        rights.revoke();
    }
    if (!requestStillCurrent(pendingRequest)) {
        return;
    }

    if (pendingRequest.kind == RequestKind::config) {
        if (response.status == HTTP_CODE_OK) {
            discardOfflineSample = sensorRunning && response.enabled && !rights.maySend(now);
            rights.updateFromServer(response.enabled, response.receivedAt);
            nextConfigAt = now + config::configRefreshMs;
            Serial.printf("Toestelrechten ontvangen: v%llu, %s\n",
                static_cast<unsigned long long>(response.configVersion),
                response.enabled ? "actief" : "uitgeschakeld");
        } else {
            rights.connectionLost();
            nextConfigAt = now + (denied ? config::configRefreshMs : config::configRetryMs);
            Serial.printf("Toestelrechten niet vernieuwd (%d)\n", response.status);
        }
        return;
    }

    if (denied) {
        nextConfigAt = now + config::configRefreshMs;
    } else if (response.status < 0 || response.status >= 500) {
        rights.connectionLost();
        nextConfigAt = now + config::configRetryMs;
    }
    Serial.printf("Meetverzoek HTTP-resultaat: %d\n", response.status);
}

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

void ensureBootId() {
    if (bootId[0] != '\0') {
        return;
    }
    std::uint8_t bytes[16];
    esp_fill_random(bytes, sizeof(bytes));
    bytes[6] = (bytes[6] & 0x0f) | 0x40;
    bytes[8] = (bytes[8] & 0x3f) | 0x80;
    constexpr char hex[] = "0123456789abcdef";
    std::size_t next = 0;
    for (std::size_t i = 0; i < sizeof(bytes); ++i) {
        if (i == 4 || i == 6 || i == 8 || i == 10) {
            bootId[next++] = '-';
        }
        bootId[next++] = hex[bytes[i] >> 4];
        bootId[next++] = hex[bytes[i] & 0x0f];
    }
}

bool queueMeasurement(const Measurement& measurement, std::uint64_t now) {
    if (requestPending || !rights.maySend(now) || !sameConnection(observedWifiEpoch)) {
        return false;
    }
    ensureBootId();
    NetworkRequest request;
    request.kind = RequestKind::measurement;
    request.wifiEpoch = observedWifiEpoch;
    request.clockRevision = clockVersion();
    request.rightsExpireAt = now + rights.remainingMs(now);
    request.sequence = sequence;
    request.measuredAt = std::time(nullptr);
    std::memcpy(request.bootId, bootId, sizeof(bootId));
    request.measurement = measurement;
    if (!queueRequest(request)) {
        return false;
    }
    ++sequence;
    return true;
}

void sample(std::uint64_t now) {
    const bool allowed = rights.mayMeasure(now);
    if (couldMeasureLastLoop && !allowed) {
        Serial.println("Toestelrechten vervallen. Geen nieuwe sensoruitlezing.");
    }
    couldMeasureLastLoop = allowed;
    if (!allowed) {
        stopSensor(now);
        return;
    }
    if (discardOfflineSample) {
        discardOfflineSample = false;
        stopSensor(now);
        nextSampleAt = monotonicMs();
    }
    if (now < nextSampleAt) {
        return;
    }
    nextSampleAt = now + sampleIntervalMs;
    if (!sensorRunning && i2cReady) {
        if (!sensorKnownStopped) {
            stopSensor(now);
        }
        if (sensorKnownStopped && sensor.startPeriodicMeasurement() == 0) {
            sensorRunning = true;
            sensorKnownStopped = false;
            return;
        }
    }
    const Measurement value = sensorRunning ? readSensor() : Measurement{};
    const auto afterReading = monotonicMs();
    if (queueMeasurement(value, afterReading)) {
        return;
    }
    if (value.error) {
        Serial.printf("Sensorfout lokaal: %s\n", value.error);
    } else {
        Serial.printf("Meting lokaal: %u ppm, %.1f C\n", static_cast<unsigned>(value.co2Ppm), value.temperatureC);
    }
}

}

void setup() {
    Serial.begin(115200);
    i2cReady = Wire.begin(config::sdaPin, config::sclPin, config::i2cFrequency);
    sensor.begin(Wire, SCD40_I2C_ADDR_62);
    stopSensor(monotonicMs());
    provisioned = provisionedSettings() && startNetworkWorker();
    if (provisioned) {
        connectWifi();
    } else {
        Serial.println("Vul secrets.h en tls_ca.h in voor netwerktoegang.");
    }
    Serial.println("Stel de UTC-klok in via TIME gevolgd door Unix-seconden.");
}

void loop() {
    if (readSerialClock()) {
        clockReady = true;
        rights.connectionLost();
        nextConfigAt = 0;
    }
    observeConnection();

    applyNetworkResponse();
    sample(monotonicMs());
    refreshRights(monotonicMs());
    delay(20);
}

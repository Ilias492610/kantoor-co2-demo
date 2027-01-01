#include "meter_api.h"

#include <Arduino.h>
#include <ArduinoJson.h>
#include <HTTPClient.h>
#include <NetworkClientSecure.h>
#include <WiFi.h>
#include <freertos/FreeRTOS.h>
#include <freertos/queue.h>
#include <freertos/task.h>

#include <atomic>
#include <cstring>

#include "config.h"
#include "serial_clock.h"

#if __has_include("secrets.h")
#include "secrets.h"
#else
#include "secrets.example.h"
#endif

#if __has_include("tls_ca.h")
#include "tls_ca.h"
#else
#include "tls_ca.example.h"
#endif

namespace {
std::atomic<std::uint32_t> wifiEpoch{0};
QueueHandle_t networkRequests = nullptr;
QueueHandle_t networkResponses = nullptr;

constexpr std::size_t maxConfigBytes = 512;
constexpr int invalidConfig = -100;
class ConfigBody : public Stream {
public:
    std::size_t write(std::uint8_t byte) override {
        return write(&byte, 1);
    }

    std::size_t write(const std::uint8_t* data, std::size_t count) override {
        if (count > sizeof(buffer_) - size_) {
            setWriteError();
            return 0;
        }
        std::memcpy(buffer_ + size_, data, count);
        size_ += count;
        return count;
    }

    int available() override { return 0; }
    int read() override { return -1; }
    int peek() override { return -1; }

    const char* data() const { return buffer_; }
    std::size_t size() const { return size_; }

private:
    char buffer_[maxConfigBytes]{};
    std::size_t size_ = 0;
};

bool beginRequest(HTTPClient& http, NetworkClientSecure& client, const char* path) {
    client.setCACert(deviceSettings::trustedCaPem);
    client.setHandshakeTimeout(3);
    http.setConnectTimeout(2'000);
    http.setTimeout(2'000);
    http.setReuse(false);
    http.setFollowRedirects(HTTPC_DISABLE_FOLLOW_REDIRECTS);
    if (!http.begin(client, String(deviceSettings::apiOrigin) + path)) {
        return false;
    }
    http.addHeader("Authorization", String("ApiKey ") + deviceSettings::apiKey);
    return true;
}

void observeWiFiEvent(WiFiEvent_t event) {
    if (event == ARDUINO_EVENT_WIFI_STA_DISCONNECTED || event == ARDUINO_EVENT_WIFI_STA_GOT_IP) {
        ++wifiEpoch;
    }
}

bool parseConfig(const ConfigBody& body, NetworkResponse& result) {
    JsonDocument response;
    if (deserializeJson(response, body.data(), body.size(), DeserializationOption::NestingLimit(2))) {
        return false;
    }
    const char* deviceId = response["device_id"].as<const char*>();
    const auto version = response["config_version"];
    const auto enabled = response["enabled"];
    const auto interval = response["sample_interval_seconds"];
    const auto ttl = response["rights_ttl_seconds"];
    if (!deviceId || std::strcmp(deviceId, deviceSettings::deviceId) != 0 ||
        !version.is<std::uint64_t>() || version.as<std::uint64_t>() == 0 ||
        !enabled.is<bool>() ||
        !interval.is<std::uint32_t>() || interval.as<std::uint32_t>() != config::sampleIntervalSeconds ||
        !ttl.is<std::uint32_t>() || ttl.as<std::uint32_t>() != config::rightsTtlSeconds) {
        return false;
    }
    result.enabled = enabled.as<bool>();
    result.configVersion = version.as<std::uint64_t>();
    return true;
}

NetworkResponse fetchConfig() {
    NetworkResponse result;
    NetworkClientSecure client;
    HTTPClient http;
    if (!beginRequest(http, client, config::configPath)) {
        result.status = invalidConfig;
        return result;
    }
    result.status = http.GET();
    if (result.status != HTTP_CODE_OK) {
        return result;
    }
    if (http.getSize() > static_cast<int>(maxConfigBytes)) {
        result.status = invalidConfig;
        return result;
    }
    ConfigBody body;
    if (http.writeToStream(&body) < 0 || body.getWriteError() || !parseConfig(body, result)) {
        result.status = invalidConfig;
        return result;
    }
    result.receivedAt = monotonicMs();
    return result;
}

int postMeasurement(const NetworkRequest& request) {
    NetworkClientSecure client;
    HTTPClient http;
    if (!beginRequest(http, client, config::measurementsPath)) {
        return invalidConfig;
    }

    JsonDocument body;
    body["boot_id"] = request.bootId;
    body["sequence"] = request.sequence;
    body["simulated"] = false;
    std::tm utc{};
    char timestamp[25]{};
    if (gmtime_r(&request.measuredAt, &utc) &&
        std::strftime(timestamp, sizeof(timestamp), "%Y-%m-%dT%H:%M:%S.000Z", &utc)) {
        body["measured_at"] = timestamp;
    } else {
        body["measured_at"] = nullptr;
    }

    const auto& measurement = request.measurement;
    if (measurement.error) {
        body["sensor_status"] = "error";
        body["sensor_error"] = measurement.error;
        body["temp_c"] = nullptr;
        body["co2_ppm"] = nullptr;
    } else {
        body["sensor_status"] = "ok";
        body["sensor_error"] = nullptr;
        body["temp_c"] = measurement.temperatureC;
        body["co2_ppm"] = measurement.co2Ppm;
    }
    String payload;
    serializeJson(body, payload);
    http.addHeader("Content-Type", "application/json");
    if (!requestStillCurrent(request) || monotonicMs() >= request.rightsExpireAt) {
        return staleConnection;
    }
    return http.POST(payload);
}

void runNetwork(void*) {
    for (;;) {
        NetworkRequest request;
        if (xQueueReceive(networkRequests, &request, portMAX_DELAY) != pdTRUE) {
            continue;
        }
        NetworkResponse result;
        if (requestStillCurrent(request)) {
            if (request.kind == RequestKind::config) {
                result = fetchConfig();
            } else {
                result.status = postMeasurement(request);
            }
        }
        xQueueSend(networkResponses, &result, portMAX_DELAY);
    }
}

}

bool provisionedSettings() {
    const auto& key = deviceSettings::apiKey;
    const String origin = deviceSettings::apiOrigin;
    return deviceSettings::wifiSsid[0] != '\0' &&
        std::strlen(deviceSettings::deviceId) == 36 &&
        std::strlen(key) == 64 && std::strspn(key, "0123456789abcdefABCDEF") == 64 &&
        origin.startsWith("https://") && origin.length() > 8 && !origin.endsWith("/") &&
        deviceSettings::trustedCaPem[0] != '\0';
}

bool startNetworkWorker() {
    networkRequests = xQueueCreate(1, sizeof(NetworkRequest));
    networkResponses = xQueueCreate(1, sizeof(NetworkResponse));
    if (networkRequests && networkResponses &&
        xTaskCreate(runNetwork, "co2-network", 12288, nullptr, 1, nullptr) == pdPASS) {
        return true;
    }
    if (networkRequests) {
        vQueueDelete(networkRequests);
        networkRequests = nullptr;
    }
    if (networkResponses) {
        vQueueDelete(networkResponses);
        networkResponses = nullptr;
    }
    Serial.println("Netwerktaak kon niet worden gestart.");
    return false;
}

void connectWifi() {
    WiFi.persistent(false);
    WiFi.onEvent(observeWiFiEvent);
    WiFi.mode(WIFI_STA);
    WiFi.setAutoReconnect(true);
    WiFi.begin(deviceSettings::wifiSsid, deviceSettings::wifiPassword);
}

std::uint32_t connectionVersion() {
    return wifiEpoch.load();
}

bool sameConnection(std::uint32_t epoch) {
    return WiFi.status() == WL_CONNECTED && wifiEpoch.load() == epoch;
}

bool requestStillCurrent(const NetworkRequest& request) {
    return sameConnection(request.wifiEpoch) && clockVersion() == request.clockRevision;
}

bool sendNetworkRequest(const NetworkRequest& request) {
    return networkRequests && xQueueSend(networkRequests, &request, 0) == pdTRUE;
}

bool takeNetworkResponse(NetworkResponse& response) {
    return xQueueReceive(networkResponses, &response, 0) == pdTRUE;
}

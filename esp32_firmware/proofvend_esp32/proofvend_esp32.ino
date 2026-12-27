/*
 * ProofVend 2.0 — Phase 6 ESP32 Production-Structured Arduino C++ Firmware
 *
 * Features:
 *   - Wi-Fi connect & automatic reconnection
 *   - MQTT connect/reconnect with Last Will & Testament (LWT offline status)
 *   - Authenticated payloads carrying DEVICE_API_KEY (server verifies SHA-256 hash)
 *   - Interrupt-driven Hall-effect flow sensor pulse counting
 *   - Runtime-configurable pulses_per_litre calibration
 *   - Payment-authorized START_PUMP command handling + ACK publishing
 *   - Fail-safe auto-stop on target volume, timeout, no-flow, or MQTT disconnect
 *   - Periodic device heartbeat & status reporting
 *
 * MQTT Topics:
 *   Publish:   {prefix}/devices/{device_id}/telemetry
 *   Publish:   {prefix}/devices/{device_id}/ack
 *   Publish:   {prefix}/devices/{device_id}/status
 *   Subscribe: {prefix}/devices/{device_id}/commands
 *
 * Required Arduino Libraries:
 *   - PubSubClient (Nick O'Leary)
 *   - ArduinoJson (Benoit Blanchon, v6/v7)
 *
 * SAFETY NOTICE:
 *   This firmware has NOT been bench-tested on physical ESP32 hardware in this repo.
 *   NEVER drive a pump directly from an ESP32 GPIO. Always use an external rated
 *   relay/MOSFET driver module with flyback protection and a separate power supply.
 */

#include <WiFi.h>
#include <PubSubClient.h>
#include <ArduinoJson.h>
#include <time.h>
#include "config.h"

#if MQTT_USE_TLS
  #include <WiFiClientSecure.h>
  WiFiClientSecure netClient;
#else
  WiFiClient netClient;
#endif

PubSubClient mqtt(netClient);

// MQTT Topics
String topicTelemetry;
String topicCommands;
String topicAck;
String topicStatus;

// Flow Sensor State (ISR-safe)
volatile unsigned long totalPulses = 0;
unsigned long lastTelemetryPulses = 0;
unsigned long lastFlowActivityMs = 0;

// Active Dispense State
bool pumpRunning = false;
bool faultLocked = false;
String activeTxId = "";
float targetLitres = 0.0f;
float pulsesPerLitre = DEFAULT_PULSES_PER_LITRE;
unsigned long dispenseStartMs = 0;
unsigned long maxDispenseSec = DEFAULT_MAX_DISPENSE_SEC;
unsigned long lastTelemetryMs = 0;
unsigned long lastHeartbeatMs = 0;
unsigned long msgSeq = 0;

void IRAM_ATTR onFlowPulse() {
  totalPulses++;
}

String getIsoTimestamp() {
  time_t now = time(nullptr);
  if (now < 1700000000) {
    return ""; // NTP not synced yet; backend falls back cleanly
  }
  struct tm tmBuf;
  gmtime_r(&now, &tmBuf);
  char iso[32];
  strftime(iso, sizeof(iso), "%Y-%m-%dT%H:%M:%SZ", &tmBuf);
  return String(iso);
}

void setPumpDriver(bool on) {
  pumpRunning = on;
  digitalWrite(PUMP_DRIVER_PIN, on ? HIGH : LOW);
}

void publishAck(const char* commandId, const char* ackMessage) {
  StaticJsonDocument<256> doc;
  doc["device_key"] = DEVICE_API_KEY;
  doc["command_id"] = commandId;
  doc["ack_message"] = ackMessage;
  String out;
  serializeJson(doc, out);
  mqtt.publish(topicAck.c_str(), out.c_str(), false);
}

void publishStatus(const char* connectionState) {
  StaticJsonDocument<320> doc;
  doc["device_key"] = DEVICE_API_KEY;
  doc["device_id"] = DEVICE_ID;
  doc["machine_id"] = MACHINE_ID;
  doc["status"] = connectionState;
  doc["firmware_version"] = FIRMWARE_VERSION;
  doc["rssi_dbm"] = WiFi.RSSI();
  doc["pump_status"] = faultLocked ? "SAFE_SHUTDOWN" : (pumpRunning ? "RUNNING" : "IDLE");
  doc["sensor_status"] = faultLocked ? "FAULT" : "CONNECTED";
  String out;
  serializeJson(doc, out);
  mqtt.publish(topicStatus.c_str(), out.c_str(), false);
}

void publishTelemetry(unsigned long pulses, float delivered, float flowLpm, const char* sensorState) {
  msgSeq++;
  StaticJsonDocument<512> doc;
  doc["device_key"] = DEVICE_API_KEY;
  doc["device_id"] = DEVICE_ID;
  doc["machine_id"] = MACHINE_ID;
  if (activeTxId.length() > 0) doc["transaction_id"] = activeTxId;
  doc["message_id"] = String(DEVICE_ID) + "-" + String(millis()) + "-" + String(msgSeq);
  doc["pulse_count"] = pulses;
  doc["delivered_litres"] = serialized(String(delivered, 3));
  doc["flow_rate"] = serialized(String(flowLpm, 3));
  doc["pump_status"] = faultLocked ? "SAFE_SHUTDOWN" : (pumpRunning ? "RUNNING" : "IDLE");
  doc["sensor_status"] = sensorState;
  doc["is_simulated"] = false;
  String ts = getIsoTimestamp();
  if (ts.length() > 0) doc["timestamp"] = ts;

  String out;
  serializeJson(doc, out);
  mqtt.publish(topicTelemetry.c_str(), out.c_str(), false);
}

void safeStopPump(const char* reason) {
  setPumpDriver(false);
  noInterrupts();
  unsigned long pulses = totalPulses;
  interrupts();
  float delivered = pulses / pulsesPerLitre;
  publishTelemetry(pulses, delivered, 0.0f, faultLocked ? "FAULT" : "OK");
  Serial.printf("[SAFETY] Pump stopped: %s | delivered=%.3f L\n", reason, delivered);
}

void onMqttCommand(char* topic, byte* payload, unsigned int length) {
  StaticJsonDocument<512> doc;
  DeserializationError err = deserializeJson(doc, payload, length);
  if (err) {
    Serial.println("[MQTT] Invalid command JSON ignored.");
    return;
  }

  const char* cmdId = doc["command_id"] | "";
  const char* cmdType = doc["command_type"] | "";

  if (strcmp(cmdType, "EMERGENCY_SHUTDOWN") == 0) {
    faultLocked = true;
    safeStopPump("EMERGENCY_SHUTDOWN");
    publishAck(cmdId, "SAFE_SHUTDOWN_ENGAGED");
    publishStatus("ONLINE");
    return;
  }

  if (strcmp(cmdType, "RESET_FAULT") == 0) {
    faultLocked = false;
    activeTxId = "";
    targetLitres = 0.0f;
    publishAck(cmdId, "FAULT_CLEARED");
    publishStatus("ONLINE");
    return;
  }

  if (strcmp(cmdType, "STOP_PUMP") == 0) {
    safeStopPump("STOP_PUMP_COMMAND");
    activeTxId = "";
    targetLitres = 0.0f;
    publishAck(cmdId, "PUMP_STOPPED");
    return;
  }

  if (strcmp(cmdType, "START_PUMP") == 0) {
    if (faultLocked) {
      publishAck(cmdId, "REJECTED_FAULT_LOCKED");
      return;
    }
    const char* txId = doc["transaction_id"] | "";
    float reqLitres = doc["target_litres"] | 0.0f;
    if (strlen(txId) == 0 || reqLitres <= 0.0f) {
      publishAck(cmdId, "REJECTED_INVALID_AUTH_PAYLOAD");
      return;
    }

    float cfgPpl = doc["pulses_per_litre"] | DEFAULT_PULSES_PER_LITRE;
    if (cfgPpl > 10.0f) pulsesPerLitre = cfgPpl;
    maxDispenseSec = doc["max_duration_seconds"] | DEFAULT_MAX_DISPENSE_SEC;

    noInterrupts();
    totalPulses = 0;
    interrupts();
    lastTelemetryPulses = 0;
    activeTxId = String(txId);
    targetLitres = reqLitres;
    dispenseStartMs = millis();
    lastFlowActivityMs = millis();
    setPumpDriver(true);
    publishAck(cmdId, "PUMP_ACTIVATED");
    Serial.printf("[CMD] START_PUMP tx=%s target=%.2f L ppl=%.1f\n", txId, reqLitres, pulsesPerLitre);
    return;
  }

  if (strcmp(cmdType, "PING") == 0) {
    publishAck(cmdId, "PONG");
    publishStatus("ONLINE");
  }
}

void ensureWifi() {
  if (WiFi.status() == WL_CONNECTED) return;
  Serial.printf("[WiFi] Connecting to %s...\n", WIFI_SSID);
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  unsigned long start = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - start < 15000) {
    delay(400);
    Serial.print(".");
  }
  if (WiFi.status() == WL_CONNECTED) {
    Serial.printf("\n[WiFi] Connected IP: %s\n", WiFi.localIP().toString().c_str());
    configTime(0, 0, "pool.ntp.org", "time.nist.gov");
  } else {
    // Fail-safe: stop pump if network dropped during active dispense
    if (pumpRunning) safeStopPump("WIFI_DISCONNECTED");
  }
}

void ensureMqtt() {
  if (mqtt.connected()) return;
  // Fail-safe: never continue running pump unsupervised without broker link
  if (pumpRunning) {
    safeStopPump("MQTT_DISCONNECTED");
  }

  String lwtPayload = "{\"status\":\"OFFLINE\",\"device_id\":\"" + String(DEVICE_ID) + "\"}";
  String clientId = "pv-" + String(DEVICE_ID);

  if (mqtt.connect(
        clientId.c_str(),
        MQTT_USERNAME,
        MQTT_PASSWORD,
        topicStatus.c_str(),
        1,
        false,
        lwtPayload.c_str())) {
    mqtt.subscribe(topicCommands.c_str(), 1);
    publishStatus("ONLINE");
    Serial.println("[MQTT] Connected & subscribed: " + topicCommands);
  } else {
    Serial.printf("[MQTT] Connect failed rc=%d\n", mqtt.state());
  }
}

void setup() {
  Serial.begin(115200);
  pinMode(PUMP_DRIVER_PIN, OUTPUT);
  digitalWrite(PUMP_DRIVER_PIN, LOW); // Safe OFF on boot!
  pinMode(FLOW_SENSOR_PIN, INPUT_PULLUP);
  attachInterrupt(digitalPinToInterrupt(FLOW_SENSOR_PIN), onFlowPulse, FALLING);

  topicTelemetry = String(MQTT_TOPIC_PREFIX) + "/devices/" + DEVICE_ID + "/telemetry";
  topicCommands  = String(MQTT_TOPIC_PREFIX) + "/devices/" + DEVICE_ID + "/commands";
  topicAck       = String(MQTT_TOPIC_PREFIX) + "/devices/" + DEVICE_ID + "/ack";
  topicStatus    = String(MQTT_TOPIC_PREFIX) + "/devices/" + DEVICE_ID + "/status";

#if MQTT_USE_TLS
  // Configure your broker CA certificate before production deployment!
  netClient.setInsecure(); // REPLACE with setCACert(rootCA) for production TLS
#endif

  mqtt.setServer(MQTT_BROKER_HOST, MQTT_BROKER_PORT);
  mqtt.setBufferSize(768);
  mqtt.setCallback(onMqttCommand);

  ensureWifi();
  ensureMqtt();
}

void loop() {
  ensureWifi();
  if (WiFi.status() == WL_CONNECTED) {
    ensureMqtt();
    mqtt.loop();
  }

  unsigned long now = millis();

  // Fail-safe pump timeout & target cutoff
  if (pumpRunning) {
    noInterrupts();
    unsigned long curPulses = totalPulses;
    interrupts();
    float delivered = curPulses / pulsesPerLitre;

    if (curPulses > lastTelemetryPulses) {
      lastFlowActivityMs = now;
    }

    if (targetLitres > 0.0f && delivered >= targetLitres) {
      safeStopPump("TARGET_VOLUME_REACHED");
      activeTxId = "";
      targetLitres = 0.0f;
    } else if ((now - dispenseStartMs) > (maxDispenseSec * 1000UL)) {
      faultLocked = true;
      safeStopPump("MAX_DISPENSE_TIMEOUT");
    } else if ((now - lastFlowActivityMs) > NO_FLOW_CUTOFF_MS) {
      faultLocked = true;
      safeStopPump("NO_FLOW_DETECTED");
    }
  }

  if (now - lastTelemetryMs >= TELEMETRY_INTERVAL_MS) {
    unsigned long dtMs = now - lastTelemetryMs;
    lastTelemetryMs = now;
    noInterrupts();
    unsigned long curPulses = totalPulses;
    interrupts();
    unsigned long delta = (curPulses >= lastTelemetryPulses) ? (curPulses - lastTelemetryPulses) : 0;
    lastTelemetryPulses = curPulses;

    float delivered = curPulses / pulsesPerLitre;
    float dtMin = dtMs / 60000.0f;
    float flowLpm = dtMin > 0.0f ? ((delta / pulsesPerLitre) / dtMin) : 0.0f;

    if (mqtt.connected() && (pumpRunning || delta > 0)) {
      publishTelemetry(curPulses, delivered, flowLpm, "OK");
    }
  }

  if (now - lastHeartbeatMs >= HEARTBEAT_INTERVAL_MS) {
    lastHeartbeatMs = now;
    if (mqtt.connected()) {
      publishStatus("ONLINE");
    }
  }
}

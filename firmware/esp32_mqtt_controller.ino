/*
 * ProofVend 2.0 — ESP32 MQTT Controller + Heartbeat + Command ACK + Safe Shutdown
 *
 * Requires libraries:
 *   - PubSubClient (MQTT)
 *   - ArduinoJson
 *
 * Hardware Calibration Notice:
 *   NOT YET BENCH-TESTED ON PHYSICAL HARDWARE. Calibrate PULSES_PER_LITRE using
 *   a known 1L / 2L measuring vessel and use a voltage divider on YF-S201 signal.
 */

#include <WiFi.h>
#include <PubSubClient.h>

const char* WIFI_SSID     = "YOUR_WIFI_SSID";
const char* WIFI_PASSWORD = "YOUR_WIFI_PASSWORD";
const char* MQTT_HOST     = "YOUR_MQTT_BROKER_HOST";
const int   MQTT_PORT     = 1883; // Use 8883 with WiFiClientSecure for TLS
const char* MQTT_USER     = "YOUR_MQTT_USER";
const char* MQTT_PASS     = "YOUR_MQTT_PASSWORD";
const char* DEVICE_UID    = "ESP32-HW-01";
const char* TOPIC_PREFIX  = "proofvend";

const int FLOW_PIN  = 27;
const int PUMP_PIN  = 26;
const float PULSES_PER_LITRE = 450.0f;

WiFiClient espClient;
PubSubClient mqtt(espClient);

volatile unsigned long totalPulses = 0;
unsigned long lastPulses = 0;
unsigned long lastTelemetryMs = 0;
unsigned long lastHeartbeatMs = 0;
bool pumpRunning = false;
bool faultLocked = false;

void IRAM_ATTR onPulse() {
  totalPulses++;
}

void publishAck(const char* cmdId, const char* msg) {
  String topic = String(TOPIC_PREFIX) + "/devices/" + DEVICE_UID + "/ack";
  String body = "{\"command_id\":\"" + String(cmdId) + "\",\"ack_message\":\"" + String(msg) + "\"}";
  mqtt.publish(topic.c_str(), body.c_str());
}

void handleCommand(char* topic, byte* payload, unsigned int length) {
  String cmd;
  for (unsigned int i = 0; i < length; i++) cmd += (char)payload[i];
  Serial.println("[MQTT CMD] " + cmd);

  if (cmd.indexOf("EMERGENCY_SHUTDOWN") >= 0) {
    pumpRunning = false;
    faultLocked = true;
    digitalWrite(PUMP_PIN, LOW);
    publishAck("last", "SAFE_SHUTDOWN_ENGAGED");
  } else if (cmd.indexOf("START_PUMP") >= 0 && !faultLocked) {
    pumpRunning = true;
    totalPulses = 0;
    lastPulses = 0;
    digitalWrite(PUMP_PIN, HIGH);
    publishAck("last", "PUMP_STARTED");
  } else if (cmd.indexOf("STOP_PUMP") >= 0) {
    pumpRunning = false;
    digitalWrite(PUMP_PIN, LOW);
    publishAck("last", "PUMP_STOPPED");
  } else if (cmd.indexOf("RESET_FAULT") >= 0) {
    faultLocked = false;
    publishAck("last", "FAULT_CLEARED");
  }
}

void ensureMqtt() {
  while (!mqtt.connected()) {
    String cid = String("pv-") + DEVICE_UID;
    if (mqtt.connect(cid.c_str(), MQTT_USER, MQTT_PASS)) {
      String cmdTopic = String(TOPIC_PREFIX) + "/devices/" + DEVICE_UID + "/command";
      mqtt.subscribe(cmdTopic.c_str(), 1);
      Serial.println("[MQTT] Connected & subscribed to " + cmdTopic);
    } else {
      delay(2000);
    }
  }
}

void setup() {
  Serial.begin(115200);
  pinMode(FLOW_PIN, INPUT_PULLUP);
  pinMode(PUMP_PIN, OUTPUT);
  digitalWrite(PUMP_PIN, LOW);
  attachInterrupt(digitalPinToInterrupt(FLOW_PIN), onPulse, FALLING);

  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  while (WiFi.status() != WL_CONNECTED) delay(500);

  mqtt.setServer(MQTT_HOST, MQTT_PORT);
  mqtt.setCallback(handleCommand);
}

void loop() {
  if (!mqtt.connected()) ensureMqtt();
  mqtt.loop();

  unsigned long now = millis();
  if (now - lastHeartbeatMs >= 10000) {
    lastHeartbeatMs = now;
    String hbTopic = String(TOPIC_PREFIX) + "/devices/" + DEVICE_UID + "/heartbeat";
    String hb = "{\"rssi_dbm\":" + String(WiFi.RSSI()) + ",\"pump_status\":\"" +
                (faultLocked ? "SAFE_SHUTDOWN" : (pumpRunning ? "RUNNING" : "IDLE")) + "\"}";
    mqtt.publish(hbTopic.c_str(), hb.c_str());
  }

  if (now - lastTelemetryMs >= 1000) {
    lastTelemetryMs = now;
    noInterrupts();
    unsigned long cur = totalPulses;
    interrupts();
    unsigned long delta = cur - lastPulses;
    lastPulses = cur;
    float delivered = cur / PULSES_PER_LITRE;
    float flowLpm = (delta / PULSES_PER_LITRE) * 60.0f;

    String tTopic = String(TOPIC_PREFIX) + "/devices/" + DEVICE_UID + "/telemetry";
    String body = "{\"pulse_count\":" + String(cur) +
                  ",\"flow_rate_lpm\":" + String(flowLpm, 3) +
                  ",\"delivered_litres\":" + String(delivered, 3) +
                  ",\"pump_status\":\"" + (faultLocked ? "SAFE_SHUTDOWN" : (pumpRunning ? "RUNNING" : "IDLE")) + "\"" +
                  ",\"sensor_status\":\"OK\"}";
    mqtt.publish(tTopic.c_str(), body.c_str());
  }
}

/*
 * ProofVend 2.0 — Wokwi ESP32 Simulation Sketch
 * Simulates a YF-S201 Hall-effect flow sensor using potentiometer (GPIO34),
 * pump relay LED (GPIO26), fault lock LED (GPIO25), and fault inject button (GPIO32).
 */

const int PIN_FLOW_POT = 34;
const int PIN_PUMP_LED = 26;
const int PIN_FAULT_LED = 25;
const int PIN_FAULT_BTN = 32;

const float PULSES_PER_LITRE = 450.0f;
unsigned long pulseCount = 0;
float deliveredLitres = 0.0f;
bool pumpRunning = true;
bool faultLocked = false;
unsigned long lastTick = 0;

void setup() {
  Serial.begin(115200);
  pinMode(PIN_PUMP_LED, OUTPUT);
  pinMode(PIN_FAULT_LED, OUTPUT);
  pinMode(PIN_FAULT_BTN, INPUT_PULLUP);
  digitalWrite(PIN_PUMP_LED, HIGH);
  digitalWrite(PIN_FAULT_LED, LOW);
  Serial.println("[WOKWI] ProofVend 2.0 simulator ready (is_simulated=true).");
}

void loop() {
  if (digitalRead(PIN_FAULT_BTN) == LOW && !faultLocked) {
    faultLocked = true;
    pumpRunning = false;
    digitalWrite(PIN_PUMP_LED, LOW);
    digitalWrite(PIN_FAULT_LED, HIGH);
    Serial.println("{\"event\":\"fault\",\"fault_code\":\"FLOW_SENSOR_DISCONNECTED\",\"safe_shutdown\":true,\"is_simulated\":true}");
  }

  unsigned long now = millis();
  if (now - lastTick >= 1000) {
    lastTick = now;
    if (pumpRunning && !faultLocked) {
      int raw = analogRead(PIN_FLOW_POT); // 0..4095
      float flowLpm = (raw / 4095.0f) * 8.0f;
      float stepLitres = flowLpm / 60.0f;
      deliveredLitres += stepLitres;
      pulseCount = (unsigned long)(deliveredLitres * PULSES_PER_LITRE);
      Serial.printf(
        "{\"pulse_count\":%lu,\"flow_rate_lpm\":%.3f,\"delivered_litres\":%.3f,\"pump_status\":\"RUNNING\",\"sensor_status\":\"OK\",\"is_simulated\":true}\n",
        pulseCount, flowLpm, deliveredLitres
      );
    } else {
      Serial.printf(
        "{\"pulse_count\":%lu,\"flow_rate_lpm\":0.000,\"delivered_litres\":%.3f,\"pump_status\":\"SAFE_SHUTDOWN\",\"sensor_status\":\"FAULT\",\"is_simulated\":true}\n",
        pulseCount, deliveredLitres
      );
    }
  }
}

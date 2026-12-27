# ProofVend 2.0 — ESP32 Firmware & Calibration Guide

> **Honesty & Safety Notice:** This firmware has **not yet been bench-tested on physical ESP32 hardware** in this workspace. Do not connect water pumps or solenoids directly to an ESP32 GPIO pin — always use an appropriately rated external driver (relay module or logic-level MOSFET with flyback diode) and a separate power supply sized for your pump.

## 1. Files
- `proofvend_esp32/proofvend_esp32.ino` — Main Arduino C++ firmware (Wi-Fi, MQTT, LWT, interrupt pulse counter, command ACK, fail-safe cutoff).
- `proofvend_esp32/config.example.h` — Template configuration (copy to `config.h` and fill real values; never commit `config.h`).

## 2. Arduino IDE Setup
1. Install the **ESP32 by Espressif Systems** board package.
2. Install libraries: **PubSubClient** and **ArduinoJson**.
3. Copy `config.example.h` → `config.h`.
4. Fill in `WIFI_SSID`, `WIFI_PASSWORD`, `MQTT_BROKER_HOST`, `MQTT_USERNAME`, `MQTT_PASSWORD`, `DEVICE_ID`, `MACHINE_ID`, and `DEVICE_API_KEY` (must match the device registered via `POST /api/devices/register`).
5. For production TLS (`MQTT_USE_TLS true`), replace `netClient.setInsecure()` with `netClient.setCACert(BROKER_ROOT_CA)`.

## 3. MQTT Topic Contract
| Topic | Direction | Purpose |
| --- | --- | --- |
| `proofvend/devices/{device_id}/telemetry` | Device → Backend | Pulse count, calibrated litres, flow rate, pump/sensor status |
| `proofvend/devices/{device_id}/commands` | Backend → Device | `START_PUMP`, `STOP_PUMP`, `EMERGENCY_SHUTDOWN`, `RESET_FAULT`, `PING` |
| `proofvend/devices/{device_id}/ack` | Device → Backend | Command acknowledgement (`command_id`, `ack_message`) |
| `proofvend/devices/{device_id}/status` | Device → Backend | Periodic heartbeat (`ONLINE`) and MQTT LWT (`OFFLINE`) |

## 4. Flow Sensor Calibration Procedure (Required!)
Never assume a universal `pulses_per_litre` constant — flow meters vary significantly by batch, tubing, and pressure.

1. Set `DEFAULT_PULSES_PER_LITRE` to your sensor datasheet's starting estimate.
2. Run water into a **calibrated measuring jug** (e.g., exactly **1.000 L** or **2.000 L**).
3. Record the total `pulse_count` printed on Serial / telemetry for that run.
4. Compute:
   ```
   pulses_per_litre = total_pulses / actual_measured_litres
   ```
5. Repeat 3 times and average the result.
6. Update both `DEFAULT_PULSES_PER_LITRE` in `config.h` **and** the machine's `pulses_per_litre` field in the Operator Console (`PATCH /api/machines/{id}`).

## 5. Signal Safety Note
If your Hall-effect flow sensor is powered at 5 V and outputs a 5 V pulse signal, pass its signal output through a voltage divider (to keep peak voltage ≤ 3.3 V) before connecting it to an ESP32 GPIO input. Exact resistor/component choices depend on your specific sensor model and datasheet.

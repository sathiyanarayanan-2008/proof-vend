/*
 * ProofVend 2.0 — ESP32 Firmware Configuration Template
 * Copy this file to `config.h` and fill in your real credentials.
 * NEVER commit `config.h` with real passwords or device API keys to Git!
 */

#ifndef PROOFVEND_CONFIG_H
#define PROOFVEND_CONFIG_H

// Wi-Fi Credentials
#define WIFI_SSID           "YOUR_WIFI_SSID"
#define WIFI_PASSWORD       "YOUR_WIFI_PASSWORD"

// MQTT Broker Configuration (TLS port 8883 recommended in production)
#define MQTT_BROKER_HOST    "YOUR_MQTT_BROKER_HOST"
#define MQTT_BROKER_PORT    1883
#define MQTT_USE_TLS        false
#define MQTT_USERNAME       "YOUR_MQTT_USERNAME"
#define MQTT_PASSWORD       "YOUR_MQTT_PASSWORD"
#define MQTT_TOPIC_PREFIX   "proofvend"

// Device Identity & Authentication (must match registered DB device!)
#define DEVICE_ID           "ESP32-HW-01"
#define MACHINE_ID          "PV-HW01"
#define DEVICE_API_KEY      "REPLACE_WITH_REGISTERED_DEVICE_API_KEY"
#define FIRMWARE_VERSION    "v2.6.0-mqtt"

// Hardware Pins (adjust strictly to match your actual external driver board!)
// ELECTRICAL SAFETY: NEVER connect a pump directly to an ESP32 GPIO pin.
// Drive the pump through an appropriately rated external MOSFET / relay module
// with flyback diode protection and a dedicated pump power supply.
#define FLOW_SENSOR_PIN     27   // Use a 5V->3.3V divider if your sensor outputs 5V pulses
#define PUMP_DRIVER_PIN     26   // Logic signal to external relay/MOSFET driver ONLY

// Flow Sensor Calibration (DO NOT assume a universal constant!)
// Follow esp32_firmware/README.md to measure actual pulses per litre on your unit.
#define DEFAULT_PULSES_PER_LITRE   450.0f

// Timing & Fail-Safe Limits
#define TELEMETRY_INTERVAL_MS      1000UL
#define HEARTBEAT_INTERVAL_MS      10000UL
#define DEFAULT_MAX_DISPENSE_SEC   180UL
#define NO_FLOW_CUTOFF_MS          15000UL

#endif

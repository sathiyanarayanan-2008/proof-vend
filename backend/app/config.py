from decimal import Decimal
from functools import lru_cache
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "ProofVend 2.0 API"
    environment: str = "development"
    debug: bool = True

    # SQLite locally, PostgreSQL / Supabase compatible via SQLAlchemy URL
    database_url: str = "sqlite:///./proofvend.db"

    # Pricing in INR per litre
    default_price_per_litre: Decimal = Decimal("2.00")

    # Comma-separated list of allowed frontend origins
    cors_origins: str = (
        "http://localhost:3000,http://127.0.0.1:3000,"
        "http://localhost:5173,http://127.0.0.1:5173"
    )

    # Supabase Auth JWT
    supabase_url: str = ""
    supabase_anon_key: str = ""
    supabase_jwt_secret: str = ""
    auth_dev_mode: bool = True
    operator_dev_token: str = "pv_dev_operator_token_change_me"

    # Razorpay Test Mode (empty -> explicit DEMO_TEST_FALLBACK, never fake live charges)
    razorpay_key_id: str = ""
    razorpay_key_secret: str = ""
    razorpay_webhook_secret: str = ""

    # MQTT Broker
    mqtt_enabled: bool = False
    mqtt_broker_host: str = "localhost"
    mqtt_broker_port: int = 1883
    mqtt_username: str = ""
    mqtt_password: str = ""
    mqtt_use_tls: bool = False
    mqtt_topic_prefix: str = "proofvend"

    # Device API keys for seeding (stored hashed in DB; never returned via API)
    sim_device_api_key: str = "pv_sim_dev_key_change_me"
    hw_device_api_key: str = "pv_hw_esp32_key_change_me"
    admin_api_key: str = "pv_admin_dev_key_change_me"

    # Fault detection & pump safety thresholds
    heartbeat_timeout_seconds: int = 45
    telemetry_max_age_seconds: int = 120
    max_dispense_duration_seconds: int = 180
    max_flow_rate_lpm: Decimal = Decimal("15.000")
    min_expected_flow_lpm: Decimal = Decimal("0.400")
    empty_tank_threshold_litres: Decimal = Decimal("5.00")

    # Rate limit
    rate_limit_requests_per_minute: int = 120

    # Public web URL embedded in machine QR codes
    public_web_url: str = "http://localhost:3000"

    seed_demo_data: bool = True
    simulation_step_seconds: float = 0.55

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    @property
    def razorpay_configured(self) -> bool:
        return bool(self.razorpay_key_id.strip() and self.razorpay_key_secret.strip())

    @property
    def supabase_auth_configured(self) -> bool:
        return bool(self.supabase_jwt_secret.strip())


@lru_cache
def get_settings() -> Settings:
    return Settings()

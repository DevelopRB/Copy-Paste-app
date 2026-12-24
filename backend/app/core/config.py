from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./data/tracking.db"
    jwt_secret: str = "change-this-secret-before-production"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60 * 12
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:8000,http://127.0.0.1:8000"
    agent_offline_seconds: int = 90
    seed_on_startup: bool = True
    default_admin_username: str = "admin"
    default_admin_password: str = "ChangeMeNow!123"
    default_operator_username: str = "operator"
    default_operator_password: str = "ChangeMeNow!123"
    enrollment_key: str = ""
    nas_worker_enabled: bool = True
    nas_default_scan_interval_seconds: int = 300
    nas_default_stable_seconds: float = 2.0
    nas_username: str = ""
    nas_password: str = ""
    audit_collector_enabled: bool = True
    audit_channel: str = "ForwardedEvents"
    audit_servers: str = "publishing"
    audit_drop_dir: str = ""
    audit_match_window_seconds: int = 900

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]

    @property
    def sqlite_connect_args(self) -> dict:
        if self.database_url.startswith("sqlite"):
            return {"check_same_thread": False, "timeout": 30}
        return {}


settings = Settings()

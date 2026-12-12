from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    DATABASE_URL: str
    REDIS_URL: str
    JWT_SECRET: str
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = 60 * 24
    MOCK_URL: str
    SERVICE_TOKEN: str
    CACHE_TTL: int = 30
    LOCK_TTL: int = 30
    FRONTEND_DIR: str = "../frontend"
    LOG_LEVEL: str = "INFO"


settings = Settings()

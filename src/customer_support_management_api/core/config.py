from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    DATABASE_URL: str = ''
    TEST_DATABASE_URL: str = ''
    OTP_EXPIRY_MINUTES: int = 10
    SECRET_KEY: str = ''
    ALGORITHM : str = ''
    ACCESS_TOKEN_EXPIRE_MINUTES : int = 60
    DATABASE_POOL_SIZE: int = 20
    DATABASE_MAX_OVERFLOW: int = 20
    DATABASE_POOL_TIMEOUT: int = 30

    # Mail Settings
    MAIL_SERVER: str = "localhost"
    MAIL_PORT: int = 1025
    MAIL_FROM: str = "noreply@supportdesk.local"

    model_config = SettingsConfigDict(env_file = '.env',extra='ignore')

settings = Settings()    
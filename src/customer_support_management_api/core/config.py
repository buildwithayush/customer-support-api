from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    DATABASE_URL: str = ''
    OTP_EXPIRY_MINUTES:int = 0

    model_config = SettingsConfigDict(env_file = '.env',extra='ignore')

settings = Settings()    
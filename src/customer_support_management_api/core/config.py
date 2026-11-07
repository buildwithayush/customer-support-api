from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    DATABASE_URL: str = ''
    OTP_EXPIRY_MINUTES:int = 0
    
    # Mail Settings
    MAIL_SERVER: str = "localhost"
    MAIL_PORT: int = 1025
    MAIL_FROM: str = "noreply@supportdesk.local"

    model_config = SettingsConfigDict(env_file = '.env',extra='ignore')

settings = Settings()    
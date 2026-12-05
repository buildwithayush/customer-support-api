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

    # MinIO S3 Settings
    STORAGE_ENDPOINT: str = "minio:9000"
    STORAGE_PUBLIC_URL: str = "http://localhost:9000"
    STORAGE_ACCESS_KEY: str = "minioadmin"
    STORAGE_SECRET_KEY: str = "miniopassword"
    STORAGE_BUCKET_NAME: str = "ticket-attachments"
    STORAGE_TEST_BUCKET_NAME: str = "ticket-attachments-test"
    STORAGE_SECURE: bool = False
    STORAGE_REGION: str = "ap-south-1"

    model_config = SettingsConfigDict(env_file = '.env',extra='ignore')

settings = Settings()    
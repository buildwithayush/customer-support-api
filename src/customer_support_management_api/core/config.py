from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    DATABASE_URL: str = ''
    TEST_DATABASE_URL: str = ''
    OTP_EXPIRY_MINUTES: int = 10
    SECRET_KEY: str = ''
    ALGORITHM : str = ''
    ACCESS_TOKEN_EXPIRE_MINUTES : int = 60
    DATABASE_POOL_SIZE: int = 5
    DATABASE_MAX_OVERFLOW: int = 5
    DATABASE_POOL_TIMEOUT: int = 30

    # Mail Settings
    MAIL_SERVER: str = "localhost"
    MAIL_PORT: int = 1025
    MAIL_FROM: str = "hii_from_ayush@gmail.com"

    # Email Provider Switch: "smtp" (local/Mailpit/test) | "brevo" (prod)
    EMAIL_PROVIDER: str = "smtp"

    # Brevo HTTP API (only required when EMAIL_PROVIDER="brevo")
    BREVO_API_KEY: str | None = None
    EMAIL_FROM_NAME: str = "Support Desk"
    BREVO_API_URL: str= "https://api.brevo.com/v3/smtp/email"

    # MinIO S3 Settings
    STORAGE_ENDPOINT: str = "minio:9000"
    STORAGE_PUBLIC_URL: str = "http://localhost:9000"
    STORAGE_ACCESS_KEY: str = "minioadmin"
    STORAGE_SECRET_KEY: str = "miniopassword"
    STORAGE_BUCKET_NAME: str = "ticket-attachments"
    STORAGE_TEST_BUCKET_NAME: str = "ticket-attachments-test"
    STORAGE_SECURE: bool = False
    STORAGE_REGION: str = "ap-south-1"

    LOAD_TEST_PASSWORD: str = "LoadTestPass@123"
    LOAD_DOMAIN: str = "@loadtest.dev"

    CUSTOMER_COUNT: int = 30
    AGENT_COUNT: int = 10
    ADMIN_COUNT: int = 2
    INITIAL_OPEN_TICKETS: int = 15

    # Storage Provider Switch: "minio" (local/dev/test) | "supabase" (prod)
    STORAGE_PROVIDER: str = "minio"

    SUPABASE_URL: str | None = None
    SUPABASE_SERVICE_ROLE_KEY: str | None = None
    SUPABASE_STORAGE_BUCKET: str = "ticket-attachments"

    CORS_ORIGINS: str = "http://localhost:3000,http://localhost:5173"

    model_config = SettingsConfigDict(env_file = '.env',extra='ignore')

settings = Settings()    
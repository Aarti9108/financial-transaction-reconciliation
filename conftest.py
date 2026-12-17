"""Set isolated configuration before pytest imports any application module."""
import os
import secrets

os.environ.update(
    PYTHON_DOTENV_DISABLED="1",
    DATABASE_URL="sqlite://",
    JWT_SECRET_KEY=secrets.token_urlsafe(48),
    JWT_EXPIRE_MINUTES="30",
    CORS_ORIGINS="https://frontend.example.org",
)

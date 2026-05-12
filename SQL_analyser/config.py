import os
from dotenv import load_dotenv

load_dotenv()

ANTHROPIC_API_KEY: str = os.getenv("ANTHROPIC_API_KEY", "")
GCP_PROJECT_ID: str = os.getenv("GCP_PROJECT_ID", "")
GOOGLE_APPLICATION_CREDENTIALS: str = os.getenv("GOOGLE_APPLICATION_CREDENTIALS", "")
BQ_LOCATION: str = os.getenv("BQ_LOCATION", "US")
BQ_MAX_BYTES_BILLED: int = int(os.getenv("BQ_MAX_BYTES_BILLED", str(10 * 1024 ** 3)))
COST_PER_TB: float = float(os.getenv("COST_PER_TB", "6.25"))
APP_HOST: str = os.getenv("APP_HOST", "0.0.0.0")
# Render injects $PORT — always prefer it over APP_PORT
APP_PORT: int = int(os.getenv("PORT", os.getenv("APP_PORT", "8000")))
DEBUG: bool = os.getenv("DEBUG", "false").lower() == "true"

import os
from pathlib import Path
from dotenv import load_dotenv

env_path = Path(__file__).parent / ".env"
print("Looking for .env at:", env_path)
print(".env exists?", env_path.exists())

load_dotenv(dotenv_path=env_path)

print("API_EMAIL:", os.environ.get("API_EMAIL"))
print("API_PASSWORD:", os.environ.get("API_PASSWORD"))
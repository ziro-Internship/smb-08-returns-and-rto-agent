import os
import sys
from pathlib import Path

# Make "import app" work when running pytest from the repo root.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# Tests always run offline (rule-based OfflineLLM), even if .env sets LLM_MODEL.
# load_dotenv() never overwrites a variable that already exists, so this empty value wins.
# Result: tests are fast, free, and give the same answer every run.
os.environ["LLM_MODEL"] = ""

# Tests use the default shop, config/client.yaml.
os.environ["CLIENT_CONFIG"] = ""

# Tests keep everything in RAM and never touch the real database.
os.environ["DATABASE_URL"] = ""

# Tests never send traces to Langfuse.
os.environ["LANGFUSE_PUBLIC_KEY"] = ""
os.environ["LANGFUSE_SECRET_KEY"] = ""

import os

# agent.py creates its client at import time, which needs a key to be set.
# A dummy value also stops load_dotenv() from loading a real one from .env.
os.environ["OPENAI_API_KEY"] = "test-key"

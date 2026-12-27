import os
from dotenv import load_dotenv
load_dotenv()
BASE_URL = os.getenv("PROTRADER_BASE_URL", "https://protrader247.com/sport")
MATCH_CONTAINER_SELECTOR = os.getenv("PROTRADER_MATCH_CONTAINER_SELECTOR", "")
REFRESH_SECONDS = int(os.getenv("REFRESH_SECONDS", "40"))

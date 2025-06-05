import os
from dotenv import load_dotenv
import logging

logger = logging.getLogger(__name__)

load_dotenv()

BROKER_HOST = os.getenv("BROKER_HOST", "wss://mantiscluster.csail.mit.edu/ws/broker/connect")
BROKER_QUERY_PATH = os.getenv("BROKER_QUERY_PATH", "https://mantiscluster.csail.mit.edu/api/broker/")
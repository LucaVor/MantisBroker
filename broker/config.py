import os
from dotenv import load_dotenv
import logging

logger = logging.getLogger(__name__)

load_dotenv()

BROKER_HOST = os.getenv("BROKER_HOST", "http://mantiscluster.csail.mit.edu/")
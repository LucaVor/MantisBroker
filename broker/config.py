import os
from dotenv import load_dotenv
import logging

logger = logging.getLogger(__name__)

load_dotenv()


def _get_positive_int_from_env(name: str, default: int) -> int:
	"""Fetch an integer from the environment while guarding against bad inputs."""
	raw_value = os.getenv(name)

	if raw_value is None:
		return default

	try:
		value = int(raw_value)
		if value <= 0:
			raise ValueError
		return value

	except ValueError:
		logger.warning(
			"Environment variable %s must be a positive integer. Using default %s.",
			name,
			default,
		)
		return default


BROKER_HOST = os.getenv("BROKER_HOST", "wss://mantiscluster.csail.mit.edu/ws/broker/connect")
BROKER_QUERY_PATH = os.getenv("BROKER_QUERY_PATH", "https://mantiscluster.csail.mit.edu/api/broker/")

# maximum payload we will inline into a single websocket frame before chunking (bytes)
BROKER_MAX_INLINE_PAYLOAD_BYTES = _get_positive_int_from_env(
	"BROKER_MAX_INLINE_PAYLOAD_BYTES",
	512 * 1024,
)

# size of each chunk when a payload is streamed over multiple websocket frames (bytes)
BROKER_CHUNK_SIZE_BYTES = _get_positive_int_from_env(
	"BROKER_CHUNK_SIZE_BYTES",
	256 * 1024,
)
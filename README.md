# Mantis Broker CLI

A command-line tool for interacting with the Mantis Broker, which proxies Docker API requests and manages tunnels via WebSocket.

## Features

- Connect to a remote broker via WebSocket.
- Proxy Docker API requests.
- Execute commands in containers.
- Health/status checks.

## Requirements

- Python 3.8+
- Docker daemon running (for local operations)
- [pip](https://pip.pypa.io/en/stable/)

## Installation
> **Quick Start:**  
> To download and use the tool without any setup, simply run:
>
> ```bash
> pip install git+https://github.com/LucaVor/MantisBroker.git
> ```
1. Clone this repository.
2. Install dependencies:

   ```bash
   pip install -r requirements.txt
   ```

3. (Optional) Install as a CLI tool:

   ```bash
   pip install .
   ```

4. Prebuild Notebook Dockerfile

   ```bash
   mkdir -p ./notebook-context && docker build -f ./broker/notebook.Dockerfile -t mantis-notebook:latest ./notebook-context
   ```

5. For GPU utilization

   Ensure that the host has recent NVIDIA drivers and install `nvidia-container-toolkit`. Restart Docker after so the `nvidia` runtime is available. The `MantisAI Backend` will request GPU access automatically.
   ```bash
   sudo apt install -y nvidia-cuda-toolkit
   ```
   ```bash
   # Add the NVIDIA GPG key and repository
   curl -fsSL https://nvidia.github.io/libnvidia-container/gpgkey | sudo gpg --dearmor -o /usr/share/keyrings/nvidia-container-toolkit-keyring.gpg \
   && curl -s -L https://nvidia.github.io/libnvidia-container/stable/deb/nvidia-container-toolkit.list | \
      sed 's#deb https://#deb [signed-by=/usr/share/keyrings/nvidia-container-toolkit-keyring.gpg] https://#g' | \
      sudo tee /etc/apt/sources.list.d/nvidia-container-toolkit.list

   # Update your package list
   sudo apt-get update
   ```
   ```bash
   sudo apt-get install -y nvidia-container-toolkit
   ```
## Usage

```bash
# Show help
python -m broker.cli --help

# Check status
python -m broker.cli status

# Connect to broker
python -m broker.cli connect <BROKER_TOKEN> <USER_ID>

# Show config
python -m broker.cli config

# Archive a file into a container via the broker
# you may access the corresponding file in the Mantis notebook
# from /dump/<TARGET_PATH>
python -m broker.cli archive <BROKER_TOKEN> <FILE_PATH> <TARGET_PATH>
```

Or, if installed as a CLI:

```bash
brokerm connect <BROKER_TOKEN> <USER_ID>
brokerm archive <BROKER_TOKEN> <FILE_PATH> <TARGET_PATH>
```

## Configuration

Set the broker host in a `.env` file:

```
BROKER_HOST=ws://localhost:8000/ws/broker/connect/
```

### WebSocket payload chunking

Large Docker API responses are now streamed over multiple WebSocket frames to avoid the 1009 "message too big" close code. Two environment variables control the behaviour:

- `BROKER_MAX_INLINE_PAYLOAD_BYTES` – payloads smaller than this threshold are still sent inline in a single message. Defaults to `524288` (512 KiB).
- `BROKER_CHUNK_SIZE_BYTES` – chunk size used when streaming big payloads. Defaults to `262144` (256 KiB).

When chunking is active the broker emits a metadata message followed by `total_chunks` data messages that share the same `message_id`. Each data message carries raw bytes in `message['data']`. A cooperating receiver can reconstruct the original body by ordering the chunks by `chunk_index` and concatenating them. The metadata message exposes `content_length`, `chunk_size`, and a SHA-256 checksum (`checksum_sha256`) that can be used to validate the reassembled content.

## Development

- Code is in the `broker/` directory.
- Logging is enabled with `--verbose`.

## License

MIT License

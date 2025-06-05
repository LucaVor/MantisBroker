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

## Development

- Code is in the `broker/` directory.
- Logging is enabled with `--verbose`.

## License

MIT License

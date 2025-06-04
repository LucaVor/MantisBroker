import asyncio
import click
import logging
from .config import BROKER_HOST
from .tunnel_worker import connect_to_broker
from .dock import healthy

logger = logging.getLogger(__name__)

@click.group()
@click.option('--verbose', '-V', is_flag=True, help="Enable verbose logging (INFO level).")
def cli(verbose: bool):
    """Mantis Broker CLI"""
    log_level = logging.DEBUG if verbose else logging.WARNING
    logging.basicConfig(
        level=log_level,
        format='%(asctime)s [%(levelname)s] %(name)s: %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )

@cli.command()
@click.argument("broker_token", required=True, type=str)
@click.argument("user_id", required=False, type=str)
def connect(broker_token: str, user_id: str):
    """Connects to the Mantis Broker."""
    print (f"Attempting to connect to broker with token: {broker_token[:5]}... [HOST: {BROKER_HOST}]")
    asyncio.run(connect_to_broker(broker_token, user_id=user_id))

@cli.command()
def status():
    """Checks the status of the Mantis Broker."""
    print (f"Mantis Broker Host: {BROKER_HOST}")

    if healthy():
        print ("Status: Healthy")
    else:
        print ("Status: Unhealthy (use --verbose for more details from Docker check)")

@cli.command()
def config():
    """Displays the current configuration of the Mantis Broker."""
    print (f"Broker Host: {BROKER_HOST}")
    print ("Configuration is loaded from environment variables or defaults.")

@cli.command()
def help():
    """Displays this help message."""
    click.echo(cli.get_help(click.Context(cli)))

if __name__ == "__main__":
    cli()
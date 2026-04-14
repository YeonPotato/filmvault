"""Shared Rich console and printing helpers."""

from rich.console import Console

console = Console()


def info(message: str) -> None:
    console.print(message)


def success(message: str) -> None:
    console.print(f"[green]OK[/green] {message}")


def warn(message: str) -> None:
    console.print(f"[yellow]![/yellow]  {message}")


def error(message: str, hint: str | None = None) -> None:
    """Print a fatal error. Two lines minimum: cause, then next action."""
    console.print(f"[red]X[/red]  {message}")
    if hint:
        console.print(f"   [dim]Next:[/dim] {hint}")

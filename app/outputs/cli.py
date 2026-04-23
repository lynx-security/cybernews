"""CLI output formatter for terminal reports."""

from datetime import datetime
from typing import Any, Optional

from rich import box
from rich.console import Console
from rich.layout import Layout
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from app.config import settings
from app.models import RiskLevel, Story
from app.utils.logging import get_logger

logger = get_logger(__name__)


class CLIReporter:
    """Generate terminal-based reports."""

    def __init__(self):
        self.console = Console()

    def generate_report(
        self,
        top_stories: list[Story],
        immediate_attention: list[Any],
        trending_topics: list[tuple],
        recurring_cves: list[tuple],
        exploitable: list[dict],
        stats: dict,
    ) -> None:
        """Print formatted report to terminal."""
        self.console.print()
        self.console.print(
            Panel.fit(
                "[bold red]🔴 OFFENSIVE SECURITY INTELLIGENCE DAILY BRIEFING[/bold red]",
                border_style="red",
            )
        )
        self.console.print(
            f"[dim]Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}[/dim]"
        )
        self.console.print()

        # Immediate Attention Section
        if immediate_attention:
            self._print_immediate_attention(immediate_attention)

        # Top Stories Table
        self._print_top_stories(top_stories)

        # Exploitable Vulnerabilities
        if exploitable:
            self._print_exploitable(exploitable)

        # Stats Section
        self._print_stats(stats, trending_topics, recurring_cves)

        self.console.print()

    def _print_immediate_attention(self, items: list[Any]) -> None:
        """Print immediate attention banner."""
        self.console.print(
            Panel(
                f"[bold yellow]⚠️  IMMEDIATE OPERATOR ATTENTION REQUIRED: {len(items)} items[/bold yellow]",
                border_style="yellow",
            )
        )

        for item in items[:5]:
            story = item.article if hasattr(item, 'article') else item
            self.console.print(
                f"  [bold red]▸[/bold red] [white]{story.title[:70]}...[/white]"
            )
            self.console.print(
                f"    [dim]Risk: {item.risk_level.value if hasattr(item, 'risk_level') else 'HIGH'} | "
                f"Score: {item.relevance_score if hasattr(item, 'relevance_score') else story.relevance_score} | "
                f"Source: {story.source_name}[/dim]"
            )
        self.console.print()

    def _print_top_stories(self, stories: list[Story]) -> None:
        """Print top stories table."""
        self.console.print(
            Panel(
                "[bold cyan]📰 TOP STORIES[/bold cyan]",
                border_style="cyan",
            )
        )

        for i, story in enumerate(stories[:settings.max_stories_per_day], 1):
            risk_color = self._risk_color(story.risk_level)

            # Title with rank
            self.console.print()
            self.console.print(
                f"[bold {risk_color}]{i:2}.[/bold {risk_color}] "
                f"[bold white]{story.title[:80]}[/bold white]"
            )

            # Metadata line
            tags_str = ", ".join(story.tags[:5]) if story.tags else "N/A"
            self.console.print(
                f"     [dim]Source:[/dim] [cyan]{story.source_name}[/cyan] | "
                f"[dim]Risk:[/dim] [{risk_color}]{story.risk_level.value}[/{risk_color}] | "
                f"[dim]Score:[/dim] [yellow]{story.relevance_score:.1f}[/yellow] | "
                f"[dim]Tags:[/dim] [green]{tags_str}[/green]"
            )

            # Summary
            if story.summary:
                self.console.print(
                    f"     [dim]{story.summary[:120]}...[/dim]"
                )

            # Why it matters
            if story.why_matters:
                self.console.print(
                    f"     [bold magenta]▸[/bold magenta] [italic]{story.why_matters[:100]}...[/italic]"
                )

            # URL
            self.console.print(f"     [blue][link={story.url}]{story.url[:70]}...[/link][/blue]")

        self.console.print()

    def _print_exploitable(self, exploitable: list[dict]) -> None:
        """Print exploitable vulnerabilities table."""
        self.console.print(
            Panel(
                "[bold red]💣 EXPLOITABLE VULNERABILITIES[/bold red]",
                border_style="red",
            )
        )

        table = Table(show_header=True, header_style="bold", box=box.MINIMAL)
        table.add_column("CVE/Title", style="cyan", width=50)
        table.add_column("Risk", style="yellow", width=8)
        table.add_column("Indicators", style="green", width=30)

        for item in exploitable[:10]:
            cves = ", ".join(item.get("cves", [])[:2])
            title = item["title"][:45] + "..." if len(item["title"]) > 45 else item["title"]

            indicators = item.get("exploit_indicators", [])
            ind_str = ", ".join(indicators[:3]) if indicators else "N/A"

            table.add_row(
                f"{cves}\n[dim]{title}[/dim]",
                item["risk_level"],
                ind_str,
            )

        self.console.print(table)
        self.console.print()

    def _print_stats(
        self,
        stats: dict,
        trending: list[tuple],
        cves: list[tuple],
    ) -> None:
        """Print statistics section."""
        self.console.print(
            Panel(
                "[bold green]📊 INTELLIGENCE SUMMARY[/bold green]",
                border_style="green",
            )
        )

        # Two column layout
        left = Table(show_header=False, box=None)
        left.add_column(style="bold cyan")
        left.add_column()

        left.add_row("Total Stories:", str(stats.get("total_stories", 0)))
        left.add_row("Date:", stats.get("date", "N/A")[:10])

        # Risk distribution
        risk_dist = stats.get("by_risk_level", {})
        if risk_dist:
            left.add_row("Risk Distribution:", "")
            for level, count in sorted(risk_dist.items()):
                left.add_row(f"  {level}:", str(count))

        right = Table(show_header=False, box=None)
        right.add_column(style="bold cyan")
        right.add_column()

        # Trending topics
        if trending:
            right.add_row("Trending Topics (30d):", "")
            for topic, count in trending[:8]:
                bar = "█" * min(count, 10)
                right.add_row(f"  {topic}:", f"{bar} {count}")

        # Recurring CVEs
        if cves:
            right.add_row("", "")
            right.add_row("Recurring CVEs:", "")
            for cve, count in cves[:5]:
                right.add_row(f"  {cve}:", f"{count} mentions")

        self.console.print(left)
        self.console.print()
        self.console.print(right)
        self.console.print()

    def _risk_color(self, level: RiskLevel) -> str:
        """Get color for risk level."""
        colors = {
            RiskLevel.CRITICAL: "red",
            RiskLevel.HIGH: "orange3",
            RiskLevel.MEDIUM: "yellow",
            RiskLevel.LOW: "green",
            RiskLevel.INFO: "blue",
        }
        return colors.get(level, "white")

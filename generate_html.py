#!/usr/bin/env python3
"""Build the GitHub Pages-ready static site from JSON output."""

from app.outputs.site_output import SiteOutput


def main() -> None:
    site_output = SiteOutput()
    site_output.build()
    print(f"HTML report generated: {site_output.site_dir / 'index.html'}")


if __name__ == "__main__":
    main()

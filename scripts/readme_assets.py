"""Regenerate the README previews from a real run of ``devlens analyze``.

    uv run --with pillow python scripts/readme_assets.py [owner/repo]

Writes ``docs/images/summary.png`` (the whole terminal summary), ``docs/images/demo.gif``
(the command typed, its progress, then the summary scrolling by) and ``docs/images/report.png``
and ``report.pt-BR.png`` (the top of the HTML report in both languages), and prints a short
excerpt of the JSON report for the README. The terminal is drawn with Pillow, so nothing but a
monospace font is needed (``--font`` / ``--bold-font``, Consolas by default on Windows); the page
needs Chrome or Edge (``--browser``).
"""

from __future__ import annotations

import argparse
import io
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from rich.color import Color
from rich.console import Console
from rich.style import Style
from rich.text import Text

from devlens import cli
from devlens.analyze import DEFAULT_LIMITS, analyze
from devlens.report import Report
from devlens.reports import render_html

ROOT = Path(__file__).resolve().parent.parent
IMAGES = ROOT / "docs" / "images"

COLUMNS = 100
BACKGROUND = (13, 17, 23)
FOREGROUND = (201, 209, 217)
CHROME = (22, 27, 34)
PROMPT = "$ "
#: The terminal's 16 colors (GitHub dark), used for the named colors Rich prints.
PALETTE = [
    (72, 79, 88), (255, 123, 114), (63, 185, 80), (210, 153, 34),
    (88, 166, 255), (188, 140, 255), (57, 197, 207), (177, 186, 196),
    (110, 118, 129), (255, 161, 152), (86, 211, 100), (227, 179, 65),
    (121, 192, 255), (210, 168, 255), (86, 212, 221), (240, 246, 252),
]  # fmt: skip
SPINNER = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"


class Terminal:
    def __init__(self, font: str, bold: str, size: int) -> None:
        self.regular = ImageFont.truetype(font, size)
        self.bold = ImageFont.truetype(bold, size)
        self.cell = (int(self.regular.getlength("M")), int(size * 1.35))
        self.margin = 24
        self.bar = 36

    def size(self, rows: int) -> tuple[int, int]:
        width = COLUMNS * self.cell[0] + 2 * self.margin
        return width, self.bar + rows * self.cell[1] + 2 * self.margin - 8

    def draw(self, lines: list[Text], rows: int, title: str) -> Image.Image:
        image = Image.new("RGB", self.size(rows), BACKGROUND)
        pen = ImageDraw.Draw(image)
        pen.rectangle((0, 0, image.width, self.bar), fill=CHROME)
        for i, dot in enumerate(DOTS):
            x = 18 + i * 22
            pen.ellipse((x, 12, x + 12, 24), fill=dot)
        pen.text((image.width // 2, 18), title, fill=TITLE, font=self.regular, anchor="mm")
        for row, line in enumerate(lines[:rows]):
            y = self.bar + self.margin - 8 + row * self.cell[1]
            x = self.margin
            for text, style in _runs(line):
                font = self.bold if style.bold else self.regular
                color = _rgb(style.color, FOREGROUND)
                if style.dim:
                    color = _half(color)
                if style.bgcolor is not None:
                    width = len(text) * self.cell[0]
                    pen.rectangle(
                        (x, y - 2, x + width, y + self.cell[1] - 2),
                        fill=_rgb(style.bgcolor, BACKGROUND),
                    )
                for char in text:
                    pen.text((x, y), char, fill=color, font=font)
                    x += self.cell[0]
        return image


def _runs(line: Text) -> list[tuple[str, Style]]:
    """The line split where its style changes."""
    styles = [Style.parse(str(line.style)) if line.style else Style()] * len(line.plain)
    for span in line.spans:
        style = span.style if isinstance(span.style, Style) else Style.parse(span.style)
        for i in range(span.start, min(span.end, len(styles))):
            styles[i] = styles[i] + style
    runs: list[tuple[str, Style]] = []
    for char, style in zip(line.plain, styles, strict=True):
        if runs and runs[-1][1] == style:
            runs[-1] = (runs[-1][0] + char, style)
        else:
            runs.append((char, style))
    return runs


def _rgb(color: Color | None, default: tuple[int, int, int]) -> tuple[int, int, int]:
    if color is None or color.is_default:
        return default
    if color.triplet is not None:
        return tuple(color.triplet)  # type: ignore[return-value]
    if color.number is not None and color.number < 16:
        return PALETTE[color.number]
    return tuple(color.get_truecolor())  # type: ignore[return-value]


def _summary_lines(report: object) -> list[Text]:
    """The summary exactly as ``devlens analyze`` prints it in a 100-column terminal."""
    buffer = io.StringIO()
    cli.console = Console(
        file=buffer, width=COLUMNS, force_terminal=True, color_system="256", legacy_windows=False
    )
    cli._print_summary(report)  # type: ignore[arg-type]
    return [Text.from_ansi(line) for line in buffer.getvalue().rstrip("\n").split("\n")]


def _frames(
    terminal: Terminal, command: str, steps: list[str], summary: list[Text], rows: int
) -> tuple[list[Image.Image], list[int]]:
    title = "devlens"
    frames: list[Image.Image] = []
    durations: list[int] = []

    def add(lines: list[Text], ms: int) -> None:
        frames.append(terminal.draw(lines[-rows:], rows, title))
        durations.append(ms)

    prompt = Text(PROMPT, style="bold green")
    add([prompt.copy()], 600)
    for end in range(1, len(command) + 1):
        add([prompt + Text(command[:end])], 45)
    typed = prompt + Text(command)
    add([typed], 500)
    tick = 0
    for step in steps:
        for _ in range(3):
            spinner = Text.assemble((SPINNER[tick % len(SPINNER)], "green"), f" {step}...")
            add([typed, spinner], 110)
            tick += 1
    shown = [typed]
    for start in range(0, len(summary), 3):
        shown += summary[start : start + 3]
        add(shown, 90)
    add(shown, 4000)
    return frames, durations


DOTS = ((255, 95, 86), (255, 189, 46), (39, 201, 63))
TITLE = (139, 148, 158)


def _palette() -> Image.Image:
    """Every color the terminal draws, each with a ramp to the background behind it (the
    anti-aliased edges of the letters): an adaptive palette would drop the rare ones."""
    colors: list[tuple[int, ...]] = [BACKGROUND, CHROME]
    for base, inks in (
        (BACKGROUND, [FOREGROUND, *PALETTE, *(_half(c) for c in (FOREGROUND, *PALETTE))]),
        (CHROME, [TITLE, *DOTS]),
    ):
        for ink in inks:
            colors += [
                tuple(b + (i - b) * step // 7 for b, i in zip(base, ink, strict=True))
                for step in range(1, 8)
            ]
    colors = list(dict.fromkeys(colors))[:256]
    image = Image.new("P", (1, 1))
    image.putpalette([v for c in colors for v in c] + [0, 0, 0] * (256 - len(colors)))
    return image


def _half(color: tuple[int, int, int]) -> tuple[int, int, int]:
    """A dim color: halfway to the background."""
    return tuple((c + b) // 2 for c, b in zip(color, BACKGROUND, strict=True))  # type: ignore[return-value]


def _without_names(report: Report) -> Report:
    """The previews are published: the people of the analyzed project stay out of them."""
    data = report.model_dump()
    numbers: dict[str, int] = {}
    for file in (data["history"] or {"files": []})["files"]:
        for author in file["top_authors"]:
            author["name"] = f"Author {numbers.setdefault(author['name'], len(numbers) + 1)}"
    return Report.model_validate(data)


def _screenshot(report: Report, browser: str, name: str, language: str) -> None:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        page = Path(folder) / "report.html"
        page.write_text(render_html(report), encoding="utf-8", newline="\n")
        subprocess.run(
            [
                browser,
                "--headless=new",
                "--disable-gpu",
                "--hide-scrollbars",
                f"--lang={language}",
                f"--user-data-dir={folder}/profile",
                "--window-size=1200,900",
                f"--screenshot={IMAGES / name}",
                page.as_uri(),
            ],
            check=True,
            capture_output=True,
            timeout=60,
            # Chrome on Linux ignores --lang and follows the environment.
            env={**os.environ, "LANGUAGE": language.replace("-", "_"), "LC_ALL": "C.UTF-8"},
        )
    image = Image.open(IMAGES / name).convert("RGB")
    image.quantize(256, dither=Image.Dither.NONE).save(IMAGES / name, optimize=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("source", nargs="?", default="lobsters/lobsters")
    parser.add_argument("--font", default="C:/Windows/Fonts/consola.ttf")
    parser.add_argument("--bold-font", default="C:/Windows/Fonts/consolab.ttf")
    parser.add_argument(
        "--browser", default="C:/Program Files/Google/Chrome/Application/chrome.exe"
    )
    args = parser.parse_args()

    steps: list[str] = []
    report = _without_names(analyze(args.source, DEFAULT_LIMITS, progress=steps.append))
    summary = _summary_lines(report)
    IMAGES.mkdir(parents=True, exist_ok=True)

    _screenshot(report, args.browser, "report.png", "en-US")
    _screenshot(report, args.browser, "report.pt-BR.png", "pt-BR")
    terminal = Terminal(args.font, args.bold_font, 15)
    command = f"devlens analyze {args.source}"
    full = [Text(PROMPT, style="bold green") + Text(command), *summary]
    image = terminal.draw(full, len(full), "devlens")
    image.save(IMAGES / "summary.png", optimize=True)

    small = Terminal(args.font, args.bold_font, 13)
    frames, durations = _frames(small, command, steps, summary, rows=34)
    reference = _palette()
    palette = [f.quantize(palette=reference, dither=Image.Dither.NONE) for f in frames]
    palette[0].save(
        IMAGES / "demo.gif",
        save_all=True,
        append_images=palette[1:],
        duration=durations,
        loop=0,
        optimize=True,
    )

    data = json.loads(report.model_dump_json())
    entry = next(f for f in data["files"] if f.get("functions"))
    excerpt = {
        "files": [{**entry, "functions": entry["functions"][:1]}],
        "graph": {
            "edges": data["graph"]["edges"][:1],
            "external": data["graph"]["external"][:1],
        },
        # The file whose change reaches the most others (D-066).
        "architecture": {
            "files": sorted(
                data["architecture"]["files"], key=lambda m: (-m["dependents"], m["path"])
            )[:1],
        },
    }
    sys.stdout.write(json.dumps(excerpt, indent=2, ensure_ascii=False) + "\n")
    for name in ("summary.png", "demo.gif", "report.png", "report.pt-BR.png"):
        print(f"{name}: {(IMAGES / name).stat().st_size // 1024} KB", file=sys.stderr)


if __name__ == "__main__":
    main()

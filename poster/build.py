"""Inline the screenshots into the poster template and render it to PDF.

The poster must be a single self-contained file (the gallery only ever sees
poster.pdf), so the screenshots are embedded as data: URIs rather than linked.
"""

import base64
import pathlib
import shutil
import subprocess
import time

HERE = pathlib.Path(__file__).parent
SHOTS = HERE / "shots"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

IMAGES = {
    "__IMG_REPORT__": "report.png",
    "__IMG_PREFS__": "prefs.png",
    "__IMG_FORUM__": "forum.png",
    "__IMG_MESSAGES__": "messages.png",
}


def data_uri(path: pathlib.Path) -> str:
    return "data:image/png;base64," + base64.b64encode(path.read_bytes()).decode()


def main() -> None:
    html = (HERE / "poster.template.html").read_text()
    for token, filename in IMAGES.items():
        html = html.replace(token, data_uri(SHOTS / filename))

    out_html = HERE / "poster.html"
    out_html.write_text(html)
    print(f"wrote {out_html} ({out_html.stat().st_size / 1e6:.1f} MB)")

    profile = HERE / ".chrome-profile"
    pdf = HERE / "poster.pdf"
    pdf.unlink(missing_ok=True)

    # Headless Chrome writes the PDF and then lingers instead of exiting, so the
    # run is bounded and the result is judged by the file, not the exit code.
    proc = subprocess.Popen(
        [
            CHROME,
            "--headless",
            "--disable-gpu",
            "--no-pdf-header-footer",
            f"--user-data-dir={profile}",
            f"--print-to-pdf={pdf}",
            out_html.as_uri(),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        if pdf.exists() and pdf.stat().st_size > 0:
            time.sleep(1)  # let the write settle
            break
        if proc.poll() is not None:
            break
        time.sleep(1)
    proc.terminate()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
    shutil.rmtree(profile, ignore_errors=True)

    if not pdf.exists():
        raise SystemExit("Chrome did not produce poster.pdf")
    print(f"wrote {pdf} ({pdf.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()

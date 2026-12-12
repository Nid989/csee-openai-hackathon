"""Felix, Pip and Clippy go through the same workflow: same cards, same answers, same result.

    (cd app && npx vite build --outDir /tmp/pet-dist --emptyOutDir)
    uv run python -m demo.check_pets /tmp/pet-dist [screenshot dir]

Plays the scripted outreach demo in stage mode (no brain, no model calls) once per pet, and once
more while the pet is swapped at every card. Any difference between the pets is a failure.
"""

import sys
import tempfile
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
PETS = {"felix": "Felix", "pip": "Pip", "clippy": "Clippy"}
# every card that waits for the human, in the order the workflow shows them
ANSWERS = ["Do it", "Start", "Jan Weber · Kontor AG", "Save rule"]


def walk(page: Page, url: str, pet: str, shots: Path, swap: bool = False) -> dict:
    """One run of the workflow. Returns what the human saw, without the pet itself."""
    page.goto(f"{url}?mode=stage&pet={pet}")
    seat = page.locator(".pet-seat .pets-sprite")
    cards, names = [], list(PETS)
    for n, answer in enumerate(ANSWERS):
        button = page.locator("button:not(.ctl)").filter(has_text=answer).or_(
            page.locator(f'button[aria-label="{answer}"]')).first
        button.wait_for(timeout=60_000)
        if swap:
            pet = names[(n + 1) % len(names)]
            page.locator("button.ctl", has_text=PETS[pet]).click()
        assert PETS[pet] in (seat.get_attribute("aria-label") or ""), f"{pet} is not shown"
        cards.append(page.locator(".panel").first.inner_text())
        page.screenshot(path=shots / f"{'swap' if swap else pet}-{n + 1}.png")
        button.click()
    done = page.locator(".did").first
    done.wait_for(timeout=120_000)
    assert PETS[pet] in (seat.get_attribute("aria-label") or ""), f"{pet} is gone at the end"
    page.screenshot(path=shots / f"{'swap' if swap else pet}-done.png")
    return {"cards": cards, "done": done.inner_text()}


def main(dist: Path, shots: Path) -> int:
    shots.mkdir(parents=True, exist_ok=True)
    url = (dist / "index.html").resolve().as_uri()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=CHROME, args=["--allow-file-access-from-files"])
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        runs = {pet: walk(page, url, pet, shots) for pet in PETS}
        runs["swapped at every card"] = walk(page, url, "felix", shots, swap=True)
        browser.close()
    failed = len(errors)
    for error in errors:
        print("FAIL  page error:", error)
    for name, run in runs.items():
        same = run == runs["felix"]
        failed += not same
        print("ok   " if same else "FAIL ", name)
        if not same:
            print("      got", run, "\n      not", runs["felix"])
    print("\nresult:", runs["felix"]["done"].replace("\n", " | "))
    print(f"{failed} failed" if failed else "all passed", f"(screenshots in {shots})")
    return bool(failed)


if __name__ == "__main__":
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(tempfile.mkdtemp())
    sys.exit(main(Path(sys.argv[1]), out))

"""How far ahead is the forecast right? Held-out open cases vs. what the recruiter did (T0030).

    uv run python -m evals.forecast          # about 45 cheap calls; LLM_CACHE=on replays them

Every open case is forecast at every point (after 0, 1, 2... steps). "h ahead" = the h-th next step
is the right action; a missing step counts as wrong. Baseline = code only: the most common
continuation in past cases from the same channel, what a step miner without reading can do.
"""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor

from brain.forecast import Case, load, predict


def baseline(case: Case, done: list[str], past: list[Case]) -> list[str]:
    n = len(done)
    rest = Counter(
        tuple(c.steps[n:]) for c in past if c.channel == case.channel and c.steps[:n] == done
    )
    return list(rest.most_common(1)[0][0]) if rest else []


def main() -> None:
    past, cases = load("past_cases"), load("open_cases")
    points = [(c, k) for c in cases for k in range(len(c.steps))]
    with ThreadPoolExecutor(8) as pool:
        got = list(pool.map(lambda p: predict(p[0], p[0].steps[: p[1]], past), points))

    runs = {
        "forecast": [[s.action for s in f.steps] for f in got],
        "baseline": [baseline(c, c.steps[:k], past) for c, k in points],
    }
    print(f"{len(cases)} cases, {len(points)} points\n")
    print(f"{'':10}" + "".join(f"{h} ahead".rjust(13) for h in range(1, 6)) + "   whole case")
    for name, preds in runs.items():
        line = f"{name:10}"
        for h in range(5):
            due = [(p, c.steps[k:]) for p, (c, k) in zip(preds, points, strict=True)
                   if len(c.steps) - k > h]
            hits = sum(len(p) > h and p[h] == truth[h] for p, truth in due)
            line += f"{hits}/{len(due)} {hits / len(due):.0%}".rjust(13)
        start = [p == c.steps for p, (c, k) in zip(preds, points, strict=True) if k == 0]
        print(line + f"   {sum(start)}/{len(start)}")

    shown = [(a, t) for p, (c, k) in zip(runs["forecast"], points, strict=True)
             for a, t in zip(p, [*c.steps[k:], *[None] * 6], strict=False)]
    print(f"\nOf the {len(shown)} steps shown, {sum(a == t for a, t in shown)} were right.")
    print("\nNot the whole rest:")
    for (c, k), p in zip(points, runs["forecast"], strict=True):
        rest = c.steps[k:]
        if p != rest:
            kind = "stopped early" if p == rest[: len(p)] else "WRONG"
            print(f"  {c.id} after {k}, {kind}: predicted {p}, did {rest}")
    withheld = [f"{f.case_id}: {f.draft_problem}" for f in got if f.draft_problem]
    print(f"\nDrafts withheld by the guard: {len(withheld)}", *withheld, sep="\n  ")


if __name__ == "__main__":
    main()

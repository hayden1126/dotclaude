"""One reading round of the setup improver (skills/improver/SKILL.md): what its agents read, and
what they cost.

  improver_round.py bundle --since DATE --out DIR [--state DIR]
  improver_round.py cost AGENT_OUTPUT_FILE...

`bundle` writes a folder per reader (READERS) of the flagged excerpts since DATE, and counts.md:
how often each thing happened. Everything in it comes from the reading half of the collector's
split (hooks/improver_collect.py); the held-back half's file is never opened, and the counts leave
its sessions out. The person's own pushback goes in whole; of any other kind, the newest excerpt
of each of PER_KIND sessions. Session ids become labels (S001), so a reader can tell sessions
apart and nothing here points it to a transcript; only its brief keeps it from searching for one.
The excerpts end at the collector's last run, which it names. DIR is new or empty, and never in a
git work tree: the excerpts are private.

`cost` prices agents at PRICES from the output file each spawn names. A model it has no price for
is an error, never $0.

Stdlib only. Exit 0; 1 when it refuses or fails; 2 on bad usage."""
import argparse
import collections
import concurrent.futures
import datetime
import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "hooks"))
import improver_collect as ic  # noqa: E402

PER_KIND = 30
FILE_MAX = 50_000  # bytes: one Read call returns it whole
JOBS = 4
READERS = {  # a kind goes to the first reader whose pattern matches it
    "pushback": re.compile(r"you:|maybe-correction$"),
    "guards": re.compile(r"refused:(?:ask-check|overwrite-guard|excluded-guard|long-runs|practices:.*)$"),
    "rest": re.compile(r""),
}
WHOLE = ("pushback",)
UUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
PART = re.compile(r"[0-9a-f]{8}-[0-9a-f-]*|[0-9a-f-]*-[0-9a-f]{12}")  # one cut at either end
SHAPED = re.compile(r"(?!\d{8}-\d{4}-)[0-9a-f]{8}-[0-9a-f]{4}-")  # no date, sha or 20261223-1405-x
HEAD = re.compile(r"^[0-9a-f]{4,12}")
TAIL = re.compile(r"[0-9a-f]{4,7}(?=$| \[\.\.\.\d+ more chars\])")

# Dollars per million tokens: input, 5-minute cache write, 1-hour cache write, cache read, output.
# platform.claude.com/docs/en/about-claude/pricing, read 2026-12-23.
PRICES = {
    "claude-fable-5-2": (8, 10, 16, 0.20, 40),
    "claude-opus-5-6": (4, 5, 8, 0.20, 20),
    "claude-opus-5-5": (4, 5, 8, 0.20, 20),
    "claude-sonnet-5-6": (2, 2.50, 4, 0.10, 10),
    "claude-sonnet-5-5": (2, 2.50, 4, 0.10, 10),
}
FAST = 2  # fast mode's price, times the standard one


def reader_of(kind):
    return next(name for name, pattern in READERS.items() if pattern.match(kind))


def sample(excerpts, whole):
    """The excerpts of one kind a reader gets, oldest first."""
    if whole:
        return excerpts
    newest = {}
    for x in reversed(excerpts):
        newest.setdefault(x["session"], x)
    return sorted(list(newest.values())[:PER_KIND], key=lambda x: x["at"])


def hider(labels, known):
    """A function that takes the session ids out of a text: whole ones, the 8-character form the
    tools here print, and what is left of one where an excerpt was cut. known: every session id
    there is, since a short piece can only be told from other hex by comparing."""
    short = {sid[:8]: labels.get(sid, "<id>") for sid in known if UUID.fullmatch(sid)}
    ends = {**short, **{sid[-12:]: "<id>" for sid in known if UUID.fullmatch(sid)}}
    either = re.compile("|".join(ends) or r"(?!)")

    def hide(text):
        text = UUID.sub(lambda m: labels.get(m[0], "<id>"), text)
        text = PART.sub(lambda m: "<id>" if SHAPED.match(m[0]) or any(m[0] in s for s in known)
                        else m[0], text)
        text = either.sub(lambda m: ends[m[0]], text)
        text = TAIL.sub(lambda m: "<id>" if any(s.startswith(m[0]) for s in short) else m[0], text)
        return HEAD.sub(lambda m: "<id>" if any(s.endswith(m[0]) for s in known) else m[0], text)
    return hide


def entry(x, labels, hide):
    text = hide(x["text"])
    quoted = "\n".join(f"| {line}" for line in text.splitlines())
    return f"### {labels[x['session']]} {x['at']} {x['kind']}\n{quoted}\n\n"


def pages(entries):
    """entries joined into texts of at most FILE_MAX bytes, none of them cut."""
    page, size = [], 0
    for e in entries:
        n = len(e.encode(errors="replace"))
        if page and size + n > FILE_MAX:
            yield "".join(page)
            page, size = [], 0
        page.append(e)
        size += n
    yield "".join(page)


def reading_rows(state, since):
    """The counts of the reading half's sessions, from their transcripts."""
    salt = ic.salt_of(state)
    start = datetime.datetime.fromisoformat(f"{since}T00:00:00+00:00").timestamp()
    paths = ic.transcripts(start)
    with concurrent.futures.ProcessPoolExecutor(max_workers=JOBS) as pool:
        scans = list(pool.map(ic.scan, paths, [since] * len(paths)))
    return [r for s in scans if s and "lost" not in s for r in s["rows"]
            if ic.half_of(salt, r["work"]) == "reading"]


def bundle(args):
    covered = ic.read_state(args.state).get("covered") or 0
    until = ic.iso(covered) if covered else "an unknown time"
    # A run also saves moments from while it scanned. They wait for the next round, since
    # `mark-read` can't mark past `until`.
    excerpts = [x for x in ic.read_jsonl(args.state, "reading.jsonl")
                if x["at"][:10] >= args.since and (not covered or x["at"] <= until)]
    if not excerpts:
        raise ic.Failure(f"no excerpts since {args.since} in {args.state}, which ends at {until}: run "
                         "`improver_collect.py collect` if that is before now")
    if os.path.isdir(args.out) and os.listdir(args.out):
        raise ic.Failure(f"{args.out} isn't empty")
    out = ic.private_dir(args.out)
    kinds, labels = collections.defaultdict(list), {}
    for x in excerpts:
        kinds[x["kind"]].append(x)
        labels.setdefault(x["session"], f"S{len(labels) + 1:03}")
    known = {r["session"] for name in ("rows.jsonl", "reading.jsonl")
             for r in ic.read_jsonl(args.state, name)}
    known |= {os.path.basename(p).removesuffix(".jsonl") for p in ic.transcripts(0)}
    hide = hider(labels, known)
    for reader in READERS:
        head, entries = [], []
        for kind in sorted(k for k in kinds if reader_of(k) == reader):
            picked = sample(kinds[kind], reader in WHOLE)
            head.append(f"- {kind}: {len(picked)} of {len(kinds[kind])}\n")
            entries += [entry(x, labels, hide) for x in picked]
        folder = ic.private_dir(os.path.join(out, reader))
        texts = list(pages([f"Excerpts here, of all from {args.since} to {until}:\n{''.join(head)}\n",
                            *entries]))
        for i, text in enumerate(texts, 1):
            ic.write_file(folder, f"{i:02}.md", text)
        print(f"{reader}: {len(entries)} excerpts in {len(texts)} files, "
              f"{sum(len(t) for t in texts)} characters")
    if time.time() - covered > ic.DAY:
        print(f"the excerpts end at {until}, the collector's last run, and the counts don't: run "
              "`improver_collect.py collect` first")
    rows = reading_rows(args.state, args.since)
    sessions = len({r["session"] for r in rows})
    days = sorted(r["day"] for r in rows)
    span = f"{sessions} sessions, {days[0]} to {days[-1]}" if days else "no sessions"
    ic.write_file(out, "counts.md", f"{span}, the reading half only\n"
                  + "".join(f"{line}\n" for line in ic.metric_lines(ic.tally(rows))))
    print(f"counts.md: {span}")
    if gone := labels.keys() - {r["session"] for r in rows}:
        print(f"{len(gone)} of {len(labels)} sessions with excerpts are not in the counts (their "
              "transcripts are gone): compare no count with a number of excerpts")
    return 0


def usages(path):
    """[(model, usage)] of an agent's messages. A message is written once per block, its counts
    growing, so the largest of each counts."""
    found = {}
    with open(path, encoding="utf-8", errors="replace") as f:
        for number, line in enumerate(f):
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
            except ValueError as e:
                raise ic.Failure(f"{path}, line {number + 1} doesn't parse: is the agent still "
                                 "running?") from e
            msg = rec.get("message") if isinstance(rec, dict) else None
            if not isinstance(msg, dict) or not isinstance(msg.get("usage"), dict):
                continue
            if msg.get("model") == "<synthetic>":
                continue
            u = msg["usage"]
            split = u.get("cache_creation") if isinstance(u.get("cache_creation"), dict) else {}
            short = split.get("ephemeral_5m_input_tokens") or 0
            now = (u.get("input_tokens") or 0, short,
                   max(0, (u.get("cache_creation_input_tokens") or 0) - short),
                   u.get("cache_read_input_tokens") or 0, u.get("output_tokens") or 0)
            key = msg.get("id") or number
            before = found.get(key, (None, (0,) * 5))[1]
            rate = FAST if u.get("speed") == "fast" else 1
            found[key] = (str(msg.get("model")), tuple(map(max, before, (n * rate for n in now))))
    return list(found.values())


def cost(args):
    total = 0
    for path in args.files:
        try:
            messages = usages(path)
        except OSError as e:
            raise ic.Failure(f"can't read {path}: {e.strerror}") from e
        if not messages:
            raise ic.Failure(f"{path} holds no token counts: is it an agent's output file?")
        spent = 0
        for model, tokens in messages:
            price = PRICES.get(re.sub(r"-\d{8}$", "", model))
            if price is None:
                raise ic.Failure(f"no price for {model}: add it to PRICES from the pricing page")
            spent += sum(n * p for n, p in zip(tokens, price)) / 1e6
        total += spent
        print(f"${spent:.2f}  {len(messages)} messages  {os.path.basename(path)}")
    print(f"total ${total:.2f} at API prices")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="improver_round.py", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="verb", required=True)
    p = sub.add_parser("bundle")
    p.add_argument("--since", type=ic.day_arg, required=True)
    p.add_argument("--out", required=True, help="a new or empty private directory")
    p.add_argument("--state", default=ic.default_dir(), help="the collector's directory")
    p = sub.add_parser("cost")
    p.add_argument("files", nargs="+", metavar="AGENT_OUTPUT_FILE")
    args = ap.parse_args(argv)
    try:
        return {"bundle": bundle, "cost": cost}[args.verb](args)
    except ic.Failure as e:
        print(f"{args.verb}: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())

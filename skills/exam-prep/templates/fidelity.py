#!/usr/bin/env python3
r"""Fidelity: each HTML fragment says what its Markdown notes file says, checked by script.

exam-prep template fidelity.py, baseline as of 2026-12-22; changes only via `12-retro`.
Copy it to _build/verify/fidelity.py; it needs no filling. Run from the hub root:

  python3 -I _build/verify/fidelity.py --self-test   first: exit 0 only on SELF-TEST OK
  python3 -I _build/verify/fidelity.py [secN ...]    every fragment, or the ones named; exit 0
                                                     only on FIDELITY OK

It pairs each `notes/*.md` whose first line is `# §N <title>` with `_build/frag/secN.html`, reads
both the way CONVERT.md maps one onto the other, and compares, in order:
- the text: words, numbers and symbols, markup aside (`<sub>`, `<sup>` and `<br>` are markup on
  both sides). Dropped on both sides: a `Step N:` label and a Markdown list number (the CSS draws
  them), a callout's label (`**Pitfall:**` and its `.lab`, and the `Definition` and `Key rule`
  labels a converter adds), the concise box's `**In short:**` heading (the fragment's
  `div.concise` has none), `{#id}` anchors, link targets, citations (compared on their own) and
  figures (the notes' FIG markers, the fragment's `<figure>`). The first word after a callout's
  label is compared in lower case, so a capital there is no change. Math meets on one form: `\le`
  and `<=` are both ≤ (and the like), `\(n^2\)` and a plain `n^2` give the same tokens, `−` is
  `-`, a curly quote is straight;
- the headings: level, id and text (`#` is the `<h2>`, `##` an `<h3>`, `###` an `<h4>`);
- the citations, `[D5 p.23]` against `<a class="slink">D5 p.23</a>`. A citation is a doc id from
  MANIFEST.md's Doc id column in brackets, in any case, bare (`[D5]`) or with a locator, outside
  any code span; any other bracket (`xs[k - 1]` in code, `[see below]`) is text. With no
  MANIFEST.md, or none with a Doc id column, the run fails;
- the in-page links' targets, `[text](#id)` against `<a class="xref" href="#id">`;
- the callouts: each worked example (its id and number), Pitfall, Not on <exam>, Unverified,
  Background, How it's tested, Connects to and Depth, and whether each joins the Review view (the
  Markdown's `.rv` in its attribute block, `{#ex-N-slug .rv}` or `**Pitfall:** {.rv}`, against
  class `rv`); a `.rv` on any other Markdown line is a difference too, and so is one in a `##`
subsection whose `**Depth:**` line reads `Not on <exam>` (the Review view leaves it out whole,
wherever the line sits, as assemble.py's rv check refuses it). An attribute block counts
  only where CONVERT.md puts one, after a space at a line's end or right after a callout's label;
  braces anywhere else, as in `x^{.5}`, are text;
- the list items and steps, with their ids: a `Step N:` line against an `<li>` of
  `<ol class="steps">`, a `-`, `*` or `1.` item against any other `<li>`.
Each difference prints one line: the fragment, the section (the nearest heading's id) and what
differs. A notes file with no fragment, or a fragment with no notes file, is a difference too.

--self-test first checks a built-in clean pair, which uses every mapping above, and requires it to
pass. Then it plants a dropped sentence, a changed number, two swapped steps, a dropped
citation (never one in a figure caption, which the comparison leaves out) and a dropped `rv`
class into an in-memory copy of that pair's fragment and of each hub fragment that has the part
to change, and requires each plant to be caught. A plant that leaves its copy unchanged fails as
PLANT DID NOTHING: a no-op replace once passed vacuously."""
import difflib
import glob
import os
import re
import sys
from html.parser import HTMLParser

HERE = os.path.dirname(os.path.abspath(__file__))
HUB = os.path.dirname(os.path.dirname(HERE))
FRAG_DIR = os.path.join(HUB, "_build", "frag")
MANIFEST = os.path.join(HUB, "MANIFEST.md")

H1 = re.compile(r"^# §(\d+)(?=\s|$)")
FRAG = re.compile(r"sec(\d+)\.html$")
QUOTE = re.compile(r"^(?:\s*>)+ ?")
FENCE = re.compile(r"^\s*(```|~~~)")
COMMENT = re.compile(r"<!--.*?-->")
RULE = re.compile(r"^\s*([-*_])(?:\s*\1){2,}\s*$")
TABLE_SEP = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)*\|?\s*$")
HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
# An attribute block (`{#id}`, `{#id .rv}`, `{.rv}`) sits only where CONVERT.md puts one: at a line's
# end (a heading, a worked example's label line, a lettered set's item) or right after a callout's
# label (`**Pitfall:** {.rv}`), after a space. Braces anywhere else, `x^{.5}` in math among them,
# are text.
_BLOCK = r"(?<!\S)\{((?:\s*[#.][A-Za-z][\w-]*)+)\s*\}"
END_ATTR = re.compile(r"\s*" + _BLOCK + r"\s*$")
LEAD_ATTR = re.compile(r"\s*" + _BLOCK)
CODE = re.compile(r"`[^`]*`")
MARKUP = re.compile(r"</?(?:sub|sup)\b[^>]*>|<br\s*/?>", re.I)
IN_SHORT = re.compile(r"^\s*\*\*In short\s*:\s*\*\*")
LINK = re.compile(r"\[([^\]]*)\]\(([^)\s]*)\)")
STEP = re.compile(r"^\s*(?:\*\*)?Step\s+\d+\s*[:.](?:\*\*)?\s*")
LIST = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")
WEX = re.compile(r"^\s*\*\*Worked example\s+(\d+(?:\.\d+)*)\s*:\s*")
LABEL = re.compile(r"^\s*\*\*(Pitfall|Not on [^*:]+|Unverified|Under review|Not written yet|Background)\s*:\s*\*\*")
CONNECTS = re.compile(r"^\s*\*\*(How it['’]s tested|Connects to|Depth)\s*:\s*\*\*")
WARN = ("Pitfall", "Not on", "Unverified", "Under review", "Not written yet")
# What a citation wrapped over a line break puts between its words: the break and any quote marks.
WRAP = re.compile(r"\s*\n(?:[ \t]*>)*[ \t]*")
# A subsection's Depth line that cuts it, read as text with its whitespace normalised: the same
# pattern as assemble.py, the chassis and verify_page.mjs, so `**Depth:**Not on` (no space) cuts
# nothing, and a Depth line inside a `>` callout is no subsection's Depth line.
NOT_ON_DEPTH = re.compile(r"^Depth: Not on \S")

SYMBOLS = {
    "le": "≤", "leq": "≤", "ge": "≥", "geq": "≥", "neq": "≠", "ne": "≠", "Rightarrow": "⇒",
    "implies": "⇒", "Leftrightarrow": "⇔", "iff": "⇔", "rightarrow": "→", "to": "→",
    "leftarrow": "←", "gets": "←", "times": "×", "cdot": "·", "infty": "∞", "pm": "±",
    "approx": "≈", "in": "∈", "notin": "∉", "subseteq": "⊆", "subset": "⊂", "cup": "∪",
    "cap": "∩", "emptyset": "∅", "varnothing": "∅", "neg": "¬", "lnot": "¬", "land": "∧",
    "wedge": "∧", "lor": "∨", "vee": "∨", "forall": "∀", "exists": "∃", "ldots": "…",
    "dots": "…", "cdots": "…", "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ",
    "epsilon": "ε", "theta": "θ", "lambda": "λ", "mu": "μ", "pi": "π", "sigma": "σ",
    "tau": "τ", "phi": "φ", "omega": "ω", "Gamma": "Γ", "Delta": "Δ", "Theta": "Θ",
    "Lambda": "Λ", "Pi": "Π", "Sigma": "Σ", "Phi": "Φ", "Omega": "Ω",
}
DIGRAPHS = [("<=>", "⇔"), ("<=", "≤"), (">=", "≥"), ("!=", "≠"), ("=>", "⇒"), ("->", "→"),
            ("...", "…"), ("−", "-"), ("’", "'"), ("‘", "'"),
            ("“", '"'), ("”", '"')]
LATEX = re.compile(r"\\([A-Za-z]+)")
TOKEN = re.compile(r"[A-Za-z]+|\d+(?:\.\d+)*|[^\sA-Za-z0-9.,;:!?()\[\]{}*_`'\"|\\]")


def cite_pattern(ids):
    """A citation: one of MANIFEST.md's doc ids in brackets, in any case as assemble.py matches
    it, bare or with a locator, not a link's text."""
    if not ids:
        return re.compile(r"(?!)")
    alts = "|".join(re.escape(i) for i in sorted(ids, key=len, reverse=True))
    return re.compile(r"(?<!\\)\[((?:" + alts + r")(?:\s[^\]]*)?)\](?!\()", re.I)


def outside_code(text, fn):
    """`text` with `fn` applied to each stretch outside a code span."""
    out, at = [], 0
    for m in CODE.finditer(text):
        out += [fn(text[at:m.start()]), m.group(0)]
        at = m.end()
    return "".join(out + [fn(text[at:])])


def doc_ids(path):
    """(MANIFEST.md's doc ids, "") or (None, why not)."""
    if not os.path.isfile(path):
        return None, "no MANIFEST.md at the hub root: a citation is one of its doc ids"
    with open(path, encoding="utf-8") as f:
        lines = f.read().split("\n")
    for k, line in enumerate(lines):
        cells = [c.strip().lower() for c in line.strip().strip("|").split("|")]
        if not line.lstrip().startswith("|") or "doc id" not in cells:
            continue
        col, ids = cells.index("doc id"), set()
        for row in lines[k + 1:]:
            if not row.lstrip().startswith("|"):
                break
            if TABLE_SEP.match(row):
                continue
            cells = row.strip().strip("|").split("|")
            if col < len(cells) and cells[col].strip().strip("`").strip():
                ids.add(cells[col].strip().strip("`").strip())
        return ids, ""
    return None, "MANIFEST.md has no table with a Doc id column: a citation is one of its doc ids"


def tokens(text):
    for a, b in DIGRAPHS:
        text = text.replace(a, b)
    text = LATEX.sub(lambda m: SYMBOLS.get(m.group(1), "\\" + m.group(1)), text)
    return TOKEN.findall(text)


def words(text):
    return " ".join(tokens(text))


class Doc:
    """One side, as lists of (value, section label) to diff."""

    def __init__(self):
        self.text, self.headings, self.cites, self.links = [], [], [], []
        self.callouts, self.items, self.misplaced = [], [], []
        self.cut_rv = []  # (section label, subsection id) of each .rv in a cut subsection


# ---- the Markdown side ----------------------------------------------------------------------

def attrs(blocks):
    """(the ids, "rv" or "") in attribute blocks' insides: `#id`, `#id .rv`, `.rv`."""
    toks = blocks.split()
    return [t[1:] for t in toks if t.startswith("#")], "rv" if ".rv" in toks else ""


def end_attrs(text):
    """(text without its line-end attribute block, the block's inside or "")."""
    e = END_ATTR.search(text)
    return (text[:e.start()], e.group(1)) if e else (text, "")


def read_md(md, ids):
    doc, label, item, fence, fold = Doc(), "top", False, False, False
    # The `##` subsection a line sits in, those whose Depth line reads Not on <exam> (cut whole,
    # wherever the line sits), and each .rv on a worked example or Pitfall with its subsection.
    sub, cut, rv_at = None, set(), []
    cite = cite_pattern(ids)
    # A citation wrapped over a line reads as one; a blank line ends it.
    md = cite.sub(lambda m: m.group(0) if re.search(r"\n[ \t>]*\n", m.group(0)) else WRAP.sub(" ", m.group(0)), md)
    for raw in md.split("\n"):
        q = QUOTE.match(raw)
        body = raw[q.end():] if q else raw
        if FENCE.match(body):
            fence, item = not fence, False
            continue
        if fence:
            doc.text += [(t, label) for t in tokens(body)]
            continue
        body = outside_code(COMMENT.sub(" ", body), lambda s: MARKUP.sub(" ", s))
        short = IN_SHORT.match(body)
        if short:
            body = body[short.end():]
        if not body.strip():
            item = False
            continue
        if RULE.match(body) or TABLE_SEP.match(body):
            continue
        h = HEADING.match(body)
        if h and not q:
            text, block = end_attrs(h.group(2))
            ids, rv = attrs(block)
            if rv:
                doc.misplaced.append(label)
            cited = [" ".join(c.group(1).split()) for c in cite.finditer(text)]
            title = words(LINK.sub(r"\1", cite.sub(" ", text)))
            level = len(h.group(1)) + 1
            m = H1.match(body)
            label = ids[0] if ids else (f"sec-{m.group(1)}" if m else label)
            doc.headings.append(((level, ids[0] if ids else "", title), label))
            doc.cites += [(c, label) for c in cited]
            if level <= 3:
                sub = (len(doc.headings), label) if level == 3 else None
            item = False
            continue
        body, block = end_attrs(body)
        lab = None if WEX.match(body) else LABEL.match(body)
        lead = lab and LEAD_ATTR.match(body, lab.end())
        if lead:
            block += " " + lead.group(1)
            body = body[:lab.end()] + " " + body[lead.end():]
        ids, rv = attrs(block)
        m = WEX.match(body)
        if m:
            doc.callouts.append((("example", ids[0] if ids else "",
                                  f"Worked example {m.group(1)}", rv), label))
            if rv:
                rv_at.append((sub, label))
            body = body[m.end():]
        elif LABEL.match(body):
            m = LABEL.match(body)
            kind = "warn" if m.group(1).startswith(WARN) else "background"
            if rv and m.group(1) != "Pitfall":
                doc.misplaced.append(label)
            elif rv:
                rv_at.append((sub, label))
            doc.callouts.append(((kind, "", words(m.group(1)), rv), label))
            body = body[m.end():]
            fold = True
        elif CONNECTS.match(body):
            c = CONNECTS.match(body)
            doc.callouts.append((("connects", "", words(c.group(1)), ""), label))
            if c.group(1) == "Depth" and sub is not None and not q and NOT_ON_DEPTH.match(
                    " ".join((c.group(0).replace("*", "") + body[c.end():]).split())):
                cut.add(sub)
            if rv:
                doc.misplaced.append(label)
        elif rv:
            doc.misplaced.append(label)
        step, lst = STEP.match(body), LIST.match(body)
        if step or lst:
            kind = "step" if step else "li"
            doc.items.append(((kind, ids[0] if ids else ""), label))
            body = body[(step or lst).end():]
            item = True
        elif not (item and raw.startswith("  ")):
            item = False

        def take(stretch):
            for c in cite.finditer(stretch):
                doc.cites.append((" ".join(c.group(1).split()), label))
            return cite.sub(" ", stretch)

        body = outside_code(body, take)
        for link in LINK.finditer(body):
            if link.group(2).startswith("#"):
                doc.links.append((link.group(2), label))
        body = LINK.sub(r"\1", body)
        toks = tokens(body)
        if fold and toks:
            toks[0], fold = toks[0].lower(), False
        doc.text += [(t, label) for t in toks]
    doc.cut_rv = [(label, s[1]) for s, label in rv_at if s in cut]
    return doc


# ---- the HTML side --------------------------------------------------------------------------

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source",
        "track", "wbr"}


class FragReader(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.doc, self.stack, self.label = Doc(), [], "top"
        self.fold = False

    def inside(self, key):
        return next((e for e in reversed(self.stack) if key in e), None)

    def handle_starttag(self, tag, attrs):
        if tag in VOID:
            return
        a = dict(attrs)
        cls = (a.get("class") or "").split()
        e = {"tag": tag}
        self.stack.append(e)
        if tag in ("figure", "svg") or self.inside("hide"):
            e["hide"] = True
            return
        if tag == "section" and a.get("id"):
            self.label = a["id"]
        if tag in ("h2", "h3", "h4"):
            e["heading"], e["id"] = [], a.get("id", "")
            if a.get("id"):
                self.label = a["id"]
        if "lab" in cls:
            e["lab"] = []
        if tag == "a" and "slink" in cls:
            e["slink"] = []
        if tag == "a" and "xref" in cls:
            self.doc.links.append((a.get("href", ""), self.label))
        if tag == "details" and "callout" in cls:
            e["callout"] = ["example", a.get("id", ""), None, "rv" if "rv" in cls else ""]
            self.doc.callouts.append((e["callout"], self.label))
        elif tag == "div" and "callout" in cls and not {"def", "key"} & set(cls):
            e["callout"] = ["warn" if "warn" in cls else "background", "", None, "rv" if "rv" in cls else ""]
            self.doc.callouts.append((e["callout"], self.label))
        elif tag == "div" and "callout" in cls:
            e["callout"] = ["ignored", "", None, ""]
        if tag == "p" and "connects" in cls:
            e["callout"] = ["connects", "", None, "rv" if "rv" in cls else ""]
            e["strong"] = True
            self.doc.callouts.append((e["callout"], self.label))
        owner = self.inside("strong")
        if tag == "strong" and owner is not None and owner["callout"][2] is None:
            e["capture"] = []
        if tag == "li":
            parent = next((x for x in reversed(self.stack[:-1]) if x["tag"] in ("ol", "ul")), None)
            kind = "step" if parent and "steps" in parent.get("cls", ()) else "li"
            self.doc.items.append(((kind, a.get("id", "")), self.label))
        e["cls"] = cls

    def handle_endtag(self, tag):
        if tag in VOID:
            return
        while self.stack:
            e = self.stack.pop()
            if "heading" in e:
                level = int(e["tag"][1])
                self.doc.headings.append(((level, e["id"], words("".join(e["heading"]))),
                                          self.label))
            if "lab" in e:
                owner = self.inside("callout")
                if owner is not None and owner["callout"][2] is None:
                    owner["callout"][2] = words("".join(e["lab"]))
                    # The label the notes write too: the word after it folds on both sides.
                    self.fold = owner["callout"][0] in ("warn", "background")
            if "slink" in e:
                self.doc.cites.append((" ".join("".join(e["slink"]).split()), self.label))
            if "capture" in e:
                owner = self.inside("strong")
                owner["callout"][2] = words("".join(e["capture"]))
            if e["tag"] == tag:
                break

    def handle_data(self, data):
        if self.inside("hide"):
            return
        for key in ("lab", "slink"):
            e = self.inside(key)
            if e is not None:
                e[key].append(data)
                return
        e = self.inside("capture")
        if e is not None:
            e["capture"].append(data)
        e = self.inside("heading")
        if e is not None:
            e["heading"].append(data)
            return
        toks = tokens(data)
        if self.fold and toks:
            toks[0], self.fold = toks[0].lower(), False
        self.doc.text += [(t, self.label) for t in toks]


def read_html(html):
    r = FragReader()
    r.feed(html)
    r.close()
    for i, (c, label) in enumerate(r.doc.callouts):
        r.doc.callouts[i] = ((c[0], c[1], c[2] or "", c[3]), label)
    r.doc.callouts = [c for c in r.doc.callouts if c[0][0] != "ignored"]
    return r.doc


# ---- the comparison -------------------------------------------------------------------------

def show(what, values):
    if what == "text":
        more = " ..." if len(values) > 14 else ""
        return "'" + " ".join(values[:14]) + more + "'"
    return "; ".join(" ".join(str(p) for p in v if p) if isinstance(v, tuple) else str(v)
                     for v in values[:6]) + (" ..." if len(values) > 6 else "")


def diff(name, what, xs, ys):
    out = []
    a, b = [x[0] for x in xs], [y[0] for y in ys]
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == "equal":
            continue
        if op == "insert" and j1 < len(ys):
            label = ys[j1][1]
        elif i1 < len(xs):
            label = xs[i1][1]
        else:
            label = xs[-1][1] if xs else "top"
        if op == "replace":
            msg = (f"the fragment has {show(what, b[j1:j2])} where the notes have "
                   f"{show(what, a[i1:i2])}")
        elif op == "delete":
            msg = f"the fragment drops {show(what, a[i1:i2])}"
        else:
            msg = f"the fragment adds {show(what, b[j1:j2])}"
        out.append(f"{name} {label}: {what}: {msg}")
    return out


def compare_pair(md, html, name, ids):
    """Every difference between one notes file and its fragment, a line each; `ids` are
    MANIFEST.md's doc ids."""
    a, b = read_md(md, ids), read_html(html)
    out = []
    for what in ("headings", "text", "cites", "links", "callouts", "items"):
        out += diff(name, "citations" if what == "cites" else what,
                    getattr(a, what), getattr(b, what))
    out += [f"{name} {label}: the notes put .rv on a line that is no worked example or Pitfall: "
            "only those join the Review view" for label in a.misplaced]
    out += [f"{name} {label}: the notes put .rv in {sub}, whose Depth line (Not on <exam>) takes it out "
            "of the Review view" for label, sub in a.cut_rv]
    return out


# ---- self-test ------------------------------------------------------------------------------

SAMPLE_MD = r"""# §1 Sample

Search order matters. It sets every trace, as [§1.1 Order](#sec-1-order) shows.

## 1.1 Order {#sec-1-order}

**Depth:** Use (inferred: a sample with no format statement).

> **In short:**
> - **Rule:** pop the cheapest node first [D1].

A frontier is the set of generated, unexpanded nodes [D1 p.2]. A cost of n^2 grows fast, and g(n) <= h(n) is the test `if xs[k - 1] < b` on x<sub>k</sub>.

Step 1: Pop the cheapest node.
Step 2: Expand it [D1 p.3].

> **Worked example 1.1: Two pops** {#ex-1-pops .rv}
> Setup: costs 4 and 9.
> Step 1: pop 4.
> Step 2: pop 9.
> **Result:** 4, then 9.
> **Conclusion:** the cheaper node goes first.

1. **Pop:** the cheapest first ([Worked example 1.1](#ex-1-pops)).
2. **Ties:** alphabetical.

| Pop | Cost |
| --- | --- |
| 1 | 4 |

**How it's tested:** give the pop order. Practice: [HW1 Q2c].

> **Pitfall:** {.rv} a stale entry still pops; skip it.

> **Background:** only [D1 p.9] has the proof; no practice question asks for it. The heap keeps the minimum at its root.

<!-- FIG fig-1-heap: a heap of 4 and 9 -->

### Members

- a) **Push:** add a node. {#set-ops-a}
- b) **Pop:** remove the cheapest. {#set-ops-b}
"""
SAMPLE_IDS = {"D1", "HW1"}
SAMPLE_HTML = r"""<section class="note" id="sec-1">
  <h2><span class="n">§1</span> Sample</h2>
  <p>Search order matters. It sets every trace, as <a class="xref" href="#sec-1-order">§1.1 Order</a> shows.</p>
  <h3 id="sec-1-order">1.1 Order</h3>
  <p class="connects"><strong>Depth:</strong> Use (inferred: a sample with no format statement).</p>
  <div class="concise"><ul><li><strong>Rule:</strong> pop the cheapest node first <a class="slink">D1</a>.</li></ul></div>
  <div class="callout def"><div class="lab">Definition</div><p>A frontier is the set of generated, unexpanded nodes <a class="slink">D1 p.2</a>.</p></div>
  <p>A cost of \(n^2\) grows fast, and \(g(n) \le h(n)\) is the test <code>if xs[k - 1] &lt; b</code> on x<sub>k</sub>.</p>
  <ol class="steps"><li>Pop the cheapest node.</li><li>Expand it <a class="slink">D1 p.3</a>.</li></ol>
  <details class="callout example wex rv" id="ex-1-pops">
  <summary><span class="lab">Worked example 1.1</span><span class="wex-t">Two pops</span></summary>
  <p>Setup: costs 4 and 9.</p>
  <ol class="steps"><li>pop 4.</li><li>pop 9.</li></ol>
  <p><strong>Result:</strong> 4, then 9.</p>
  <p><strong>Conclusion:</strong> the cheaper node goes first.</p>
  </details>
  <ol><li><strong>Pop:</strong> the cheapest first (<a class="xref" href="#ex-1-pops">Worked example 1.1</a>).</li><li><strong>Ties:</strong> alphabetical.</li></ol>
  <div class="tbl-wrap"><table><thead><tr><th>Pop</th><th>Cost</th></tr></thead><tbody><tr><td>1</td><td>4</td></tr></tbody></table></div>
  <p class="connects"><strong>How it’s tested:</strong> give the pop order. Practice: <a class="slink">HW1 Q2c</a>.</p>
  <div class="callout warn rv"><div class="lab">Pitfall</div><p>A stale entry still pops; skip it.</p></div>
  <div class="callout"><div class="lab">Background</div><p>only <a class="slink">D1 p.9</a> has the proof; no practice question asks for it. The heap keeps the minimum at its root.</p></div>
  <figure id="fig-1-heap"><svg viewBox="0 0 200 80" role="img" aria-label="A heap of 4 and 9"><rect class="bx fill-surf" x="80" y="10" width="40" height="24"/><text x="100" y="27" class="mono">4</text></svg>
  <figcaption>Fig 1.1. A heap of 4 and 9.</figcaption></figure>
  <h4>Members</h4>
  <ul><li id="set-ops-a"><strong>a)</strong> <strong>Push:</strong> add a node.</li><li id="set-ops-b"><strong>b)</strong> <strong>Pop:</strong> remove the cheapest.</li></ul>
</section>
"""


class TextNodes(HTMLParser):
    """Each text node's offset in the raw HTML, outside figures, headings, labels and citations."""

    def __init__(self, html):
        super().__init__(convert_charrefs=False)
        self.starts = [0]
        for line in html.split("\n"):
            self.starts.append(self.starts[-1] + len(line) + 1)
        self.stack, self.nodes = [], []
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        if tag not in VOID:
            cls = (dict(attrs).get("class") or "").split()
            self.stack.append("off" if tag in ("figure", "svg", "h2", "h3", "h4")
                              or {"lab", "slink"} & set(cls) else tag)

    def handle_endtag(self, tag):
        if tag not in VOID and self.stack:
            self.stack.pop()

    def handle_data(self, data):
        if "off" not in self.stack:
            line, col = self.getpos()
            self.nodes.append((self.starts[line - 1] + col, data))


def splice(text, start, end, new):
    """`text` with [start, end) replaced by `new`."""
    return text[:start] + new + text[end:]


SENTENCE = re.compile(r"[A-Z][^.!?]*[.!?](?=\s|$)")
NUMBER = re.compile(r"(?<![\w.])\d+(?!\.?\d)(?![A-Za-z])")
STEPS = re.compile(r"<ol\b[^>]*\bclass=\"[^\"]*\bsteps\b[^\"]*\"[^>]*>(.*?)</ol>", re.S)
ITEM = re.compile(r"<li\b[^>]*>.*?</li>", re.S)
TAG = re.compile(r"<[^>]*>")
SLINK = re.compile(r"<a\b[^>]*\bclass=\"[^\"]*\bslink\b[^\"]*\"[^>]*>.*?</a>", re.S)
FIGURE = re.compile(r"<figure\b.*?</figure>", re.S)


def plant_sentence(html):
    for at, data in TextNodes(html).nodes:
        for m in SENTENCE.finditer(data):
            if len(tokens(m.group(0))) >= 3:
                return splice(html, at + m.start(), at + m.end(), ""), repr(m.group(0)[:40])
    return None, "no sentence of three words or more"


def plant_number(html):
    for at, data in TextNodes(html).nodes:
        m = NUMBER.search(data)
        if m:
            new = str(int(m.group(0)) + 1)
            return (splice(html, at + m.start(), at + m.end(), new),
                    f"{m.group(0)} to {new} in {data.strip()[:30]!r}")
    return None, "no number in the text"


def plant_swap(html):
    for ol in STEPS.finditer(html):
        lis = list(ITEM.finditer(html, ol.start(1), ol.end(1)))
        for x, y in zip(lis, lis[1:]):
            if words(TAG.sub("", x.group(0))) != words(TAG.sub("", y.group(0))):
                between = html[x.end():y.start()]
                return (splice(html, x.start(), y.end(), y.group(0) + between + x.group(0)),
                        f"two steps at offset {x.start()}")
    return None, "no two different steps"


def plant_cite(html):
    """The first citation outside a figure: a caption's is left out of the comparison."""
    figures = [f.span() for f in FIGURE.finditer(html)]
    for m in SLINK.finditer(html):
        if not any(a <= m.start() < b for a, b in figures):
            return splice(html, m.start(), m.end(), ""), TAG.sub("", m.group(0))
    return None, "no citation outside a figure"


RV_CLASS = re.compile(r"<[a-z]+\b[^>]*\bclass=\"[^\"]*?(\s+rv\b|\brv\s+)[^\"]*\"")


def plant_rv(html):
    m = RV_CLASS.search(html)
    if m:
        return splice(html, m.start(1), m.end(1), ""), m.group(0)[:40]
    return None, "no rv class"


PLANTS = (("a dropped sentence", plant_sentence), ("a changed number", plant_number),
          ("two swapped steps", plant_swap), ("a dropped citation", plant_cite),
          ("a dropped .rv", plant_rv))


def self_test(pairs, ids, why):
    fails = []

    def report(ok, msg):
        print(f"{'PASS' if ok else 'FAIL'}  {msg}", flush=True)
        if not ok:
            fails.append(msg)

    clean = compare_pair(SAMPLE_MD, SAMPLE_HTML, "sample", SAMPLE_IDS)
    report(not clean, "the clean sample pair passes"
           + ("" if not clean else ": " + " | ".join(clean[:3])))
    corpora = [("sample", SAMPLE_MD, SAMPLE_HTML, SAMPLE_IDS)]
    if not pairs:
        print("SKIP  the hub: no fragment with its notes file yet")
    elif ids is None:
        report(False, f"the hub: {why}")
    else:
        corpora += [(n, md, html, ids) for n, md, html in pairs]
    for name, md, html, known in corpora:
        base = set(compare_pair(md, html, name, known))
        for what, planter in PLANTS:
            planted, where = planter(html)
            if planted is None:
                if name == "sample":
                    report(False, f"sample: nowhere to plant {what}: {where}")
                else:
                    print(f"SKIP  {name}: {what}: {where}")
            elif planted == html:
                report(False, f"{name}: PLANT DID NOTHING: {what} ({where}) left the copy "
                              "as it was")
            else:
                new = [p for p in compare_pair(md, planted, name, known) if p not in base]
                report(bool(new), f"{name}: {what} ({where}): "
                       + (f"caught ({new[0]})" if new else "NOT CAUGHT"))
    print("SELF-TEST OK" if not fails else f"SELF-TEST FAILED: {len(fails)} of the checks")
    return 1 if fails else 0


def load(only):
    """([(fragment name, notes text, fragment text)], [problems with the pairing])."""
    notes, problems, pairs = {}, [], []
    for p in sorted(glob.glob(os.path.join(HUB, "notes", "*.md"))):
        with open(p, encoding="utf-8") as f:
            text = f.read()
        m = H1.match(text.split("\n", 1)[0])
        if m:
            notes[m.group(1)] = (os.path.relpath(p, HUB), text)
    frags = {}
    for p in sorted(glob.glob(os.path.join(FRAG_DIR, "sec*.html"))):
        m = FRAG.search(os.path.basename(p))
        if m:
            frags[m.group(1)] = p
    want = {re.sub(r"\D", "", o) for o in only}
    for n in sorted(set(notes) | set(frags), key=int):
        if want and n not in want:
            continue
        if n not in frags:
            problems.append(f"{notes[n][0]}: no _build/frag/sec{n}.html")
        elif n not in notes:
            problems.append(f"_build/frag/sec{n}.html: no notes file opens with # §{n}")
        else:
            with open(frags[n], encoding="utf-8") as f:
                pairs.append((f"sec{n}.html", notes[n][1], f.read()))
    return pairs, problems


def main(argv):
    ids, why = doc_ids(MANIFEST)
    if argv == ["--self-test"]:
        return self_test(load([])[0], ids, why)
    if any(a.startswith("-") for a in argv):
        print("usage: fidelity.py [--self-test | secN ...]", file=sys.stderr)
        return 2
    if ids is None:
        print(f"fidelity.py: {why}")
        return 1
    pairs, problems = load(argv)
    for name, md, html in pairs:
        problems += compare_pair(md, html, name, ids)
    for p in problems:
        print(p)
    if not pairs and not problems:
        print("fidelity.py: no fragment to check")
        return 1
    print(f"FIDELITY OK: {len(pairs)} fragments" if not problems
          else f"{len(problems)} DIFFERENCES")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

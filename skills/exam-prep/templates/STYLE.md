# STYLE: how the notes are written

Baseline as of 2026-12-22; changes only via `12-retro`.

Content only: pedagogy, wording and structure. The look (layout, palette, components, how figures
are drawn) is `CHASSIS.md`'s, since the two change at different speeds. A hub keeps a copy in
`_build/STYLE.md`; `11-next-exam` reconciles that copy with this one.

Ids are stable. S1 to S13 are the two past runs' rules, numbered as hubs cite them; S14 on came
from later corrections. A retired rule is struck through and keeps its number. An example labeled
"(a search course)" illustrates a rule; it is not part of it. Each rule's evidence is in
`references/feedback-log.md` (FB-070 for S1 to S13).

## Structure and pedagogy

- **S1. Pedagogy.** Each section opens with a one-to-three sentence prose intro that frames the
  concept and links back to what it builds on ("Recall from §4 that ..."). A concept is introduced
  before its first use, and each subsection's opening ties it to what came before (S34).
- **S2. Structure over prose.** Short prose mixed with well-enumerated points. A tight hierarchy,
  nested at most three levels, in few words, with each key term bold at its first definition, so a
  reader can map how the ideas relate.
- **S3. Numbers for recipes, letters for sets.** An executable procedure is numbered steps
  (Step 1, Step 2, ...). A fixed set that other text refers to gets letters, a) b) c), lettered
  once, in the section the backbone's registry names, with an anchor per member that the section's
  writer adds; every other mention links to it. Example
  (a search course): the four evaluation criteria; the environment properties.
- **S4. Conclusion lines.** Every construction and every worked example ends with an explicit
  `Conclusion:` line.
- **S5. Direction and causation.** Say which condition guarantees which result, and which proof
  needs which property. Never leave an implication arrow ambiguous. Example (a search course):
  "consistent ⇒ f never decreases along a path ⇒ graph-search A* is optimal"; "admissible is
  enough for tree search only".
- **S6. No redundancy.** Each point is made once, in the part of the subsection S34 gives it.
  Back-links and recalls stay: they aren't redundancy.
- **S7. Worked examples** use fresh numbers, never a homework's or a recitation's, with numbered
  steps and a bold **Result**. Their data and traces come from the checker (in a course with
  none, from the cited sources). On the page they are collapsible and closed by default. The
  notes quote a set's official solution only once that set's own MANIFEST row says `attempted`
  (`no, attempted YYYY-MM-DD` or `yes, attempted YYYY-MM-DD`; an answers file's row stays `yes`),
  and, when its answers file solves several sets, once every set that file solves is attempted
  (until then a hit from that file's own solutions file is a blocker like any other); the mock's
  key lives in its own quarantined file.
- **S8. Conventions.** Every convention an answer depends on is stated once, in the subsection the
  backbone names, and every use says which convention applies, with a link there. Example (a
  search course): the tie-break order; goal test at expansion or at generation; an explored set or
  none; successor order and the push order.
- **S9. How it's tested.** Each subsection but the Must-know list has a "How it's tested" line:
  the answer shape the exam asks for and the practice questions that drill it ("Practice: [HW1
  Q2c], [Rec5 Q6]").
  The classic mistakes are the concise box's Trap lines (S34); a `> **Pitfall:**` callout is only
  for one that needs more than a line.
- **S10. Citations and notation.** Cite as `[D5 p.23]`, `[D2 #/14]` or `[HW1 Q2c]`; no external
  slide links (the sources are local). A section of another document is cited in brackets too
  (`[W1 §2.1]`), so it can't be mistaken for one of the notes' own sections. No em dashes. Math
  in LaTeX: `\( \)` inline, `\[ \]` display, every subscript included (`\(x_i\)`, never a bare
  x_i). When the student reads in a plain-text tool instead
  of the page, write for that tool: no LaTeX, pipe tables, cross-references as text.
- **S11. Diagram first.** A figure is often faster to learn from than words. Every section the
  slides teach through diagrams (the backbone marks it `Diagram-taught: yes`) gets at least one
  figure and leads with it, as its first subsection's small case (S34): the words annotate the figure.
  Every mechanism whose parts pass data (a pipeline whose stages hand values on), every
  construction whose count or shape matters, and every comparison of two structures gets a drawn
  figure; every trace of a drilled procedure gets a step-through fed by the checker (FB-117). Every axis and every part is
  labelled. A tree or graph example always gets a drawn figure, never ASCII art, and prose that
  only re-describes a figure goes (FB-115), while the walk-through that says how to read it stays
  (S34). The slides' diagrams are candidates, not a quota: cut a
  redundant, decorative or out-of-scope one freely (`03-backbone` step 5 sweeps and cuts). A
  mechanism is redrawn as SVG; a slide's own cropped image is used only for a reference picture
  too costly to redraw (a component photo, a dense schematic), its citation in the caption
  (`CONVERT.md`'s slide-image figure). How a figure is drawn is `CHASSIS.md`'s and `CONVERT.md`'s.
- **S12. Cross-references are clickable links, never bare text.** Every mention of an earlier or
  later concept, worked example, figure, step or lettered set member links to it, such as (a search
  course) `[§5.2 Admissible vs consistent](#sec-5-admissible-vs-consistent)`. Every target has a
  stable id fixed in the backbone before writing starts (`sec-N-<slug>`, `ex-N-<slug>`,
  `fig-N-<slug>`, `set-<name>-a`). A step links only when the backbone gives it an id; otherwise the
  link goes to its procedure's subsection. Link text names the target ("Worked example 4.3", "Fig
  5.1", "property (b)"), never "here". Recalls ("Recall from §4") and forward pointers ("used again
  in §7.3") are both links. A mention inside the subsection it points into ("Step 4" of the steps
  just above, "rule (a)" of its own list) stays text. In notes read in a plain-text tool (S10), a
  cross-reference is text naming the section instead.
- **S13. The look.** Keep the approved chassis and don't regress it; `CHASSIS.md` holds its rules.
  Writers and converters add content only, into the chassis's own classes: no inline styles and no
  new CSS. Any CSS change is the main session's, checked against the chassis screenshots.

## Wording

- **S14. The reader may have skipped the lectures.** Assume no prior exposure.
- **S15. Define every symbol and acronym at its first use.** Gloss logic symbols and unusual
  notation in plain words where they appear. A letter that another section uses for something
  else says so where it is first used.
- **S16. No exam-writer jargon** in text the student reads. Never write a skill rule id, such as
  (S12) or (FB-123), in the student's text: the build refuses an FB id in parentheses and a C id
  right after `CHASSIS`, and only warns on a bare S, L, K or C id, `rule (C3)` among them, since a
  course writes a state (S1), a lecture (L3) or the product rule (C3) the same way, and a rebuild
  never fails on course text (FB-095, FB-015).
- **S17. Never coin labels for examples** (T1, Tree A). Name an example by its source page or its
  shape ("the tree on D7 p.34", "the four-node graph"). A label the course's own sources use is
  the course's term (S25), not a coined one.
- **S18. Concise, never compressed.** Concise means fewer words and a list layout, never a
  skipped step, a dropped condition or a missing instance: cut the words, keep every step, its
  condition and the tiny example that shows it. A line too terse to use alone (no condition, no
  instance) fails as surely as a padded one. A proof goes step by step on a small instance (FB-075).
- **S19. Start from what it replaces.** Open a concept with how it compares to the one it replaces:
  what is the same, what differs, and why it exists.
- **S20. Background marked as background.** A derivation that only the slides carry and no
  practice question asks for is marked as background, with that evidence.
- **S21. Must know.** Every section ends with a "Must know" checklist: one line per subsection,
  linked to it (in plain-text notes, S10, naming it), saying what to be able to do. It doesn't
  restate the rule.
- **S22. Proof techniques.** When the exam asks for proofs, the notes carry a proof-techniques
  block (and so does the cheat sheet).
- **S23. A pitfall states its exact conditions.**
- **S24. Every step a reader would ask "why" about is explained** in plain words, in a bound or a
  derivation alike.
- **S25. The course's own terms.** Use the course's words, and list the aliases the course uses.
- **S26. Roles in a construction.** In a construction or a counter-example, label each object's
  role: the real input, the trusted component, the thing under test.
- **S27. What it provides, and what it doesn't.** Each mechanism's section says both.
- **S28. Both cases of a condition.** A conditional claim ("needs X only if Y") shows the normal
  case and the edge case.
- **S29. No compressed aphorisms.** Give the concrete situation instead: who holds what, which
  channel is trusted.
- **S30. Forward caveats.** When a later section qualifies a number, put a short caveat where the
  plain number first appears.
- **S31. Confusable pairs** get an explicit comparison table.
- **S32. One reconciliation.** Where the slides' convention and the answer keys' convention differ,
  reconcile them in one place and link there.
- **S33. Depth labels.** Each subsection states its depth: Know cold (written from memory), Use
  (applied with the definition given), Recognize, or Not on <exam>, citing the instructor's
  memorization or format statement, or marked inferred with the reason. Where the exam-format
  statement says which is which, each section's Must-know list ends with two list items, a
  "Written from memory:" line and then a "Provided on the exam:" line, inside the list, where the
  Review view shows them. The notes, the cram order, the lecture plan and the exam-day map
  carry the same label.
- **S34. One pass, small case first.** A subsection teaches its idea once (FB-094), and all but a `Not on <exam>` one do it in this order, leaving out a part it has no use for (a mechanism with no count has no formula):
  1. **The problem**, in plain words: one to three sentences, tied to what came before.
  2. **A small case**, small enough to count by hand, as a figure (a table or a few lines of code
     where there is nothing to draw). Methods being compared each get a row of their own: the steps
     or the code beside the picture, each line with its count.
  3. **A short walk-through** of the figure, numbered as the figure is, saying what happens at each
     step and where each number comes from. A count is written as the product of the counts it comes
     from, in the order the case shows them (2 × 5 × 7, not 10 × 7), and the formula keeps that order.
  4. **The formula**, built from the small case: each number lined up with the letter that replaces
     it. A term that isn't obvious (the n + 1 in n(n + 1)/2) is derived on the
     small case, drawn when it is a layout.
  5. **The concise box**, `> **In short:**`: the rule as a table or a **Rule** line, in letters,
     then a line per label that applies, from **Letters**, **Why**, **Steps**, **Needs**, **Gets**,
     **Trap** and **Answer form**, in that order (the exact form is `CONVERT.md`'s "The concise
     box"). Trap may repeat, one line each, with its condition and its instance (S23). The box is
     also read alone, in the Review view, so it defines its own letters. It explains nothing the
     text above it already explained.
  6. **How it's tested** (S9).
  7. **The worked example** at exam size, closed, when the backbone lists one (S7).

  No formula, symbol or new term comes before the small case that shows it. A small case's numbers
  come from the checker, as a worked example's do (S7). A Recognize subsection has no small case:
  it is its Depth line (S33), its figure when the section is taught through diagrams, its box and
  its How it's tested line.
- **S35. Length follows depth.** A subsection holds at most 550 words for Know cold, 350 for Use
  and 120 for Recognize, however much time the student has: the text inside a figure isn't counted,
  the worked example is. A Know cold subsection has one worked example when the backbone lists one, a Use
  subsection at most one, a Recognize subsection none. Meet a cap by cutting repeats, second
  examples and background, never a definition, a condition, a step of the walk-through or a
  derivation (S18); when one of those would have to go, report it, so the main session splits the
  subsection.
- **S36. Trace answers as tables.** When the exam's answer is a table (a trace), the worked
  example and the key's answer are that table, one numbered step per row, each row the state after
  that step; prose steps stay for derivations and proofs (K04). No row is worked by hand
  (hard rule 3, FB-156): a worked example's rows are copied from the checker's run
  (`_build/verify/examples.out.md`), a key's rows, with a checker, are row `value()`s
  (`Q2(a).3`) that `mock_key.py` asserts, and with no checker for that trace, a worked example's
  or a key's rows are a working cited from its source (in the key, the part's `reasoned()`). A
  key's table goes right under the part's `Answer:` line, leading pipes: a header row whose first
  cell is `Step`, a `|---|` separator row, then steps 1, 2, 3 and on in order (else `KEY LINE`). In a
  trace or table part with a part `value()`, nothing else in the part's block is a table or a row of
  one (`KEY TABLE`); a `reasoned()` part keeps its cited-working table. MOCK.md gives the rule in
  full.

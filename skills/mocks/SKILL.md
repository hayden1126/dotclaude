---
name: mocks
description: Use when building a clickable design mock, mockup or UI prototype in any project, a page someone clicks through to compare looks, layouts, themes or device sizes before the real thing is built. Not for test mocks or stubs, mock data or mock servers, mock exams, production pages, or static artboards on a canvas.
---

# Mocks

Every clickable mock uses one layout, so it is easy to view, use and customize. On a wide window it is one screen with no page scroll: a one-row control bar, the render fitted to the window and fixed in place, and the questions beside it as the only scroller. Under 1,101 px the columns stack and the page scrolls.

The shell is fixed. Design freedom goes into the render.

When the project has its own `.claude/skills/mocks/` (a team's copy, which never loads here because this personal skill shares its name and takes its place), also read that copy's SKILL.md and its `references/`, and follow the team copy wherever its lines differ from this page's, even where it says it covers less, except that the template file is still this skill's own and this page's **Run the check** and **Publish** steps still apply in full.

## Build a mock

1. **Copy** `<skill dir>/template/mock.html` to the project: `.lane/mock/` in a lane, otherwise wherever the project keeps design work.
2. **Set the `<title>` and fill in the config block** at the top of its script. Leave everything else alone:
   - `MOCK_ID` is a short name no other mock uses, starting with the project's name, such as `shop-orders-page`: every mock opened from local files shares one browser storage. Keep it across versions: a viewer's picks are saved under it. The check warns when a copy keeps the template's own.
   - `render(state)` returns the full HTML of the screen, built from the project's own tokens, fonts and real screens.
   - `FRAMES` are the device sizes. The render sits in an iframe of that size, so its media queries see the frame's width.
   - `MODES` are the themes `render` honors through `state.mode`. One entry hides the Mode buttons.
   - `SCREENS` are the screens the mock shows, as a top-row group; `render` gets `state.screen`. Leave it out, or give one entry, and the group hides.
   - `QUESTIONS` holds each decision the mock exists to settle, with `options` that switch the render live, and a `detail` that explains it. Each of these is optional:
     - `screens: [...]` lists where the question's subject shows. Changing its answer jumps to the first listed screen when the current one isn't listed, and its title gets a chip for each screen, which jumps there.
     - `tips: { "Option": "What it does." }` gives an option a line of its own. It shows on hovering the option, and on a touch screen under the row for the picked option.
     - `group: "Name"` prints a heading where a run of questions starts. Keep a group's questions together; numbers run on across groups.
     - `width: "half"` or `"full"` overrides the pairing. By default, two questions in a row share a line when each one's buttons fit on three lines at half width; a lone one stays full width.
   - `DETAILS` sets how every question's `detail` shows: `"tip"` (the default) puts an info mark on the title that opens it on hover, focus or a tap; `"collapsed"` puts a toggle before the title; `"inline"` prints it under the title. An empty detail shows nothing.
   - `CONTROLS` adds a button group to the top row for a choice that applies to the whole render. With `corner: true`, the group sits in the render's corner beside the zoom instead. Its label can't be `frame`, `mode`, `zoom`, `screen` or `answers`: the shell keeps its own state under those names.
   - `SETS` ships picks with the page: `[{ name: "Ann", text: "..." }]`, where `text` is what Ann's Copy choices gave. Each set gets a button beside Mine, as a pasted set does, that no viewer can remove, and the panel outlines its picks only once the viewer has shown it. A browser's stored copy of a set (same name and text) stays hidden. Leave it out, or empty, for none.
   - `ABOUT` is HTML for the intro and any secondary notes, such as swatches.

   The shell adds these to every mock. The corner zoom has Fit, 100%, 200% and 300%; when the zoomed render passes the frame, drag it to pan, and the scroll positions (the render's page and any element in it that scrolls) hold while the frame and screen stay the same. Give an element that scrolls an id, and its position holds even when an answer adds or drops something above it. The "Copy choices" button copies each question's answer as plain text, to paste back in chat. Each pick is saved in the viewer's browser, so a reload or a new version of the mock opens on it, while that question's title and option still exist; "Reset choices" clears them. "Compare with someone's choices" takes another viewer's copied text: each pasted set gets a name and a button beside Mine that shows its picks in the render, the panel outlines their picks where they differ from yours, and lines whose question or option no longer exists are listed under the set.

   The config can't reach the shell's code: the shell runs in its own scope. Everything a mock needs goes through these fields and `render(state)`. The shell reads the names above as the config declares them, so a render's own data needs other names.
3. **Inline everything** the render needs. A published page can't reach localhost. Inside `render`'s string, write `<\/script>`: a plain closing tag ends the page's own script. Screenshots in a mock are lossless (PNG, or lossless WebP): lossy compression smears small UI text, and lossless costs only about 10% more on flat UI.
4. **Run the check**, and fix what it reports until the last line is `LAYOUT_OK`:
   `python3 <skill dir>/scripts/layout_check.py <page>`
   It runs inside the sandbox and needs headless Chromium. It clicks every button the shell shows. Then, with every question on its first option, then its second and so on, it copies the choices, pastes them back as a set and shows it: a pick that doesn't come back to its own question fails, as one does when a title starts with a space or an option ends with one. Script errors count from every frame, a frame from another origin inside the render (such as a wrapped dev app) included. Once the page opens, and after each click that changes the render, it waits 0.4 s more for errors, a nested frame's included. One thrown later, such as on a slow timer or after a slow request, can go unseen (the size checks may still catch it, since they read errors again at each device frame), and so can one in a combination only the copy-and-paste round trip reaches, since the round trip doesn't wait. An error line names the first two errors and how many more there were. For both that wait and the `WARN` line below, a click counts a change the render makes before its page holds still for two frames (about 0.4 s at most), or, on a render that changed its own page during the wait as the page opened (one that redraws itself on a timer, say), only one made within the click or in a microtask it queues (a promise callback, say). Exit 2 means it couldn't judge the page: it says why, and for a missing browser how to install one. If the top row won't fit on one row, move a control to the corner (`corner: true`) or into `QUESTIONS`. A `WARN` line names a control that changed nothing in the render: wire it into `render`, unless it only shows beside another option. It may also mean an option that only shows on another screen: give that question `screens`. A `WARN` about `MOCK_ID` means the copy kept the template's own: give it a name of its own. A `SKIP` line means a script error stopped the copy-and-paste round trip: fix the error it names, and the round trip runs again.
5. **Look at it** at laptop and phone frames before showing it. The check measures layout, not whether the render looks right.
6. **Publish** it as a plain page: the Artifact tool's quickstart with intent `other`, then publish the file. Skip this only when asked to. The local copy stays either way: it is the source for every change.

## Mocks built from files

A big mock may keep its config and generated assets in separate files and splice them in with a script. Splice or slice between the `/* ==== MOCK CONFIG` and `/* ==== END OF MOCK CONFIG` markers, never at a `<script>` tag: a render's string can hold scripts of its own.

## Patterns

- Comparing typefaces in place on real screens, without shipping the fonts: read `<skill dir>/references/type-in-place.md`.
- A question that turns on an input the reviewer lacks (a trackpad flick, touch, a slow network), or render content that drags: read `<skill dir>/references/render-inputs.md`.

## With the Artifact tool and artifact-design

A clickable mock goes through this skill, not the Design type. Use the Design canvas only when Hayden asks for a canvas or artboards.

Load `artifact-design` before publishing. Its page contract applies, and the template already meets it. Two of its lines give way to this skill:
- The layout check runs before every publish, and again after every change, however many times that takes.
- Its call to avoid templated designs applies to the render, never to the shell.

Saved picks stay in each viewer's own browser. To share picks across viewers, add the `db` capability through `artifact-capabilities`.

## Known edges

- A Phone frame on a big window leaves a very wide questions column.
- Pairing reads only a question's buttons, so a long title in a half-width box wraps over several lines. An explicit `width: "half"` beside a full-width question leaves a gap.
- A tip on the panel's last row can run past the panel's bottom edge and be cut off.
- The check's headless Chromium has no hover, so it lays out the panel as a touch screen does, with the picked tips under their rows.
- Fit stops at 100%, so a big monitor leaves space under the render. Larger would misstate the real size.
- Zoom above 100% enlarges the paint and doesn't reflow the render: its media queries still see the frame's width.
- Drag to pan starts after a few pixels of movement. It never starts on a control (by tag, ARIA role or `onclick`), on an element with its own cursor such as `pointer` or `grab`, or on anything marked `data-no-pan`: add that to a render's own draggable or clickable piece that has none of these.
- Drag to pan can't start over a frame inside the render, whatever its origin: the shell listens only in the render's own page. Pan with the scrollbars around the render, or use Fit.
- The corner control sits over the render's bottom-left, so it covers what a render draws there, such as the first tab of a phone's bottom tab bar, at every zoom.
- The switch to one screen goes by width alone, so a wide, very short window gets a small render.
- Top-row buttons shrink to fit, below a touch target's size. Mocks are a desktop tool.
- The check runs Chromium only, expects the page to open at Fit, and can't see published safe-area insets.
- It clicks each button from the page's defaults, not every combination.
- After each click it waits up to 10 s for the render to load, nested frames included. A wrapped app slower than that is judged before it finishes loading.
- `WARN` is a hint: it can't see a canvas redrawn in place, or, on a render that changes its own page, a change put off to a timer, a message or the next frame.
- On any other render, a change put off past two frames of its page holding still doesn't count, so a control that makes one gets a `WARN`; and on a render that updates its page in place that late, a control that changes nothing can get none.
- Saved picks never reach another viewer, another device or Claude: Copy choices is how they get to chat.
- A reworded question, or a renamed option, opens on its first option again. A pasted line for it is listed as no longer matching, and the render shows your pick for that question.
- Pasted sets stay in one browser, like picks. Put a set that should reach every viewer in `SETS`.
- Two questions with options and one title would share a saved pick, so the shell names that as a config mistake.

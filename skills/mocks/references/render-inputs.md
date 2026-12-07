# Inputs the reviewer lacks, and content that drags

Some questions turn on an input the reviewer can't produce at a desk: a hard trackpad flick, a finger on a phone, a slow network. A mock that only describes the input gets a guess back. Play the input inside the render instead, so the reviewer sees each option respond to it.

## Simulate the input in the render

- **A trackpad flick:** a button in the render that fires a run of `wheel` events on the scroller, with `deltaY` falling from about 120 to 0 over half a second, the way momentum scrolling decays. Each option's handler then reacts as it would to a real flick.
- **Touch:** let a mouse drag stand in for a finger. Read `pointerdown`, `pointermove` and `pointerup` rather than touch events, so the same code takes a real finger when the published page opens on a phone. Mark the draggable piece `data-no-pan`, so the shell's drag to pan leaves it alone.
- **A slow network:** wrap the render's own loading step in a delay, and offer it as a `CONTROLS` group with `corner: true`, such as `Network: Fast | Slow`, so every option can be tried under both.

Put the simulation in `render`'s own script, keyed to `state`, never in the shell. Label each control with what it stands for, such as "Flick (plays a hard trackpad flick)", and say in `ABOUT` what it can't show: a real device still differs in timing and feel.

## Content that drags

A drag across text selects it, so a render whose content drags (a finger stand-in, a slider, a reorderable list) sets `user-select: none` on that content. Leave it on for text fields (`input`, `textarea` and `[contenteditable]`), or the reviewer can't select what they type:

```css
.drag-area { user-select: none; }
.drag-area input, .drag-area textarea, .drag-area [contenteditable] { user-select: text; }
```

The shell switches selection off only while it pans the frame, so a render's own drag needs this rule.

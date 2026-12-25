// Every wait of the plugin, in milliseconds. In a file of their own so the live tests can load a
// copy of the plugin with shorter ones and leave its code as it ships.

/** After a start, how long a resume prompt has to carry what waits, before it gets its own turn. */
export const SETTLE = 20_000
/** After the session goes idle, how long a sent text may still turn up in a request. */
export const IDLE_GRACE = 5_000
/** A turn that died on an API error is told again after each of these, then no more. */
export const TELL_AGAIN = [60_000, 300_000, 900_000]
/** How long a store that failed is left alone: before one of those is tried again, and after a call
 *  that hung, before any other is made. */
export const STORE_AGAIN = 30_000
/** The bell died: start it again after each of these, the last one from then on. */
export const BELL_AGAIN = [1_000, 5_000, 30_000]
/** A bell that lived this long had a good start: the next death begins at the first wait. */
export const BELL_STEADY = 60_000
/** The pane is gone: open it after each of these, the last one from then on. */
export const PANE_AGAIN = [0, 5_000, 30_000, 300_000]
/** A pane that stood this long had a good start: the next time begins at the first wait. */
export const PANE_STEADY = 60_000
/** The longest the store may hold up a prompt, a request, the end of a turn or the session's start:
 *  one call takes no longer, and after one that did, none is made for STORE_AGAIN. */
export const CALL_LIMIT = 3_000

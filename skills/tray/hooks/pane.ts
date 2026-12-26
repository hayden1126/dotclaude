// The pane, from the session's side: opened beside Claude and opened again when it is gone, and
// whether Hayden can see the Tray at the moment. What the pane shows it says itself, in the store,
// and the bell passes that on.
import type { EngineInterface } from 'claude-code'
import { debug } from './store.ts'
import * as timing from './timing.ts'

/** What the bell says of the pane. A strip is one that is minimized, or in too narrow a window.
 *  An empty Tray is a strip as well, but its first item opens it. */
export type Shows = 'open' | 'strip' | 'empty' | 'gone'

const NO_TMUX = 3  // tray-pane's exit code of that name

const view = {
  shows: null as Shows | null,  // null: not said yet, or a different session has the lane
  since: 0,  // when it came up
  opens: 0,  // attempts since it last stood for a while
  attempt: 0,  // the number of the one that may still open it: each new one takes the place of the last
  isMissing: false,  // gone, and opening it hasn't helped
  hasTmux: true,
  onPhone: false,  // his last message came from there
}

/** Whether what Claude puts on the Tray needs naming in the reply too. */
export const isHidden = () => view.onPhone || view.shows === 'strip' || view.isMissing

/** He wrote: at the terminal, or on his phone, where no pane shows. */
export function heWrote(origin: string) {
  if (origin === 'composer' || origin === 'bridge') view.onPhone = origin === 'bridge'
}

/** The bell said so. Only the session that reads for the lane hears it, so one pane is opened. */
export async function paneShows($: EngineInterface, at: string, shows: Shows) {
  const wasUp = view.shows !== null && view.shows !== 'gone'
  view.shows = shows
  const now = await $.clock.now()
  if (shows !== 'gone') {
    view.isMissing = false
    view.attempt++  // none is needed now
    if (!wasUp) view.since = now
    return
  }
  if (wasUp && now - view.since >= timing.PANE_STEADY) view.opens = 0
  view.isMissing = view.opens > 0
  openLater($, at)
}

/** This session has no pane any more: the Tray went off, or the lane to a different session. */
export function forgetPane() {
  view.shows = null
  view.isMissing = false
}

function openLater($: EngineInterface, at: string) {
  if (!view.hasTmux) return
  const mine = ++view.attempt
  const wait = timing.PANE_AGAIN[Math.min(view.opens, timing.PANE_AGAIN.length - 1)]!
  $.clock.after(wait, () => {
    if (view.attempt !== mine) return
    open($, at).catch(err => debug($, 'pane', err))
  })
}

async function open($: EngineInterface, at: string) {
  if (view.shows !== 'gone') return
  if (view.opens++) view.isMissing = true
  const run = await $.process.run([`${$.plugin.root}/scripts/tray-pane`, 'open', at],
    { timeoutMs: timing.CALL_LIMIT }).catch(err => ({ exitCode: null, stderr: `${err}` }))
  if (run.exitCode === NO_TMUX) view.hasTmux = false
  else if (run.exitCode !== 0) debug($, 'pane', run.stderr.slice(-300))
  if (view.shows !== 'gone') return  // it is up, and said so already
  if (run.exitCode !== 0) view.isMissing = true
  openLater($, at)  // unless it shows by then
}

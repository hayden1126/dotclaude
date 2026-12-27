// The Tray's plugin: gives a session the `tray` tool, and brings it what Hayden ticks and answers.
//
// Off is the default, and then this module does one thing: as a session starts it asks
// scripts/tray-store whether the repo has the Tray on (`lane init --tray`). When it hasn't, no
// tool, helper or text exists, and no other hook but the one that would answer the tool. A session that could never hear an answer (headless, in
// the background) doesn't even ask, and lists what waits on Hayden in its reply, as before.
//
// hooks/delivery.ts holds the rules, hooks/store.ts the calls to the store, hooks/pane.ts the pane
// beside Claude, hooks/words.ts every text. docs/tray.md has the design. Built on the 2.1.357 mod API.
//
// On a machine with managed settings Claude Code skips a personal plugin's handlers for `classic.*`,
// `session.compact` and a few more events (tests/tray/test_hooks.py has them all). So two parts are
// command hooks, which it leaves alone (hooks.json, scripts/trayhooks.py): the check as a reply ends, and
// telling the session its open items again after a compaction.
import type { EngineInterface, Register } from 'claude-code'
import {
  back, call, idle, isOn, replaced, seen, start, toolEnded, toolStarted,
  turnEnded, turnStarted, withPrompt,
} from './delivery.ts'
import { heWrote, isHidden } from './pane.ts'
import { debug, SwitchedOff, whereAmI } from './store.ts'
import * as words from './words.ts'

/** The tool's answer to Claude, ids as he sees them (T7). `needs` is in a step's details. */
function spoken(answer: any): string {
  const id = (x: any) => typeof x === 'number' ? `T${x}` : x
  const named = (x: any): any => {
    if (typeof x !== 'object' || !x) return id(x)
    const out = { ...x }
    for (const key of ['id', 'guide', 'parent']) if (key in out) out[key] = id(out[key])
    for (const key of ['items', 'steps']) if (Array.isArray(out[key])) out[key] = out[key].map(named)
    if (Array.isArray(out.body?.needs)) out.body = { ...out.body, needs: out.body.needs.map(id) }
    return out
  }
  return words.quoted(named(answer))
}

async function useTool($: EngineInterface, e: Record<string, unknown>) {
  if (!isOn()) return { deny: words.OFF }
  // The call's own fields only: the engine puts its keys beside them, and the store has actions
  // that are this plugin's, not Claude's.
  const input = Object.fromEntries(Object.entries(e).filter(([k]) => words.FIELDS.includes(k)))
  if (!words.ACTIONS.includes(input.action as string))
    return { result: `Not done: action must be one of ${words.ACTIONS.join(', ')}` }
  if (input.action === 'add' && !words.KINDS.includes(input.kind as string))
    return { result: `Not done: kind must be one of ${words.KINDS.join(', ')}` }
  const beside = words.DETAILS.find(name => name in e)
  if (beside) return { result: `Not done: ${beside} goes inside body` }
  const unseen = words.NOT_SHOWN.find(name => name in e)
  if (unseen) return { result: `Not done: the Tray shows no ${unseen}. Put them in body.text` }
  try {
    const answer = await call($, input)
    if (answer.error) return { result: `Not done: ${answer.error}` }
    const isNamed = isHidden() && (input.action === 'add' || input.action === 'edit')
    return { result: spoken(answer) + (isNamed ? `\n${words.NAME_IT}` : '') }
  } catch (err) {
    debug($, 'tool', err)
    return { deny: err instanceof SwitchedOff ? words.OFF : words.DOWN }
  }
}

export const register: Register = on => {
  let hasStarted = false  // a second session.start in one process hooks nothing twice
  let hasFailed = false
  let settle = () => {}
  const settled = new Promise<void>(done => { settle = done })

  // Attached as the module loads, because Claude Code loads it again in a running session when an install
  // changes it. The tool is still there then, and a call that no hook answers before session.start is
  // through asks him for a permission.
  on('tool.call', { tool: 'mcp__tray__tray' }, async ($, e) => {
    await settled
    return (hasFailed ? { deny: words.DOWN } : await useTool($, e)) as any
  })

  on('session.start', async ($, e, next) => {
    if (hasStarted || !e.isInteractive) return next(e)
    hasStarted = true
    // Asked twice: an install loads every session's plugin at once, and one that fails has no Tray until
    // the session starts again.
    try {
      const env = await $.process.hookEnv()
      const at = env.CLAUDE_CODE_SESSION_ATTENDED === '1' ? await whereAmI($).catch(() => whereAmI($)) : null
      if (!at) return next(e)
      await start($, at, env.CLAUDE_PID ?? '0')
    } catch (err) {  // no tool, so what waits is listed in the reply
      hasFailed = true
      debug($, 'start', err)
      return next(e)
    } finally {
      settle()
    }

    on('tool.call', async ($, e, next) => {
      if (e.agentId || !isOn()) return next(e)
      toolStarted($, e.tool)
      try {
        return await next(e)
      } finally {
        toolEnded($, e.tool)
      }
    })

    on('prompt.submit', async ($, e, next) => {
      if (e.origin.kind === 'plugin' || !isOn()) return next(e)
      heWrote(e.origin.kind)
      const mine = await withPrompt($, e.origin.kind === 'bridge')
      if (!mine) return next(e)
      try {
        const entered = await next({ ...e, context: [...(e.context ?? []), mine.text] })
        if (entered.drop) back(mine.mark)
        return entered
      } catch (err) {
        back(mine.mark)
        throw err
      }
    })

    on('turn.start', ($, e, next) => {
      if (!e.agentId) turnStarted($)
      return next(e)
    })

    on('turn.step', async function* ($, e, next) {
      if (!e.agentId && isOn()) await seen($).catch(err => debug($, 'request', err))
      return yield* next(e)
    })

    on('turn.complete', async ($, e, next) => {
      if (!e.agentId && isOn()) await turnEnded($, e.reason, e.isAborted)
      return next(e)
    })

    on('session.state', ($, e, next) => {
      if (e.status === 'idle') idle($)
      return next(e)
    })

    on('session.load', async ($, e, next) => {
      const done = await next(e)
      if (!('skip' in done && done.skip) && isOn()) await replaced($)
      return done
    })

    return next(e)
  })
}

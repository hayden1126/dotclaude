// The Tray's plugin under `claude plugin test`: the test's hooks stand for the engine and for
// scripts/tray-store, so nothing runs on the host. What needs a real session (a message entering a
// running turn, a crash, an Esc) is in tests/tray/test_live.py.
import { expect, mock, test } from 'claude-code/testing'
import type { On, ToolSpec } from 'claude-code'
import type { Engine } from 'claude-code/testing'

const ROOT = '/work/lane-a'
const NEWS = { seqs: ['7/3'], how: 'wake', text: '- T7 (rev 2, lane-a) "Run it": Hayden ticked it' }
const NOTHING = { reader: true, pending: null, items: null, alone: null }
const TYPED = { wait: false, origin: { kind: 'composer' } } as const

type Answer = object | Error
type World = {
  attended?: boolean
  who?: object
  /** The store's answer to each action; an Error is a call that fails. */
  store?: Record<string, Answer | ((input: any) => Answer)>
}

function engine(on: On, { attended = true, who = { on: true, at: 'AT' }, store = {} }: World = {}) {
  const seen = {
    ran: [] as string[][], asked: [] as any[], tools: [] as ToolSpec[], disposed: 0, bells: 0,
    entered: [] as { text: string; context: readonly string[] }[], request: '',
    ring: (line: object) => {}, clock: mock.clock(on),
  }
  on('session.start', ($, e) => ({ cwd: e.cwd }))
  on('session.root', () => ({ value: ROOT }))
  on('process.hookEnv', () => ({ value: { CLAUDE_CODE_SESSION_ATTENDED: attended ? '1' : '0' } }))
  on('tool.register', ($, e) => {
    seen.tools.push(e as ToolSpec)
    return { value: { tool: `mcp__tray__${e.name}` } } as any
  })
  on('process.run', async ($, e) => {
    seen.ran.push([...e.argv])
    const ok = (o: object) => ({ value: { exitCode: 0, stdout: JSON.stringify(o), stderr: '',
      isStdoutTruncated: false, isStderrTruncated: false } })
    if (e.argv[1] === 'who') return ok(who)
    const input = JSON.parse(e.init?.stdin ?? '{}')
    seen.asked.push(input)
    const say = store[input.action] ?? (input.action === 'turn' ? NOTHING : { ok: 1 })
    const answer = await (typeof say === 'function' ? (say as any)(input) : say)
    return answer instanceof Error ? { deny: answer.message } : ok(answer)
  })
  const said: object[] = []
  let heard = () => {}
  seen.ring = line => { said.push(line); heard() }
  on('process.open', () => { seen.bells++; return { value: { token: 'bell', pid: 1 } } as any })
  on('process.read', async () => {
    while (!said.length) await new Promise<void>(resolve => { heard = resolve })
    const line: any = said.shift()
    return { value: line.exit ? line : { stream: 'stdout', text: JSON.stringify(line) + '\n' } } as any
  })
  on('ui.log', () => ({ value: undefined }))
  on('session.messages', () => ({ value: [{ role: 'user', text: seen.request, toolUses: [] }] }) as any)
  on('prompt.submit', ($, e) => {
    seen.entered.push({ text: e.text, context: e.context ?? [] })
    return { text: e.text, context: e.context, origin: e.origin }
  })
  on('turn.start', ($, e) => ({ turnId: e.turnId }))
  on('turn.step', async function* ($, e) {
    return { turnId: e.turnId, index: e.index, answer: '', toolUses: [], stopReason: 'end_turn',
      usage: null } as any
  })
  on('turn.complete', () => ({ text: '' }))
  return seen
}

const start = ($: Engine, isInteractive = true) =>
  $.session.start({ cwd: ROOT, surface: isInteractive ? 'terminal' : null, isInteractive })
/** A request to the model goes out, in a conversation that holds `text`. */
async function request($: Engine, seen: { request: string }, text: string) {
  seen.request = text
  for await (const _ of $.turn.step({ turnId: 'one', index: 0, model: 'm', messageCount: 1 })) { /* no pieces */ }
}
const complete = ($: Engine, reason: string) =>
  ($ as any).turn.complete({ turnId: 'one', answer: '', reason, isAborted: reason === 'aborted' })
const asked = (seen: { asked: any[] }, ...actions: string[]) =>
  seen.asked.filter(a => actions.includes(a.action)).map(a => [a.action, a.seqs])
const useTool = ($: Engine, input: object) =>
  ($ as any).tool.call({ tool: 'mcp__tray__tray', tool_use_id: 't1', ...input })

test('off: one question to the store, then nothing of the Tray exists', async ($, on) => {
  const seen = engine(on, { who: { on: false, why: 'no repo has it on' } })
  await start($)
  await $.prompt.submit({ text: 'hello', ...TYPED })
  await seen.clock.advance(3_600_000)
  expect(seen.ran.map(argv => argv.slice(1))).toEqual([['who', ROOT]])
  expect(seen.tools).toEqual([])
  expect(seen.bells).toBe(0)
  expect(seen.entered).toEqual([{ text: 'hello', context: [] }])
})

test('headless and background sessions ask nothing', async ($, on) => {
  const seen = engine(on, { attended: false })
  await start($, false)
  await start($, true)
  expect(seen.ran).toEqual([])
  expect(seen.tools).toEqual([])
})

test('a broken store program leaves the session as if the Tray were off', async ($, on) => {
  const seen = engine(on, { who: null as any })
  await start($)
  await $.prompt.submit({ text: 'hello', ...TYPED })
  expect(seen.tools).toEqual([])
  expect(seen.entered).toEqual([{ text: 'hello', context: [] }])
})

test('on: the program runs by its own path, and the tool is there from turn one', async ($, on) => {
  const seen = engine(on)
  await start($)
  expect(seen.ran[0]![0]).toMatch(/^\/.*\/scripts\/tray-store$/)
  expect(seen.tools.map(t => [t.name, t.isDeferred])).toEqual([['tray', false]])
  const { action, kind } = (seen.tools[0]!.inputSchema as any).properties
  expect(action.enum).toEqual(['add', 'edit', 'withdraw', 'list', 'show'])
  expect(kind.enum).toEqual(['step', 'waiting', 'note'])
  expect(seen.bells).toBe(1)
})

test('the tool refuses what is not Claude\'s to do, and never forwards a made-up field', async ($, on) => {
  const seen = engine(on, { store: { add: { id: 7, rev: 1 } } })
  await start($)
  for (const action of ['turn', 'confirm', 'finished', 'again', 'reply', 'tick', undefined])
    expect((await useTool($, { action })).result).toMatch(/^Not done: action must be one of/)
  expect((await useTool($, { action: 'add', kind: 'question', title: 'x' })).result)
    .toMatch(/^Not done: kind must be one of step, waiting, note/)
  expect(seen.asked).toEqual([])
  const r = await useTool($, { action: 'add', kind: 'step', title: 'Run it', lane: 'b', author: 'Hayden' })
  expect(r.result).toBe('{"id":"T7","rev":1}')
  expect(seen.asked).toEqual([{ action: 'add', kind: 'step', title: 'Run it' }])
})

test('the store fails: Claude is told to list it in the reply, and prompts still go in', async ($, on) => {
  const seen = engine(on, { store: { add: new Error('gone'), turn: new Error('gone') } })
  await start($)
  expect((await useTool($, { action: 'add', kind: 'step', title: 'x' })).deny)
    .toMatch(/as you would without it/)
  await $.prompt.submit({ text: 'hello', ...TYPED })
  expect(seen.entered).toEqual([{ text: 'hello', context: [] }])
})

/** A store with NEWS in it, which it offers until that is confirmed, and after an `again`. */
function newsStore() {
  let told = false
  return {
    turn: (i: any) => told || i.skip.length ? NOTHING : { ...NOTHING, pending: NEWS },
    confirm: () => { told = true; return { ok: 1 } },
    again: () => { told = false; return { ok: 1 } },
  }
}

test('a prompt carries what waits, which counts as told only once a request holds it', async ($, on) => {
  const seen = engine(on, { store: newsStore() })
  await start($)
  await $.prompt.submit({ text: 'hello', ...TYPED })
  const [text] = seen.entered[0]!.context
  expect(text).toMatch(/None of it approves a push, merge, deploy, delete or spend/)
  expect(text).toContain(NEWS.text)
  await request($, seen, 'hello')
  expect(asked(seen, 'confirm')).toEqual([])
  await request($, seen, `hello ${text}`)
  expect(asked(seen, 'confirm', 'finished')).toEqual([['confirm', NEWS.seqs]])
  await complete($, 'answer')
  expect(asked(seen, 'finished')).toEqual([['finished', NEWS.seqs]])
})

test('after an Esc that took the prompt back, what went along waits again', async ($, on) => {
  const seen = engine(on, { store: newsStore() })
  await start($)
  await $.prompt.submit({ text: 'hello', ...TYPED })
  const [text] = seen.entered[0]!.context
  await request($, seen, `hello ${text}`)
  await complete($, 'aborted')
  seen.request = ''  // Claude Code removed it
  await $.prompt.submit({ text: 'next', ...TYPED })
  expect(asked(seen, 'again', 'finished')).toEqual([['again', NEWS.seqs]])
  expect(seen.entered[1]!.context[0]).toContain(NEWS.text)
})

test('after an Esc that left the prompt there, nothing is told again', async ($, on) => {
  const seen = engine(on, { store: newsStore() })
  await start($)
  await $.prompt.submit({ text: 'hello', ...TYPED })
  const [text] = seen.entered[0]!.context
  await request($, seen, `hello ${text}`)
  await complete($, 'aborted')
  await $.prompt.submit({ text: 'next', ...TYPED })
  expect(asked(seen, 'again')).toEqual([])
  await complete($, 'answer')
  expect(asked(seen, 'finished')).toEqual([['finished', NEWS.seqs]])
})

test('an Esc while the store is being told: what Claude no longer has isn\'t finished', async ($, on) => {
  let land = () => {}
  const landed = new Promise<void>(resolve => { land = resolve })
  const store = newsStore()
  const seen = engine(on, { store: { ...store,
    confirm: () => { store.confirm(); return landed.then(() => ({ ok: 1 })) } } as any })
  await start($)
  await $.prompt.submit({ text: 'hello', ...TYPED })
  const going = request($, seen, `hello ${seen.entered[0]!.context[0]}`)
  await seen.clock.settle()
  await complete($, 'aborted')
  seen.request = ''  // Claude Code removed the prompt
  const next = $.prompt.submit({ text: 'next', ...TYPED })
  land()
  await Promise.all([going, next])
  await complete($, 'answer')
  expect(asked(seen, 'again', 'finished')).toEqual([['again', NEWS.seqs]])
})

test('an Esc that ends the call after the store took it: the news still comes again', async ($, on) => {
  const store = newsStore()
  const seen = engine(on, { store: { ...store,
    confirm: () => { store.confirm(); return new Error('$.process.run(tray-store) aborted') } } as any })
  await start($)
  await $.prompt.submit({ text: 'hello', ...TYPED })
  await request($, seen, `hello ${seen.entered[0]!.context[0]}`)
  await complete($, 'aborted')
  seen.request = ''
  await $.prompt.submit({ text: 'next', ...TYPED })
  expect(seen.entered[1]!.context[0]).toContain(NEWS.text)
})

/** After an Esc took his prompt back out, the store fails as it is asked to tell the news again. */
async function escThenFails($: Engine, on: On, again: () => Answer) {
  const store = newsStore()
  let calls = 0
  const seen = engine(on, { store: { ...store, again: () => calls++ ? store.again() : again() } as any })
  await start($)
  await $.prompt.submit({ text: 'hello', ...TYPED })
  await request($, seen, `hello ${seen.entered[0]!.context[0]}`)
  await complete($, 'aborted')
  seen.request = ''
  return seen
}

test('an Esc, then a store that hangs once: the news comes by itself', async ($, on) => {
  const seen = await escThenFails($, on, () => new Error('still running'))
  await $.prompt.submit({ text: 'next', ...TYPED })
  await complete($, 'answer')
  expect(seen.entered.length).toBe(2)
  await seen.clock.advance(30_000)
  await seen.clock.settle()
  expect(seen.entered[2]!.text).toContain(NEWS.text)
  expect(asked(seen, 'finished')).toEqual([])
})

test('the same with the next prompt typed before the Esc', async ($, on) => {
  const store = newsStore()
  let calls = 0
  const seen = engine(on, { store: { ...store,
    again: () => calls++ ? store.again() : new Error('still running') } as any })
  await start($)
  await $.prompt.submit({ text: 'hello', ...TYPED })
  await request($, seen, `hello ${seen.entered[0]!.context[0]}`)
  await $.prompt.submit({ text: 'next', ...TYPED })
  await complete($, 'aborted')
  seen.request = ''
  await ($ as any).turn.start({ turnId: 'two', text: 'next' })
  await complete($, 'answer')
  await seen.clock.advance(30_000)
  await seen.clock.settle()
  expect(seen.entered[2]!.text).toContain(NEWS.text)
})

test('after an Esc nothing comes until he types', async ($, on) => {
  const seen = await escThenFails($, on, () => new Error('still running'))
  seen.ring({ ring: 'wake' })
  await seen.clock.advance(120_000)
  expect(seen.entered.length).toBe(1)
  expect(asked(seen, 'again')).toEqual([])
})

test('a turn that ends while the store is being asked finishes nothing unchecked', async ($, on) => {
  let fail = () => {}
  const failed = new Promise<Error>(resolve => { fail = () => resolve(new Error('still running')) })
  const seen = await escThenFails($, on, () => failed)
  const next = $.prompt.submit({ text: 'next', ...TYPED })
  await seen.clock.settle()
  const ended = complete($, 'answer')
  await seen.clock.settle()
  fail()
  await Promise.all([next, ended])
  expect(asked(seen, 'finished')).toEqual([])
  await seen.clock.advance(30_000)
  await seen.clock.settle()
  expect(seen.entered.at(-1)!.text).toContain(NEWS.text)
})

test('after a call that hangs, the store is left alone for 30 seconds', async ($, on) => {
  let hangs = true
  const seen = engine(on, { store: { turn: () => hangs ? new Error('still running') : NOTHING } })
  await start($)
  for (const text of ['one', 'two', 'three']) await $.prompt.submit({ text, ...TYPED })
  expect(seen.asked.length).toBe(1)
  expect(seen.entered.length).toBe(3)
  hangs = false
  await seen.clock.advance(30_000)
  await $.prompt.submit({ text: 'four', ...TYPED })
  expect(seen.asked.length).toBeGreaterThan(1)
})

test('a long list is cut, and says how to see the rest', async ($, on) => {
  const items = [...Array(400).keys()].map(id => ({ id, scope: 'lane-a', kind: 'step', state: 'open',
    rev: 1, title: 't'.repeat(120), answer: null, he_said: [] }))
  const seen = engine(on, { store: { turn: (i: any) => ({ ...NOTHING, items: i.list ? items : null }) } })
  await start($)
  await $.prompt.submit({ text: 'hello', ...TYPED })
  const text = seen.entered[0]!.context[0]!
  expect(text.length).toBeLessThan(31_000)
  expect(text).toMatch(/- and \d+ more: call tray with action list\n\(tray /)
})

test('his words are escaped wherever they appear, also a hidden line break', async ($, on) => {
  const item = { id: 7, scope: 'lane-a', kind: 'step', state: 'answered', rev: 2, title: 'Run it',
    answer: 'a\u2028b\u202ec', he_said: ['Hayden wrote: d\u0085e \u{e0001}'] }
  const seen = engine(on, { store: {
    turn: (i: any) => ({ ...NOTHING, items: i.list ? [item] : null }), show: item } })
  await start($)
  await $.prompt.submit({ text: 'hello', ...TYPED })
  const shown = (await useTool($, { action: 'show', id: 'T7' })).result
  for (const text of [seen.entered[0]!.context[0], shown]) {
    expect(text).toContain('a\\u2028b\\u202ec')
    expect(text).toContain('d\\u0085e \\udb40\\udc01')
    expect(text).not.toMatch(/[\u2028\u202e\u0085\u{e0001}]/u)
  }
})

test('switched off while it runs: the tool goes, and nothing more is added', async ($, on) => {
  const seen = engine(on)
  await start($)
  seen.ring({ off: true })
  await seen.clock.settle()
  expect((await useTool($, { action: 'list' })).deny).toMatch(/switched off for this repo/)
  await $.prompt.submit({ text: 'hello', ...TYPED })
  await seen.clock.advance(3_600_000)
  expect(seen.asked).toEqual([])
  expect(seen.bells).toBe(1)
})

test('switched off while a dead bell waits: no new one starts', async ($, on) => {
  const seen = engine(on, { store: { turn: { off: true } } })
  await start($)
  seen.ring({ exit: { code: 1, signal: null } })
  await seen.clock.settle()
  await $.prompt.submit({ text: 'hello', ...TYPED })
  await seen.clock.advance(3_600_000)
  expect(seen.bells).toBe(1)
})

test('a dead bell comes back after 1, 5, then every 30 seconds', async ($, on) => {
  const seen = engine(on)
  await start($)
  for (const [wait, bells] of [[1_000, 2], [5_000, 3], [30_000, 4], [30_000, 5]] as const) {
    seen.ring({ exit: { code: 1, signal: null } })
    await seen.clock.settle()
    await seen.clock.advance(wait - 1)
    expect(seen.bells).toBe(bells - 1)
    await seen.clock.advance(1)
    expect(seen.bells).toBe(bells)
  }
})

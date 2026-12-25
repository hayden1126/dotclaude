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
  on('process.run', ($, e) => {
    seen.ran.push([...e.argv])
    const ok = (o: object) => ({ value: { exitCode: 0, stdout: JSON.stringify(o), stderr: '',
      isStdoutTruncated: false, isStderrTruncated: false } })
    if (e.argv[1] === 'who') return ok(who)
    const input = JSON.parse(e.init?.stdin ?? '{}')
    seen.asked.push(input)
    const say = store[input.action] ?? (input.action === 'turn' ? NOTHING : { ok: 1 })
    const answer = typeof say === 'function' ? (say as any)(input) : say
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
  on('turn.complete', () => ({ text: '' }))
  return seen
}

const start = ($: Engine, isInteractive = true) =>
  $.session.start({ cwd: ROOT, surface: isInteractive ? 'terminal' : null, isInteractive })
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

test('a prompt carries what waits, which counts as told only once a request holds it', async ($, on) => {
  const seen = engine(on, { store: { turn: (i: any) =>
    i.skip.length ? NOTHING : { ...NOTHING, pending: NEWS } } })
  await start($)
  await $.prompt.submit({ text: 'hello', ...TYPED })
  const [text] = seen.entered[0]!.context
  expect(text).toMatch(/None of it approves a push, merge, deploy, delete or spend/)
  expect(text).toContain(NEWS.text)
  expect(seen.asked.filter(a => a.action === 'confirm')).toEqual([])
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

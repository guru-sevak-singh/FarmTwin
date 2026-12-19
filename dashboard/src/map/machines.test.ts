import { readFileSync } from 'node:fs'
import * as THREE from 'three'
import { describe, expect, it, vi } from 'vitest'
import { MACHINE_KINDS, kindOf } from '../lib/machineKind'
import { fromLocal, localFrame, toLocal } from '../lib/projection'
import { MachineNode, type MachineView, type PathPoint } from './machineNode'
import { ModelKit } from './models'
import { FarmScene } from './scene'
import {
  type Fix,
  easeHeading,
  firstHeading,
  followHitch,
  lastDrivenHeading,
  poseAt,
  routeTo,
} from './motion'

const deg = (d: number) => (d * Math.PI) / 180
const fix = (t: number, x: number, y: number, more: Partial<Fix> = {}): Fix => ({
  t: t * 1000,
  x,
  y,
  speed_mps: 1,
  bearing_deg: null,
  ...more,
})

describe('which model', () => {
  it.each([
    ['tractor', 'tractor'],
    ['Seed Drill', 'seed drill'],
    ['seed-drill', 'seed drill'],
    ['SEED_DRILL ', 'seed drill'],
    ['combine', 'harvester'],
    ['Rotary Tiller', 'rotavator'],
    ['plow', 'plough'],
    ['other', 'tractor'],
    ['', 'tractor'],
    [undefined, 'tractor'],
  ])('%s is drawn as %s', (type, kind) => expect(kindOf(type)).toBe(kind))

  it('knows every kind by its own name, and the README lists it', () => {
    const readme = readFileSync('README.md', 'utf8')
    for (const kind of MACHINE_KINDS) {
      expect(kindOf(kind)).toBe(kind)
      expect(readme).toContain(`| \`${kind}\` |`)
    }
  })
})

describe('the way through the points', () => {
  const batch = Array.from({ length: 10 }, (_, i) => fix(i + 1, i + 1, 0))
  const start = { x: 0, y: 0, t: 0 }

  it('passes every point at the recorded pace and ends exactly on the newest', () => {
    const r = routeTo(start, batch, 10_000)
    for (const f of batch.slice(0, -1)) {
      const p = poseAt(r, f.t)
      expect([p.x, p.y, p.t]).toEqual([f.x, f.y, f.t])
    }
    expect(poseAt(r, 2500)).toMatchObject({ x: 2.5, driven: 2.5, driving: true, arrived: false })
    expect(poseAt(r, 1e9)).toMatchObject({ x: 10, y: 0, t: 10_000, driven: 10, arrived: true, driving: false })
  })

  it('goes round a corner instead of cutting it', () => {
    const r = routeTo(start, [fix(1, 0, 5), fix(2, 5, 5)], 10_000)
    expect(poseAt(r, 999.999).heading).toBe(0)
    expect(poseAt(r, 1000)).toMatchObject({ x: 0, y: 5, heading: Math.PI / 2 })
    expect(poseAt(r, 1500)).toMatchObject({ x: 2.5, y: 5 })
  })

  it('catches up with an 8-minute backlog in 10 seconds', () => {
    const r = routeTo(start, Array.from({ length: 480 }, (_, i) => fix(i + 1, i, 0)), 10_000)
    expect(r.duration).toBeCloseTo(10_000)
    expect(poseAt(r, 10_001)).toMatchObject({ x: 479, arrived: true })
  })

  it('jumps over a gap and drives on from its far side', () => {
    const r = routeTo(start, [fix(1, 1, 0), fix(300, 500, 0), fix(301, 501, 0)], 10_000)
    expect(poseAt(r, 0)).toMatchObject({ x: 500 })
    expect(r.duration).toBe(1000)
    const lone = routeTo(start, [fix(300, 500, 0)], 10_000)
    expect(poseAt(lone, 0)).toMatchObject({ x: 500, arrived: true })
  })

  it('ignores points it has passed, and goes straight there when told not to drive', () => {
    const r = routeTo({ x: 4.5, y: 0, t: 4500 }, batch, 10_000)
    expect(r.duration).toBe(5500)
    expect(poseAt(r, 0).x).toBe(4.5)
    expect(poseAt(routeTo(start, batch, 0), 0)).toMatchObject({ x: 10, arrived: true })
  })

  it('does not call GPS wander driving', () => {
    const r = routeTo(start, [fix(1, 2, 0, { speed_mps: 0 }), fix(2, 4, 0)], 10_000)
    expect(poseAt(r, 500)).toMatchObject({ x: 1, driving: false, heading: null, driven: 0 })
    expect(poseAt(r, 1500)).toMatchObject({ x: 3, driving: true, driven: 1 })
  })

  it('uses distance and time when the phone sent no speed', () => {
    const none = { speed_mps: null }
    const r = routeTo(start, [fix(1, 0.2, 0, none), fix(2, 2, 0, none)], 10_000)
    expect(poseAt(r, 500).driving).toBe(false)
    expect(poseAt(r, 1500).driving).toBe(true)
  })
})

describe('which way it faces', () => {
  it('keeps the last bearing from when it really moved', () => {
    const parked = [5, 200, 310].map((b, i) => fix(i + 2, 0, 0, { speed_mps: 0, bearing_deg: b }))
    expect(lastDrivenHeading([fix(1, 0, 0, { bearing_deg: 90 }), ...parked])).toBeCloseTo(deg(90))
  })
  it('falls back to its own bearing, then to north', () => {
    expect(firstHeading([fix(1, 0, 0, { speed_mps: null, bearing_deg: 45 })])).toBeCloseTo(deg(45))
    expect(firstHeading([fix(1, 0, 0)])).toBe(0)
  })
  it('turns through north the short way and ends exactly', () => {
    const half = easeHeading(deg(350), deg(10), 100)
    expect(Math.cos(half)).toBeGreaterThan(Math.cos(deg(11)))
    let h = deg(350)
    for (let i = 0; i < 100; i++) h = easeHeading(h, deg(10), 16)
    expect(h).toBe(deg(10))
  })
  it('pulls a trolley in line with the distance, not with time', () => {
    expect(followHitch(0, deg(90), 0, 4)).toBeCloseTo(0)
    const some = followHitch(0, deg(90), 2, 4)
    expect(some).toBeGreaterThan(0)
    expect(some).toBeLessThan(deg(90))
    expect(followHitch(0, deg(90), 100, 4)).toBeCloseTo(deg(90))
  })
})

describe('the models', () => {
  const kit = new ModelKit()
  const bounds = (o: THREE.Object3D) => {
    o.updateMatrixWorld(true)
    return new THREE.Box3().setFromObject(o, true)
  }

  it.each(MACHINE_KINDS)('%s stands on the ground, in the middle of its position', (kind) => {
    const { group } = kit.build(kind)
    const b = bounds(group)
    expect(b.min.z).toBeGreaterThan(-0.07)
    expect(b.min.z).toBeLessThan(0.05)
    expect(b.max.z).toBeGreaterThan(1.5)
    expect(b.max.z).toBeLessThan(kit.build(kind).height + 0.05) // so its label clears it
    if (kind === 'tractor' || kind === 'harvester') {
      expect(b.min.y + b.max.y).toBeCloseTo(0, 0)
      expect(Math.abs(b.min.y + b.max.y) / 2).toBeLessThan(0.1)
    } else if (kind !== 'axe') expect(b.min.y).toBeLessThan(-2) // the tool is behind, to the south
  })

  it('faces north at first, with its sides even', () => {
    const tractor = kit.build('tractor')
    tractor.group.updateMatrixWorld(true)
    const front = tractor.steered[0]!.getWorldPosition(new THREE.Vector3())
    expect(front.y).toBeGreaterThan(1)
    const wide = bounds(kit.build('seed drill').group)
    expect(wide.max.x).toBeCloseTo(-wide.min.x, 1)
  })

  it('shares shapes between machines of one kind, but not their colour', () => {
    const [a, b] = [kit.build('plough'), kit.build('plough')]
    const shapes = (m: typeof a) => {
      const out: THREE.BufferGeometry[] = []
      m.group.traverse((o) => o instanceof THREE.Mesh && out.push(o.geometry))
      return out
    }
    expect(shapes(a)).toEqual(shapes(b))
    expect(shapes(a).length).toBeLessThan(80)
    expect(a.paint).not.toBe(b.paint)
  })
})

describe('a machine on the map', () => {
  const frame = localFrame(76.7, 30.7)
  const T0 = Date.UTC(2026, 11, 19, 10)
  const at = (s: number, x: number, y = 0, more: Partial<PathPoint> = {}): PathPoint => {
    const [lon, lat] = fromLocal(frame, x, y)
    return { lon, lat, timeMs: T0 + s * 1000, speed_mps: 1, bearing_deg: 90, ...more }
  }
  const view = (path: PathPoint[], more: Partial<MachineView> = {}): MachineView => {
    const { lon, lat, timeMs } = path.at(-1)!
    return { id: 'd1', kind: 'tractor', lon, lat, timeMs, accuracy_m: 4, live: true, path, ...more }
  }
  const open = (path: PathPoint[], more: Partial<MachineView> = {}) =>
    new MachineNode(view(path, more), new ModelKit(), frame, 0)
  const x = (n: MachineNode) => n.model.group.position.x
  const roll = (n: MachineNode) => n.model.rolling.map((w) => w.spin.rotation.x)
  const first = [at(0, 0)]
  const ten = [...first, ...Array.from({ length: 10 }, (_, i) => at(i + 1, i + 1))]

  it('converts places there and back', () => {
    const [lon, lat] = fromLocal(frame, 1234.5, -987.6)
    const [bx, by] = toLocal(frame, lon, lat)
    expect(bx).toBeCloseTo(1234.5, 5)
    expect(by).toBeCloseTo(-987.6, 5)
  })

  it('drives, rolls its wheels by the distance, and stops exactly on the newest point', () => {
    const n = open(first)
    expect(n.step(0, 0.01)).toBe(false)
    n.show(view(ten), 0, false)
    expect(n.ring.position.x).toBeCloseTo(10, 5) // at once, before the model
    for (let t = 0; t <= 5000; t += 50) expect(n.step(t, 0.01)).toBe(true)
    expect(x(n)).toBeCloseTo(5, 4)
    const { rolling } = n.model
    for (const w of rolling) expect(w.spin.rotation.x).toBeCloseTo(5 / w.radius, 3)
    expect(n.place()[0]).toBeCloseTo(fromLocal(frame, 5, 0)[0], 9)
    for (let t = 5050; t <= 11_000; t += 50) n.step(t, 0.01)
    expect(n.step(11_050, 0.01)).toBe(false) // nothing more to draw
    expect(n.place()).toEqual([ten.at(-1)!.lon, ten.at(-1)!.lat])
    const stopped = roll(n)
    n.step(12_000, 0.01)
    expect(roll(n)).toEqual(stopped)
  })

  it('rolls slower when it is drawn larger', () => {
    const n = open(first)
    n.show(view(ten), 0, false)
    n.step(5000, 1)
    const scale = n.model.group.scale.x
    expect(scale).toBeCloseTo(42 / n.model.size)
    const w = n.model.rolling[0]!
    expect(w.spin.rotation.x).toBeCloseTo(5 / w.radius / scale, 3)
  })

  it('is not slowed down or restarted by being told the same again', () => {
    const n = open(first)
    const late = [...first, ...Array.from({ length: 480 }, (_, i) => at((i + 1) * 0.9, i))]
    n.show(view(late), 0, false)
    for (let t = 0; t <= 10_000; t += 100) {
      n.step(t, 0.01)
      if (t % 1000 === 0) n.show(view(late), t, false)
    }
    expect(x(n)).toBeCloseTo(479, 4)
  })

  it('carries on from where it is when new points come during the drive', () => {
    const n = open(first)
    n.show(view(ten), 0, false)
    n.step(4000, 0.01)
    n.show(view([...ten, at(11, 11)]), 4000, false)
    n.step(4000, 0.01)
    expect(x(n)).toBeCloseTo(4, 4)
    n.step(5000, 0.01)
    expect(x(n)).toBeCloseTo(5, 4)
  })

  it('leaves out a point that is flagged during the drive', () => {
    const n = open(first)
    n.show(view([...ten.slice(0, 6), at(6, 500)]), 0, false)
    n.step(2000, 0.01)
    n.show(view(ten.slice(0, 6)), 2000, false)
    let furthest = 0
    for (let t = 2000; t < 13_000; t += 50) {
      n.step(t, 0.01)
      furthest = Math.max(furthest, x(n))
    }
    expect(furthest).toBeCloseTo(5, 4)
    expect(x(n)).toBeCloseTo(5, 4)
  })

  it('stands still while parked, whatever the GPS does', () => {
    const n = open([at(0, 0)])
    const before = roll(n)
    const wander = [3, 1, 2].map((m, i) =>
      at(i + 1, m, -m, { speed_mps: 0, bearing_deg: 100 * i }),
    )
    n.show(view([at(0, 0), ...wander]), 0, false)
    for (let t = 0; t < 4000; t += 50) {
      n.step(t, 0.01)
      expect(n.model.group.rotation.z).toBeCloseTo(-deg(90))
    }
    expect(x(n)).toBeCloseTo(2, 4)
    expect(roll(n)).toEqual(before)
  })

  it('is grey and still when not live, and does not drive to old points', () => {
    const n = open(first)
    n.show(view(ten, { live: false }), 0, false)
    expect(n.step(0, 0.01)).toBe(false)
    expect(x(n)).toBeCloseTo(10, 4)
    expect(n.model.paint.color.getHex()).toBe(0x777c80)
    expect(roll(n).every((r) => r === 0)).toBe(true)
  })

  it('goes straight there with reduced motion', () => {
    const n = open(first)
    n.show(view(ten), 0, true)
    expect(n.step(0, 0.01)).toBe(false)
    expect(x(n)).toBeCloseTo(10, 4)
    expect(roll(n).every((r) => r === 0)).toBe(true)
  })

  it('lets the trolley swing in a corner and follow', () => {
    const n = open(first, { kind: 'trolley' })
    const round = [...ten, ...Array.from({ length: 30 }, (_, i) => at(i + 11, 10, -i - 1, { bearing_deg: 180 }))]
    const part = round.slice(0, 13)
    n.show(view(part, { kind: 'trolley' }), 0, false)
    for (let t = 0; t <= 13_000; t += 50) n.step(t, 0.01)
    expect(Math.abs(n.model.trolley!.rotation.y)).toBeGreaterThan(0.3)
    n.show(view(round, { kind: 'trolley' }), 13_000, false)
    for (let t = 13_000; t <= 24_000; t += 50) n.step(t, 0.01)
    expect(Math.abs(n.model.trolley!.rotation.y)).toBeLessThan(0.02)
  })

  it('frees its own colour and circle', () => {
    const n = open(first)
    const gone = vi.fn()
    n.model.paint.addEventListener('dispose', gone)
    n.ring.geometry.addEventListener('dispose', gone)
    n.dispose()
    expect(gone).toHaveBeenCalledTimes(2)
  })

  it('swaps the model when the phone moves to another machine, and frees the old one', () => {
    vi.stubGlobal('matchMedia', () => ({ matches: false }))
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(null)
    const freed = vi.spyOn(MachineNode.prototype, 'dispose')
    const scene = new FarmScene(frame)
    const drawn = () => (scene as unknown as { nodes: Map<string, MachineNode> }).nodes.get('d1')!
    scene.setMachines([view(ten)])
    const before = drawn()
    scene.setMachines([view(ten, { kind: 'mower' })])
    expect(freed).toHaveBeenCalledOnce()
    expect(drawn()).not.toBe(before)
    expect([drawn().kind, drawn().place()]).toEqual(['mower', before.place()])
    scene.setMachines([])
    expect(freed).toHaveBeenCalledTimes(2)
    vi.restoreAllMocks()
  })
})

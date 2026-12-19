/**
 * The ten machines, drawn in code for FarmTwin (design D1 of dashboard-machine-models): no
 * files and no licences. Every machine faces +z with +y up, in metres, standing on y = 0.
 */
import * as THREE from 'three'
import type { MachineKind } from '../lib/machineKind'
import { type Outline, add, arc, axle, box, groupAt, loose, material, rod, slab } from './shapes'

const PI = Math.PI

/** Called every frame: metres driven, seconds, seconds since the last frame, moving or not. */
export type Tick = (metres: number, time: number, dt: number, moving: boolean) => void

export interface Draft {
  body: THREE.Group
  /** The machine's own colour: red when live, grey when not. */
  paint: THREE.MeshStandardMaterial
  rolling: { spin: THREE.Group; radius: number }[]
  steered: THREE.Group[]
  /** Wheels at the back that steer the other way. */
  rearSteered: THREE.Group[]
  steeringWheel: THREE.Mesh | null
  /** Turns about the hitch. */
  trolley: THREE.Group | null
  ticks: Tick[]
}

export const makeMaterials = () => ({
  tool: material('#2863a5', { roughness: 0.5 }),
  dark: material('#25252a'),
  rubber: material('#1c1c1e', { roughness: 0.95 }),
  rim: material('#e9b52c', { roughness: 0.5 }),
  steel: material('#aab0b5', { metalness: 0.5, roughness: 0.35 }),
  glass: material('#a9d3e2', { transparent: true, opacity: 0.55 }),
  lamp: material('#fff3c2', { emissive: '#ffe9a0', emissiveIntensity: 0.5 }),
  skin: material('#9a6544'),
  shirt: material('#e8e2d4'),
  trouser: material('#3f4c63'),
  cloth: material('#e08a1e'),
  wood: material('#a8733d'),
  grain: material('#d9a83a'),
  seat: material('#33302d'),
  tank: material('#f1efe6', { roughness: 0.4 }),
  spray: material('#d8f0fa', { transparent: true, opacity: 0.35, depthWrite: false }),
})

export function drawings(
  mat: ReturnType<typeof makeMaterials>,
): Record<MachineKind, (k: Draft) => void> {
  const { tool, dark, rubber, rim, steel, glass, lamp, grain, seat, wood } = mat

  /** Returns the part that steers; the part inside it rolls. */
  function wheel(
    k: Draft,
    p: THREE.Object3D,
    radius: number,
    width: number,
    x: number,
    z: number,
    lugs = 0,
  ): THREE.Group {
    const hold = groupAt(p, x, radius, z)
    const spin = groupAt(hold)
    axle(spin, rubber, radius * (lugs ? 0.94 : 1), width, 0, 0, 0, 36)
    axle(spin, rim, radius * 0.58, width * 1.04, 0, 0, 0)
    axle(spin, dark, radius * 0.42, width * 1.06, 0, 0, 0)
    axle(spin, rim, radius * 0.17, width * 1.16, 0, 0, 0, 14)
    for (let i = 0; i < 5; i++)
      box(spin, rim, width * 1.1, radius * 0.95, radius * 0.13, 0, 0, 0).rotation.x = (i * PI) / 5
    for (let i = 0; i < lugs; i++)
      for (const side of [-1, 1]) {
        const t = ((i + (side > 0 ? 0.5 : 0)) / lugs) * 2 * PI
        const lug = box(spin, rubber, width * 0.56, radius * 0.1, radius * 0.09, 0, 0, 0)
        const out = radius * 0.95
        lug.position.set(side * width * 0.24, Math.cos(t) * out, Math.sin(t) * out)
        lug.rotation.set(t, side * 0.45, 0)
      }
    k.rolling.push({ spin, radius })
    return hold
  }

  function human(p: THREE.Object3D, x: number, y: number, z: number, sitting: boolean) {
    const g = groupAt(p, x, y, z)
    const ball = (r: number) => new THREE.SphereGeometry(r, 18, 14)
    add(g, new THREE.CylinderGeometry(0.17, 0.2, 0.55, 14), mat.shirt, 0, 0.3, 0)
    add(g, ball(0.125), mat.skin, 0, 0.74, 0)
    add(g, new THREE.SphereGeometry(0.15, 18, 12, 0, 2 * PI, 0, 1.45), mat.cloth, 0, 0.79, -0.02)
    for (const e of [-0.045, 0.045]) add(g, ball(0.016), dark, e, 0.755, 0.118)
    add(g, ball(0.022), mat.skin, 0, 0.725, 0.128)
    const limb = (m: THREE.Material, lx: number, ly: number, length: number, r: number) => {
      const joint = groupAt(g, lx, ly, 0)
      add(joint, new THREE.CylinderGeometry(r, r * 0.8, length, 10), m, 0, -length / 2, 0)
      return joint
    }
    const leftLeg = limb(mat.trouser, -0.1, 0.05, 0.8, 0.08)
    const rightLeg = limb(mat.trouser, 0.1, 0.05, 0.8, 0.08)
    const leftArm = limb(mat.shirt, -0.22, 0.52, 0.6, 0.055)
    const rightArm = limb(mat.shirt, 0.22, 0.52, 0.6, 0.055)
    if (sitting) {
      for (const l of [leftLeg, rightLeg]) {
        l.rotation.x = -1.25
        l.scale.y = 0.75
      }
      for (const a of [leftArm, rightArm]) a.rotation.x = -1.05
    }
    return { g, leftLeg, rightLeg, leftArm, rightArm }
  }

  function tractor(k: Draft): void {
    const { body: p, paint } = k
    box(p, dark, 0.46, 0.34, 2.5, 0, 0.72, 0.35)
    const bonnet: Outline = [
      [0.2, 0.86], [1.72, 0.86], [1.82, 1], [1.78, 1.28], [1.6, 1.38], [0.2, 1.5],
    ]
    slab(p, paint, bonnet, 0.66)
    box(p, dark, 0.5, 0.4, 0.05, 0, 1.08, 1.86)
    for (const x of [-0.2, 0.2]) add(p, new THREE.SphereGeometry(0.075, 14, 10), lamp, x, 1.24, 1.83)
    for (const x of [-0.345, 0.345])
      for (let i = 0; i < 4; i++) box(p, dark, 0.02, 0.22, 0.07, x, 1.14, 0.75 + i * 0.17)
    rod(p, dark, 0.045, [0.2, 1.35, 1.05], [0.2, 2.05, 1.05])
    rod(p, steel, 0.035, [0.2, 2.02, 1.05], [0.2, 2.16, 0.98])
    box(p, dark, 1, 0.07, 0.95, 0, 0.82, -0.28)
    box(p, seat, 0.46, 0.12, 0.44, 0, 1.12, -0.55)
    box(p, seat, 0.46, 0.42, 0.1, 0, 1.36, -0.78)
    rod(p, dark, 0.025, [0, 1.2, 0.3], [0, 1.52, 0.02])
    k.steeringWheel = loose(add(p, new THREE.TorusGeometry(0.19, 0.022, 8, 24), dark, 0, 1.54, 0))
    k.steeringWheel.rotation.x = -1
    for (const x of [-0.78, 0.78]) {
      slab(p, paint, arc(-0.7, 0.8, 0.88, 0.94, 0.25, 2.75), 0.46, x, 0.012)
      rod(p, dark, 0.03, [x * 0.72, 0.9, -1.05], [x * 0.72, 2.3, -1.05])
      rod(p, dark, 0.03, [x * 0.72, 0.9, 0.16], [x * 0.72, 2.3, 0.1])
      box(p, lamp, 0.1, 0.07, 0.04, x * 0.72, 2.2, 0.14)
    }
    slab(p, paint, [[-1.3, 2.3], [0.4, 2.3], [0.46, 2.34], [0.35, 2.4], [-1.2, 2.42]], 1.4)
    human(p, 0, 1.18, -0.52, true)
    for (const x of [-0.78, 0.78]) {
      wheel(k, p, 0.8, 0.42, x, -0.7, 13)
      k.steered.push(wheel(k, p, 0.46, 0.26, x * 0.92, 1.28, 11))
    }
    axle(p, dark, 0.09, 1.5, 0, 0.8, -0.7)
    axle(p, dark, 0.06, 1.3, 0, 0.46, 1.28)
  }

  function tractorWithHitch(k: Draft, z = -1.95): THREE.Group {
    tractor(k)
    const p = k.body
    for (const x of [-0.42, 0.42]) {
      rod(p, steel, 0.035, [x * 0.7, 0.62, -1.15], [x, 0.55, z])
      rod(p, tool, 0.035, [x, 0.5, z], [0, 1.18, z])
    }
    rod(p, steel, 0.035, [0, 0.95, -1.1], [0, 1.15, z])
    return p
  }

  return {
    tractor,

    cultivator(k) {
      const g = groupAt(tractorWithHitch(k))
      for (const z of [-1.95, -2.4]) box(g, tool, 2.3, 0.1, 0.1, 0, 0.6, z)
      for (const x of [-1.1, 0, 1.1]) box(g, tool, 0.08, 0.08, 0.5, x, 0.6, -2.17)
      for (let i = 0; i < 9; i++) {
        const x = -1.08 + i * 0.27
        const z = i % 2 ? -1.95 : -2.4
        const tine = new THREE.TorusGeometry(0.25, 0.028, 8, 18, PI * 1.1)
        add(g, tine, steel, x, 0.33, z).rotation.y = PI / 2
        box(g, steel, 0.09, 0.2, 0.03, x, 0.1, z + 0.05).rotation.x = 0.6
      }
      k.ticks.push((_d, t, _dt, moving) => {
        g.position.y = moving ? Math.sin(t * 31) * 0.012 : 0
      })
    },

    rotavator(k) {
      const p = tractorWithHitch(k)
      slab(p, tool, arc(-2.25, 0.42, 0.4, 0.44, 0.1, 2.9), 2.1, 0, 0.01)
      const side: Outline = [[-2.68, 0.2], [-1.82, 0.2], [-1.85, 0.7], [-2.1, 0.88], [-2.5, 0.82]]
      for (const x of [-1.07, 1.07]) slab(p, tool, side, 0.06, x, 0.01)
      box(p, tool, 0.3, 0.3, 0.4, 0, 0.92, -2.15)
      const rotor = groupAt(p, 0, 0.38, -2.25)
      axle(rotor, dark, 0.07, 2.05, 0, 0, 0)
      for (let i = 0; i < 9; i++)
        for (let j = 0; j < 4; j++) {
          const blade = groupAt(rotor, -0.96 + i * 0.24)
          blade.rotation.x = (j * PI) / 2 + i * 0.35
          box(blade, steel, 0.05, 0.3, 0.06, 0, 0.2, 0)
          box(blade, steel, 0.13, 0.04, 0.09, 0.04, 0.34, 0)
        }
      const back: Outline = [[-2.95, 0.12], [-2.91, 0.12], [-2.66, 0.5], [-2.7, 0.5]]
      const flap = loose(slab(p, steel, back, 2, 0, 0))
      k.ticks.push((_d, t, dt, moving) => {
        if (moving) rotor.rotation.x += dt * 11
        flap.position.y = moving ? Math.sin(t * 24) * 0.01 : 0
      })
    },

    plough(k) {
      const p = tractorWithHitch(k)
      rod(p, tool, 0.07, [-0.65, 0.72, -1.95], [0.65, 0.72, -3.5])
      rod(p, tool, 0.05, [-0.5, 0.72, -1.95], [0.5, 0.72, -1.95])
      for (let i = 0; i < 3; i++) {
        const x = -0.5 + i * 0.46
        const z = -2.15 - i * 0.55
        rod(p, tool, 0.045, [x, 0.72, z], [x, 0.2, z])
        const plate = new THREE.CylinderGeometry(0.42, 0.42, 0.5, 16, 1, true, 0, 1.5)
        add(p, plate, steel, x - 0.25, 0.33, z - 0.3).rotation.set(0.25, 0.35, 0.5)
        box(p, dark, 0.36, 0.04, 0.16, x + 0.05, 0.04, z + 0.12).rotation.y = 0.6
      }
      wheel(k, p, 0.26, 0.12, 0.82, -3.45)
      rod(p, tool, 0.035, [0.65, 0.72, -3.45], [0.8, 0.28, -3.45])
    },

    'seed drill'(k) {
      const p = tractorWithHitch(k)
      slab(p, tool, [[-2.75, 1.45], [-2.05, 1.45], [-2.2, 0.95], [-2.6, 0.95]], 2.4)
      box(p, grain, 2.25, 0.03, 0.58, 0, 1.49, -2.4)
      box(p, tool, 2.5, 0.1, 0.1, 0, 0.62, -2.15)
      for (let i = 0; i < 9; i++) {
        const x = -1.04 + i * 0.26
        const spin = groupAt(p, x, 0.2, -2.5)
        axle(spin, steel, 0.2, 0.025, 0, 0, 0)
        box(spin, dark, 0.035, 0.36, 0.05, 0, 0, 0)
        box(spin, dark, 0.035, 0.05, 0.36, 0, 0, 0)
        k.rolling.push({ spin, radius: 0.2 })
        rod(p, dark, 0.022, [x, 0.95, -2.4], [x, 0.3, -2.55])
        rod(p, tool, 0.025, [x, 0.62, -2.15], [x, 0.2, -2.5])
      }
      for (const x of [-1.4, 1.4]) {
        wheel(k, p, 0.36, 0.14, x, -2.4, 10)
        rod(p, tool, 0.04, [x * 0.85, 0.62, -2.15], [x, 0.36, -2.4])
      }
    },

    sprayer(k) {
      const p = tractorWithHitch(k, -1.75)
      axle(p, mat.tank, 0.5, 1.25, 0, 1.12, -2.2).scale.y = 1.1
      add(p, new THREE.CylinderGeometry(0.15, 0.15, 0.1, 18), dark, 0, 1.7, -2.2)
      box(p, tool, 1.2, 0.12, 0.8, 0, 0.52, -2.15)
      for (const side of [-1, 1]) {
        rod(p, tool, 0.035, [0, 0.82, -2.75], [side * 4, 0.82, -2.75])
        rod(p, tool, 0.025, [0, 1.3, -2.75], [side * 2.6, 0.84, -2.75])
      }
      rod(p, tool, 0.04, [0, 0.5, -2.75], [0, 1.35, -2.75])
      const spray = groupAt(p, 0, 0.42, -2.75)
      for (let i = 0; i < 15; i++)
        add(spray, new THREE.ConeGeometry(0.3, 0.72, 14, 1, true), mat.spray, -3.85 + i * 0.55)
      spray.visible = false
      k.ticks.push((_d, t, _dt, moving) => {
        spray.visible = moving
        spray.scale.z = 1 + 0.12 * Math.sin(t * 19)
      })
    },

    mower(k) {
      const p = tractorWithHitch(k, -1.75)
      box(p, tool, 1.5, 0.12, 0.14, 0.5, 0.62, -1.85)
      rod(p, tool, 0.05, [1.1, 0.62, -1.85], [1.25, 0.3, -2.15])
      box(p, k.paint, 1.9, 0.05, 0.95, 1.85, 0.46, -2.15).rotation.x = 0.05
      const discs = [1.38, 2.3].map((x) => {
        const g = groupAt(p, x, 0.14, -2.15)
        add(g, new THREE.CylinderGeometry(0.36, 0.4, 0.07, 28), steel)
        add(g, new THREE.CylinderGeometry(0.16, 0.2, 0.26, 18), rim, 0, 0.14, 0)
        for (let i = 0; i < 3; i++) {
          const a = groupAt(g)
          a.rotation.y = (i * 2 * PI) / 3
          box(a, dark, 0.1, 0.02, 0.18, 0, 0, 0.46)
          box(a, dark, 0.08, 0.02, 0.28, 0, 0.045, 0.2)
        }
        return g
      })
      k.ticks.push((_d, _t, dt, moving) => {
        if (moving) discs.forEach((g, i) => (g.rotation.y += (i ? 1 : -1) * dt * 13))
      })
    },

    trolley(k) {
      tractor(k)
      const hitch = -1.5
      const bar = 2.35 // from the hitch to the middle of the trolley
      rod(k.body, steel, 0.04, [0, 0.55, -1.1], [0, 0.55, hitch])
      k.trolley = groupAt(k.body, 0, 0, hitch)
      const g = groupAt(k.trolley, 0, 0, -bar)
      for (const x of [-0.4, 0.4]) rod(g, tool, 0.05, [0, 0.6, bar], [x, 0.72, 1.3])
      box(g, dark, 0.9, 0.16, 3, 0, 0.78, -0.2)
      box(g, tool, 1.9, 0.1, 3.2, 0, 0.92, -0.2)
      for (const x of [-0.95, 0.95]) {
        box(g, k.paint, 0.06, 0.62, 3.2, x, 1.26, -0.2)
        for (let i = 0; i < 5; i++) box(g, tool, 0.07, 0.66, 0.07, x * 1.04, 1.25, -1.68 + i * 0.74)
      }
      for (const z of [-1.8, 1.4]) box(g, k.paint, 1.9, 0.62, 0.06, 0, 1.26, z)
      const heap = new THREE.SphereGeometry(1, 28, 14, 0, 2 * PI, 0, PI / 2)
      add(g, heap, grain, 0, 1.42, -0.2).scale.set(0.9, 0.38, 1.55)
      for (const x of [-0.85, 0.85]) for (const z of [-1, 0.2]) wheel(k, g, 0.42, 0.24, x, z)
    },

    harvester(k) {
      const { body: p, paint } = k
      const hull: Outline = [[-3, 0.95], [0.7, 0.95], [0.9, 1.3], [0.75, 2.4], [-2.4, 2.5], [-3.1, 1.9]]
      slab(p, paint, hull, 1.7)
      slab(p, dark, [[-2.6, 2.45], [-0.5, 2.45], [-0.35, 2.85], [-2.75, 2.85]], 1.5)
      box(p, grain, 1.4, 0.05, 2, 0, 2.88, -1.5)
      slab(p, glass, [[0.35, 1.75], [1.5, 1.75], [1.65, 2.9], [0.35, 2.9]], 1.25, 0.1, 0.02)
      slab(p, paint, [[0.2, 2.9], [1.75, 2.9], [1.7, 3.02], [0.25, 3.04]], 1.4, 0.1)
      box(p, dark, 1.2, 0.1, 1.3, 0.1, 1.72, 0.95)
      human(p, 0.1, 2.02, 0.75, true)
      slab(p, dark, [[0.8, 0.85], [2.3, 0.3], [2.3, 0.62], [0.8, 1.4]], 0.9)
      const header: Outline = [
        [2.2, 0.12], [3.1, 0.12], [3.1, 0.18], [2.35, 0.3], [2.3, 0.95], [2.2, 0.95],
      ]
      slab(p, rim, header, 3.6, 0, 0.01)
      for (const x of [-1.8, 1.8])
        slab(p, paint, [[2.2, 0.12], [3.35, 0.12], [3.1, 0.6], [2.3, 1]], 0.06, x, 0.01)
      const reel = groupAt(p, 0, 0.92, 2.95)
      axle(reel, dark, 0.05, 3.5, 0, 0, 0)
      for (let i = 0; i < 6; i++) {
        const bar = groupAt(reel)
        bar.rotation.x = (i * PI) / 3
        box(bar, rim, 3.5, 0.06, 0.05, 0, 0.5, 0)
        for (const x of [-1.7, 0, 1.7]) box(bar, rim, 0.04, 0.5, 0.04, x, 0.25, 0)
        for (let j = 0; j < 13; j++)
          box(bar, steel, 0.018, 0.16, 0.018, -1.62 + j * 0.27, 0.57, 0.02)
      }
      for (const x of [-1.75, 1.75]) rod(p, dark, 0.04, [x, 0.92, 2.95], [x, 0.8, 2.25])
      rod(p, rim, 0.13, [-0.95, 2.35, -0.1], [-0.95, 2.6, -3.4])
      for (const x of [-1.05, 1.05]) {
        wheel(k, p, 0.88, 0.55, x, 0.35, 14)
        k.rearSteered.push(wheel(k, p, 0.5, 0.32, x * 0.85, -2.45, 11))
      }
      k.ticks.push((d) => {
        reel.rotation.x += d * 1.15
      })
    },

    axe(k) {
      const { g, leftLeg, rightLeg, leftArm, rightArm } = human(k.body, 0, 0.79, 0, false)
      const axe = groupAt(rightArm, 0, -0.58, 0)
      rod(axe, wood, 0.02, [0, 0, -0.32], [0, 0, 0.42])
      slab(axe, steel, [[0.3, -0.02], [0.42, -0.02], [0.46, -0.22], [0.26, -0.22]], 0.04, 0, 0.005)
      let walked = 0
      const step: Tick = (d, _t, _dt, moving) => {
        walked += d * 4.2
        const s = moving ? Math.sin(walked) * 0.55 : 0
        leftLeg.rotation.x = s
        rightLeg.rotation.x = -s
        leftArm.rotation.x = -s * 0.8
        rightArm.rotation.x = s * 0.5 - 0.25
        g.position.y = 0.79 - Math.abs(s) * 0.06
      }
      step(0, 0, 0, false)
      k.ticks.push(step)
    },
  }
}

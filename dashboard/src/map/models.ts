/**
 * Turns the drawn machines into models for the map (design D1, D5, D7 of
 * dashboard-machine-models): facing +y (north) with +z up, the middle of the main body on
 * the GPS position, and moved by one `animate` call per frame.
 */
import * as THREE from 'three'
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js'
import type { MachineKind } from '../lib/machineKind'
import { type Draft, drawings, makeMaterials } from './drawings'
import { followHitch, turnBetween } from './motion'
import { material } from './shapes'

const TROLLEY_M = 3.9 // from the hitch to the trolley's wheels, which decides how it swings

export interface Motion {
  /** Metres driven since the last frame, already divided by the model's scale. */
  metres: number
  /** Radians clockwise from north. */
  heading: number
  /** How far the front wheels are turned, radians; right is positive. */
  steer: number
  /** Seconds. */
  time: number
  dt: number
  moving: boolean
}

export interface Model extends Pick<Draft, 'paint' | 'rolling' | 'steered' | 'trolley'> {
  group: THREE.Group
  /** The length used to keep it readable from far away, metres. */
  size: number
  /** Metres. */
  height: number
  animate: (m: Motion) => void
  /** Put a pulled trolley straight behind, after the model was placed somewhere new. */
  straighten: (heading: number) => void
  dispose: () => void
}

/** Where the middle of the main body is along the drawing, and its size from far away. */
const LAYOUT = {
  tractor: { middle: 0.16, size: 3.4, height: 2.45 },
  harvester: { middle: 0.06, size: 5, height: 3.1 },
  axe: { middle: 0, size: 1.8, height: 1.75 },
}

/**
 * Builds models. Those of one kind share their shapes, and everything that never moves
 * against its neighbours is merged, so a machine costs tens of draw calls, not hundreds.
 */
export class ModelKit {
  private materials = makeMaterials()
  private draw = drawings(this.materials)
  private shapes = new Map<string, THREE.BufferGeometry>()

  build(kind: MachineKind): Model {
    const draft: Draft = {
      body: new THREE.Group(),
      paint: material('#c4211c', { roughness: 0.4 }),
      rolling: [],
      steered: [],
      rearSteered: [],
      steeringWheel: null,
      trolley: null,
      ticks: [],
    }
    this.draw[kind](draft)
    this.merge(kind, draft.body)

    const { middle, size, height } = LAYOUT[kind === 'harvester' || kind === 'axe' ? kind : 'tractor']
    draft.body.position.z = -middle
    const turned = new THREE.Group()
    const [x, y, z] = [[-1, 0, 0], [0, 0, 1], [0, 1, 0]].map((a) => new THREE.Vector3().fromArray(a))
    turned.quaternion.setFromRotationMatrix(new THREE.Matrix4().makeBasis(x!, y!, z!))
    turned.add(draft.body)
    const group = new THREE.Group()
    group.add(turned)
    group.traverse((o) => (o.frustumCulled = false))

    const { paint, rolling, steered, rearSteered, steeringWheel, trolley, ticks } = draft
    let trolleyHeading = 0
    return {
      group,
      paint,
      size,
      height,
      rolling,
      steered,
      trolley,
      animate: ({ metres, heading, steer, time, dt, moving }) => {
        for (const w of rolling) w.spin.rotation.x += metres / w.radius
        for (const w of steered) w.rotation.y = -steer
        for (const w of rearSteered) w.rotation.y = steer
        if (steeringWheel) steeringWheel.rotation.z = steer * 3
        if (trolley) {
          trolleyHeading = followHitch(trolleyHeading, heading, metres, TROLLEY_M)
          trolley.rotation.y = -turnBetween(heading, trolleyHeading)
        }
        for (const tick of ticks) tick(metres, time, dt, moving)
      },
      straighten: (heading) => {
        trolleyHeading = heading
        if (trolley) trolley.rotation.y = 0
      },
      dispose: () => paint.dispose(),
    }
  }

  dispose(): void {
    for (const g of this.shapes.values()) g.dispose()
    for (const m of Object.values(this.materials)) m.dispose()
    this.shapes.clear()
  }

  /** In each group, join the meshes of one material into one. */
  private merge(kind: string, root: THREE.Group): void {
    const groups: THREE.Object3D[] = []
    root.traverse((o) => {
      if (!(o instanceof THREE.Mesh)) groups.push(o)
    })
    groups.forEach((group, g) => {
      const byMaterial = new Map<THREE.Material, THREE.Mesh[]>()
      group.children
        .filter((c): c is THREE.Mesh => c instanceof THREE.Mesh)
        .forEach((mesh, i) => {
          if (mesh.userData.loose) {
            mesh.geometry = this.shape(`${kind}/${g}/loose ${i}`, () => mesh.geometry)
            return
          }
          const m = mesh.material as THREE.Material
          byMaterial.set(m, [...(byMaterial.get(m) ?? []), mesh])
          group.remove(mesh)
        })
      let n = 0
      for (const [m, meshes] of byMaterial) {
        const joined = this.shape(`${kind}/${g}/${n++}`, () =>
          mergeGeometries(
            meshes.map((mesh) => {
              mesh.updateMatrix()
              const flat = mesh.geometry.index ? mesh.geometry.toNonIndexed() : mesh.geometry
              return flat.applyMatrix4(mesh.matrix)
            }),
          ),
        )
        group.add(new THREE.Mesh(joined, m))
      }
    })
  }

  private shape(key: string, make: () => THREE.BufferGeometry): THREE.BufferGeometry {
    let g = this.shapes.get(key)
    if (!g) this.shapes.set(key, (g = make()))
    return g
  }
}

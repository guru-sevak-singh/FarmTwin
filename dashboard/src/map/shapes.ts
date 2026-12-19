/**
 * Simple solid shapes for the machine models. Machines face +z with +y up, in metres,
 * standing on y = 0.
 */
import * as THREE from 'three'

const PI = Math.PI
type Vec3 = [number, number, number]
/** Points of a side view: [z, y]. */
export type Outline = [number, number][]

export const material = (color: string, more: THREE.MeshStandardMaterialParameters = {}) =>
  new THREE.MeshStandardMaterial({ color, roughness: 0.7, side: THREE.DoubleSide, ...more })

export function add(
  parent: THREE.Object3D,
  geometry: THREE.BufferGeometry,
  m: THREE.Material,
  x = 0,
  y = 0,
  z = 0,
): THREE.Mesh {
  const mesh = new THREE.Mesh(geometry, m)
  mesh.position.set(x, y, z)
  parent.add(mesh)
  return mesh
}

/** Keep a mesh that moves on its own out of the merging in models.ts. */
export function loose(mesh: THREE.Mesh): THREE.Mesh {
  mesh.userData.loose = true
  return mesh
}

export function groupAt(parent: THREE.Object3D, x = 0, y = 0, z = 0): THREE.Group {
  const g = new THREE.Group()
  g.position.set(x, y, z)
  parent.add(g)
  return g
}

export const box = (
  p: THREE.Object3D,
  m: THREE.Material,
  w: number,
  h: number,
  d: number,
  x: number,
  y: number,
  z: number,
) => add(p, new THREE.BoxGeometry(w, h, d), m, x, y, z)

export function rod(
  p: THREE.Object3D,
  m: THREE.Material,
  radius: number,
  a: Vec3,
  b: Vec3,
): THREE.Mesh {
  const from = new THREE.Vector3(...a)
  const to = new THREE.Vector3(...b)
  const mesh = add(p, new THREE.CylinderGeometry(radius, radius, from.distanceTo(to), 10), m)
  mesh.position.copy(from).lerp(to, 0.5)
  const up = new THREE.Vector3(0, 1, 0)
  mesh.quaternion.setFromUnitVectors(up, to.sub(from).normalize())
  return mesh
}

/** A cylinder lying across the machine. */
export function axle(
  p: THREE.Object3D,
  m: THREE.Material,
  radius: number,
  width: number,
  x: number,
  y: number,
  z: number,
  sides = 28,
): THREE.Mesh {
  return add(p, new THREE.CylinderGeometry(radius, radius, width, sides).rotateZ(PI / 2), m, x, y, z)
}

/** A side view, given a width across. */
export function slab(
  p: THREE.Object3D,
  m: THREE.Material,
  outline: Outline,
  width: number,
  x = 0,
  bevel = 0.04,
): THREE.Mesh {
  const shape = new THREE.Shape(outline.map((q) => new THREE.Vector2(...q)))
  const geometry = new THREE.ExtrudeGeometry(shape, {
    depth: width - 2 * bevel,
    bevelEnabled: bevel > 0,
    bevelSize: bevel,
    bevelThickness: bevel,
    bevelSegments: 3,
    curveSegments: 16,
  })
  return add(p, geometry.translate(0, 0, -width / 2 + bevel).rotateY(-PI / 2), m, x)
}

/** The side view of a curved plate, such as a mudguard. */
export function arc(
  cz: number,
  cy: number,
  inner: number,
  outer: number,
  a: number,
  b: number,
): Outline {
  const out: Outline = []
  const steps = 18
  const at = (r: number, i: number): [number, number] => {
    const t = a + ((b - a) * i) / steps
    return [cz + r * Math.cos(t), cy + r * Math.sin(t)]
  }
  for (let i = 0; i <= steps; i++) out.push(at(outer, i))
  for (let i = steps; i >= 0; i--) out.push(at(inner, i))
  return out
}

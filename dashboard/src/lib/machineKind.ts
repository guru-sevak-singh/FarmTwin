/** Which 3D model stands for a machine: chosen from its type, which is free text. */
export const MACHINE_KINDS = [
  'tractor',
  'cultivator',
  'rotavator',
  'plough',
  'seed drill',
  'sprayer',
  'mower',
  'trolley',
  'harvester',
  'axe',
] as const
export type MachineKind = (typeof MACHINE_KINDS)[number]

const squash = (text: string) => text.toLowerCase().replace(/[\s_-]+/g, '')

/** Other names for the same machine, already squashed. */
const OTHER_NAMES: Record<string, MachineKind> = {
  fieldcultivator: 'cultivator',
  rotovator: 'rotavator',
  rotarytiller: 'rotavator',
  tiller: 'rotavator',
  plow: 'plough',
  mouldboardplough: 'plough',
  moldboardplow: 'plough',
  seeder: 'seed drill',
  boomsprayer: 'sprayer',
  grasscutter: 'mower',
  lawnmower: 'mower',
  trailer: 'trolley',
  wagon: 'trolley',
  combine: 'harvester',
  combineharvester: 'harvester',
  person: 'axe',
  worker: 'axe',
  handtool: 'axe',
}
const BY_NAME = new Map<string, MachineKind>([
  ...Object.entries(OTHER_NAMES),
  ...MACHINE_KINDS.map((kind) => [squash(kind), kind] as const),
])

export const kindOf = (type: string | null | undefined): MachineKind =>
  BY_NAME.get(squash(type ?? '')) ?? 'tractor'

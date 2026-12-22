import { createBoxGeometry, createSphereGeometry } from '@forgeax/engine/geometry';
import { definePack } from '@forgeax/engine/pack/source';
import { Materials } from '@forgeax/engine/render';
import type { AssetGuid, MeshAsset } from '@forgeax/engine/types';
import { ok } from '@forgeax/engine/types';
import { assetGuid, PACKAGE_IDS } from '../shared/asset-refs.ts';

export const TOWN_MESH_KEYS = [
  'mesh/tile', 'mesh/resource', 'mesh/place', 'mesh/agent',
  'mesh/animal', 'mesh/project',
] as const;
export type TownMeshKey = typeof TOWN_MESH_KEYS[number];

export const TOWN_MATERIAL_GUID: AssetGuid = assetGuid(PACKAGE_IDS.townGeometry, 'material/town-tint');

export function townMeshGuid(key: TownMeshKey): AssetGuid {
  return assetGuid(PACKAGE_IDS.townGeometry, key);
}

function withMaterial(mesh: MeshAsset, sourceKey: string): MeshAsset {
  return {
    ...mesh,
    materialSlots: [{ slotName: 'surface', sourceKey, defaultMaterial: TOWN_MATERIAL_GUID }],
  };
}

export default definePack({
  schemaVersion: '2.0.0',
  packageId: PACKAGE_IDS.townGeometry,
  name: 'mytown / Geometry',
  build: () => {
    const tile = createBoxGeometry(2, 0.5, 2);
    if (!tile.ok) return tile;
    const resource = createSphereGeometry(0.36, 12, 8);
    if (!resource.ok) return resource;
    const place = createBoxGeometry(1.5, 1.1, 1.5);
    if (!place.ok) return place;
    const agent = createBoxGeometry(0.55, 1.3, 0.55);
    if (!agent.ok) return agent;
    const animal = createBoxGeometry(0.45, 0.35, 0.65);
    if (!animal.ok) return animal;
    const project = createBoxGeometry(1.3, 0.35, 1.3);
    if (!project.ok) return project;
    return ok({
      'material/town-tint': Materials.standard({
        baseColor: [1, 1, 1, 1], metallic: 0, roughness: 0.85,
      }),
      'mesh/tile': withMaterial(tile.value, 'mytown:tile'),
      'mesh/resource': withMaterial(resource.value, 'mytown:resource'),
      'mesh/place': withMaterial(place.value, 'mytown:place'),
      'mesh/agent': withMaterial(agent.value, 'mytown:agent'),
      'mesh/animal': withMaterial(animal.value, 'mytown:animal'),
      'mesh/project': withMaterial(project.value, 'mytown:project'),
    });
  },
});

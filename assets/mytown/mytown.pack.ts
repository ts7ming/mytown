import { defineComponent, defineSystem, FixedUpdate, Time, Update } from '@forgeax/engine/ecs';
import type { EntityHandle, World } from '@forgeax/engine/ecs';
import { createPrimitiveMesh } from '@forgeax/engine/geometry';
import { MeshFilter, MeshRenderer } from '@forgeax/engine/render';
import { Name, PropagateTransforms, Transform } from '@forgeax/engine/scene';
import { definePack } from '@forgeax/engine/pack/source';
import type { Plugin } from '@forgeax/engine/plugin';
import { ok } from '@forgeax/engine/types';
import type { AssetHandle } from '@forgeax/engine/types';
import { PACKAGE_IDS } from '../shared/asset-refs.ts';
import { MytownHud, toHudState } from '../shared/mytown-protocol.ts';
import type { MytownCommand, MytownHudState } from '../shared/mytown-protocol.ts';
import { SimulationEngine } from './sim/engine.ts';
import { mergeSettings } from './sim/settings.ts';
import { TERRAIN_CODES } from './sim/state.ts';
import type { JsonObject, WorldState } from './sim/types.ts';

/** ECS 中标记由模拟同步生成的实体，便于清理与检索。 */
export const TownEntity = defineComponent('MytownEntity', {
  key: { type: 'string', default: '' },
  kind: { type: 'string', default: '' },
});

const TILE_SIZE = 2;
const TERRAIN_RADIUS = 11;
const AGENT_COLORS = ['#0969da', '#8250df', '#bc4c00', '#1a7f37', '#9a6700', '#0550df'];

function hexToTint(hex: string): [number, number, number, number] {
  const match = /^#([0-9a-f]{6})$/i.exec(hex.trim());
  if (!match) return [0.7, 0.7, 0.7, 1];
  const value = parseInt(match[1], 16);
  const toLinear = (channel: number) => {
    const s = channel / 255;
    return s <= 0.04045 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
  };
  return [
    toLinear((value >> 16) & 255),
    toLinear((value >> 8) & 255),
    toLinear(value & 255),
    1,
  ];
}

type MeshKind = 'cube' | 'sphere';

interface DesiredEntity {
  key: string;
  kind: MeshKind;
  label: string;
  pos: [number, number, number];
  scale: [number, number, number];
  tint: [number, number, number, number];
}

function desiredEntities(state: WorldState): DesiredEntity[] {
  const center = state.agents.find(a => a.is_user) ?? state.agents[0];
  const cx = center?.x ?? Math.floor(state.map.width / 2);
  const cy = center?.y ?? Math.floor(state.map.height / 2);
  const toWorld = (x: number, y: number, height: number): [number, number, number] => [
    (x - cx) * TILE_SIZE, height, (y - cy) * TILE_SIZE,
  ];
  const items: DesiredEntity[] = [];

  for (let y = Math.max(0, cy - TERRAIN_RADIUS); y <= Math.min(state.map.height - 1, cy + TERRAIN_RADIUS); y++) {
    for (let x = Math.max(0, cx - TERRAIN_RADIUS); x <= Math.min(state.map.width - 1, cx + TERRAIN_RADIUS); x++) {
      const code = (state.map.tiles[y]?.[x] ?? 'g') as keyof typeof TERRAIN_CODES;
      const info = TERRAIN_CODES[code] ?? TERRAIN_CODES.g;
      items.push({
        key: `tile:${x},${y}`, kind: 'cube', label: info.label,
        pos: toWorld(x, y, info.height), scale: [1, 1, 1], tint: hexToTint(info.color),
      });
    }
  }
  for (const r of state.resources) {
    const info = TERRAIN_CODES[(state.map.tiles[r.y]?.[r.x] ?? 'g') as keyof typeof TERRAIN_CODES] ?? TERRAIN_CODES.g;
    items.push({
      key: `res:${r.id}`, kind: 'sphere', label: r.kind,
      pos: toWorld(r.x, r.y, info.height + 0.45), scale: [1, 1, 1], tint: hexToTint(r.color),
    });
  }
  for (const p of state.places) {
    const info = TERRAIN_CODES[(state.map.tiles[p.y]?.[p.x] ?? 'g') as keyof typeof TERRAIN_CODES] ?? TERRAIN_CODES.g;
    items.push({
      key: `place:${p.id}`, kind: 'cube', label: p.label,
      pos: toWorld(p.x, p.y, info.height + 0.7), scale: [1, 1, 1], tint: hexToTint(p.color),
    });
  }
  for (const p of state.projects) {
    const info = TERRAIN_CODES[(state.map.tiles[p.y]?.[p.x] ?? 'g') as keyof typeof TERRAIN_CODES] ?? TERRAIN_CODES.g;
    items.push({
      key: `project:${p.id}`, kind: 'cube', label: p.label,
      pos: toWorld(p.x, p.y, info.height + 0.3), scale: [1, 1, 1], tint: [0.85, 0.6, 0.15, 1],
    });
  }
  for (const a of state.animals) {
    const info = TERRAIN_CODES[(state.map.tiles[a.y]?.[a.x] ?? 'g') as keyof typeof TERRAIN_CODES] ?? TERRAIN_CODES.g;
    items.push({
      key: `animal:${a.id}`, kind: 'cube', label: a.kind,
      pos: toWorld(a.x, a.y, info.height + 0.35), scale: [1, 1, 1], tint: hexToTint(a.color),
    });
  }
  state.agents.forEach((a, index) => {
    const info = TERRAIN_CODES[(state.map.tiles[a.y]?.[a.x] ?? 'g') as keyof typeof TERRAIN_CODES] ?? TERRAIN_CODES.g;
    items.push({
      key: `agent:${a.id}`, kind: 'cube', label: a.name,
      pos: toWorld(a.x, a.y, info.height + 0.85),
      scale: a.is_mayor ? [1.15, 1.2, 1.15] : [1, 1, 1],
      tint: hexToTint(a.is_user ? '#cf222e' : (a.color === '#57606a' ? AGENT_COLORS[index % AGENT_COLORS.length] : a.color)),
    });
  });
  return items;
}

function syncEntities(world: World, state: WorldState | null,
                      handles: Map<string, EntityHandle>, meshes: Record<MeshKind, AssetHandle<'mesh'>>): void {
  const desired = state ? desiredEntities(state) : [];
  const wanted = new Set(desired.map(item => item.key));
  for (const [key, entity] of handles) {
    if (!wanted.has(key)) {
      world.despawn(entity).unwrap();
      handles.delete(key);
    }
  }
  for (const item of desired) {
    let entity = handles.get(item.key);
    if (!entity) {
      entity = world.spawn().unwrap();
      world.addComponent(entity, { component: Name, data: { value: item.label } }).unwrap();
      world.addComponent(entity, { component: TownEntity, data: { key: item.key, kind: item.kind } }).unwrap();
      world.addComponent(entity, {
        component: MeshFilter,
        data: { assetHandle: meshes[item.kind] },
      }).unwrap();
      world.addComponent(entity, {
        component: MeshRenderer, data: { materials: [], tint: item.tint },
      }).unwrap();
      world.addComponent(entity, {
        component: Transform, data: { pos: item.pos, scale: item.scale, quat: [0, 0, 0, 1] },
      }).unwrap();
      handles.set(item.key, entity);
    } else {
      world.set(entity, Name, { value: item.label }).unwrap();
      world.set(entity, Transform, { pos: item.pos, scale: item.scale, quat: [0, 0, 0, 1] }).unwrap();
      world.set(entity, MeshRenderer, { materials: [], tint: item.tint }).unwrap();
    }
  }
}

export const mytown: Plugin.Object<Record<string, never>> = {
  name: 'mytown/simulation',
  inject: ['world', 'gameHost'],
  provide: 'mytownSim',
  async apply(ctx, _config) {
    const world = ctx.world;
    const host = ctx.gameHost;
    if (host === undefined) throw new Error('mytown/simulation requires the App-owned GameHost');
    const settings = mergeSettings();
    const engine = new SimulationEngine(settings);
    const handles = new Map<string, EntityHandle>();
    let meshes: Record<MeshKind, AssetHandle<'mesh'>> | undefined;
    let paused = false;
    let busy = false;
    let accumulator = 0;
    let uiState: MytownHudState = toHudState(null, {
      phase: engine.phase, error: engine.error, model: engine.model, provider: engine.provider,
      lastTickSeconds: engine.lastTickSeconds, thoughts: [], paused,
    });
    let hud: ReturnType<typeof MytownHud.publish> | undefined;

    const publishHud = () => {
      uiState = toHudState(engine.state, {
        phase: engine.phase, error: engine.error, model: engine.model, provider: engine.provider,
        lastTickSeconds: engine.lastTickSeconds,
        thoughts: engine.status().thoughts.slice(0, 12).map(t => `#${t.tick} ${t.soul}/${t.agent}：${t.thought}`),
        paused,
      });
      hud?.set(uiState);
    };

    await ctx.effect(async function* () {
      if (!host.assets) throw new Error('mytown/simulation requires GameHost.assets');
      const cubePayload = createPrimitiveMesh('cube');
      const spherePayload = createPrimitiveMesh('sphere');
      if (!cubePayload.ok || !spherePayload.ok) {
        throw new Error('创建 mytown 基础网格失败');
      }
      const cube = host.assets.create(cubePayload.value).unwrap();
      const sphere = host.assets.create(spherePayload.value).unwrap();
      meshes = { cube, sphere };
      yield () => {
        host.assets!.release(cube).unwrap();
        host.assets!.release(sphere).unwrap();
      };

      hud = host.port ? MytownHud.publish(host.port) : undefined;
      hud?.set(uiState);
      yield () => hud?.dispose();

      const lease = world.components.register(TownEntity);
      if (!lease.ok) throw new Error(`注册 TownEntity 失败：${lease.error}`);
      yield () => lease.value.dispose().unwrap();

      const unsubscribe = hud?.onCommand((command: MytownCommand) => {
        void handleCommand(command);
      });
      if (unsubscribe) yield unsubscribe;

      const tickSystem = defineSystem({
        name: 'mytown-tick',
        after: [FixedUpdate],
        before: [PropagateTransforms],
        queries: [],
        fn: () => {
          const dt = world.getResource(Time).delta;
          if (busy || engine.phase === 'generating') return;
          if (engine.state && !paused) {
            accumulator += dt;
            const interval = Math.max(0.05, settings.simulation.seconds_per_tick);
            if (accumulator >= interval) {
              accumulator = 0;
              busy = true;
              void engine.step()
                .catch(err => { engine.error = String(err).slice(0, 300); })
                .finally(() => { busy = false; publishHud(); });
            }
          }
          if (meshes) syncEntities(world, engine.state, handles, meshes);
          publishHud();
        },
      });
      world.addSystem(Update, tickSystem).unwrap();
      yield () => {
        world.removeSystem(Update, tickSystem).unwrap();
        for (const entity of handles.values()) world.despawn(entity).unwrap();
        handles.clear();
      };

      async function handleCommand(command: MytownCommand): Promise<void> {
        try {
          if (command.kind === 'generate') {
            if (busy) return;
            busy = true;
            await engine.generateWorld(command.keyword);
            publishHud();
          } else if (command.kind === 'command') {
            await engine.userIntent({ type: 'command', text: command.text });
          } else if (command.kind === 'talk') {
            await engine.userIntent({ type: 'talk', to_agent_id: command.agentId, text: command.text });
          } else if (command.kind === 'move') {
            await engine.userIntent({ type: 'move', x: command.x, y: command.y });
          } else if (command.kind === 'model') {
            engine.setModel(command.model);
          } else if (command.kind === 'provider') {
            if (busy) return;
            engine.setProvider(command.provider, command.apiKey);
          } else if (command.kind === 'pause') {
            paused = command.paused;
          } else if (command.kind === 'restore') {
            engine.restore(command.state as JsonObject);
          }
          publishHud();
        } catch (err) {
          engine.error = String(err).slice(0, 300);
          engine.phase = 'error';
          publishHud();
        } finally {
          if (command.kind === 'generate') busy = false;
        }
      }

      ctx.provide('mytownSim', { engine, getState: () => engine.state });
    }, 'mytown/simulation');
  },
};

export default definePack({
  schemaVersion: '2.0.0',
  plugins: true,
  packageId: PACKAGE_IDS.mytown,
  name: 'mytown / Simulation',
  build: () => ok({
    'plugin/mytown': {
      kind: 'plugin',
      module: { specifier: './mytown.pack.ts', export: 'mytown' },
      config: {},
    },
  }),
});

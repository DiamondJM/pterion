import * as THREE from 'three';

// Patient-space directions are shared by the reflection panels and their direct lights.
const KEY = [-260, 430, 360], RIM = [320, 140, -380], FILL = [220, -240, 420];

/** A compact radiance environment: linear HDR values, no images or baked highlights. */
export class LightingEnvironment extends THREE.Scene {
  constructor() {
    super();
    this.background = new THREE.Color(0.035, 0.045, 0.06);
    this.panelGeometry = new THREE.PlaneGeometry();
    // Large neutral sources give wet tissue broad reflections with a bright core;
    // the dim room between them leaves the folds readable. Radiance exceeds 1 here,
    // and stays HDR through PMREM; only the final displayed image is tone mapped.
    for (const [direction, width, height, radiance] of [
      [KEY, 5, 3, [22, 21.1, 20]],
      [RIM, 1.3, 4.5, [7, 8, 9.5]],
      [FILL, 4.5, 3, [1.4, 1.45, 1.5]],
    ]) {
      const material = new THREE.MeshBasicMaterial({ color: new THREE.Color(...radiance), toneMapped: false });
      const panel = new THREE.Mesh(this.panelGeometry, material);
      panel.position.fromArray(direction).setLength(8);
      panel.scale.set(width, height, 1);
      panel.lookAt(0, 0, 0);
      this.add(panel);
    }
  }

  dispose() {
    this.panelGeometry.dispose();
    for (const panel of this.children) panel.material.dispose();
  }
}

/** Fixed lights: orbiting the head changes reflections without an idle animation. */
export function createLighting(renderer, scene, lowPower) {
  const key = new THREE.DirectionalLight(0xfff3e8, 2.5);
  key.position.fromArray(KEY);
  key.castShadow = true;
  key.shadow.mapSize.set(lowPower ? 1024 : 2048, lowPower ? 1024 : 2048);
  Object.assign(key.shadow.camera, { left: -240, right: 240, top: 240, bottom: -280, near: 100, far: 1300 });
  key.shadow.bias = -0.0001;
  key.shadow.normalBias = 0.3;
  const rim = new THREE.DirectionalLight(0xd9e4ff, 0.45);
  rim.position.fromArray(RIM);
  const fill = new THREE.DirectionalLight(0xffffff, 0.55);
  fill.position.fromArray(FILL);
  scene.add(key, rim, fill);

  let target;
  function rebuildEnvironment() {
    const room = new LightingEnvironment(), pmrem = new THREE.PMREMGenerator(renderer);
    try {
      const next = pmrem.fromScene(room, 0.015);
      target?.dispose();
      target = next;
      scene.environment = target.texture;
    } finally {
      room.dispose();
      pmrem.dispose();
    }
  }
  rebuildEnvironment();
  return {
    key, rebuildEnvironment,
    // A section removes occluders and exposes the underside; keep it legible.
    setSection(on) { fill.intensity = on ? 1.2 : 0.55; },
    dispose() {
      if (scene.environment === target?.texture) scene.environment = null;
      target?.dispose();
      key.shadow.dispose();
      scene.remove(key, rim, fill);
    },
  };
}

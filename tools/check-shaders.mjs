// Node 24+: node tools/check-shaders.mjs. Checks the real material wiring without a GPU.
import assert from 'node:assert/strict';
import { registerHooks } from 'node:module';
import { readFile } from 'node:fs/promises';
registerHooks({ resolve(specifier, context, next) {
  if (specifier === 'three') return { url: new URL('../vendor/three.module.min.js', import.meta.url).href, shortCircuit: true };
  return next(specifier, context);
} });
const THREE = await import('three');
const tissue = await import('../src/tissue.js');
const carve = await import('../src/carve.js');
const { LightingEnvironment } = await import('../src/lighting.js');

// Construct the production materials without starting the app. Checking this section
// directly catches later hook assignments and clones that bypass detail or lose masks.
const source = await readFile(new URL('../src/main.js', import.meta.url), 'utf8');
const start = source.indexOf('const MASK ='), end = source.indexOf('/**\n * Per-vertex concavity');
assert.ok(start >= 0 && end > start, 'material section boundaries');
const dependencies = { THREE, ...tissue, ...carve };
const materials = Function(...Object.keys(dependencies), source.slice(start, end)
  + '\nreturn { mats, underside, duraEdgeMat, boneDepthMat, brainDepthMat, duraDepthMat, maskUniforms };')(...Object.values(dependencies));
const { mats, maskUniforms } = materials;
const entries = Object.entries(mats).flatMap(([key, set]) => Object.entries(set).map(([state, m]) => [`${key}.${state}`, m]));
for (const key of ['underside', 'duraEdgeMat', 'boneDepthMat', 'brainDepthMat', 'duraDepthMat']) entries.push([key, materials[key]]);
const programs = new Map();
let texture, detailed = 0;
function expand(code) {
  return code.replace(/#include <(\w+)>/g, (_, chunk) => {
    assert.ok(chunk in THREE.ShaderChunk, `unknown shader chunk ${chunk}`);
    return expand(THREE.ShaderChunk[chunk]);
  });
}
for (const [name, material] of entries) {
  const lib = THREE.ShaderLib[material.isMeshDepthMaterial ? 'depth' : 'physical'];
  const shader = { uniforms: THREE.UniformsUtils.clone(lib.uniforms), vertexShader: lib.vertexShader, fragmentShader: lib.fragmentShader };
  const color = material.color?.getHex();
  material.onBeforeCompile(shader);
  assert.equal(material.color?.getHex(), color, `${name}: selection tint changed`);
  const identity = `${material.type}:${material.customProgramCacheKey()}`;
  const code = `${expand(shader.vertexShader)}\n${expand(shader.fragmentShader)}`;
  if (programs.has(identity)) assert.equal(code, programs.get(identity), `${name}: shader cache collision`);
  else programs.set(identity, code);
  if (shader.uniforms.uTissueNoise) {
    if (texture) assert.strictEqual(shader.uniforms.uTissueNoise.value, texture);
    texture = shader.uniforms.uTissueNoise.value;
    assert.ok(shader.fragmentShader.indexOf('float tissueGrain') < shader.fragmentShader.indexOf('vec3 tissueGradient'));
    detailed++;
  }
  if (!material.isMeshDepthMaterial) assert.strictEqual(shader.uniforms.uMaskOn, maskUniforms.uMaskOn, `${name}: outline mask`);
  if (name.startsWith('bone.') || name === 'boneDepthMat') assert.strictEqual(shader.uniforms.uCarveOn, carve.carveUniforms.uCarveOn);
  if (name.startsWith('grey.') || name === 'brainDepthMat') assert.strictEqual(shader.uniforms.uResectOn, carve.resectUniforms.uResectOn);
  if (name.startsWith('dura.') || name === 'duraDepthMat') assert.strictEqual(shader.uniforms.uTornOn, carve.tornUniforms.uTornOn);
  if (name.startsWith('csf.') || material.isMeshDepthMaterial) assert.ok(!shader.uniforms.uTissueNoise, `${name}: unexpected surface shader`);
}
assert.equal(texture.image.data.byteLength, 32768);
assert.equal(mats.grey.base.customProgramCacheKey(), mats.white.base.customProgramCacheKey(), 'compatible tissues share programs');
assert.notEqual(mats.bone.base.customProgramCacheKey(), mats.tooth.base.customProgramCacheKey(), 'bone needs its cavity attribute');
// Explicit identities supplied by another material extension must survive composition.
const extension = new THREE.MeshStandardMaterial();
extension.customProgramCacheKey = () => 'existing-extension';
tissue.applyTissue(extension, 'bone');
assert.ok(extension.customProgramCacheKey().startsWith('existing-extension|'));

// The HDR panels must face the sampling origin, retain linear values above one,
// share geometry and release the temporary bake resources exactly once.
const room = new LightingEnvironment();
let released = 0;
room.panelGeometry.addEventListener('dispose', () => released++);
assert.equal(room.children.length, 3);
for (const panel of room.children) {
  assert.strictEqual(panel.geometry, room.panelGeometry);
  assert.equal(panel.material.toneMapped, false);
  assert.ok(Math.max(...panel.material.color.toArray()) > 1, 'HDR panel radiance');
  assert.ok(new THREE.Vector3(0, 0, 1).applyQuaternion(panel.quaternion).dot(panel.position.clone().normalize()) < -0.999, 'panel faces patient');
  panel.material.addEventListener('dispose', () => released++);
}
room.dispose();
assert.equal(released, 4);
console.log(`Shader composition passed: ${entries.length} materials, ${programs.size} program identities, ${detailed} detailed surfaces; GPU compilation still requires the browser.`);

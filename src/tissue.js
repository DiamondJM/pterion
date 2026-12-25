import * as THREE from 'three';

// Display finishes, not additional anatomy. All tissues remain nonmetallic; a thin
// clearcoat supplies the moist highlight without transmission or another draw pass.
const FINISH = {
  bone: { color: 0xe4d9c4, roughness: 0.72, envMapIntensity: 0.45 },
  tooth: { color: 0xeee8d9, roughness: 0.28, clearcoat: 0.24, clearcoatRoughness: 0.2 },
  grey: { color: 0xc8a99d, roughness: 0.48, clearcoat: 0.28, clearcoatRoughness: 0.26 },
  white: { color: 0xe6d8c4, roughness: 0.52, clearcoat: 0.2, clearcoatRoughness: 0.3 },
  limbic: { color: 0xd6b8a9, roughness: 0.48, clearcoat: 0.25, clearcoatRoughness: 0.26 },
  nucleus: { color: 0xb49289, roughness: 0.52, clearcoat: 0.2, clearcoatRoughness: 0.3 },
  plexus: { color: 0xb66c70, roughness: 0.4, clearcoat: 0.3, clearcoatRoughness: 0.24 },
  pia: { color: 0xce9e92, roughness: 0.4, clearcoat: 0.3, clearcoatRoughness: 0.24 },
  dura: { color: 0xcfc9c4, roughness: 0.62, clearcoat: 0.12, clearcoatRoughness: 0.35 },
  artery: { color: 0xad332c, roughness: 0.32, clearcoat: 0.38, clearcoatRoughness: 0.2 },
  vein: { color: 0x65516f, roughness: 0.34, clearcoat: 0.34, clearcoatRoughness: 0.22 },
  sinus: { color: 0x625a81, roughness: 0.38, clearcoat: 0.28, clearcoatRoughness: 0.24 },
  nerve: { color: 0xe7d296, roughness: 0.5, clearcoat: 0.12, clearcoatRoughness: 0.32 },
};

/** Apply before cloning the hover/selection materials, so their tints are retained. */
export function tissueOptions(key) { return FINISH[key] || {}; }

// x: relief in millimetres; y: albedo variation; z: roughness variation.
const DETAIL = {
  bone: [0.11, 0.13, 0.22], tooth: [0.008, 0.025, 0.04],
  grey: [0.025, 0.055, 0.1], white: [0.018, 0.035, 0.08],
  limbic: [0.025, 0.05, 0.1], nucleus: [0.025, 0.05, 0.1],
  plexus: [0.025, 0.06, 0.1], pia: [0.015, 0.04, 0.08],
  dura: [0.035, 0.05, 0.12], nerve: [0.015, 0.035, 0.07],
  artery: [0.012, 0.045, 0.08], vein: [0.012, 0.045, 0.08], sinus: [0.012, 0.045, 0.08],
};

// One 32 KiB, repeatable volume for every material. Hardware trilinear filtering
// replaces per-fragment noise hashes; nothing is fetched or rebuilt per structure.
let noiseTexture;
function surfaceNoise() {
  if (noiseTexture) return noiseTexture;
  const size = 32, data = new Uint8Array(size ** 3);
  let seed = 0x51f15e;
  for (let i = 0; i < data.length; i++) {
    seed ^= seed << 13; seed ^= seed >>> 17; seed ^= seed << 5;
    data[i] = seed >>> 24;
  }
  noiseTexture = new THREE.Data3DTexture(data, size, size, size);
  Object.assign(noiseTexture, {
    format: THREE.RedFormat, type: THREE.UnsignedByteType,
    minFilter: THREE.LinearFilter, magFilter: THREE.LinearFilter,
    wrapS: THREE.RepeatWrapping, wrapT: THREE.RepeatWrapping, wrapR: THREE.RepeatWrapping,
    unpackAlignment: 1, needsUpdate: true,
  });
  return noiseTexture;
}

const PARS = /* glsl */`
uniform highp sampler3D uTissueNoise;
uniform vec3 uTissueDetail;
varying vec3 vTissuePos;
float tissueNoise(vec3 p) { return texture(uTissueNoise, p * (1.0 / 32.0)).r; }
`;

const COLOR = /* glsl */`
// Patient-space millimetres keep detail the same size on every atlas structure.
float tissuePixel = max(length(dFdx(vTissuePos)), length(dFdy(vTissuePos)));
float tissueMedium = 1.0 - smoothstep(0.35, 0.9, tissuePixel * 0.85);
float tissueFine = 1.0 - smoothstep(0.35, 0.9, tissuePixel * 2.4);
float tissueMottle = 0.65 * tissueNoise(vTissuePos * 0.055)
  + 0.35 * tissueNoise(vTissuePos * 0.13 + 9.3) - 0.5;
float tissueGrain = (tissueNoise(vTissuePos * 0.85) - 0.5) * 0.7 * tissueMedium
  + (tissueNoise(vTissuePos * 2.4 + 17.1) - 0.5) * 0.3 * tissueFine;
// Multiplication preserves hover/selection hue. No drawn vessels, folds or lesions.
diffuseColor.rgb *= 1.0 + uTissueDetail.y * (1.8 * tissueMottle + tissueGrain);
`;

const BUMP = /* glsl */`
// Surface-gradient bump: no UV seams, mesh displacement, or extra geometry.
// Evaluate derivatives outside branches; detail fades before it becomes subpixel.
vec3 tissueDx = dFdx(-vViewPosition), tissueDy = dFdy(-vViewPosition);
vec3 tissueR1 = cross(tissueDy, normal), tissueR2 = cross(normal, tissueDx);
float tissueDet = dot(tissueDx, tissueR1);
vec3 tissueGradient = sign(tissueDet)
  * (dFdx(tissueGrain) * tissueR1 + dFdy(tissueGrain) * tissueR2);
normal = normalize(normal - uTissueDetail.x * tissueGradient / max(abs(tissueDet), 1e-8));
`;

/** Shader identity, separate from uniform values so soft tissues share programs. */
function tissueProgramKey(key) {
  return !DETAIL[key] ? '' : key === 'bone' ? 'tissue-bone-v1' : 'tissue-soft-v1';
}

/**
 * Compose after the existing carve/resect/mask hook. Only lit surface materials
 * need this; depth, picking, section caps and raymarched cut walls keep their shaders.
 */
function injectTissue(shader, key) {
  const detail = DETAIL[key];
  if (!detail) return;
  shader.uniforms.uTissueNoise = { value: surfaceNoise() };
  shader.uniforms.uTissueDetail = { value: new THREE.Vector3(...detail) };
  shader.vertexShader = shader.vertexShader
    .replace('#include <common>', '#include <common>\nvarying vec3 vTissuePos;')
    .replace('#include <project_vertex>', '#include <project_vertex>\nvTissuePos = (modelMatrix * vec4(transformed, 1.0)).xyz;');
  shader.fragmentShader = shader.fragmentShader
    .replace('#include <common>', `#include <common>\n${PARS}`)
    .replace('#include <color_fragment>', `#include <color_fragment>\n${COLOR}`)
    .replace('#include <roughnessmap_fragment>', '#include <roughnessmap_fragment>\nroughnessFactor = clamp(roughnessFactor + uTissueDetail.z * tissueGrain, 0.2, 1.0);')
    .replace('#include <normal_fragment_maps>', `#include <normal_fragment_maps>\n${BUMP}`);
  if (key !== 'bone') return;
  // Intrinsic bone concavity only: removing another structure cannot leave a baked
  // shadow behind. Occlude ambient light, rather than painting crevices black.
  shader.vertexShader = shader.vertexShader
    .replace('#include <common>', '#include <common>\nattribute float cavity;\nvarying float vTissueCavity;')
    .replace('#include <begin_vertex>', '#include <begin_vertex>\nvTissueCavity = cavity;');
  shader.fragmentShader = shader.fragmentShader
    .replace('#include <common>', '#include <common>\nvarying float vTissueCavity;')
    .replace('#include <lights_fragment_end>', `#include <lights_fragment_end>
reflectedLight.indirectDiffuse *= 1.0 - 0.45 * smoothstep(0.52, 0.95, vTissueCavity);`)
    .replace('#include <roughnessmap_fragment>', `#include <roughnessmap_fragment>
roughnessFactor += 0.08 * (smoothstep(0.52, 0.95, vTissueCavity) - (1.0 - smoothstep(0.1, 0.48, vTissueCavity)));`);
}

/** Preserve surgical clipping, picking uniforms and the existing shader identity. */
export function applyTissue(material, key) {
  const suffix = tissueProgramKey(key);
  if (!suffix) return;
  const hook = material.onBeforeCompile, program = material.customProgramCacheKey();
  material.onBeforeCompile = function(shader) { hook.call(this, shader); injectTissue(shader, key); };
  material.customProgramCacheKey = () => `${program}|${suffix}`;
}

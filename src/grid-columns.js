// Conservative candidates for a grid column. A tile shares one small list, in the original
// part order; the caller still checks the exact bounds before casting its ray. The meshes and
// the grid stay fixed, so thousands of columns need not each visit every anatomical part.
const TILE = 8;

export function columnIndex(parts, volume, voxel) {
  const rows = Math.ceil(volume.ny / TILE), cols = Math.ceil(volume.nz / TILE);
  const bins = Array.from({ length: rows * cols }, () => []);
  const low = (v, m) => Math.floor(((v - 0.1 - m) / voxel - 0.5) / TILE);
  const high = (v, m) => Math.ceil(((v + 0.1 - m) / voxel - 0.5) / TILE);
  for (let i = 0; i < parts.length; i++) {
    const b = parts[i].mesh.geometry.boundingBox;
    const y0 = Math.max(0, low(b.min.y, volume.min.y)), y1 = Math.min(rows - 1, high(b.max.y, volume.min.y));
    const z0 = Math.max(0, low(b.min.z, volume.min.z)), z1 = Math.min(cols - 1, high(b.max.z, volume.min.z));
    for (let z = z0; z <= z1; z++) for (let y = y0; y <= y1; y++) bins[y + z * rows].push(i);
  }
  return (y, z) => bins[Math.floor(y / TILE) + Math.floor(z / TILE) * rows];
}

// Nudge off triangle edges, retrying an odd crossing count. Reuse one scratch array for every
// column and compact it in place; voxelization otherwise makes two arrays for every ray.
const NUDGE = [[0.013, 0.007], [-0.021, 0.017], [0.009, -0.023]];

export function interiorCrossings(bvh, ox, y, z, out) {
  for (const [jy, jz] of NUDGE) {
    bvh.crossings(ox, y + jy, z + jz, 1, 0, 0, Infinity, out);
    let kept = 0, previous = -Infinity;
    for (let i = 0; i < out.length; i++) {
      const t = out[i];
      if (i === 0 || t - previous > 1e-4) out[kept++] = t;
      previous = t;
    }
    out.length = kept;
    if (kept % 2 === 0) return out;
  }
  out.length = 0; // leave a pinhole rather than risk a false streak of solid tissue
  return out;
}

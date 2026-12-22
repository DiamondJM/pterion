import { VOXEL } from './carve.js';
import { MeshBVH, fullIndex } from './bvh.js';

// Which cells of the carve volume are bone, and which bone.
//
// The carve volume only records what has been removed. Two things need to know where the
// bone itself is: the tool log, to say how much of which bone a stroke took, and the advanced
// craniotome, where a flap lifts out only once it is really cut free. That is decided here by
// walking through the bone that is left, cell to cell, from each side of a new cut: a piece
// that can be walked all over without reaching the rest of the skull is loose.
//
// A cell is bone if its centre is inside a bone mesh. That is worked out a column of cells at
// a time, when it is first needed: a line along x crosses each closed mesh an even number of
// times, and is inside it between an odd crossing and the next. The whole skull takes about a
// fifth of a second.

/** A cell counts as cut from this value up. Bone is drawn down to 127, so this is 0.4 mm more forgiving: a sliver too thin to see does not hold a flap. */
const CUT = 64;
/** Empty cells a walk may step across to reach more bone: sutures in this data are hairline gaps between separate meshes. Never across a cut. */
const BRIDGE = 3;
/** A piece this many cells or more (about 200 cm3 of bone) is the skull, not a flap. */
const LIMIT = 400000;
const SEED = 255, HALO = 254, MAX_PIECES = 200;
/** A piece of drawn bone with this many cells or more (about 2 cm3) is not a scrap (see scraps). */
const SCRAP_LIMIT = 4000;
/** Links across a suture that hold a small piece, per cell of its size to the power 2/3 (its girth, so to speak). */
const SUTURE_HOLD = 0.5;
/** The most removed cells followed from a cut looking for a hole wide enough (see room). */
const ROOM_LIMIT = 200000;
// A crossing that lands exactly on an edge between two triangles can be counted twice or not
// at all, so the lines are nudged off the cell centres, and nudged again if the count is odd.
const NUDGE = [[0.013, 0.007], [-0.021, 0.017], [0.009, -0.023]];
/** Where in a cell, across y and z, the lines go that measure how much of it is bone (see showSolid). */
const SUB = [[-0.25, -0.25], [0.25, -0.25], [-0.25, 0.25], [0.25, 0.25]];
/** Edge length (in voxels) of each lazy tile for carve.solid (8 voxels = 6.4 mm). */
const SOLID_TILE = 8;

export class BoneGrid {
  constructor(carve) {
    this.carve = carve;
    const n = carve.nx * carve.ny * carve.nz;
    this.owner = new Uint8Array(n);                     // 0 = not bone, else index into bones + 1
    this.filled = new Uint8Array(carve.ny * carve.nz);  // columns worked out so far
    this.next = 0;                                      // where fill() has got to
    this.bones = [];
    this.bonesKey = '';
    this.solidKey = '';                                 // bone set currently held in carve.solid
    this.txN = Math.ceil(carve.nx / SOLID_TILE);
    this.tyN = Math.ceil(carve.ny / SOLID_TILE);
    this.tzN = Math.ceil(carve.nz / SOLID_TILE);
    this.solidDone = new Uint8Array(this.txN * this.tyN * this.tzN);
    this.solidRow = new Float32Array(carve.nx);
    this.mark = new Uint8Array(n);                      // scratch for freePieces
    this.queue = new Int32Array(LIMIT + 8);
  }

  /** @param parts the bone parts the tools can work on (each with name, mesh and a lazily built bvh) */
  setBones(parts) {
    this.bones = parts.slice(0, 250);
    this.bonesKey = this.bones.map((p) => p.id).join();
    this.owner.fill(0);
    this.filled.fill(0);
    this.next = 0;
  }

  /**
   * Populate carve.solid lazily for the 8³-voxel tiles overlapping `box` (or the whole volume if
   * omitted), building BVHs and casting sub-rays only for bones whose bounding boxes touch those
   * tiles, and uploading only the newly filled region via texSubImage3D.
   */
  showSolid(renderer = null, box = null) {
    const c = this.carve;
    if (!c.solid) return;
    const to = c.solid.image.data;
    if (this.solidKey !== this.bonesKey) {
      this.solidKey = this.bonesKey;
      this.solidDone.fill(0);
      to.fill(0);
      c.solid.needsUpdate = true;
    }
    const pad = 3; // covers uBoxMin/Max ±1.5 mm + wall shader 0.3 mm step + trilinear margin
    const bx0 = box ? Math.max(1, box.x0 - pad) : 1;
    const by0 = box ? Math.max(1, box.y0 - pad) : 1;
    const bz0 = box ? Math.max(1, box.z0 - pad) : 1;
    const bx1 = box ? Math.min(c.nx - 2, box.x1 + pad) : c.nx - 2;
    const by1 = box ? Math.min(c.ny - 2, box.y1 + pad) : c.ny - 2;
    const bz1 = box ? Math.min(c.nz - 2, box.z1 + pad) : c.nz - 2;
    if (bx0 > bx1 || by0 > by1 || bz0 > bz1) {
      if (renderer && c.solid.needsUpdate) renderer.initTexture(c.solid);
      return;
    }

    const tx0 = (bx0 / SOLID_TILE) | 0, tx1 = (bx1 / SOLID_TILE) | 0;
    const ty0 = (by0 / SOLID_TILE) | 0, ty1 = (by1 / SOLID_TILE) | 0;
    const tz0 = (bz0 / SOLID_TILE) | 0, tz1 = (bz1 / SOLID_TILE) | 0;
    const nx = c.nx, sl = nx * c.ny, ox = c.min.x - 1, part = 255 / SUB.length;
    const row = this.solidRow, done = this.solidDone, txN = this.txN, tsl = txN * this.tyN;
    let dx0 = nx, dy0 = c.ny, dz0 = c.nz, dx1 = -1, dy1 = -1, dz1 = -1;

    for (let tz = tz0; tz <= tz1; tz++) {
      const z0 = Math.max(1, tz * SOLID_TILE), z1 = Math.min(c.nz - 2, (tz + 1) * SOLID_TILE - 1);
      const wz0 = c.min.z + (z0 - 1) * VOXEL, wz1 = c.min.z + (z1 + 2) * VOXEL;
      for (let ty = ty0; ty <= ty1; ty++) {
        const y0 = Math.max(1, ty * SOLID_TILE), y1 = Math.min(c.ny - 2, (ty + 1) * SOLID_TILE - 1);
        const wy0 = c.min.y + (y0 - 1) * VOXEL, wy1 = c.min.y + (y1 + 2) * VOXEL;
        const tBase = ty * txN + tz * tsl;
        for (let tx = tx0; tx <= tx1;) {
          if (done[tx + tBase]) { tx++; continue; }
          const u0 = tx;
          while (tx <= tx1 && !done[tx + tBase]) done[tx++ + tBase] = 1;
          const u1 = tx - 1;
          const rx0 = Math.max(1, u0 * SOLID_TILE), rx1 = Math.min(nx - 2, (u1 + 1) * SOLID_TILE - 1);
          const wx0 = c.min.x + (rx0 - 1) * VOXEL, wx1 = c.min.x + (rx1 + 2) * VOXEL;
          const hits = [];
          for (let b = 0; b < this.bones.length; b++) {
            const p = this.bones[b], bb = p.mesh.geometry.boundingBox;
            if (bb.max.x >= wx0 && bb.min.x <= wx1 && bb.max.y >= wy0 && bb.min.y <= wy1 && bb.max.z >= wz0 && bb.min.z <= wz1) hits.push(p);
          }
          if (!hits.length) continue;
          if (rx0 < dx0) dx0 = rx0; if (rx1 > dx1) dx1 = rx1;
          if (y0 < dy0) dy0 = y0; if (y1 > dy1) dy1 = y1;
          if (z0 < dz0) dz0 = z0; if (z1 > dz1) dz1 = z1;
          for (let h = 0; h < hits.length; h++) {
            const p = hits[h], g = p.mesh.geometry, bb = g.boundingBox;
            if (!p.bvh) p.bvh = new MeshBVH(g.attributes.position.array, fullIndex(g).array);
            const py0 = Math.max(y0, Math.floor((bb.min.y - c.min.y) / VOXEL) - 1);
            const py1 = Math.min(y1, Math.ceil((bb.max.y - c.min.y) / VOXEL) + 1);
            const pz0 = Math.max(z0, Math.floor((bb.min.z - c.min.z) / VOXEL) - 1);
            const pz1 = Math.min(z1, Math.ceil((bb.max.z - c.min.z) / VOXEL) + 1);
            for (let z = pz0; z <= pz1; z++) {
              for (let y = py0; y <= py1; y++) {
                row.fill(0, rx0, rx1 + 1);
                for (const [sy, sz] of SUB) {
                  const ts = this.inside(p, ox, c.min.y + (y + 0.5 + sy) * VOXEL, c.min.z + (z + 0.5 + sz) * VOXEL);
                  for (let k = 0; k < ts.length; k += 2) {
                    const f0 = Math.max(rx0, (ts[k] - 1) / VOXEL), f1 = Math.min(rx1 + 1, (ts[k + 1] - 1) / VOXEL);
                    for (let i = Math.floor(f0); i < f1; i++) row[i] += part * (Math.min(i + 1, f1) - Math.max(i, f0));
                  }
                }
                const rowOff = y * nx + z * sl;
                for (let i = rx0; i <= rx1; i++) {
                  if (row[i] >= 0.5) to[rowOff + i] = Math.min(255, to[rowOff + i] + Math.round(row[i]));
                }
              }
            }
          }
        }
      }
    }

    if (dx1 >= dx0) {
      if (renderer) c.uploadSolid(renderer, { x0: dx0, y0: dy0, z0: dz0, x1: dx1, y1: dy1, z1: dz1 });
      else c.solid.needsUpdate = true;
    } else if (renderer && c.solid.needsUpdate) {
      renderer.initTexture(c.solid);
    }
  }

  /** Where a line along x from ox enters and leaves a bone, in pairs; empty if that cannot be told. */
  inside(p, ox, y, z) {
    for (const [jy, jz] of NUDGE) {
      const raw = p.bvh.crossings(ox, y + jy, z + jz, 1, 0, 0);
      const ts = raw.filter((t, k) => k === 0 || t - raw[k - 1] > 1e-4);
      if (ts.length % 2 === 0) return ts;
    }
    return []; // leave a pinhole here rather than risk a false streak of bone
  }

  /** Work out one column of cells, if it has not been done. */
  column(y, z) {
    const c = this.carve, key = y + z * c.ny;
    if (this.filled[key]) return;
    this.filled[key] = 1;
    // The outer layer of cells is left empty, so a walk through the bone never leaves the volume.
    if (y < 1 || z < 1 || y > c.ny - 2 || z > c.nz - 2) return;
    const row = y * c.nx + z * c.nx * c.ny;
    const ox = c.min.x - 1;
    const cy = c.min.y + (y + 0.5) * VOXEL, cz = c.min.z + (z + 0.5) * VOXEL;
    for (let b = 0; b < this.bones.length; b++) {
      const p = this.bones[b], g = p.mesh.geometry, bb = g.boundingBox;
      if (cy < bb.min.y - 0.1 || cy > bb.max.y + 0.1 || cz < bb.min.z - 0.1 || cz > bb.max.z + 0.1) continue;
      if (!p.bvh) p.bvh = new MeshBVH(g.attributes.position.array, fullIndex(g).array);
      const ts = this.inside(p, ox, cy, cz);
      for (let k = 0; k < ts.length; k += 2) {
        const f0 = (ox + ts[k] - c.min.x) / VOXEL - 0.5, f1 = (ox + ts[k + 1] - c.min.x) / VOXEL - 0.5;
        let i0 = Math.ceil(f0), i1 = Math.floor(f1);
        if (i0 > i1) i0 = i1 = Math.round((f0 + f1) / 2); // thinner than a cell: keep the cell it is in
        i0 = Math.max(1, i0); i1 = Math.min(c.nx - 2, i1);
        for (let i = i0; i <= i1; i++) if (!this.owner[row + i]) this.owner[row + i] = b + 1;
      }
    }
  }

  /** Work out every column not yet done. */
  fill() {
    const ny = this.carve.ny, total = this.filled.length;
    for (; this.next < total; this.next++) this.column(this.next % ny, (this.next / ny) | 0);
  }

  /** Bone that an operation has taken away so far, in cubic millimetres per bone name. */
  removed(op) {
    const out = {};
    if (!op || !op.box) return out;
    const c = this.carve, b = op.box, sl = c.nx * c.ny;
    const counts = new Uint32Array(this.bones.length + 1);
    let k = 0;
    for (let z = b.z0; z <= b.z1; z++) {
      for (let y = b.y0; y <= b.y1; y++) {
        this.column(y, z);
        let i = b.x0 + y * c.nx + z * sl;
        for (let x = b.x0; x <= b.x1; x++, i++, k++) {
          if (op.data[k] <= 127 && c.data[i] > 127) counts[this.owner[i]]++;
        }
      }
    }
    for (let j = 1; j < counts.length; j++) {
      if (counts[j]) out[this.bones[j - 1].name] = Math.round(counts[j] * VOXEL ** 3);
    }
    return out;
  }

  /**
   * Pieces of bone that the operation in progress has cut loose from the rest of the skull.
   * Each is { cells, box, volume }: the cells to remove (the piece and a thin margin of empty
   * space round it, so its surface goes too), their index box, and the bone's volume in mm3.
   */
  freePieces(op) {
    if (!op || !op.box) return [];
    this.fill();
    const c = this.carve, d = c.data, own = this.owner, mark = this.mark, queue = this.queue;
    const nx = c.nx, ny = c.ny, sl = nx * ny, n = d.length;
    const STEP = [1, -1, nx, -nx, sl, -sl];

    // Start from the bone left standing right beside what this operation cut.
    const seeds = [];
    const b = op.box;
    let k = 0;
    for (let z = b.z0; z <= b.z1; z++) {
      for (let y = b.y0; y <= b.y1; y++) {
        let i = b.x0 + y * nx + z * sl;
        for (let x = b.x0; x <= b.x1; x++, i++, k++) {
          if (op.data[k] > CUT || d[i] <= CUT) continue; // not cut by this operation
          for (let s = 0; s < 6; s++) {
            const j = i + STEP[s];
            if (mark[j] === 0 && own[j] !== 0 && d[j] <= CUT) { mark[j] = SEED; seeds.push(j); }
          }
        }
      }
    }

    // Walk each piece. One that runs out of bone below LIMIT is closed; one that reaches
    // LIMIT, or an earlier piece that did, is the skull.
    const pieces = [];
    let left = seeds.length, single = false;
    for (let si = 0; si < seeds.length && pieces.length < MAX_PIECES && !single; si++) {
      if (mark[seeds[si]] !== SEED) continue;
      const id = pieces.length + 1;
      let head = 0, tail = 0, anchored = false;
      mark[seeds[si]] = id; queue[tail++] = seeds[si]; left--;
      walk: while (head < tail) {
        if (id === 1 && left === 0) { single = true; break; } // every side of the cut is one piece: nothing is loose
        const i = queue[head++];
        for (let s = 0; s < 6; s++) {
          const st = STEP[s];
          let j = i + st;
          if (d[j] > CUT) continue;
          if (own[j] === 0) {
            let g = 0;
            for (; g < BRIDGE; g++) {
              j += st;
              if (j < 0 || j >= n || d[j] > CUT) { g = BRIDGE; break; }
              if (own[j] !== 0) break;
            }
            if (g === BRIDGE) continue;
          }
          const m = mark[j];
          if (m === id) continue;
          if (m === SEED) left--;
          else if (m !== 0) { anchored = true; break walk; }
          mark[j] = id; queue[tail++] = j;
          if (tail >= LIMIT) { anchored = true; break walk; }
        }
      }
      pieces.push({ id, cells: queue.slice(0, tail), anchored });
    }

    // The largest piece stays even if every one of them is closed.
    let free = [];
    if (!single) {
      free = pieces.filter((p) => !p.anchored);
      if (free.length && free.length === pieces.length) {
        const biggest = free.reduce((a, p) => (p.cells.length > a.cells.length ? p : a));
        free = free.filter((p) => p !== biggest);
      }
    }
    const out = free.map((p) => this.withMargin(p));
    for (const p of pieces) for (let q = 0; q < p.cells.length; q++) mark[p.cells[q]] = 0;
    for (const s of seeds) mark[s] = 0;
    for (const p of out) for (let q = 0; q < p.cells.length; q++) mark[p.cells[q]] = 0;
    return out;
  }

  /**
   * Scraps left hanging round the cuts: all of them, not only those beside the latest one.
   * freePieces deals with pieces of sound bone; two sorts of leftover are too slight for it.
   *
   * - Bone is drawn down to 127 but counts as cut from CUT up, so a burr that skims it leaves
   *   cells that are still drawn and yet hold nothing. Any small piece of drawn bone, sound or
   *   not, that touches no other bone goes; one that lies along a suture stays if it has a fair
   *   length of it (see BRIDGE), and goes if it only comes near other bone at a point or two.
   * - A cell whose centre is just outside the bone can still hold a sliver of its surface. Once
   *   the bone beside it has gone that sliver is all that is drawn there, so it goes as well.
   *
   * Returns { cells, box } for all of them together, or null.
   */
  scraps() {
    const c = this.carve, d = c.data, own = this.owner, mark = this.mark, queue = this.queue;
    if (!c.active || c.bounds.isEmpty()) return null;
    this.fill();
    const nx = c.nx, ny = c.ny, nz = c.nz, sl = nx * ny;
    const STEP = [1, -1, nx, -nx, sl, -sl];
    const lo = c.bounds.min, hi = c.bounds.max;
    const b = c.indexBox(lo.x, lo.y, lo.z, hi.x, hi.y, hi.z);
    if (!b) return null;
    const x0 = Math.max(4, b.x0), y0 = Math.max(4, b.y0), z0 = Math.max(4, b.z0);
    const x1 = Math.min(nx - 5, b.x1), y1 = Math.min(ny - 5, b.y1), z1 = Math.min(nz - 5, b.z1);
    const cells = [], seen = [];
    const box = { x0: nx, y0: ny, z0: nz, x1: 0, y1: 0, z1: 0 };
    const take = (j) => {
      cells.push(j);
      const cx = j % nx, cy = ((j / nx) | 0) % ny, cz = (j / sl) | 0;
      if (cx < box.x0) box.x0 = cx; if (cx > box.x1) box.x1 = cx;
      if (cy < box.y0) box.y0 = cy; if (cy > box.y1) box.y1 = cy;
      if (cz < box.z0) box.z0 = cz; if (cz > box.z1) box.z1 = cz;
    };
    const besideCut = (i) => d[i + 1] > 127 || d[i - 1] > 127 || d[i + nx] > 127 || d[i - nx] > 127 || d[i + sl] > 127 || d[i - sl] > 127;

    // Small pieces. mark: 1 = in the piece being walked, 2 = known to be held, 3 = going.
    for (let z = z0; z <= z1; z++) {
      for (let y = y0; y <= y1; y++) {
        let i = x0 + y * nx + z * sl;
        for (let x = x0; x <= x1; x++, i++) {
          if (own[i] === 0 || d[i] > 127 || mark[i] !== 0 || !besideCut(i)) continue;
          let head = 0, tail = 0, held = false, links = 0;
          mark[i] = 1; queue[tail++] = i;
          walk: while (head < tail) {
            const a = queue[head++];
            for (let s = 0; s < 6; s++) {
              let j = a + STEP[s];
              if (d[j] > 127 || mark[j] === 1) continue;
              if (own[j] !== 0) {
                if (mark[j] === 2 || tail >= SCRAP_LIMIT) { held = true; break walk; }
                mark[j] = 1; queue[tail++] = j;
                continue;
              }
              for (let g = 1; g < BRIDGE; g++) {
                j += STEP[s];
                if (j < 0 || j >= d.length || d[j] > CUT) break;
                if (own[j] !== 0) { if (mark[j] !== 1) links++; break; }
              }
            }
          }
          if (!held && links > 0) held = links >= Math.max(3, SUTURE_HOLD * Math.cbrt(tail * tail));
          for (let q = 0; q < tail; q++) {
            const j = queue[q];
            seen.push(j);
            mark[j] = held ? 2 : 3;
            if (!held) take(j);
          }
        }
      }
    }

    // Slivers of surface with no bone left beside them: looked for round every cell of bone that
    // has gone, at its corners too. mark: 4 = looked at.
    const gone = (j) => d[j] > 127 || mark[j] === 3;
    for (let z = z0; z <= z1; z++) {
      for (let y = y0; y <= y1; y++) {
        let i = x0 + y * nx + z * sl;
        for (let x = x0; x <= x1; x++, i++) {
          if (own[i] === 0 || !gone(i)) continue;
          for (let dz = -sl; dz <= sl; dz += sl) {
            for (let dy = -nx; dy <= nx; dy += nx) {
              for (let dx = -1; dx <= 1; dx++) {
                const j = i + dz + dy + dx;
                if (own[j] !== 0 || d[j] > 127 || mark[j] !== 0) continue;
                mark[j] = 4; seen.push(j);
                if (!this.bonesBeside(j, gone)) take(j);
              }
            }
          }
        }
      }
    }
    for (let q = 0; q < seen.length; q++) mark[seen[q]] = 0;
    return cells.length ? { cells, box } : null;
  }

  /** Whether any bone that has not gone touches cell i, corners included. */
  bonesBeside(i, gone) {
    const own = this.owner, nx = this.carve.nx, sl = nx * this.carve.ny;
    for (let dz = -sl; dz <= sl; dz += sl) {
      for (let dy = -nx; dy <= nx; dy += nx) {
        for (let dx = -1; dx <= 1; dx++) {
          const j = i + dz + dy + dx;
          if (own[j] !== 0 && !gone(j)) return true;
        }
      }
    }
    return false;
  }

  /**
   * Whether an opening in the bone has room for something `wide` mm across. `p` is a point in
   * the opening, level with the bone beside it, and `away` points from that bone out into the
   * opening (1 mm long).
   *
   * In a hole or a cut, the removed cells are followed from p (along a cut back to its burr
   * hole, say) until one is found that was bone and has no bone left standing within wide / 2
   * of it. That takes a hole wide enough across and about as deep as half its width, or
   * through; a narrow hole, a narrow groove, or a shallow dish with a pinhole in it has no such
   * cell. In space that never held bone (off an edge the skull has of its own) the room is
   * looked for straight out from the edge.
   *
   * With `long` more than `wide` the opening also has to be that long: two such cells are needed,
   * long - wide apart across `axis` (the line the hole was drilled along, as near as it is known),
   * so that a slot or a larger round hole will do and a round hole only `wide` across will not.
   */
  room(p, away, wide, long = wide, axis = null) {
    const c = this.carve, d = c.data, own = this.owner, mark = this.mark, queue = this.queue;
    const nx = c.nx, ny = c.ny, nz = c.nz, sl = nx * ny;
    const R = (wide / 2 - 0.3) / VOXEL; // 0.3 mm of grace, set by drilling holes of known size: the cells are 0.8 mm and a hole comes out a little wider than its burr
    if (!this.ball || this.ball.R !== R) {
      const o = [];
      const m = Math.ceil(R);
      for (let z = -m; z <= m; z++) for (let y = -m; y <= m; y++) for (let x = -m; x <= m; x++) {
        if (x * x + y * y + z * z <= R * R) o.push([x * x + y * y + z * z, x, y, z]);
      }
      o.sort((a, b) => a[0] - b[0]); // nearest first: in a narrow place the walls are found at once
      this.ball = { R, at: Int8Array.from(o.flatMap((q) => q.slice(1))) };
    }
    const ball = this.ball.at;
    const clear = (x, y, z) => {
      for (let k = 0; k < ball.length; k += 3) {
        const xx = x + ball[k], yy = y + ball[k + 1], zz = z + ball[k + 2];
        if (xx < 1 || yy < 1 || zz < 1 || xx > nx - 2 || yy > ny - 2 || zz > nz - 2) continue; // off the volume: no bone there
        if (!this.filled[yy + zz * ny]) this.column(yy, zz);
        const j = xx + yy * nx + zz * sl;
        if (own[j] !== 0 && d[j] <= 127) return false;
      }
      return true;
    };
    const x0 = Math.floor((p.x - c.min.x) / VOXEL), y0 = Math.floor((p.y - c.min.y) / VOXEL), z0 = Math.floor((p.z - c.min.z) / VOXEL);
    if (x0 < 2 || y0 < 2 || z0 < 2 || x0 > nx - 3 || y0 > ny - 3 || z0 > nz - 3) return true;

    // The removed cell p is in, or the nearest one beside it (values ramp across a cut's edge).
    let start = -1, best = 127;
    for (let dz = -1; dz <= 1; dz++) for (let dy = -1; dy <= 1; dy++) for (let dx = -1; dx <= 1; dx++) {
      const j = x0 + dx + (y0 + dy) * nx + (z0 + dz) * sl;
      const v = d[j] + (dx || dy || dz ? 0 : 256);
      if (d[j] > 127 && v > best) { best = v; start = j; }
    }
    const span = long - wide;
    if (start < 0) {
      const out = (k) => clear(Math.floor((p.x + away.x * k - c.min.x) / VOXEL), Math.floor((p.y + away.y * k - c.min.y) / VOXEL), Math.floor((p.z + away.z * k - c.min.z) / VOXEL));
      for (let k = 3; k <= 8; k++) if (out(k) && (span <= 0 || out(k + Math.ceil(span)))) return true;
      return false;
    }
    // Cells clear all round, kept to see whether two of them are far enough apart.
    const roomy = [];
    const apart = (x, y, z) => {
      if (span <= 0) return true;
      for (let k = 0; k < roomy.length; k += 3) {
        let dx = (x - roomy[k]) * VOXEL, dy = (y - roomy[k + 1]) * VOXEL, dz = (z - roomy[k + 2]) * VOXEL;
        if (axis) { const a = dx * axis.x + dy * axis.y + dz * axis.z; dx -= a * axis.x; dy -= a * axis.y; dz -= a * axis.z; }
        if (dx * dx + dy * dy + dz * dz >= span * span - 1e-6) return true;
      }
      if (roomy.length < 600) roomy.push(x, y, z);
      return false;
    };

    const STEP = [1, -1, nx, -nx, sl, -sl];
    let head = 0, tail = 0, found = false;
    queue[tail++] = start; mark[start] = 1;
    while (head < tail && !found) {
      const i = queue[head++];
      const x = i % nx, y = ((i / nx) | 0) % ny, z = (i / sl) | 0;
      if (x < 1 || y < 1 || z < 1 || x > nx - 2 || y > ny - 2 || z > nz - 2) continue;
      if (!this.filled[y + z * ny]) this.column(y, z);
      if (own[i] !== 0 && clear(x, y, z) && apart(x, y, z)) { found = true; break; }
      if (tail > ROOM_LIMIT) continue;
      for (let s = 0; s < 6; s++) {
        const j = i + STEP[s];
        if (mark[j] === 0 && d[j] > 127) { mark[j] = 1; queue[tail++] = j; }
      }
    }
    for (let k = 0; k < tail; k++) mark[queue[k]] = 0;
    return found;
  }

  /** A loose piece's cells plus the empty or already cut cells within two of them. */
  withMargin(piece) {
    const c = this.carve, d = c.data, own = this.owner, mark = this.mark;
    const nx = c.nx, ny = c.ny, nz = c.nz, sl = nx * ny;
    const cells = Array.from(piece.cells);
    let x0 = nx, y0 = ny, z0 = nz, x1 = 0, y1 = 0, z1 = 0;
    for (let q = 0, count = piece.cells.length; q < count; q++) {
      const i = piece.cells[q];
      const x = i % nx, y = ((i / nx) | 0) % ny, z = (i / sl) | 0;
      for (let dz = -2; dz <= 2; dz++) {
        const zz = z + dz;
        if (zz < 1 || zz > nz - 2) continue;
        for (let dy = -2; dy <= 2; dy++) {
          const yy = y + dy;
          if (yy < 1 || yy > ny - 2) continue;
          for (let dx = -2; dx <= 2; dx++) {
            const xx = x + dx;
            if (xx < 1 || xx > nx - 2 || dx * dx + dy * dy + dz * dz > 6) continue;
            if (xx < x0) x0 = xx; if (xx > x1) x1 = xx;
            if (yy < y0) y0 = yy; if (yy > y1) y1 = yy;
            if (zz < z0) z0 = zz; if (zz > z1) z1 = zz;
            const j = xx + yy * nx + zz * sl;
            if (mark[j] !== 0) continue;                    // part of a piece, or already taken
            if (own[j] !== 0 && d[j] <= CUT) continue;      // bone that stays
            mark[j] = HALO;
            cells.push(j);
          }
        }
      }
    }
    return { cells, box: { x0, y0, z0, x1, y1, z1 }, volume: Math.round(piece.cells.length * VOXEL ** 3) };
  }
}

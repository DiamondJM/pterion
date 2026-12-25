# Licences

## Anatomy data

The anatomy in `data/` (`atlas.bin`, `atlas.json`) is derived from **BodyParts3D / Anatomography
4.3, (c) The Database Center for Life Science**, licensed under
[Creative Commons Attribution-ShareAlike 2.1 Japan](https://creativecommons.org/licenses/by-sa/2.1/jp/).

The data here has been modified from the original meshes: parts were selected, renamed and
grouped; coordinates were moved to a head-centred frame; left-sided vessels and the left half
of the tentorium were made by mirroring the right; and the surface of the cerebral hemispheres
was moved inward by up to a few millimetres where it passed through the dura. `tools/build_data.py`
is the program that does this.

The files in `data/` are offered under the same licence, CC BY-SA 2.1 Japan. If you pass them
on, keep the attribution above, say what you changed, and use the same licence.

The inner ear (the cochlea, vestibule and semicircular canals, `tools/labyrinth.obj` and the parts
made from it in `data/`) comes from two datasets licensed under
[Creative Commons Attribution 4.0](https://creativecommons.org/licenses/by/4.0/):

- its shape, from "Human Inner Ear Anatomy: Labeled Volume CT Data of Inner Ear Fluid Space and
  Anatomical Landmarks", University of Wuerzburg, specimen 1,
  [doi:10.5281/zenodo.8277159](https://doi.org/10.5281/zenodo.8277159);
- its placement, and the course of the facial nerve beside it, from the OpenEar library,
  specimen ZETA (Sieber et al., Scientific Data 2019;6:41),
  [doi:10.5281/zenodo.1473724](https://doi.org/10.5281/zenodo.1473724).

The labelled volume was resampled to 0.2 mm, made into surfaces, smoothed and thinned, then
turned, moved and mirrored to fit this skull (`tools/labyrinth.py`).

The air sinuses (`tools/sinuses.obj`, and the hollows made with it in the frontal, sphenoid and ethmoid bones and the maxillae
in `data/`) come from two datasets of CT scans licensed under
[Creative Commons Attribution 4.0](https://creativecommons.org/licenses/by/4.0/):

- the sphenoid, maxillary and frontal sinuses, from the MUG500+ Repository, skulls A0033 and A0034 (Li et al., Data in
  Brief 2021;39:107524), [doi:10.6084/m9.figshare.9616319](https://doi.org/10.6084/m9.figshare.9616319);
- the ethmoid cells, from the NasalSeg dataset, scan P126 (Zhang et al., Scientific Data 2024;11:1329),
  [doi:10.5281/zenodo.13893419](https://doi.org/10.5281/zenodo.13893419).

The course of the carotid canals was measured on skulls A0031 to A0035 of MUG500+ (above) and on "CT Dataset of a Human Head"
([doi:10.5281/zenodo.3374839](https://doi.org/10.5281/zenodo.3374839)), both CC BY 4.0. None of their data is included.

The scans were moved, turned, scaled and bent to fit this skull, and the air in them was made into surfaces, smoothed and
held inside its bones (`tools/build_sinuses.py`).

The positions and sizes of the deep structures of the brain, the shape of the brainstem, the thickness of the cortex and the white matter of the
cerebellum (`tools/scan_fit.npz`, `tools/stem_fit.npz`, and the parts fitted with it in `data/`) were worked out from T1-weighted MRI scans of
ten people and their FreeSurfer segmentations, from OpenNeuro, released under
[CC0](https://creativecommons.org/publicdomain/zero/1.0/): datasets ds000224 (the Midnight Scan Club), ds002872, ds004835
and ds004894. No scan is included here.

## three.js

`vendor/` holds three.js and three of its add-ons, (c) three.js authors, under the MIT licence
(`vendor/LICENSE-three.txt`).

## Pterion's code

Pterion's own code (`index.html`, `privacy.html`, `src/`, `server/`, `compete/`, `start.command` and the
programs in `tools/`) is under the MIT licence below. It does not cover the anatomy in `data/`, the
meshes and fits in `tools/` (`.obj` and `.npz` files) or `vendor/`, which keep the terms given above.

MIT License

Copyright (c) 2026 DiamondJM and the Pterion contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

## Not for clinical use

Pterion is for study and reference. The anatomy is one reconstructed individual with known
gaps and errors (see the README) and must not be used for diagnosis or to plan treatment.

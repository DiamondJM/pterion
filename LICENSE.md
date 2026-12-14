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

## three.js

`vendor/` holds three.js and three of its add-ons, (c) three.js authors, under the MIT licence
(`vendor/LICENSE-three.txt`).

## The viewer

The viewer's own code (`index.html`, `src/`, `tools/`) has not been given an open licence yet.

## Not for clinical use

Pterion is for study and reference. The anatomy is one reconstructed individual with known
gaps and errors (see the README) and must not be used for diagnosis or to plan treatment.

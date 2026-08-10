# Changelog

## 0.8.1

- Added source-aware automatic STL naming.
- Preserves the original imported model filename.
- Volume exports include the final milliliter capacity.
- Weight exports include target grams, material, and actual volume.
- Dimension exports include final X × Y × Z millimeter dimensions.
- Prevents repeated `MS_MASTER` and duplicate suffixes.
- Added filename sanitization and source-name length protection.
- Updated Final Export Summary and export dialog to use the same name.
- No changes to geometry, sizing, repair, Clear All, or STL coordinate export.


## 0.8.0

- Added Resize by Target Weight.
- Added an optional material-density preset dropdown.
- Added editable density for every preset.
- Added Custom material name and density.
- Added calibration from measured sample weight and volume.
- Added a clear Skip Weight — Use Volume action.
- Added calculated volume before Preview.
- Added estimated weight to Preview, logs, object metadata, and Export Summary.
- Added weight-and-material-aware STL naming.
- Added stale-preview protection when sizing settings change.
- Added density guidance documentation.
- No changes to mesh repair, Ground Pick, Clear All, or XYZ-centered STL
  export.


## 0.7.1

- Added a prominent Final Export Summary to the Export stage.
- Shows the final X, Y, and Z dimensions.
- Shows the final volume in milliliters.
- Shows the suggested STL filename before export.
- Uses lightweight live bounding-box dimensions to remain responsive on dense
  production meshes.
- No changes to sizing, repair, Clear All, or STL export calculations.


## 0.7.0

- Added the MasterMoldSizer Studio visual style.
- Added custom colored icons with Blender-native controls.
- Added active and completed workflow stage indicators.
- Made Target Volume larger and easier to find.
- Updated UI labels to Blender title-case and file-dialog conventions.
- Removed user-facing Moldboxer and pastry-only wording.
- Broadened positioning for pastry, chocolate, candle, soap, resin, ceramic,
  and general mold-making workflows.
- Added official Blender Extensions manifest permissions for files and clipboard.
- Added GPL license and publication-ready documentation.
- Prepared validation/build scripts and official listing assets.

## 0.6.1

- Updated the extension description.

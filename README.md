# MasterMoldSizer

Prepare, resize, repair, and export precise 3D master models for mold making.

## Intended Uses

MasterMoldSizer is product-neutral and can prepare master models for:

- Pastry, cake, and chocolate molds
- Candle and soap molds
- Resin and casting molds
- Ceramic and craft molds
- Other silicone or rigid mold-making workflows

## Workflow

1. Import an STL, OBJ, or PLY model.
2. Automatically analyze and conservatively repair it when necessary.
3. Pick the surface that should face the ground.
4. Resize by exact cavity volume in milliliters or by dimensions.
5. Preview and apply the result.
6. Clear previous objects while retaining the latest master when desired.
7. Export a clean millimeter STL centered on X, Y, and Z.



## Resize by Target Weight

The Size stage now offers three independent modes:

- Target Volume
- Target Dimensions
- Target Weight

Target Weight estimates the required geometric volume from the desired weight
and an editable material density.

The material dropdown contains approximate starting presets for common food,
wax, soap, resin, plaster, ceramic, and mineral materials. These values are
not production specifications. Recipes, brands, additives, temperature, air
content, and processing methods can change density.

For better accuracy, users can:

- Edit any preset density
- Choose Custom and enter their own material
- Calibrate density from a measured sample weight and volume
- Skip Weight mode at any time and return to Target Volume

When Weight mode is used, the Export Summary includes the selected material,
density, calculated volume, and estimated final weight.


## Automatic Export Naming

MasterMoldSizer preserves the original imported model name and adds a
mode-specific specification:

- Volume: `OriginalName_MASTER_150ML.stl`
- Weight: `OriginalName_MASTER_300G_MILK_CHOCOLATE_234.38ML.stl`
- Dimensions: `OriginalName_MASTER_83.45x94.43x120.63MM.stl`

The Weight filename includes both the target weight and the actual geometric
volume because weight is an estimate based on material density, while volume
is a property of the exported geometry.

Names are sanitized for filesystem use and the original-name section is
limited to prevent excessively long Windows paths.

## Final Export Summary

After **Apply Size**, the Export stage shows the exact final:

- X, Y, and Z dimensions in the selected display unit
- Volume in milliliters
- Suggested STL filename

The dimensions are read from the final object's live bounding box without
performing an expensive full-mesh analysis on every panel redraw.

## Physical Unit Standard

MasterMoldSizer uses one fixed convention:

`1 Blender Unit = 1 centimeter`

The mm/cm option changes display and input units only. It never reinterprets
the geometry.

## Repair Scope

The conservative repair workflow may:

- Merge near-duplicate vertices
- Remove degenerate geometry
- Remove loose geometry
- Recalculate face normals
- Fill boundary holes when enabled

It does not decimate or remesh the model.

## Permissions

- **Files:** Required to import mesh files and export STL files.
- **Clipboard:** Used only when the user presses **Copy Log**.

The extension does not use the network and includes no external Python
dependencies.

## Installation

Install the release ZIP through:

`Edit > Preferences > Get Extensions > Install from Disk`

The extension appears in:

`3D Viewport > Sidebar > MasterMoldSizer`

## License

GPL-3.0-or-later

## Author

Kamran Lolo

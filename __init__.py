# SPDX-License-Identifier: GPL-3.0-or-later
#
# MasterMoldSizer for Blender
# Version 0.1.0
#
# Purpose:
#   Prepare precise 3D master models for mold-making workflows.
#   The add-on measures physical dimensions and watertight volume, then
#   resizes the master by target cavity volume or target dimensions.
#
# No external Python packages are required.

bl_info = {
    "name": "MasterMoldSizer",
    "author": "Kamran Lolo",
    "version": (0, 8, 1),
    "blender": (4, 2, 0),
    "location": "3D Viewport > Sidebar > MasterMoldSizer",
    "description": (
        "Prepare, resize, repair, and export precise 3D master models for mold making."
    ),
    "category": "Object",
}

import math
import re
import textwrap
import traceback
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import bpy
import bpy.utils.previews
import bmesh
from mathutils import Vector, Matrix
from mathutils.bvhtree import BVHTree
from bpy_extras import view3d_utils
from bpy_extras.io_utils import ExportHelper, ImportHelper
from bpy.props import (
    BoolProperty,
    EnumProperty,
    FloatProperty,
    IntProperty,
    PointerProperty,
    StringProperty,
)
from bpy.types import Operator, Panel, PropertyGroup


ADDON_VERSION = "0.8.1"
WORK_COLLECTION_NAME = "MasterMoldSizer_Work"
ROLE_KEY = "moldsizer_role"
ROLE_PREVIEW = "PREVIEW"
ROLE_RESULT = "RESULT"
ROLE_REPAIRED = "REPAIRED"

LATEST_MASTER_COLOR = (0.08, 0.72, 0.18, 1.0)
OLDER_MASTER_COLOR = (0.46, 0.46, 0.46, 1.0)
PREVIEW_MASTER_COLOR = (1.0, 0.28, 0.03, 0.78)
INVALID_MASTER_COLOR = (0.72, 0.08, 0.08, 1.0)

MATERIAL_PRESET_DATA = {
    "DARK_CHOCOLATE": ("Dark Chocolate", 1.30),
    "MILK_CHOCOLATE": ("Milk Chocolate", 1.28),
    "WHITE_CHOCOLATE": ("White Chocolate", 1.25),
    "GANACHE": ("Ganache", 1.10),
    "MOUSSE": ("Mousse", 0.65),
    "CAKE_BATTER": ("Cake Batter", 0.95),
    "ICE_CREAM": ("Ice Cream", 0.55),
    "FONDANT": ("Fondant", 1.30),
    "SOY_WAX": ("Soy Wax", 0.90),
    "PARAFFIN_WAX": ("Paraffin Wax", 0.90),
    "BEESWAX": ("Beeswax", 0.96),
    "COCONUT_WAX": ("Coconut Wax", 0.88),
    "MELT_POUR_SOAP": ("Melt-and-Pour Soap", 1.05),
    "EPOXY_RESIN": ("Epoxy Resin", 1.15),
    "POLYURETHANE_RESIN": ("Polyurethane Resin", 1.05),
    "PLASTER_SLURRY": ("Plaster / Gypsum Slurry", 1.50),
    "CERAMIC_SLIP": ("Ceramic Slip", 1.75),
    "CONCRETE_MIX": ("Concrete Mix", 2.30),
}

MATERIAL_PRESET_ITEMS = [
    (
        "SELECT",
        "Select Material...",
        "Choose an estimated material preset or use Custom",
    ),
    (
        "DARK_CHOCOLATE",
        "Food — Dark Chocolate",
        "Estimated starting density: 1.30 g/ml",
    ),
    (
        "MILK_CHOCOLATE",
        "Food — Milk Chocolate",
        "Estimated starting density: 1.28 g/ml",
    ),
    (
        "WHITE_CHOCOLATE",
        "Food — White Chocolate",
        "Estimated starting density: 1.25 g/ml",
    ),
    (
        "GANACHE",
        "Food — Ganache",
        "Estimated starting density: 1.10 g/ml; recipe dependent",
    ),
    (
        "MOUSSE",
        "Food — Mousse",
        "Estimated starting density: 0.65 g/ml; recipe dependent",
    ),
    (
        "CAKE_BATTER",
        "Food — Cake Batter",
        "Estimated starting density: 0.95 g/ml; recipe dependent",
    ),
    (
        "ICE_CREAM",
        "Food — Ice Cream",
        "Estimated starting density: 0.55 g/ml; formulation dependent",
    ),
    (
        "FONDANT",
        "Food — Fondant",
        "Estimated starting density: 1.30 g/ml",
    ),
    (
        "SOY_WAX",
        "Wax — Soy Wax",
        "Estimated starting density: 0.90 g/ml",
    ),
    (
        "PARAFFIN_WAX",
        "Wax — Paraffin Wax",
        "Estimated starting density: 0.90 g/ml",
    ),
    (
        "BEESWAX",
        "Wax — Beeswax",
        "Estimated starting density: 0.96 g/ml",
    ),
    (
        "COCONUT_WAX",
        "Wax — Coconut Wax",
        "Estimated starting density: 0.88 g/ml",
    ),
    (
        "MELT_POUR_SOAP",
        "Soap — Melt-and-Pour",
        "Estimated starting density: 1.05 g/ml",
    ),
    (
        "EPOXY_RESIN",
        "Casting — Epoxy Resin",
        "Estimated starting density: 1.15 g/ml; product dependent",
    ),
    (
        "POLYURETHANE_RESIN",
        "Casting — Polyurethane Resin",
        "Estimated starting density: 1.05 g/ml; product dependent",
    ),
    (
        "PLASTER_SLURRY",
        "Casting — Plaster / Gypsum Slurry",
        "Estimated starting density: 1.50 g/ml; mix dependent",
    ),
    (
        "CERAMIC_SLIP",
        "Ceramic — Ceramic Slip",
        "Estimated starting density: 1.75 g/ml; body dependent",
    ),
    (
        "CONCRETE_MIX",
        "Mineral — Concrete Mix",
        "Estimated starting density: 2.30 g/ml; mix dependent",
    ),
    (
        "CUSTOM",
        "Custom...",
        "Enter a custom material name and density",
    ),
]

LOG_LINES = []
MAX_LOG_LINES = 300

STUDIO_ICON_FILES = {
    "logo": "logo.png",
    "prepare": "prepare.png",
    "orient": "orient.png",
    "size": "size.png",
    "export": "export.png",
    "volume": "volume.png",
    "check": "check.png",
    "repair": "repair.png",
}
STUDIO_PREVIEWS = None


def register_studio_icons():
    global STUDIO_PREVIEWS

    unregister_studio_icons()
    previews = bpy.utils.previews.new()
    icon_directory = Path(__file__).resolve().parent / "icons"

    try:
        for name, filename in STUDIO_ICON_FILES.items():
            filepath = icon_directory / filename

            if filepath.is_file():
                previews.load(
                    name,
                    str(filepath),
                    "IMAGE",
                )

        STUDIO_PREVIEWS = previews

    except Exception:
        bpy.utils.previews.remove(previews)
        STUDIO_PREVIEWS = None
        raise


def unregister_studio_icons():
    global STUDIO_PREVIEWS

    if STUDIO_PREVIEWS is not None:
        try:
            bpy.utils.previews.remove(STUDIO_PREVIEWS)
        except Exception:
            pass

    STUDIO_PREVIEWS = None


def studio_icon_id(name):
    if STUDIO_PREVIEWS is None:
        return 0

    preview = STUDIO_PREVIEWS.get(name)
    return preview.icon_id if preview is not None else 0


def studio_operator(
    layout,
    operator_id,
    text,
    icon_name=None,
    fallback_icon="NONE",
    **kwargs,
):
    icon_value = studio_icon_id(icon_name)

    if icon_value:
        return layout.operator(
            operator_id,
            text=text,
            icon_value=icon_value,
            **kwargs,
        )

    return layout.operator(
        operator_id,
        text=text,
        icon=fallback_icon,
        **kwargs,
    )


def studio_label(
    layout,
    text,
    icon_name=None,
    fallback_icon="NONE",
):
    icon_value = studio_icon_id(icon_name)

    if icon_value:
        layout.label(
            text=text,
            icon_value=icon_value,
        )
    else:
        layout.label(
            text=text,
            icon=fallback_icon,
        )


# ---------------------------------------------------------------------------
# Data helpers
# ---------------------------------------------------------------------------

@dataclass
class MeshStats:
    object_name: str = ""
    vertices: int = 0
    edges: int = 0
    faces: int = 0
    triangles: int = 0
    boundary_edges: int = 0
    boundary_loops: int = 0
    wire_edges: int = 0
    loose_vertices: int = 0
    degenerate_faces: int = 0
    non_manifold_edges: int = 0
    non_contiguous_edges: int = 0
    x_mm: float = 0.0
    y_mm: float = 0.0
    z_mm: float = 0.0
    volume_ml: float = 0.0
    signed_volume_ml: float = 0.0
    volume_valid: bool = False
    watertight: bool = False
    normals_consistent: bool = False
    center_distance_mm: float = 0.0
    bottom_z_mm: float = 0.0
    mm_per_blender_unit: float = 1000.0


def log(message):
    timestamp = datetime.now().strftime("%H:%M:%S")
    prefix = "[MasterMoldSizer v{} {}]".format(ADDON_VERSION, timestamp)
    formatted = "{} {}".format(prefix, str(message))

    print(formatted)

    # Store every physical line separately so traceback text remains readable
    # in Blender's narrow sidebar.
    for line in formatted.splitlines() or [formatted]:
        LOG_LINES.append(line)

    if len(LOG_LINES) > MAX_LOG_LINES:
        del LOG_LINES[:-MAX_LOG_LINES]


def complete_log_text(context=None):
    lines = list(LOG_LINES)

    if context is not None:
        try:
            status = context.scene.moldsizer_settings.status_message
            lines.append("")
            lines.append("Current panel status:")
            lines.append(status)
        except Exception:
            pass

    if not lines:
        return "[MasterMoldSizer v{}] No log entries yet.".format(ADDON_VERSION)

    return "\n".join(lines)


def draw_wrapped_log(layout, entries, width=44):
    for entry in entries:
        chunks = textwrap.wrap(
            str(entry),
            width=max(int(width), 20),
            replace_whitespace=False,
            drop_whitespace=False,
        )

        if not chunks:
            layout.label(text="")
            continue

        for chunk in chunks:
            layout.label(text=chunk)


def is_mesh_object(obj):
    return obj is not None and obj.type == "MESH"


def get_active_mesh(context):
    obj = context.view_layer.objects.active
    if not is_mesh_object(obj):
        return None
    return obj


def configure_scene_for_moldsizer(scene, settings):
    """
    MasterMoldSizer uses one physical convention only:

        1 Blender Unit = 1 centimeter

    The mm/cm choice in the panel changes display and entry units only. It
    never reinterprets geometry and therefore never changes calculated volume.
    """
    units = scene.unit_settings
    units.system = "METRIC"
    units.scale_length = 0.01

    try:
        units.length_unit = (
            "MILLIMETERS"
            if settings.display_unit == "MM"
            else "CENTIMETERS"
        )
    except Exception:
        # Older/newer Blender builds may fall back to adaptive metric display.
        pass


def physical_mm_per_blender_unit(scene, settings):
    # Fixed standard: 1 Blender Unit = 1 cm = 10 mm.
    return 10.0


def migrate_legacy_moldsizer_object(context, obj, settings):
    """
    Convert a MasterMoldSizer result made by older versions under a different
    mm-per-Blender-Unit interpretation to the fixed centimeter standard.

    Only MasterMoldSizer-owned objects containing the metadata key are changed.
    Generic imported objects are never modified automatically.
    """
    stored = obj.get("moldsizer_mm_per_bu")

    if stored is None:
        return False

    stored = float(stored)
    target = 10.0

    if math.isclose(
        stored,
        target,
        rel_tol=1.0e-9,
        abs_tol=1.0e-9,
    ):
        return False

    factor = stored / target

    # Preserve the physical size and world placement while changing the
    # coordinate convention from the legacy value to 1 BU = 1 cm.
    obj.location.x *= factor
    obj.location.y *= factor
    obj.location.z *= factor
    obj.scale.x *= factor
    obj.scale.y *= factor
    obj.scale.z *= factor

    apply_object_scale(context, obj)

    obj["moldsizer_mm_per_bu"] = target
    obj["moldsizer_legacy_unit_migrated"] = True

    message = (
        "Legacy MasterMoldSizer object '{}' converted from {:.6g} mm/BU to the "
        "fixed 10 mm/BU centimeter standard. Physical size was preserved."
        .format(obj.name, stored)
    )
    log(message)
    settings.status_message = message
    return True



def display_dimension(mm_value, settings):
    if settings.display_unit == "CM":
        return mm_value / 10.0
    return mm_value


def display_unit_suffix(settings):
    return "cm" if settings.display_unit == "CM" else "mm"


def target_value_to_mm(value, settings):
    if settings.display_unit == "CM":
        return float(value) * 10.0
    return float(value)


def mm_to_target_value(value_mm, settings):
    if settings.display_unit == "CM":
        return float(value_mm) / 10.0
    return float(value_mm)


def material_preset_name(settings):
    if settings.material_preset == "CUSTOM":
        return (
            settings.custom_material_name.strip()
            or "Custom Material"
        )

    data = MATERIAL_PRESET_DATA.get(settings.material_preset)
    return data[0] if data is not None else ""


def material_density_is_ready(settings):
    return bool(
        settings.material_preset != "SELECT"
        and float(settings.material_density_g_ml) > 0.0
    )


def target_weight_volume_ml(settings):
    if float(settings.target_weight_g) <= 0.0:
        raise RuntimeError(
            "Target weight must be greater than zero."
        )

    if settings.material_preset == "SELECT":
        raise RuntimeError(
            "Choose a material preset, select Custom, or skip Weight mode."
        )

    density = float(settings.material_density_g_ml)

    if density <= 0.0:
        raise RuntimeError(
            "Material density must be greater than zero."
        )

    return float(settings.target_weight_g) / density


def active_target_volume_ml(settings):
    if settings.resize_mode == "WEIGHT":
        return target_weight_volume_ml(settings)

    return float(settings.target_volume_ml)


def material_filename_slug(settings):
    name = material_preset_name(settings) or "MATERIAL"
    return bpy.path.clean_name(name).upper()


def resize_settings_signature(settings):
    values = [
        settings.resize_mode,
        settings.target_volume_ml,
        settings.target_weight_g,
        settings.material_preset,
        settings.custom_material_name,
        settings.material_density_g_ml,
        settings.dimension_scaling,
        settings.uniform_axis,
        settings.target_x,
        settings.target_y,
        settings.target_z,
        settings.display_unit,
        settings.auto_place_result,
        settings.result_gap_mm,
    ]
    return "|".join(str(value) for value in values)


def compact_filename_number(value, precision=2):
    """
    Format a numeric filename token without unnecessary trailing zeros.

    Decimal points are kept because they are valid inside a filename and make
    the measurement easier to read.
    """
    value = float(value)

    if abs(value - round(value)) <= 1.0e-6:
        return str(int(round(value)))

    return (
        ("{:.%df}" % int(precision)).format(value)
        .rstrip("0")
        .rstrip(".")
    )


def clean_original_basename(name):
    """
    Create a stable source-model name suitable for export filenames.
    """
    clean = bpy.path.clean_name(name or "Master")
    clean = re.sub(r"\.\d{3}$", "", clean)

    # Remove internal prefixes created by this extension.
    for prefix in (
        "MS_PREVIEW_",
        "MS_REPAIRED_",
        "MS_MASTER_",
        "MS_EXPORT_TEMP_",
    ):
        if clean.upper().startswith(prefix):
            clean = clean[len(prefix):]
            break

    # Prevent repeated MasterMoldSizer suffixes when an exported result is
    # imported and processed again.
    clean = re.sub(
        r"_MASTER_.*$",
        "",
        clean,
        flags=re.IGNORECASE,
    )
    clean = clean.strip("_") or "Master"

    # Keep names useful without creating excessively long Windows paths.
    return clean[:64].rstrip("_") or "Master"


def ensure_original_basename(obj, source_path=""):
    if obj is None:
        return "Master"

    existing = str(
        obj.get(
            "moldsizer_original_basename",
            "",
        )
    ).strip()

    if existing:
        return clean_original_basename(existing)

    if source_path:
        candidate = Path(source_path).stem
    else:
        candidate = obj.name

    basename = clean_original_basename(candidate)
    obj["moldsizer_original_basename"] = basename
    return basename


def master_export_basename(obj, stats):
    """
    Build a mode-aware final STL filename from the original imported name.
    """
    original = ensure_original_basename(obj)
    volume_ml = float(stats.volume_ml)
    resize_mode = str(
        obj.get(
            "moldsizer_resize_mode",
            "VOLUME",
        )
    )

    if resize_mode == "WEIGHT":
        target_weight = float(
            obj.get(
                "moldsizer_target_weight_g",
                obj.get(
                    "moldsizer_estimated_weight_g",
                    0.0,
                ),
            )
        )
        material = bpy.path.clean_name(
            str(
                obj.get(
                    "moldsizer_material_name",
                    "MATERIAL",
                )
            )
        ).upper()
        material = re.sub(r"_+", "_", material).strip("_") or "MATERIAL"

        return "{}_MASTER_{}G_{}_{}ML".format(
            original,
            compact_filename_number(target_weight, precision=2),
            material,
            compact_filename_number(volume_ml, precision=2),
        )

    if resize_mode == "DIMENSIONS":
        return "{}_MASTER_{}x{}x{}MM".format(
            original,
            compact_filename_number(stats.x_mm, precision=2),
            compact_filename_number(stats.y_mm, precision=2),
            compact_filename_number(stats.z_mm, precision=2),
        )

    return "{}_MASTER_{}ML".format(
        original,
        compact_filename_number(volume_ml, precision=2),
    )


def formatted_dimensions(stats, settings):
    unit = display_unit_suffix(settings)
    return "{:.3f} × {:.3f} × {:.3f} {}".format(
        display_dimension(stats.x_mm, settings),
        display_dimension(stats.y_mm, settings),
        display_dimension(stats.z_mm, settings),
        unit,
    )


def physical_unit_label(settings):
    labels = {
        "SCENE": "Blender Scene Units",
        "ONE_BU_MM": "1 Blender Unit = 1 mm",
        "ONE_BU_CM": "1 Blender Unit = 1 cm",
    }
    return labels.get(settings.unit_interpretation, "Unknown units")


def show_ready_popup(context, object_name, stats, settings):
    dimensions_text = formatted_dimensions(stats, settings)
    capacity_text = "{:.3f} ml".format(stats.volume_ml)
    def draw_popup(menu, popup_context):
        column = menu.layout.column(align=True)
        column.label(text="Object: {}".format(object_name), icon="MESH_DATA")
        column.label(text="Dimensions: {}".format(dimensions_text))
        column.label(text="Capacity: {}".format(capacity_text))
        column.separator()
        column.label(
            text="The master is active and ready for the next mold-making step.",
            icon="CHECKMARK",
        )

    context.window_manager.popup_menu(
        draw_popup,
        title="MasterMoldSizer — Master Ready",
        icon="CHECKMARK",
    )


def count_boundary_components(boundary_edges):
    """
    Count connected boundary-edge components.

    A component usually corresponds to one open hole loop. On badly damaged
    meshes it may be an open chain; it is still reported as one boundary
    component for repair diagnostics.
    """
    remaining = set(boundary_edges)
    components = 0

    while remaining:
        components += 1
        seed = remaining.pop()
        stack = [seed]

        while stack:
            edge = stack.pop()

            for vert in edge.verts:
                for linked in vert.link_edges:
                    if linked in remaining and linked.is_boundary:
                        remaining.remove(linked)
                        stack.append(linked)

    return components


def evaluated_mesh_stats(context, obj, settings):
    if not is_mesh_object(obj):
        raise RuntimeError("The active object must be a Mesh.")

    depsgraph = context.evaluated_depsgraph_get()
    obj_eval = obj.evaluated_get(depsgraph)
    mesh = None
    bm = None

    try:
        mesh = obj_eval.to_mesh()
        if mesh is None:
            raise RuntimeError("Blender could not evaluate the selected Mesh.")

        # Triangle count is calculated by Blender in C and is fast even for
        # high-density meshes.
        mesh.calc_loop_triangles()

        bm = bmesh.new()
        bm.from_mesh(mesh)
        bm.transform(obj_eval.matrix_world)
        bm.normal_update()

        vertices = len(bm.verts)
        edges = len(bm.edges)
        faces = len(bm.faces)
        triangles = len(mesh.loop_triangles)

        boundary_edge_items = []
        boundary_edges = 0
        wire_edges = 0
        loose_vertices = 0
        degenerate_faces = 0
        non_manifold_edges = 0
        non_contiguous_edges = 0

        for edge in bm.edges:
            if edge.is_boundary:
                boundary_edges += 1
                boundary_edge_items.append(edge)
            if edge.is_wire:
                wire_edges += 1
            if not edge.is_manifold:
                non_manifold_edges += 1
            elif not getattr(edge, "is_contiguous", True):
                non_contiguous_edges += 1

        for vert in bm.verts:
            if not vert.link_edges and not vert.link_faces:
                loose_vertices += 1

        # Fixed scene convention: 1 BU = 10 mm.
        # 1e-10 BU² is far below printable detail and only flags truly
        # collapsed/zero-area faces.
        degenerate_area_tolerance = 1.0e-10
        for face in bm.faces:
            try:
                if face.calc_area() <= degenerate_area_tolerance:
                    degenerate_faces += 1
            except Exception:
                degenerate_faces += 1

        boundary_loops = (
            count_boundary_components(boundary_edge_items)
            if boundary_edge_items
            else 0
        )

        watertight = (
            faces > 0
            and boundary_edges == 0
            and wire_edges == 0
            and non_manifold_edges == 0
        )
        normals_consistent = watertight and non_contiguous_edges == 0

        # World-space bounding box from evaluated geometry.
        #
        # Do not index bm.verts directly. BMesh element sequences can have an
        # outdated lookup table after from_mesh/transform, which raises:
        # "BMElemSeq[index]: outdated internal index table".
        #
        # Iterator traversal is both safe and memory-efficient for dense meshes.
        if vertices:
            vert_iterator = iter(bm.verts)
            first_vert = next(vert_iterator)
            first = first_vert.co

            min_x = max_x = first.x
            min_y = max_y = first.y
            min_z = max_z = first.z

            for vert in vert_iterator:
                co = vert.co
                min_x = min(min_x, co.x)
                max_x = max(max_x, co.x)
                min_y = min(min_y, co.y)
                max_y = max(max_y, co.y)
                min_z = min(min_z, co.z)
                max_z = max(max_z, co.z)

            dimensions_bu = (
                max_x - min_x,
                max_y - min_y,
                max_z - min_z,
            )
        else:
            dimensions_bu = (0.0, 0.0, 0.0)

        mm_per_bu = physical_mm_per_blender_unit(
            context.scene,
            settings,
        )

        x_mm = dimensions_bu[0] * mm_per_bu
        y_mm = dimensions_bu[1] * mm_per_bu
        z_mm = dimensions_bu[2] * mm_per_bu

        if vertices:
            center_x_bu = (min_x + max_x) * 0.5
            center_y_bu = (min_y + max_y) * 0.5
            center_z_bu = (min_z + max_z) * 0.5
            center_distance_mm = (
                math.sqrt(
                    center_x_bu ** 2
                    + center_y_bu ** 2
                    + center_z_bu ** 2
                )
                * mm_per_bu
            )
            bottom_z_mm = min_z * mm_per_bu
        else:
            center_distance_mm = 0.0
            bottom_z_mm = 0.0

        signed_volume_bu3 = 0.0
        volume_valid = False

        if watertight:
            try:
                signed_volume_bu3 = float(bm.calc_volume(signed=True))
                volume_valid = math.isfinite(signed_volume_bu3)
            except Exception:
                signed_volume_bu3 = 0.0
                volume_valid = False

        # 1 ml = 1000 mm³.
        signed_volume_ml = (
            signed_volume_bu3 * (mm_per_bu ** 3) / 1000.0
        )
        volume_ml = abs(signed_volume_ml)

        return MeshStats(
            object_name=obj.name,
            vertices=vertices,
            edges=edges,
            faces=faces,
            triangles=triangles,
            boundary_edges=boundary_edges,
            boundary_loops=boundary_loops,
            wire_edges=wire_edges,
            loose_vertices=loose_vertices,
            degenerate_faces=degenerate_faces,
            non_manifold_edges=non_manifold_edges,
            non_contiguous_edges=non_contiguous_edges,
            x_mm=x_mm,
            y_mm=y_mm,
            z_mm=z_mm,
            volume_ml=volume_ml,
            signed_volume_ml=signed_volume_ml,
            volume_valid=volume_valid,
            watertight=watertight,
            normals_consistent=normals_consistent,
            center_distance_mm=center_distance_mm,
            bottom_z_mm=bottom_z_mm,
            mm_per_blender_unit=mm_per_bu,
        )

    finally:
        if bm is not None:
            bm.free()
        if mesh is not None:
            obj_eval.to_mesh_clear()


def write_stats_to_settings(stats, settings, initialize_targets=False):
    settings.analyzed_object_name = stats.object_name
    settings.current_vertices = stats.vertices
    settings.current_edges = stats.edges
    settings.current_faces = stats.faces
    settings.current_triangles = stats.triangles
    settings.current_boundary_edges = stats.boundary_edges
    settings.current_boundary_loops = stats.boundary_loops
    settings.current_wire_edges = stats.wire_edges
    settings.current_loose_vertices = stats.loose_vertices
    settings.current_degenerate_faces = stats.degenerate_faces
    settings.current_non_manifold_edges = stats.non_manifold_edges
    settings.current_non_contiguous_edges = stats.non_contiguous_edges
    settings.current_x_mm = stats.x_mm
    settings.current_y_mm = stats.y_mm
    settings.current_z_mm = stats.z_mm
    settings.current_volume_ml = stats.volume_ml
    settings.current_watertight = stats.watertight
    settings.current_normals_consistent = stats.normals_consistent
    settings.current_volume_valid = stats.volume_valid
    settings.current_center_distance_mm = stats.center_distance_mm
    settings.current_bottom_z_mm = stats.bottom_z_mm
    settings.current_mm_per_bu = stats.mm_per_blender_unit
    settings.has_analysis = True

    if initialize_targets:
        settings.target_volume_ml = max(stats.volume_ml, 0.001)
        settings.target_x = mm_to_target_value(stats.x_mm, settings)
        settings.target_y = mm_to_target_value(stats.y_mm, settings)
        settings.target_z = mm_to_target_value(stats.z_mm, settings)

    dimensions_text = formatted_dimensions(stats, settings)

    if stats.volume_valid:
        settings.status_message = (
            "Analysis complete — {} — {:.3f} ml cavity capacity."
            .format(
                dimensions_text,
                stats.volume_ml,
            )
        )
    else:
        settings.status_message = (
            "Dimensions: {}. Volume is unreliable because the Mesh is not "
            "watertight.".format(dimensions_text)
        )


def ensure_work_collection(context):
    collection = bpy.data.collections.get(WORK_COLLECTION_NAME)
    if collection is None:
        collection = bpy.data.collections.new(WORK_COLLECTION_NAME)
        context.scene.collection.children.link(collection)
    return collection


def remove_object_and_unused_data(obj):
    if obj is None:
        return

    data = obj.data if obj.type == "MESH" else None
    bpy.data.objects.remove(obj, do_unlink=True)

    if data is not None and data.users == 0:
        bpy.data.meshes.remove(data)


def clear_preview_objects(context):
    settings = context.scene.moldsizer_settings
    preview_names = []

    if settings.preview_object_name:
        preview_names.append(settings.preview_object_name)

    for obj in list(bpy.data.objects):
        if obj.get(ROLE_KEY) == ROLE_PREVIEW:
            preview_names.append(obj.name)

    for name in set(preview_names):
        obj = bpy.data.objects.get(name)
        if obj is not None:
            remove_object_and_unused_data(obj)

    settings.preview_object_name = ""
    settings.has_preview = False


def get_resize_source(context):
    settings = context.scene.moldsizer_settings

    if settings.source_object_name:
        source = bpy.data.objects.get(settings.source_object_name)
        if is_mesh_object(source):
            return source

    active = get_active_mesh(context)
    if active is not None and active.get(ROLE_KEY) != ROLE_PREVIEW:
        return active

    return None


def duplicate_for_preview(context, source):
    collection = ensure_work_collection(context)
    preview = source.copy()

    if source.data is not None:
        preview.data = source.data.copy()

    preview.animation_data_clear()
    collection.objects.link(preview)

    preview.name = "MS_PREVIEW_{}".format(source.name)
    preview[ROLE_KEY] = ROLE_PREVIEW
    preview["moldsizer_source"] = source.name
    preview["moldsizer_original_basename"] = (
        ensure_original_basename(source)
    )
    preview.color = PREVIEW_MASTER_COLOR
    preview.show_in_front = True

    return preview


def calculate_scale_factors(stats, settings):
    if not stats.volume_valid:
        raise RuntimeError(
            "Volume-based resizing requires one watertight manifold Mesh."
        )

    if settings.resize_mode in {"VOLUME", "WEIGHT"}:
        target = active_target_volume_ml(settings)

        if target <= 0.0:
            raise RuntimeError("Target volume must be greater than zero.")
        if stats.volume_ml <= 0.0:
            raise RuntimeError("Current volume must be greater than zero.")

        factor = (target / stats.volume_ml) ** (1.0 / 3.0)
        return factor, factor, factor

    target_x_mm = target_value_to_mm(settings.target_x, settings)
    target_y_mm = target_value_to_mm(settings.target_y, settings)
    target_z_mm = target_value_to_mm(settings.target_z, settings)

    if settings.dimension_scaling == "UNIFORM":
        axis = settings.uniform_axis

        current_by_axis = {
            "X": stats.x_mm,
            "Y": stats.y_mm,
            "Z": stats.z_mm,
        }
        target_by_axis = {
            "X": target_x_mm,
            "Y": target_y_mm,
            "Z": target_z_mm,
        }

        current = current_by_axis[axis]
        target = target_by_axis[axis]

        if current <= 0.0 or target <= 0.0:
            raise RuntimeError(
                "The selected target dimension must be greater than zero."
            )

        factor = target / current
        return factor, factor, factor

    if (
        stats.x_mm <= 0.0
        or stats.y_mm <= 0.0
        or stats.z_mm <= 0.0
        or target_x_mm <= 0.0
        or target_y_mm <= 0.0
        or target_z_mm <= 0.0
    ):
        raise RuntimeError("All exact target dimensions must be positive.")

    return (
        target_x_mm / stats.x_mm,
        target_y_mm / stats.y_mm,
        target_z_mm / stats.z_mm,
    )


def predicted_values(stats, scale_factors):
    sx, sy, sz = scale_factors

    return {
        "x_mm": stats.x_mm * sx,
        "y_mm": stats.y_mm * sy,
        "z_mm": stats.z_mm * sz,
        "volume_ml": stats.volume_ml * abs(sx * sy * sz),
    }


def enable_object_colors_in_viewports(context):
    screen = context.window.screen if context.window is not None else None

    if screen is None:
        return

    for area in screen.areas:
        if area.type != "VIEW_3D":
            continue

        try:
            area.spaces.active.shading.color_type = "OBJECT"
        except Exception:
            pass


def mark_latest_master(context, obj, previous_objects=None):
    """
    The newest exportable master is always green.

    Older MasterMoldSizer results are gray. Preview objects remain orange.
    """
    if obj is None:
        return

    settings = context.scene.moldsizer_settings
    previous_objects = list(previous_objects or [])

    for scene_obj in context.scene.objects:
        if not is_mesh_object(scene_obj):
            continue

        role = scene_obj.get(ROLE_KEY)
        is_moldsizer_result = (
            role in {ROLE_RESULT, ROLE_REPAIRED}
            or scene_obj.name.startswith("MS_MASTER_")
            or scene_obj.name.startswith("MS_READY_")
            or scene_obj.name.startswith("MS_REPAIRED_")
        )

        if scene_obj == obj:
            scene_obj.color = LATEST_MASTER_COLOR
        elif role == ROLE_PREVIEW:
            scene_obj.color = PREVIEW_MASTER_COLOR
        elif is_moldsizer_result or scene_obj in previous_objects:
            scene_obj.color = OLDER_MASTER_COLOR

    obj.color = LATEST_MASTER_COLOR
    obj[ROLE_KEY] = ROLE_RESULT
    settings.latest_master_name = obj.name
    enable_object_colors_in_viewports(context)


def get_latest_master(context):
    settings = context.scene.moldsizer_settings

    if settings.latest_master_name:
        candidate = bpy.data.objects.get(settings.latest_master_name)
        if is_mesh_object(candidate):
            return candidate

    active = get_active_mesh(context)
    if active is not None and active.get(ROLE_KEY) != ROLE_PREVIEW:
        return active

    return None


def object_world_bounds(obj):
    """
    Return world-space bounds from Blender's object bounding box.

    This is intentionally lightweight and does not iterate through every face,
    so it remains fast on very dense production meshes.
    """
    if obj is None:
        return None

    corners = [
        obj.matrix_world @ Vector(corner)
        for corner in obj.bound_box
    ]

    if not corners:
        return None

    min_x = min(point.x for point in corners)
    max_x = max(point.x for point in corners)
    min_y = min(point.y for point in corners)
    max_y = max(point.y for point in corners)
    min_z = min(point.z for point in corners)
    max_z = max(point.z for point in corners)

    return {
        "min_x": min_x,
        "max_x": max_x,
        "min_y": min_y,
        "max_y": max_y,
        "min_z": min_z,
        "max_z": max_z,
        "center_x": (min_x + max_x) * 0.5,
        "center_y": (min_y + max_y) * 0.5,
        "center_z": (min_z + max_z) * 0.5,
    }


def snap_to_ground_and_place_beside(
    context,
    result_obj,
    source_obj,
    settings,
):
    """
    Snap the resized result to World Z=0 and place it to the right of the
    original object, with the requested physical gap.

    The original object is not moved.
    """
    if result_obj is None:
        raise RuntimeError("No resized object was available for placement.")

    context.view_layer.update()

    result_bounds = object_world_bounds(result_obj)
    if result_bounds is None:
        raise RuntimeError("Could not calculate resized object bounds.")

    # First snap the result's lowest world-space point to the ground plane.
    result_obj.location.z -= result_bounds["min_z"]
    context.view_layer.update()

    if source_obj is None or source_obj == result_obj:
        return {
            "grounded": True,
            "placed_beside": False,
            "gap_mm": 0.0,
        }

    source_bounds = object_world_bounds(source_obj)
    result_bounds = object_world_bounds(result_obj)

    if source_bounds is None or result_bounds is None:
        raise RuntimeError(
            "Could not calculate source/result bounds for side placement."
        )

    mm_per_bu = physical_mm_per_blender_unit(
        context.scene,
        settings,
    )
    gap_bu = float(settings.result_gap_mm) / max(mm_per_bu, 1.0e-12)

    # Place to the right on World X and align both objects on their Y centers.
    move_x = (
        source_bounds["max_x"]
        + gap_bu
        - result_bounds["min_x"]
    )
    move_y = (
        source_bounds["center_y"]
        - result_bounds["center_y"]
    )

    result_obj.location.x += move_x
    result_obj.location.y += move_y
    context.view_layer.update()

    # Re-snap once more after the lateral move, for numerical safety.
    result_bounds = object_world_bounds(result_obj)
    result_obj.location.z -= result_bounds["min_z"]
    context.view_layer.update()

    return {
        "grounded": True,
        "placed_beside": True,
        "gap_mm": float(settings.result_gap_mm),
    }


def center_and_ground_object(context, obj):
    """
    Move the active object's world bounding-box center to X=0/Y=0 and its
    lowest point to World Z=0.
    """
    context.view_layer.update()
    bounds = object_world_bounds(obj)

    if bounds is None:
        raise RuntimeError("Could not calculate object bounds.")

    obj.location.x -= bounds["center_x"]
    obj.location.y -= bounds["center_y"]
    obj.location.z -= bounds["min_z"]
    context.view_layer.update()

    final_bounds = object_world_bounds(obj)

    return {
        "center_x": final_bounds["center_x"],
        "center_y": final_bounds["center_y"],
        "bottom_z": final_bounds["min_z"],
    }


def frame_object_in_view(context, obj):
    """
    Frame the selected object in the first available 3D Viewport.
    """
    set_object_selected(context, obj)

    window = context.window
    screen = window.screen if window is not None else None

    if screen is None:
        return False

    for area in screen.areas:
        if area.type != "VIEW_3D":
            continue

        region = next(
            (
                candidate
                for candidate in area.regions
                if candidate.type == "WINDOW"
            ),
            None,
        )

        if region is None:
            continue

        space = area.spaces.active

        try:
            with context.temp_override(
                window=window,
                screen=screen,
                area=area,
                region=region,
                space_data=space,
            ):
                bpy.ops.view3d.view_selected(
                    use_all_regions=False,
                )
            return True
        except Exception:
            continue

    return False


def duplicate_for_repair(context, source):
    collection = ensure_work_collection(context)
    repaired = source.copy()

    if source.data is not None:
        repaired.data = source.data.copy()

    repaired.animation_data_clear()
    collection.objects.link(repaired)
    repaired.name = "MS_REPAIRED_{}".format(source.name)
    repaired[ROLE_KEY] = ROLE_REPAIRED
    repaired["moldsizer_source"] = source.name
    repaired["moldsizer_original_basename"] = (
        ensure_original_basename(source)
    )
    repaired.color = (0.08, 0.65, 0.42, 1.0)
    repaired.show_in_front = False
    return repaired


def repair_mesh_copy(
    context,
    source,
    settings,
    place_beside=True,
):
    """
    Conservative repair on a duplicate.

    Operations:
    - merge near-duplicate vertices
    - dissolve collapsed edges/faces
    - optionally remove loose vertices/wire geometry
    - optionally fill boundary holes
    - recalculate face normals

    No decimation, remeshing, or polygon reduction is performed.
    """
    repaired = duplicate_for_repair(context, source)
    set_object_selected(context, repaired)
    apply_object_scale(context, repaired)

    before = evaluated_mesh_stats(
        context,
        repaired,
        settings,
    )

    bm = bmesh.new()

    try:
        bm.from_mesh(repaired.data)
        bm.normal_update()

        mm_per_bu = physical_mm_per_blender_unit(
            context.scene,
            settings,
        )
        merge_distance_bu = (
            float(settings.repair_merge_distance_mm)
            / max(mm_per_bu, 1.0e-12)
        )
        degenerate_distance_bu = (
            float(settings.repair_degenerate_distance_mm)
            / max(mm_per_bu, 1.0e-12)
        )

        if settings.repair_merge_vertices and bm.verts:
            bmesh.ops.remove_doubles(
                bm,
                verts=list(bm.verts),
                dist=merge_distance_bu,
            )

        if settings.repair_degenerate and bm.edges:
            bmesh.ops.dissolve_degenerate(
                bm,
                edges=list(bm.edges),
                dist=degenerate_distance_bu,
            )

        if settings.repair_remove_loose:
            loose_verts = [
                vert
                for vert in bm.verts
                if not vert.link_faces
            ]

            if loose_verts:
                bmesh.ops.delete(
                    bm,
                    geom=loose_verts,
                    context="VERTS",
                )

        filled_boundary_edges = 0

        if settings.repair_fill_holes:
            boundary = [
                edge
                for edge in bm.edges
                if edge.is_boundary
            ]

            if boundary:
                filled_boundary_edges = len(boundary)
                bmesh.ops.holes_fill(
                    bm,
                    edges=boundary,
                    sides=0,
                )

        if settings.repair_recalculate_normals and bm.faces:
            bmesh.ops.recalc_face_normals(
                bm,
                faces=list(bm.faces),
            )

        bm.normal_update()
        bm.to_mesh(repaired.data)
        repaired.data.update(
            calc_edges=True,
            calc_edges_loose=True,
        )

    finally:
        bm.free()

    repaired["moldsizer_mm_per_bu"] = 10.0
    repaired["moldsizer_repair_copy"] = True

    if place_beside and settings.auto_place_result:
        snap_to_ground_and_place_beside(
            context,
            repaired,
            source,
            settings,
        )
    else:
        center_and_ground_object(
            context,
            repaired,
        )

    set_object_selected(context, repaired)
    after = evaluated_mesh_stats(
        context,
        repaired,
        settings,
    )

    return repaired, before, after, filled_boundary_edges


def mesh_stats_need_repair(stats):
    return bool(
        (not stats.watertight)
        or (not stats.normals_consistent)
        or stats.non_manifold_edges > 0
        or stats.boundary_edges > 0
        or stats.wire_edges > 0
        or stats.loose_vertices > 0
        or stats.degenerate_faces > 0
    )


def import_mesh_from_disk(context, filepath):
    extension = Path(filepath).suffix.lower()

    bpy.ops.object.select_all(action="DESELECT")

    if extension == ".stl":
        try:
            result = bpy.ops.wm.stl_import(
                filepath=filepath,
                use_scene_unit=False,
            )
        except TypeError:
            result = bpy.ops.wm.stl_import(
                filepath=filepath,
            )

    elif extension == ".obj":
        result = bpy.ops.wm.obj_import(
            filepath=filepath,
        )

    elif extension == ".ply":
        result = bpy.ops.wm.ply_import(
            filepath=filepath,
        )

    else:
        raise RuntimeError(
            "Unsupported model type '{}'. Use STL, OBJ, or PLY."
            .format(extension or "(none)")
        )

    if "FINISHED" not in result:
        raise RuntimeError(
            "Blender did not finish importing the selected model."
        )

    imported_meshes = [
        obj
        for obj in context.selected_objects
        if is_mesh_object(obj)
    ]

    if not imported_meshes:
        raise RuntimeError(
            "The selected file did not create a Mesh object."
        )

    if len(imported_meshes) > 1:
        active = max(
            imported_meshes,
            key=lambda item: len(item.data.polygons),
        )
        context.view_layer.objects.active = active

        for obj in imported_meshes:
            obj.select_set(True)

        bpy.ops.object.join()
        imported_meshes = [active]

    obj = imported_meshes[0]
    obj.name = bpy.path.clean_name(
        Path(filepath).stem
    )
    set_object_selected(context, obj)
    return obj


def duplicate_for_centered_export(context, source):
    """
    Create a temporary independent duplicate used only for STL export.

    The visible green Master is not moved.

    To avoid floating-point drift from large object locations, all world
    transforms are baked directly into the temporary Mesh first. The Mesh
    vertices are then translated in Mesh space so the bounding-box center is
    X=0, Y=0, Z=0 and the temporary object's world matrix is identity.
    """
    export_copy = source.copy()

    if source.data is not None:
        export_copy.data = source.data.copy()

    export_copy.animation_data_clear()
    context.scene.collection.objects.link(export_copy)
    export_copy.name = "MS_EXPORT_TEMP"

    set_object_selected(context, export_copy)
    context.view_layer.update()

    try:
        # Bake location, rotation, and scale directly into the temporary Mesh.
        world_matrix = export_copy.matrix_world.copy()
        export_copy.data.transform(world_matrix)
        export_copy.matrix_world = Matrix.Identity(4)
        export_copy.data.update()
        context.view_layer.update()

        bounds = object_world_bounds(export_copy)

        if bounds is None:
            raise RuntimeError(
                "Could not calculate final Master bounds for centered export."
            )

        center = Vector(
            (
                bounds["center_x"],
                bounds["center_y"],
                bounds["center_z"],
            )
        )

        # Move Mesh vertices themselves, not the object location. This avoids
        # the tiny residual caused by object transform / bound-box precision.
        export_copy.data.transform(
            Matrix.Translation(-center)
        )
        export_copy.data.update()
        export_copy.matrix_world = Matrix.Identity(4)
        context.view_layer.update()

        final_bounds = object_world_bounds(export_copy)

        if final_bounds is None:
            raise RuntimeError(
                "Could not verify centered export bounds."
            )

        center_error_bu = max(
            abs(final_bounds["center_x"]),
            abs(final_bounds["center_y"]),
            abs(final_bounds["center_z"]),
        )
        center_error_mm = center_error_bu * 10.0

        # Binary STL stores single-precision coordinates. Requiring nanometer
        # precision is unrealistic and caused v0.5.2 to reject a valid export.
        # 0.001 mm is far below any practical printing tolerance.
        if center_error_mm > 0.001:
            raise RuntimeError(
                "Automatic XYZ centering residual is {:.6f} mm, which exceeds "
                "the 0.001 mm export tolerance."
                .format(center_error_mm)
            )

        export_copy["moldsizer_export_center_error_mm"] = float(
            center_error_mm
        )
        return export_copy

    except Exception:
        remove_object_and_unused_data(export_copy)
        raise


def set_object_selected(context, obj):
    for selected in list(context.selected_objects):
        selected.select_set(False)

    obj.hide_set(False)
    obj.hide_viewport = False
    obj.select_set(True)
    context.view_layer.objects.active = obj


def apply_object_scale(context, obj):
    set_object_selected(context, obj)

    if context.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")

    bpy.ops.object.transform_apply(
        location=False,
        rotation=False,
        scale=True,
    )


def make_preview(context):
    settings = context.scene.moldsizer_settings
    settings.ready_for_moldboxer = False

    configure_scene_for_moldsizer(
        context.scene,
        settings,
    )

    source = get_resize_source(context)

    if source is None:
        raise RuntimeError(
            "Select a Mesh and press ANALYZE ACTIVE OBJECT first."
        )

    clear_preview_objects(context)

    stats = evaluated_mesh_stats(context, source, settings)
    scale_factors = calculate_scale_factors(stats, settings)
    prediction = predicted_values(stats, scale_factors)

    preview = duplicate_for_preview(context, source)
    sx, sy, sz = scale_factors

    preview.scale.x *= sx
    preview.scale.y *= sy
    preview.scale.z *= sz

    placement = None

    if settings.auto_place_result:
        placement = snap_to_ground_and_place_beside(
            context,
            preview,
            source,
            settings,
        )

    settings.source_object_name = source.name
    settings.preview_object_name = preview.name
    settings.has_preview = True
    settings.predicted_x_mm = prediction["x_mm"]
    settings.predicted_y_mm = prediction["y_mm"]
    settings.predicted_z_mm = prediction["z_mm"]
    settings.predicted_volume_ml = prediction["volume_ml"]

    if settings.resize_mode == "WEIGHT":
        settings.predicted_weight_g = (
            prediction["volume_ml"]
            * float(settings.material_density_g_ml)
        )
    else:
        settings.predicted_weight_g = 0.0

    settings.last_scale_x = sx
    settings.last_scale_y = sy
    settings.last_scale_z = sz

    preview["moldsizer_resize_signature"] = (
        resize_settings_signature(settings)
    )

    if settings.resize_mode == "WEIGHT":
        settings.status_message = (
            "Preview created: {:.3f} ml and {:.3f} g estimated {}."
            .format(
                prediction["volume_ml"],
                settings.predicted_weight_g,
                material_preset_name(settings),
            )
        )
    else:
        settings.status_message = (
            "Preview created: {:.3f} ml estimated capacity."
            .format(prediction["volume_ml"])
        )

    set_object_selected(context, preview)

    placement_text = ""

    if placement is not None:
        if placement["placed_beside"]:
            placement_text = (
                " Snapped to Z=0 and placed beside the original with a "
                "{:.2f} mm gap."
                .format(placement["gap_mm"])
            )
        else:
            placement_text = " Snapped to Z=0."

    weight_text = ""

    if settings.resize_mode == "WEIGHT":
        weight_text = (
            " estimated weight={:.6f} g; material='{}'; "
            "density={:.4f} g/ml;"
            .format(
                settings.predicted_weight_g,
                material_preset_name(settings),
                settings.material_density_g_ml,
            )
        )

    log(
        "Preview created from '{}': scale X={:.8f}, Y={:.8f}, Z={:.8f}; "
        "predicted volume={:.6f} ml;{}{}"
        .format(
            source.name,
            sx,
            sy,
            sz,
            prediction["volume_ml"],
            weight_text,
            placement_text,
        )
    )

    return preview


# ---------------------------------------------------------------------------
# Property update callbacks
# ---------------------------------------------------------------------------

def update_material_preset(self, context):
    data = MATERIAL_PRESET_DATA.get(self.material_preset)

    if data is not None:
        self.material_density_g_ml = float(data[1])


def update_display_unit(self, context):
    old = self.last_display_unit
    new = self.display_unit

    if old == new:
        return

    if old == "MM" and new == "CM":
        factor = 0.1
    elif old == "CM" and new == "MM":
        factor = 10.0
    else:
        factor = 1.0

    self.target_x *= factor
    self.target_y *= factor
    self.target_z *= factor
    self.last_display_unit = new

    if context is not None and context.scene is not None:
        configure_scene_for_moldsizer(
            context.scene,
            self,
        )


def invalidate_analysis(self, context):
    self.has_analysis = False
    self.ready_for_moldboxer = False
    self.unit_warning_message = ""
    self.status_message = (
        "Physical unit interpretation changed to {}. Analyze the Master again."
        .format(physical_unit_label(self))
    )


# ---------------------------------------------------------------------------
# Scene settings
# ---------------------------------------------------------------------------

class MOLDSIZER_PG_Settings(PropertyGroup):
    display_unit: EnumProperty(
        name="Display / Entry Unit",
        description=(
            "Changes displayed and entered dimensions only; physical volume "
            "and geometry remain unchanged"
        ),
        items=[
            ("MM", "Millimeters", "Display and enter dimensions in millimeters"),
            ("CM", "Centimeters", "Display and enter dimensions in centimeters"),
        ],
        default="CM",
        update=update_display_unit,
    )

    last_display_unit: StringProperty(
        default="CM",
        options={"HIDDEN"},
    )

    # Legacy hidden setting retained only so older .blend files load safely.
    # v0.1.6 always uses 1 Blender Unit = 1 cm.
    unit_interpretation: EnumProperty(
        name="Legacy Physical Unit Source",
        items=[
            ("SCENE", "Scene", "Legacy value"),
            ("ONE_BU_MM", "Millimeters", "Legacy value"),
            ("ONE_BU_CM", "Centimeters", "Legacy value"),
        ],
        default="ONE_BU_CM",
        options={"HIDDEN"},
    )

    import_source_unit: EnumProperty(
        name="Imported File Units",
        description=(
            "One-time conversion used when preparing a newly imported object"
        ),
        items=[
            (
                "MM",
                "Millimeters (STL / Rhino)",
                "Convert millimeter coordinates to the centimeter Blender scene",
            ),
            (
                "CM",
                "Centimeters / Already Correct",
                "Do not change the imported object's physical scale",
            ),
        ],
        default="MM",
    )

    auto_repair_after_import: BoolProperty(
        name="Auto Repair If Needed",
        description=(
            "Run conservative repair automatically when Analyze finds topology "
            "problems"
        ),
        default=True,
    )
    auto_fill_holes_after_import: BoolProperty(
        name="Auto Fill Boundary Holes",
        description=(
            "During automatic repair, fill boundary openings to make the "
            "master model watertight"
        ),
        default=True,
    )
    auto_hide_raw_after_repair: BoolProperty(
        name="Hide Raw Import After Repair",
        default=True,
    )
    last_import_path: StringProperty(
        default="",
        options={"HIDDEN"},
    )

    repair_merge_vertices: BoolProperty(
        name="Merge Near-Duplicate Vertices",
        default=True,
    )
    repair_merge_distance_mm: FloatProperty(
        name="Merge Distance",
        default=0.01,
        min=0.0001,
        soft_max=0.5,
        precision=4,
    )
    repair_degenerate: BoolProperty(
        name="Remove Degenerate Geometry",
        default=True,
    )
    repair_degenerate_distance_mm: FloatProperty(
        name="Degenerate Distance",
        default=0.001,
        min=0.00001,
        soft_max=0.1,
        precision=5,
    )
    repair_remove_loose: BoolProperty(
        name="Remove Loose Geometry",
        default=True,
    )
    repair_recalculate_normals: BoolProperty(
        name="Recalculate Face Normals",
        default=True,
    )
    repair_fill_holes: BoolProperty(
        name="Fill Boundary Holes",
        description=(
            "Fill all detected boundary loops. Leave disabled when openings are intentional"
        ),
        default=False,
    )
    last_repair_report: StringProperty(
        default="No repair has been run.",
        options={"HIDDEN"},
    )
    last_repair_success: BoolProperty(
        default=False,
        options={"HIDDEN"},
    )

    latest_master_name: StringProperty(
        default="",
        options={"HIDDEN"},
    )
    last_export_path: StringProperty(
        default="",
        options={"HIDDEN"},
    )
    last_orientation_angle: FloatProperty(
        default=0.0,
        options={"HIDDEN"},
    )

    workflow_stage: EnumProperty(
        name="Workflow Stage",
        items=[
            ("IMPORT", "Import", "Import a model"),
            ("ORIENT", "Orient", "Pick the ground surface"),
            ("SIZE", "Size", "Set final size or volume"),
            ("EXPORT", "Export", "Export the final Master"),
            ("DONE", "Done", "Final STL exported"),
        ],
        default="IMPORT",
        options={"HIDDEN"},
    )
    ui_prepare_open: BoolProperty(
        default=True,
        options={"HIDDEN"},
    )
    ui_size_open: BoolProperty(
        default=False,
        options={"HIDDEN"},
    )
    ui_export_open: BoolProperty(
        default=False,
        options={"HIDDEN"},
    )

    resize_mode: EnumProperty(
        name="Resize By",
        items=[
            (
                "VOLUME",
                "Volume",
                "Uniformly resize to an exact cavity capacity in milliliters",
            ),
            (
                "DIMENSIONS",
                "Dimensions",
                "Resize by one proportional dimension or exact XYZ dimensions",
            ),
            (
                "WEIGHT",
                "Weight",
                "Estimate the required volume from target weight and material density",
            ),
        ],
        default="VOLUME",
    )

    target_volume_ml: FloatProperty(
        name="Target Capacity",
        description="Target geometric cavity capacity in milliliters",
        default=150.0,
        min=0.001,
        soft_max=5000.0,
        precision=3,
    )

    target_weight_g: FloatProperty(
        name="Target Weight",
        description="Desired estimated filled-product weight in grams",
        default=250.0,
        min=0.001,
        soft_max=10000.0,
        precision=3,
    )

    material_preset: EnumProperty(
        name="Material",
        description=(
            "Estimated starting density; edit the density or calibrate a sample "
            "for production accuracy"
        ),
        items=MATERIAL_PRESET_ITEMS,
        default="SELECT",
        update=update_material_preset,
    )

    custom_material_name: StringProperty(
        name="Material Name",
        default="",
    )

    material_density_g_ml: FloatProperty(
        name="Density",
        description=(
            "Material density in grams per milliliter; preset values are "
            "approximate and editable"
        ),
        default=1.0,
        min=0.001,
        soft_max=5.0,
        precision=4,
    )

    show_weight_advanced: BoolProperty(
        name="Advanced Density Settings",
        default=False,
    )

    calibration_sample_weight_g: FloatProperty(
        name="Sample Weight",
        description="Measured weight of the calibration sample in grams",
        default=100.0,
        min=0.001,
        soft_max=5000.0,
        precision=3,
    )

    calibration_sample_volume_ml: FloatProperty(
        name="Sample Volume",
        description="Measured volume of the calibration sample in milliliters",
        default=100.0,
        min=0.001,
        soft_max=5000.0,
        precision=3,
    )

    dimension_scaling: EnumProperty(
        name="Dimension Scaling",
        items=[
            (
                "UNIFORM",
                "Preserve Proportions",
                "Use one target axis and preserve the original proportions",
            ),
            (
                "EXACT",
                "Exact XYZ",
                "Scale each axis independently; changes the original proportions",
            ),
        ],
        default="UNIFORM",
    )

    uniform_axis: EnumProperty(
        name="Controlling Axis",
        items=[
            ("X", "X / Width", "Use target X dimension"),
            ("Y", "Y / Depth", "Use target Y dimension"),
            ("Z", "Z / Height", "Use target Z dimension"),
        ],
        default="Z",
    )

    target_x: FloatProperty(
        name="Target X",
        default=100.0,
        min=0.001,
        precision=3,
    )
    target_y: FloatProperty(
        name="Target Y",
        default=100.0,
        min=0.001,
        precision=3,
    )
    target_z: FloatProperty(
        name="Target Z",
        default=100.0,
        min=0.001,
        precision=3,
    )

    keep_original: BoolProperty(
        name="Keep Original Visible",
        description=(
            "Preserve the source object and keep it visible beside the resized "
            "result"
        ),
        default=True,
    )

    auto_place_result: BoolProperty(
        name="Snap to Ground + Place Beside Original",
        description=(
            "Snap the resized result to World Z=0 and place it to the right of "
            "the original object"
        ),
        default=True,
    )

    result_gap_mm: FloatProperty(
        name="Gap",
        description="Physical spacing between the original and resized result",
        default=10.0,
        min=0.0,
        soft_max=100.0,
        precision=2,
    )

    show_log: BoolProperty(
        name="Show Log",
        default=False,
        options={"HIDDEN"},
    )

    settings_schema_version: StringProperty(
        default="",
        options={"HIDDEN"},
    )

    ready_for_moldboxer: BoolProperty(
        default=False,
        options={"HIDDEN"},
    )
    ready_object_name: StringProperty(
        default="",
        options={"HIDDEN"},
    )
    ready_x_mm: FloatProperty(
        default=0.0,
        options={"HIDDEN"},
    )
    ready_y_mm: FloatProperty(
        default=0.0,
        options={"HIDDEN"},
    )
    ready_z_mm: FloatProperty(
        default=0.0,
        options={"HIDDEN"},
    )
    ready_volume_ml: FloatProperty(
        default=0.0,
        options={"HIDDEN"},
    )
    unit_warning_message: StringProperty(
        default="",
        options={"HIDDEN"},
    )

    # Analysis values.
    has_analysis: BoolProperty(default=False, options={"HIDDEN"})
    analyzed_object_name: StringProperty(default="", options={"HIDDEN"})
    source_object_name: StringProperty(default="", options={"HIDDEN"})
    preview_object_name: StringProperty(default="", options={"HIDDEN"})
    has_preview: BoolProperty(default=False, options={"HIDDEN"})

    current_vertices: IntProperty(default=0, options={"HIDDEN"})
    current_edges: IntProperty(default=0, options={"HIDDEN"})
    current_faces: IntProperty(default=0, options={"HIDDEN"})
    current_triangles: IntProperty(default=0, options={"HIDDEN"})
    current_boundary_edges: IntProperty(default=0, options={"HIDDEN"})
    current_boundary_loops: IntProperty(default=0, options={"HIDDEN"})
    current_wire_edges: IntProperty(default=0, options={"HIDDEN"})
    current_loose_vertices: IntProperty(default=0, options={"HIDDEN"})
    current_degenerate_faces: IntProperty(default=0, options={"HIDDEN"})
    current_non_manifold_edges: IntProperty(default=0, options={"HIDDEN"})
    current_non_contiguous_edges: IntProperty(default=0, options={"HIDDEN"})

    current_x_mm: FloatProperty(default=0.0, options={"HIDDEN"})
    current_y_mm: FloatProperty(default=0.0, options={"HIDDEN"})
    current_z_mm: FloatProperty(default=0.0, options={"HIDDEN"})
    current_volume_ml: FloatProperty(default=0.0, options={"HIDDEN"})
    current_center_distance_mm: FloatProperty(
        default=0.0,
        options={"HIDDEN"},
    )
    current_bottom_z_mm: FloatProperty(
        default=0.0,
        options={"HIDDEN"},
    )
    current_mm_per_bu: FloatProperty(default=1000.0, options={"HIDDEN"})

    current_watertight: BoolProperty(default=False, options={"HIDDEN"})
    current_normals_consistent: BoolProperty(default=False, options={"HIDDEN"})
    current_volume_valid: BoolProperty(default=False, options={"HIDDEN"})

    predicted_x_mm: FloatProperty(default=0.0, options={"HIDDEN"})
    predicted_y_mm: FloatProperty(default=0.0, options={"HIDDEN"})
    predicted_z_mm: FloatProperty(default=0.0, options={"HIDDEN"})
    predicted_volume_ml: FloatProperty(default=0.0, options={"HIDDEN"})
    predicted_weight_g: FloatProperty(default=0.0, options={"HIDDEN"})

    last_scale_x: FloatProperty(default=1.0, options={"HIDDEN"})
    last_scale_y: FloatProperty(default=1.0, options={"HIDDEN"})
    last_scale_z: FloatProperty(default=1.0, options={"HIDDEN"})

    status_message: StringProperty(
        default="Select a Mesh and press Analyze.",
    )


# ---------------------------------------------------------------------------
# Operators
# ---------------------------------------------------------------------------

class MOLDSIZER_OT_ToggleWorkflowSection(Operator):
    bl_idname = "moldsizer.toggle_workflow_section"
    bl_label = "Toggle Workflow Section"
    bl_description = "Open or close this workflow section"

    section: EnumProperty(
        items=[
            ("PREPARE", "Prepare", ""),
            ("SIZE", "Size", ""),
            ("EXPORT", "Export", ""),
        ],
    )

    def execute(self, context):
        settings = context.scene.moldsizer_settings
        property_name = {
            "PREPARE": "ui_prepare_open",
            "SIZE": "ui_size_open",
            "EXPORT": "ui_export_open",
        }[self.section]

        setattr(
            settings,
            property_name,
            not bool(getattr(settings, property_name)),
        )
        return {"FINISHED"}


class MOLDSIZER_OT_SkipWeightSetup(Operator):
    bl_idname = "moldsizer.skip_weight_setup"
    bl_label = "Skip Weight Setup"
    bl_description = (
        "Leave Target Weight mode and continue with Target Volume instead"
    )

    def execute(self, context):
        settings = context.scene.moldsizer_settings
        clear_preview_objects(context)

        if material_density_is_ready(settings):
            try:
                settings.target_volume_ml = target_weight_volume_ml(settings)
            except Exception:
                pass

        settings.resize_mode = "VOLUME"
        settings.status_message = (
            "Weight setup skipped. Continue with Target Volume."
        )
        return {"FINISHED"}


class MOLDSIZER_OT_CalibrateMaterialDensity(Operator):
    bl_idname = "moldsizer.calibrate_material_density"
    bl_label = "Use Sample Calibration"
    bl_description = (
        "Calculate material density from a measured sample weight and volume"
    )
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.moldsizer_settings
        weight = float(settings.calibration_sample_weight_g)
        volume = float(settings.calibration_sample_volume_ml)

        if weight <= 0.0 or volume <= 0.0:
            self.report(
                {"ERROR"},
                "Sample weight and volume must be greater than zero.",
            )
            return {"CANCELLED"}

        density = weight / volume
        settings.material_preset = "CUSTOM"
        settings.material_density_g_ml = density

        if not settings.custom_material_name.strip():
            settings.custom_material_name = "Calibrated Material"

        clear_preview_objects(context)
        settings.status_message = (
            "Material calibrated: {:.4f} g/ml from {:.3f} g / {:.3f} ml."
            .format(
                density,
                weight,
                volume,
            )
        )
        log(settings.status_message)
        self.report(
            {"INFO"},
            "Density set to {:.4f} g/ml".format(density),
        )
        return {"FINISHED"}


class MOLDSIZER_OT_ImportAutoPrepare(
    Operator,
    ImportHelper,
):
    bl_idname = "moldsizer.import_auto_prepare"
    bl_label = "Import Model + Auto Prepare"
    bl_description = (
        "Import from disk, analyze automatically, repair automatically when "
        "needed, then center X/Y, ground to Z=0, and frame the final Master"
    )
    bl_options = {"REGISTER", "UNDO"}

    filename_ext = ".stl"
    filter_glob: StringProperty(
        default="*.stl;*.obj;*.ply",
        options={"HIDDEN"},
    )

    def execute(self, context):
        settings = context.scene.moldsizer_settings
        raw_obj = None
        final_obj = None

        try:
            settings.workflow_stage = "IMPORT"
            settings.ui_prepare_open = True
            settings.ui_size_open = False
            settings.ui_export_open = False

            configure_scene_for_moldsizer(
                context.scene,
                settings,
            )
            clear_preview_objects(context)

            settings.status_message = (
                "Importing model from disk..."
            )
            log(
                "AUTO PIPELINE 1/4 — Import started: '{}'."
                .format(self.filepath)
            )

            # 1. IMPORT
            raw_obj = import_mesh_from_disk(
                context,
                self.filepath,
            )
            settings.last_import_path = self.filepath

            if settings.import_source_unit == "MM":
                raw_obj.scale.x *= 0.1
                raw_obj.scale.y *= 0.1
                raw_obj.scale.z *= 0.1
                apply_object_scale(context, raw_obj)
                unit_action = (
                    "millimeter coordinates converted to centimeter scene"
                )
            else:
                unit_action = "centimeter coordinates retained"

            raw_obj["moldsizer_import_prepared"] = True
            raw_obj["moldsizer_import_source_unit"] = (
                settings.import_source_unit
            )
            raw_obj["moldsizer_mm_per_bu"] = 10.0
            raw_obj["moldsizer_original_basename"] = (
                clean_original_basename(
                    Path(self.filepath).stem
                )
            )

            # 2. AUTO ANALYZE — intentionally before repair and centering.
            before = evaluated_mesh_stats(
                context,
                raw_obj,
                settings,
            )
            log(
                "AUTO PIPELINE 2/4 — Analyze '{}': "
                "{:.3f} × {:.3f} × {:.3f} mm; {:.6f} ml; "
                "watertight={}; non-manifold={}; boundary={}; "
                "loose={}; degenerate={}; center distance={:.3f} mm."
                .format(
                    raw_obj.name,
                    before.x_mm,
                    before.y_mm,
                    before.z_mm,
                    before.volume_ml,
                    before.watertight,
                    before.non_manifold_edges,
                    before.boundary_edges,
                    before.loose_vertices,
                    before.degenerate_faces,
                    before.center_distance_mm,
                )
            )

            # 3. AUTO REPAIR — run only when Analyze proves it is needed.
            needs_repair = mesh_stats_need_repair(before)
            final_obj = raw_obj
            after = before

            if (
                needs_repair
                and settings.auto_repair_after_import
            ):
                log(
                    "AUTO PIPELINE 3/4 — Repair required; "
                    "creating a conservative repaired copy."
                )

                previous_fill_holes = settings.repair_fill_holes

                try:
                    settings.repair_fill_holes = (
                        settings.auto_fill_holes_after_import
                    )
                    (
                        final_obj,
                        repair_before,
                        after,
                        filled_edges,
                    ) = repair_mesh_copy(
                        context,
                        raw_obj,
                        settings,
                        place_beside=False,
                    )
                finally:
                    settings.repair_fill_holes = previous_fill_holes

                repair_text = (
                    "Auto repair: boundary {}→{}, non-manifold {}→{}, "
                    "loose {}→{}, degenerate {}→{}, watertight={}"
                    .format(
                        before.boundary_edges,
                        after.boundary_edges,
                        before.non_manifold_edges,
                        after.non_manifold_edges,
                        before.loose_vertices,
                        after.loose_vertices,
                        before.degenerate_faces,
                        after.degenerate_faces,
                        after.watertight,
                    )
                )

                if settings.auto_hide_raw_after_repair:
                    raw_obj.hide_set(True)
                    raw_obj.hide_viewport = True
                    raw_obj.hide_render = True

            elif needs_repair:
                repair_text = (
                    "Repair needed, but Auto Repair is disabled."
                )
                log(
                    "AUTO PIPELINE 3/4 — {}"
                    .format(repair_text)
                )

            else:
                repair_text = (
                    "Auto repair check passed; no repair was required."
                )
                log(
                    "AUTO PIPELINE 3/4 — {}"
                    .format(repair_text)
                )

            # 4. AUTO CENTER + GROUND + FRAME
            set_object_selected(
                context,
                final_obj,
            )
            center_and_ground_object(
                context,
                final_obj,
            )
            frame_object_in_view(
                context,
                final_obj,
            )

            after = evaluated_mesh_stats(
                context,
                final_obj,
                settings,
            )
            log(
                "AUTO PIPELINE 4/4 — Centered X/Y=0, grounded Z=0, "
                "and framed '{}'."
                .format(final_obj.name)
            )

            if (
                after.watertight
                and after.normals_consistent
            ):
                mark_latest_master(
                    context,
                    final_obj,
                    previous_objects=(
                        [raw_obj]
                        if raw_obj != final_obj
                        else []
                    ),
                )
                readiness = "READY FOR SIZING"
            else:
                final_obj.color = INVALID_MASTER_COLOR
                enable_object_colors_in_viewports(context)
                settings.latest_master_name = ""
                readiness = "NEEDS MANUAL REPAIR"

            write_stats_to_settings(
                after,
                settings,
                initialize_targets=True,
            )
            settings.source_object_name = final_obj.name
            settings.last_repair_success = after.watertight
            settings.last_repair_report = repair_text
            settings.workflow_stage = "ORIENT"
            settings.ui_prepare_open = True
            settings.ui_size_open = False
            settings.ui_export_open = False

            settings.status_message = (
                "{} — {} — {} — {:.3f} ml. "
                "Next: Pick Ground Surface."
                .format(
                    readiness,
                    final_obj.name,
                    formatted_dimensions(after, settings),
                    after.volume_ml,
                )
            )
            log(settings.status_message)

            if readiness == "READY FOR SIZING":
                self.report(
                    {"INFO"},
                    "Model automatically prepared and ready for sizing.",
                )
            else:
                self.report(
                    {"WARNING"},
                    "Automatic preparation finished, but manual repair is needed.",
                )

            return {"FINISHED"}

        except Exception as error:
            traceback_text = traceback.format_exc()
            print(traceback_text)
            log("ERROR — {}\n{}".format(error, traceback_text))
            settings.status_message = (
                "Automatic import preparation failed: {}".format(error)
            )
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}


class MOLDSIZER_OT_PrepareImportedMaster(Operator):
    bl_idname = "moldsizer.prepare_imported_master"
    bl_label = "Prepare Imported Master"
    bl_description = (
        "Normalize imported file scale, center X/Y, ground to Z=0, frame it, "
        "and analyze it"
    )
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return is_mesh_object(context.view_layer.objects.active)

    def execute(self, context):
        settings = context.scene.moldsizer_settings
        obj = get_active_mesh(context)

        try:
            configure_scene_for_moldsizer(
                context.scene,
                settings,
            )

            already_prepared = bool(
                obj.get("moldsizer_import_prepared", False)
            )

            if not already_prepared:
                if settings.import_source_unit == "MM":
                    # Scene standard is centimeters. Coordinates authored in
                    # millimeters must be divided by 10 exactly once.
                    obj.scale.x *= 0.1
                    obj.scale.y *= 0.1
                    obj.scale.z *= 0.1
                    apply_object_scale(context, obj)

                obj["moldsizer_import_prepared"] = True
                obj["moldsizer_import_source_unit"] = (
                    settings.import_source_unit
                )
                obj["moldsizer_mm_per_bu"] = 10.0

            center_and_ground_object(
                context,
                obj,
            )
            mark_latest_master(
                context,
                obj,
            )
            frame_object_in_view(
                context,
                obj,
            )

            stats = evaluated_mesh_stats(
                context,
                obj,
                settings,
            )
            write_stats_to_settings(
                stats,
                settings,
                initialize_targets=True,
            )
            ensure_original_basename(
                obj,
                settings.last_import_path,
            )
            settings.source_object_name = obj.name
            settings.workflow_stage = "ORIENT"
            settings.ui_prepare_open = True
            settings.ui_size_open = False
            settings.ui_export_open = False

            if already_prepared:
                action = "Scale already prepared; centered and grounded again."
            elif settings.import_source_unit == "MM":
                action = (
                    "Converted millimeter import to the centimeter scene, "
                    "centered, and grounded."
                )
            else:
                action = "Centered and grounded without scale conversion."

            settings.status_message = (
                "{} {} — {:.3f} ml."
                .format(
                    action,
                    formatted_dimensions(stats, settings),
                    stats.volume_ml,
                )
            )
            log(settings.status_message)
            self.report({"INFO"}, action)
            return {"FINISHED"}

        except Exception as error:
            traceback_text = traceback.format_exc()
            print(traceback_text)
            log("ERROR — {}\n{}".format(error, traceback_text))
            settings.status_message = (
                "Prepare imported Master failed: {}".format(error)
            )
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}


class MOLDSIZER_OT_CenterGround(Operator):
    bl_idname = "moldsizer.center_ground"
    bl_label = "Center + Ground"
    bl_description = (
        "Move the active object's bounding-box center to X/Y=0 and bottom to Z=0"
    )
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return is_mesh_object(context.view_layer.objects.active)

    def execute(self, context):
        settings = context.scene.moldsizer_settings
        obj = get_active_mesh(context)

        try:
            center_and_ground_object(context, obj)
            mark_latest_master(context, obj)
            frame_object_in_view(context, obj)

            stats = evaluated_mesh_stats(context, obj, settings)
            write_stats_to_settings(
                stats,
                settings,
                initialize_targets=False,
            )
            settings.source_object_name = obj.name
            settings.status_message = (
                "Active Master centered at X/Y=0, grounded to Z=0, and framed."
            )
            log(settings.status_message)
            self.report({"INFO"}, settings.status_message)
            return {"FINISHED"}

        except Exception as error:
            traceback_text = traceback.format_exc()
            print(traceback_text)
            log("ERROR — {}\n{}".format(error, traceback_text))
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}


class MOLDSIZER_OT_FrameActive(Operator):
    bl_idname = "moldsizer.frame_active"
    bl_label = "Frame Active"
    bl_description = "Zoom the 3D Viewport to the active Mesh"

    @classmethod
    def poll(cls, context):
        return is_mesh_object(context.view_layer.objects.active)

    def execute(self, context):
        obj = get_active_mesh(context)

        if frame_object_in_view(context, obj):
            self.report({"INFO"}, "Active Master framed in the 3D Viewport.")
            return {"FINISHED"}

        self.report(
            {"WARNING"},
            "No 3D Viewport was available to frame the object.",
        )
        return {"CANCELLED"}


class MOLDSIZER_OT_RepairCopy(Operator):
    bl_idname = "moldsizer.repair_copy"
    bl_label = "Repair Copy"
    bl_description = (
        "Create a duplicate and conservatively repair topology without reducing polygons"
    )
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return is_mesh_object(context.view_layer.objects.active)

    def execute(self, context):
        settings = context.scene.moldsizer_settings
        source = get_active_mesh(context)

        try:
            configure_scene_for_moldsizer(
                context.scene,
                settings,
            )
            settings.status_message = (
                "Repair started. Dense meshes may make Blender appear busy."
            )
            log(
                "Repair started for '{}' — no decimation or remeshing."
                .format(source.name)
            )

            repaired, before, after, filled_edges = repair_mesh_copy(
                context,
                source,
                settings,
            )

            write_stats_to_settings(
                after,
                settings,
                initialize_targets=True,
            )
            mark_latest_master(
                context,
                repaired,
                previous_objects=[source],
            )
            settings.source_object_name = repaired.name
            settings.last_repair_success = after.watertight

            report = (
                "Repair copy '{}': boundary edges {}→{}, non-manifold {}→{}, "
                "loose vertices {}→{}, degenerate faces {}→{}, "
                "watertight={}"
                .format(
                    repaired.name,
                    before.boundary_edges,
                    after.boundary_edges,
                    before.non_manifold_edges,
                    after.non_manifold_edges,
                    before.loose_vertices,
                    after.loose_vertices,
                    before.degenerate_faces,
                    after.degenerate_faces,
                    after.watertight,
                )
            )

            if settings.repair_fill_holes:
                report += (
                    "; requested hole fill on {} boundary edges"
                    .format(filled_edges)
                )

            settings.last_repair_report = report
            settings.status_message = report
            log(report)
            frame_object_in_view(context, repaired)

            if after.watertight:
                self.report(
                    {"INFO"},
                    "Repair copy is watertight.",
                )
            else:
                self.report(
                    {"WARNING"},
                    "Repair completed, but the copy is still not watertight.",
                )

            return {"FINISHED"}

        except Exception as error:
            traceback_text = traceback.format_exc()
            print(traceback_text)
            log("ERROR — {}\n{}".format(error, traceback_text))
            settings.last_repair_success = False
            settings.last_repair_report = (
                "Repair failed: {}".format(error)
            )
            settings.status_message = settings.last_repair_report
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}


class MOLDSIZER_OT_PickGroundSurface(Operator):
    bl_idname = "moldsizer.pick_ground_surface"
    bl_label = "Pick Ground Surface"
    bl_description = (
        "Click a surface area that should face the ground; MasterMoldSizer aligns "
        "its tangent to World XY, centers the model, and snaps it to Z=0"
    )
    bl_options = {"REGISTER", "UNDO"}

    _object_name = ""

    @classmethod
    def poll(cls, context):
        return (
            context.area is not None
            and context.area.type == "VIEW_3D"
            and is_mesh_object(context.view_layer.objects.active)
        )

    def invoke(self, context, event):
        obj = get_active_mesh(context)
        self._object_name = obj.name

        context.window.cursor_modal_set("CROSSHAIR")
        context.window_manager.modal_handler_add(self)

        settings = context.scene.moldsizer_settings
        settings.status_message = (
            "Pick the surface area that should face the ground. "
            "Left-click to orient; Esc or Right-click to cancel."
        )
        log(settings.status_message)
        self.report(
            {"INFO"},
            "Click the surface that should become the bottom.",
        )
        return {"RUNNING_MODAL"}

    def _finish_cursor(self, context):
        try:
            context.window.cursor_modal_restore()
        except Exception:
            pass

    def modal(self, context, event):
        if event.type in {"ESC", "RIGHTMOUSE"}:
            self._finish_cursor(context)
            context.scene.moldsizer_settings.status_message = (
                "Ground-surface picking cancelled."
            )
            return {"CANCELLED"}

        if event.type != "LEFTMOUSE" or event.value != "PRESS":
            return {"RUNNING_MODAL"}

        obj = bpy.data.objects.get(self._object_name)

        if not is_mesh_object(obj):
            self._finish_cursor(context)
            self.report({"ERROR"}, "The target Mesh no longer exists.")
            return {"CANCELLED"}

        area = context.area

        if area is None or area.type != "VIEW_3D":
            self._finish_cursor(context)
            self.report({"ERROR"}, "A 3D Viewport is required.")
            return {"CANCELLED"}

        region = next(
            (
                candidate
                for candidate in area.regions
                if candidate.type == "WINDOW"
            ),
            None,
        )

        if region is None:
            self._finish_cursor(context)
            self.report({"ERROR"}, "Viewport window region was not found.")
            return {"CANCELLED"}

        coord = (
            event.mouse_x - region.x,
            event.mouse_y - region.y,
        )

        if (
            coord[0] < 0
            or coord[1] < 0
            or coord[0] > region.width
            or coord[1] > region.height
        ):
            self.report(
                {"WARNING"},
                "Click directly on the model inside the 3D Viewport.",
            )
            return {"RUNNING_MODAL"}

        try:
            rv3d = area.spaces.active.region_3d
            ray_origin_world = view3d_utils.region_2d_to_origin_3d(
                region,
                rv3d,
                coord,
            )
            ray_direction_world = view3d_utils.region_2d_to_vector_3d(
                region,
                rv3d,
                coord,
            )
            ray_direction_world.normalize()

            depsgraph = context.evaluated_depsgraph_get()
            tree = BVHTree.FromObject(
                obj,
                depsgraph,
                deform=True,
                cage=False,
                epsilon=0.0,
            )

            if tree is None:
                raise RuntimeError("Could not build a surface-picking tree.")

            inverse = obj.matrix_world.inverted()
            ray_origin_local = inverse @ ray_origin_world
            ray_direction_local = (
                inverse.to_3x3() @ ray_direction_world
            )
            ray_direction_local.normalize()

            (
                hit_location_local,
                hit_normal_local,
                face_index,
                hit_distance,
            ) = tree.ray_cast(
                ray_origin_local,
                ray_direction_local,
            )

            if hit_location_local is None or hit_normal_local is None:
                self.report(
                    {"WARNING"},
                    "No surface was hit. Click directly on the active model.",
                )
                return {"RUNNING_MODAL"}

            normal_world = (
                obj.matrix_world.to_3x3()
                .inverted()
                .transposed()
                @ hit_normal_local
            )
            normal_world.normalize()

            target_down = Vector((0.0, 0.0, -1.0))
            rotation = normal_world.rotation_difference(target_down)
            angle_degrees = math.degrees(rotation.angle)

            pivot = obj.location.copy()
            rotation_matrix = rotation.to_matrix().to_4x4()
            obj.matrix_world = (
                Matrix.Translation(pivot)
                @ rotation_matrix
                @ Matrix.Translation(-pivot)
                @ obj.matrix_world
            )

            context.view_layer.update()
            set_object_selected(context, obj)

            # Bake rotation so later resize/export uses clean transforms.
            bpy.ops.object.transform_apply(
                location=False,
                rotation=True,
                scale=False,
            )

            center_and_ground_object(context, obj)
            mark_latest_master(context, obj)
            frame_object_in_view(context, obj)

            settings = context.scene.moldsizer_settings
            settings.last_orientation_angle = angle_degrees

            stats = evaluated_mesh_stats(
                context,
                obj,
                settings,
            )
            write_stats_to_settings(
                stats,
                settings,
                initialize_targets=True,
            )
            settings.source_object_name = obj.name
            settings.workflow_stage = "SIZE"
            settings.ui_prepare_open = False
            settings.ui_size_open = True
            settings.ui_export_open = False
            settings.status_message = (
                "Ground surface aligned by {:.3f}°. "
                "Model centered on X/Y and snapped to Z=0."
                .format(angle_degrees)
            )
            log(settings.status_message)

            self._finish_cursor(context)
            self.report(
                {"INFO"},
                "Ground surface aligned successfully.",
            )
            return {"FINISHED"}

        except Exception as error:
            traceback_text = traceback.format_exc()
            print(traceback_text)
            log("ERROR — {}\n{}".format(error, traceback_text))
            self._finish_cursor(context)
            context.scene.moldsizer_settings.status_message = (
                "Ground-surface orientation failed: {}".format(error)
            )
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}


class MOLDSIZER_OT_Analyze(Operator):
    bl_idname = "moldsizer.analyze"
    bl_label = "Analyze Active Object"
    bl_description = (
        "Measure the active evaluated Mesh and calculate watertight volume"
    )
    bl_options = {"REGISTER"}

    @classmethod
    def poll(cls, context):
        return is_mesh_object(context.view_layer.objects.active)

    def execute(self, context):
        settings = context.scene.moldsizer_settings
        obj = get_active_mesh(context)

        try:
            settings.ready_for_moldboxer = False
            settings.unit_warning_message = ""

            configure_scene_for_moldsizer(
                context.scene,
                settings,
            )
            migrate_legacy_moldsizer_object(
                context,
                obj,
                settings,
            )

            stats = evaluated_mesh_stats(context, obj, settings)
            write_stats_to_settings(
                stats,
                settings,
                initialize_targets=True,
            )
            settings.source_object_name = obj.name

            log(
                "Analyzed '{}': {:.3f} x {:.3f} x {:.3f} mm; "
                "{:.6f} ml; {} faces; watertight={}; "
                "non-manifold edges={}; boundary loops={}; loose vertices={}; "
                "degenerate faces={}; center distance={:.3f} mm."
                .format(
                    obj.name,
                    stats.x_mm,
                    stats.y_mm,
                    stats.z_mm,
                    stats.volume_ml,
                    stats.faces,
                    stats.watertight,
                    stats.non_manifold_edges,
                    stats.boundary_loops,
                    stats.loose_vertices,
                    stats.degenerate_faces,
                    stats.center_distance_mm,
                )
            )

            if stats.volume_valid:
                self.report(
                    {"INFO"},
                    "Capacity: {:.3f} ml".format(stats.volume_ml),
                )
            else:
                self.report(
                    {"WARNING"},
                    "Mesh is not watertight; volume is not reliable.",
                )

            return {"FINISHED"}

        except Exception as error:
            traceback_text = traceback.format_exc()
            print(traceback_text)
            log("ERROR — {}\n{}".format(error, traceback_text))
            settings.status_message = "Analysis failed: {}".format(error)
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}


class MOLDSIZER_OT_PreviewResize(Operator):
    bl_idname = "moldsizer.preview_resize"
    bl_label = "Preview Size"
    bl_description = "Create a non-destructive orange resize preview"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.moldsizer_settings

        try:
            make_preview(context)
            self.report(
                {"INFO"},
                "Preview: {:.3f} ml".format(
                    settings.predicted_volume_ml
                ),
            )
            return {"FINISHED"}

        except Exception as error:
            traceback_text = traceback.format_exc()
            print(traceback_text)
            log("ERROR — {}\n{}".format(error, traceback_text))
            settings.status_message = "Preview failed: {}".format(error)
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}


class MOLDSIZER_OT_ClearPreview(Operator):
    bl_idname = "moldsizer.clear_preview"
    bl_label = "Clear Preview"
    bl_description = "Delete only MasterMoldSizer preview objects"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.moldsizer_settings

        try:
            source_name = settings.source_object_name
            clear_preview_objects(context)

            source = bpy.data.objects.get(source_name)
            if source is not None:
                set_object_selected(context, source)

            settings.status_message = "Preview cleared."
            log("Preview cleared.")
            return {"FINISHED"}

        except Exception as error:
            traceback_text = traceback.format_exc()
            print(traceback_text)
            log("ERROR — {}\n{}".format(error, traceback_text))
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}


class MOLDSIZER_OT_ApplyResize(Operator):
    bl_idname = "moldsizer.apply_resize"
    bl_label = "Apply Size"
    bl_description = (
        "Apply the current preview as a new active master while preserving "
        "the source"
    )
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.moldsizer_settings

        try:
            preview = bpy.data.objects.get(settings.preview_object_name)
            signature = resize_settings_signature(settings)

            if (
                preview is None
                or preview.get(ROLE_KEY) != ROLE_PREVIEW
                or preview.get("moldsizer_resize_signature") != signature
            ):
                preview = make_preview(context)

            source = bpy.data.objects.get(settings.source_object_name)

            apply_object_scale(context, preview)

            if settings.auto_place_result:
                snap_to_ground_and_place_beside(
                    context,
                    preview,
                    source,
                    settings,
                )

            # Remove old role and convert the orange preview into the result.
            preview[ROLE_KEY] = ROLE_RESULT
            preview["moldsizer_capacity_ml"] = float(
                settings.predicted_volume_ml
            )
            preview["moldsizer_mm_per_bu"] = 10.0
            preview["moldsizer_resize_mode"] = settings.resize_mode
            preview.show_in_front = False
            preview.color = (0.04, 0.55, 0.62, 1.0)

            capacity = max(settings.predicted_volume_ml, 0.0)

            if settings.resize_mode == "WEIGHT":
                material_name = material_preset_name(settings)
                density = float(settings.material_density_g_ml)
                estimated_weight = capacity * density

                preview["moldsizer_material_name"] = material_name
                preview["moldsizer_material_density_g_ml"] = density
                preview["moldsizer_estimated_weight_g"] = estimated_weight
                preview["moldsizer_target_weight_g"] = float(
                    settings.target_weight_g
                )

                preview.name = "MS_MASTER_{:.0f}G_{}".format(
                    settings.target_weight_g,
                    material_filename_slug(settings),
                )
            else:
                preview.name = "MS_MASTER_{:.0f}ML".format(capacity)

            if source is not None and source != preview:
                if settings.keep_original:
                    source.hide_set(False)
                    source.hide_viewport = False
                    source.hide_render = False
                else:
                    remove_object_and_unused_data(source)

            settings.preview_object_name = ""
            settings.has_preview = False
            settings.source_object_name = preview.name

            set_object_selected(context, preview)

            final_stats = evaluated_mesh_stats(
                context,
                preview,
                settings,
            )
            mark_latest_master(
                context,
                preview,
                previous_objects=[source] if source is not None else [],
            )
            write_stats_to_settings(
                final_stats,
                settings,
                initialize_targets=True,
            )
            settings.source_object_name = preview.name
            settings.ready_for_moldboxer = False
            settings.workflow_stage = "EXPORT"
            settings.ui_prepare_open = False
            settings.ui_size_open = False
            settings.ui_export_open = True
            placement_status = ""

            if settings.auto_place_result:
                placement_status = (
                    " Snapped to Z=0 and placed beside the original with a "
                    "{:.2f} mm gap."
                    .format(settings.result_gap_mm)
                )

            if settings.resize_mode == "WEIGHT":
                final_weight = (
                    final_stats.volume_ml
                    * float(settings.material_density_g_ml)
                )
                settings.status_message = (
                    "Result created — {} — {:.3f} ml — estimated {:.3f} g "
                    "{}.{}"
                    .format(
                        formatted_dimensions(final_stats, settings),
                        final_stats.volume_ml,
                        final_weight,
                        material_preset_name(settings),
                        placement_status,
                    )
                )
            else:
                settings.status_message = (
                    "Result created — {} — final cavity capacity {:.3f} ml.{}"
                    .format(
                        formatted_dimensions(final_stats, settings),
                        final_stats.volume_ml,
                        placement_status,
                    )
                )

            weight_log = ""

            if settings.resize_mode == "WEIGHT":
                weight_log = (
                    "; estimated weight={:.6f} g; material='{}'; "
                    "density={:.4f} g/ml"
                    .format(
                        final_stats.volume_ml
                        * float(settings.material_density_g_ml),
                        material_preset_name(settings),
                        settings.material_density_g_ml,
                    )
                )

            log(
                "Result '{}' created: {:.3f} x {:.3f} x {:.3f} mm; "
                "{:.6f} ml{}."
                .format(
                    preview.name,
                    final_stats.x_mm,
                    final_stats.y_mm,
                    final_stats.z_mm,
                    final_stats.volume_ml,
                    weight_log,
                )
            )

            if settings.resize_mode == "WEIGHT":
                self.report(
                    {"INFO"},
                    "Estimated final weight: {:.3f} g".format(
                        final_stats.volume_ml
                        * float(settings.material_density_g_ml)
                    ),
                )
            else:
                self.report(
                    {"INFO"},
                    "Final capacity: {:.3f} ml".format(
                        final_stats.volume_ml
                    ),
                )
            return {"FINISHED"}

        except Exception as error:
            traceback_text = traceback.format_exc()
            print(traceback_text)
            log("ERROR — {}\n{}".format(error, traceback_text))
            settings.status_message = "Apply failed: {}".format(error)
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}


class MOLDSIZER_OT_ToggleLog(Operator):
    bl_idname = "moldsizer.toggle_log"
    bl_label = "View Log"
    bl_description = "Show or hide recent MasterMoldSizer log lines in this panel"

    def execute(self, context):
        settings = context.scene.moldsizer_settings
        settings.show_log = not settings.show_log
        return {"FINISHED"}


class MOLDSIZER_OT_CopyLog(Operator):
    bl_idname = "moldsizer.copy_log"
    bl_label = "Copy Log"
    bl_description = "Copy the complete MasterMoldSizer log and current status"

    def execute(self, context):
        text = complete_log_text(context)
        context.window_manager.clipboard = text
        self.report(
            {"INFO"},
            "MasterMoldSizer log copied to clipboard.",
        )
        return {"FINISHED"}


class MOLDSIZER_OT_ClearLog(Operator):
    bl_idname = "moldsizer.clear_log"
    bl_label = "Clear Log"
    bl_description = "Clear MasterMoldSizer's in-memory log"

    def execute(self, context):
        LOG_LINES.clear()
        context.scene.moldsizer_settings.status_message = "Log cleared."
        self.report({"INFO"}, "MasterMoldSizer log cleared.")
        return {"FINISHED"}


class MOLDSIZER_OT_ClearAllKeepLatest(Operator):
    bl_idname = "moldsizer.clear_all_keep_latest"
    bl_label = "Clear All — Keep Latest Master"
    bl_description = (
        "Delete every other object in the current scene, keep only the latest "
        "green Master, center it on X/Y, and place its Z range from 0 to its "
        "full height"
    )
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return get_latest_master(context) is not None

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(
            self,
            event,
        )

    def execute(self, context):
        settings = context.scene.moldsizer_settings
        keep = get_latest_master(context)

        try:
            if keep is None:
                raise RuntimeError(
                    "No latest Master is available to keep."
                )

            configure_scene_for_moldsizer(
                context.scene,
                settings,
            )

            keep.hide_set(False)
            keep.hide_viewport = False
            keep.hide_render = False
            set_object_selected(context, keep)
            context.view_layer.update()

            # Make the kept Mesh independent before deleting other objects.
            if keep.data is not None and keep.data.users > 1:
                keep.data = keep.data.copy()

            removed_count = 0

            # Remove every other object from the current scene, including
            # previous Masters, raw imports, previews, cameras, lights,
            # empties, and helpers.
            for scene_obj in list(context.scene.objects):
                if scene_obj == keep:
                    continue

                remove_object_and_unused_data(scene_obj)
                removed_count += 1

            set_object_selected(context, keep)
            context.view_layer.update()

            # Bake the full current world transform into the kept Mesh. This
            # preserves its exact geometry and orientation while giving it a
            # clean identity transform.
            world_matrix = keep.matrix_world.copy()
            keep.data.transform(world_matrix)
            keep.matrix_world = Matrix.Identity(4)
            keep.data.update()
            context.view_layer.update()

            bounds = object_world_bounds(keep)

            if bounds is None:
                raise RuntimeError(
                    "Could not calculate the latest Master bounds."
                )

            # Final scene placement:
            # - bounding-box center X = 0
            # - bounding-box center Y = 0
            # - bottom Z = 0
            # - top Z = model height
            translation = Vector(
                (
                    -bounds["center_x"],
                    -bounds["center_y"],
                    -bounds["min_z"],
                )
            )
            keep.data.transform(
                Matrix.Translation(translation)
            )
            keep.matrix_world = Matrix.Identity(4)
            keep.data.update()
            context.view_layer.update()

            final_bounds = object_world_bounds(keep)

            if final_bounds is None:
                raise RuntimeError(
                    "Could not verify the cleaned Master placement."
                )

            mm_per_bu = physical_mm_per_blender_unit(
                context.scene,
                settings,
            )
            height_bu = (
                final_bounds["max_z"]
                - final_bounds["min_z"]
            )
            height_mm = height_bu * mm_per_bu

            placement_error_mm = max(
                abs(final_bounds["center_x"]) * mm_per_bu,
                abs(final_bounds["center_y"]) * mm_per_bu,
                abs(final_bounds["min_z"]) * mm_per_bu,
            )

            if placement_error_mm > 0.001:
                raise RuntimeError(
                    "Final cleanup placement residual is {:.6f} mm, "
                    "above the 0.001 mm tolerance."
                    .format(placement_error_mm)
                )

            keep.location = (0.0, 0.0, 0.0)
            keep.rotation_euler = (0.0, 0.0, 0.0)
            keep.scale = (1.0, 1.0, 1.0)
            keep[ROLE_KEY] = ROLE_RESULT
            keep["moldsizer_scene_cleaned"] = True
            keep["moldsizer_scene_height_mm"] = float(height_mm)

            mark_latest_master(
                context,
                keep,
            )
            set_object_selected(
                context,
                keep,
            )

            stats = evaluated_mesh_stats(
                context,
                keep,
                settings,
            )
            write_stats_to_settings(
                stats,
                settings,
                initialize_targets=True,
            )

            settings.source_object_name = keep.name
            settings.latest_master_name = keep.name
            settings.preview_object_name = ""
            settings.has_preview = False
            settings.ready_for_moldboxer = True
            settings.ready_object_name = keep.name
            settings.ready_x_mm = stats.x_mm
            settings.ready_y_mm = stats.y_mm
            settings.ready_z_mm = stats.z_mm
            settings.ready_volume_ml = stats.volume_ml

            frame_object_in_view(
                context,
                keep,
            )

            settings.status_message = (
                "CLEAR ALL COMPLETE — kept '{}' only; deleted {} object(s). "
                "X/Y center=0, Z range=0→{:.3f} mm, capacity={:.3f} ml."
                .format(
                    keep.name,
                    removed_count,
                    height_mm,
                    stats.volume_ml,
                )
            )
            log(settings.status_message)

            self.report(
                {"INFO"},
                "Kept latest Master and removed {} other object(s)."
                .format(removed_count),
            )
            return {"FINISHED"}

        except Exception as error:
            traceback_text = traceback.format_exc()
            print(traceback_text)
            log("ERROR — {}\n{}".format(error, traceback_text))
            settings.status_message = (
                "Clear All failed: {}".format(error)
            )
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}


class MOLDSIZER_OT_ExportFinalSTL(Operator, ExportHelper):
    bl_idname = "moldsizer.export_final_stl"
    bl_label = "Export Final STL"
    bl_description = (
        "Validate and export the latest green Master as a millimeter STL"
    )

    filename_ext = ".stl"
    filter_glob: StringProperty(
        default="*.stl",
        options={"HIDDEN"},
    )

    @classmethod
    def poll(cls, context):
        return get_latest_master(context) is not None

    def invoke(self, context, event):
        settings = context.scene.moldsizer_settings

        try:
            obj = get_latest_master(context)

            if obj is None:
                raise RuntimeError("No final Master is available.")

            stats = evaluated_mesh_stats(
                context,
                obj,
                settings,
            )

            self.filepath = "{}.stl".format(
                master_export_basename(
                    obj,
                    stats,
                )
            )

            return ExportHelper.invoke(
                self,
                context,
                event,
            )

        except Exception as error:
            traceback_text = traceback.format_exc()
            print(traceback_text)
            log("ERROR — {}\n{}".format(error, traceback_text))
            settings.status_message = (
                "Opening STL export dialog failed: {}".format(error)
            )
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}

    def execute(self, context):
        settings = context.scene.moldsizer_settings
        obj = get_latest_master(context)

        try:
            if obj is None:
                raise RuntimeError("No final Master is available.")

            configure_scene_for_moldsizer(
                context.scene,
                settings,
            )
            clear_preview_objects(context)
            set_object_selected(context, obj)
            apply_object_scale(context, obj)

            stats = evaluated_mesh_stats(
                context,
                obj,
                settings,
            )

            if not stats.volume_valid or not stats.watertight:
                raise RuntimeError(
                    "STL export blocked: the final Master is not a watertight "
                    "manifold Mesh."
                )

            if not stats.normals_consistent:
                raise RuntimeError(
                    "STL export blocked: face orientation is inconsistent."
                )

            mark_latest_master(context, obj)
            obj["moldsizer_ready_for_moldboxer"] = True
            obj["moldsizer_capacity_ml"] = float(stats.volume_ml)
            obj["moldsizer_mm_per_bu"] = 10.0
            obj["moldsizer_dimensions_mm"] = [
                float(stats.x_mm),
                float(stats.y_mm),
                float(stats.z_mm),
            ]

            export_copy = None

            try:
                # Export from a temporary duplicate centered on all three axes.
                # The visible green Master keeps its scene position unchanged.
                export_copy = duplicate_for_centered_export(
                    context,
                    obj,
                )
                set_object_selected(context, export_copy)

                export_bounds = object_world_bounds(export_copy)
                center_error_mm = float(
                    export_copy.get(
                        "moldsizer_export_center_error_mm",
                        0.0,
                    )
                )
                log(
                    "Export copy centered: X={:.9f}, Y={:.9f}, Z={:.9f} BU; "
                    "maximum residual={:.9f} mm."
                    .format(
                        export_bounds["center_x"],
                        export_bounds["center_y"],
                        export_bounds["center_z"],
                        center_error_mm,
                    )
                )

                # MasterMoldSizer scene standard is 1 BU = 1 cm. STL is unitless, so
                # global_scale=10 writes millimeter coordinates.
                try:
                    result = bpy.ops.wm.stl_export(
                        filepath=self.filepath,
                        ascii_format=False,
                        export_selected_objects=True,
                        global_scale=10.0,
                        use_scene_unit=False,
                        forward_axis="Y",
                        up_axis="Z",
                        apply_modifiers=True,
                        evaluation_mode="DAG_EVAL_RENDER",
                    )
                except TypeError:
                    result = bpy.ops.wm.stl_export(
                        filepath=self.filepath,
                        ascii_format=False,
                        export_selected_objects=True,
                        global_scale=10.0,
                        use_scene_unit=False,
                        apply_modifiers=True,
                    )

                if "FINISHED" not in result:
                    raise RuntimeError(
                        "Blender did not finish the STL export."
                    )

            finally:
                if export_copy is not None:
                    remove_object_and_unused_data(export_copy)

                if obj is not None and obj.name in bpy.data.objects:
                    set_object_selected(context, obj)

            settings.last_export_path = self.filepath
            settings.latest_master_name = obj.name
            settings.ready_for_moldboxer = True
            settings.ready_object_name = obj.name
            settings.ready_x_mm = stats.x_mm
            settings.ready_y_mm = stats.y_mm
            settings.ready_z_mm = stats.z_mm
            settings.ready_volume_ml = stats.volume_ml
            settings.workflow_stage = "DONE"
            settings.ui_prepare_open = False
            settings.ui_size_open = False
            settings.ui_export_open = True

            exported_filename = Path(self.filepath).name
            settings.status_message = (
                "FINAL STL EXPORTED — {} — XYZ centered at 0 — {} — "
                "{:.3f} ml."
                .format(
                    exported_filename,
                    formatted_dimensions(stats, settings),
                    stats.volume_ml,
                )
            )
            log(settings.status_message)
            self.report(
                {"INFO"},
                "Final STL exported.",
            )
            return {"FINISHED"}

        except Exception as error:
            traceback_text = traceback.format_exc()
            print(traceback_text)
            log("ERROR — {}\n{}".format(error, traceback_text))
            settings.status_message = (
                "STL export failed: {}".format(error)
            )
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}


class MOLDSIZER_OT_FinalizeForMoldboxer(Operator):
    bl_idname = "moldsizer.finalize_for_moldboxer"
    bl_label = "Finalize Master"
    bl_description = (
        "Validate the active master, apply scale, and leave it selected for "
        "the next mold-making workflow"
    )
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return is_mesh_object(context.view_layer.objects.active)

    def execute(self, context):
        settings = context.scene.moldsizer_settings
        obj = get_active_mesh(context)

        try:
            configure_scene_for_moldsizer(
                context.scene,
                settings,
            )
            clear_preview_objects(context)
            apply_object_scale(context, obj)

            stats = evaluated_mesh_stats(context, obj, settings)

            if not stats.volume_valid or not stats.watertight:
                raise RuntimeError(
                    "Finalize blocked: the Master is not a watertight "
                    "manifold Mesh, so its cavity capacity is unreliable."
                )

            if not stats.normals_consistent:
                raise RuntimeError(
                    "Finalize blocked: Mesh face orientation is inconsistent."
                )

            obj[ROLE_KEY] = ROLE_RESULT
            obj["moldsizer_ready_for_moldboxer"] = True
            obj["moldsizer_capacity_ml"] = float(stats.volume_ml)
            obj["moldsizer_mm_per_bu"] = 10.0
            obj["moldsizer_dimensions_mm"] = [
                float(stats.x_mm),
                float(stats.y_mm),
                float(stats.z_mm),
            ]
            obj.name = "MS_READY_{:.0f}ML".format(stats.volume_ml)

            set_object_selected(context, obj)
            mark_latest_master(context, obj)
            write_stats_to_settings(
                stats,
                settings,
                initialize_targets=True,
            )

            settings.source_object_name = obj.name
            settings.ready_for_moldboxer = True
            settings.ready_object_name = obj.name
            settings.ready_x_mm = stats.x_mm
            settings.ready_y_mm = stats.y_mm
            settings.ready_z_mm = stats.z_mm
            settings.ready_volume_ml = stats.volume_ml

            settings.status_message = (
                "MASTER READY — {} — {:.3f} ml capacity. "
                "The object is active and selected."
                .format(
                    formatted_dimensions(stats, settings),
                    stats.volume_ml,
                )
            )

            log(settings.status_message)
            show_ready_popup(
                context,
                obj.name,
                stats,
                settings,
            )
            self.report(
                {"INFO"},
                "READY: {} — {:.3f} ml".format(
                    formatted_dimensions(stats, settings),
                    stats.volume_ml,
                ),
            )
            return {"FINISHED"}

        except Exception as error:
            traceback_text = traceback.format_exc()
            print(traceback_text)
            log("ERROR — {}\n{}".format(error, traceback_text))
            settings.status_message = "Finalize failed: {}".format(error)
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}


# ---------------------------------------------------------------------------
# UI
# ---------------------------------------------------------------------------

def draw_workflow_header(
    layout,
    settings,
    section,
    property_name,
    title,
    icon_name,
    active=False,
    completed=False,
):
    box = layout.box()
    is_open = bool(getattr(settings, property_name))

    row = box.row(align=True)
    row.scale_y = 1.2
    row.label(
        text="",
        icon="TRIA_DOWN" if is_open else "TRIA_RIGHT",
    )

    operator = studio_operator(
        row,
        "moldsizer.toggle_workflow_section",
        title,
        icon_name=icon_name,
        fallback_icon="DOT",
        emboss=True,
        depress=active,
    )
    operator.section = section

    if completed:
        studio_label(
            row,
            "",
            icon_name="check",
            fallback_icon="CHECKMARK",
        )

    return box, is_open


def draw_prepare_content(layout, context, settings):
    layout.use_property_split = True
    layout.use_property_decorate = False

    if settings.workflow_stage == "IMPORT":
        layout.prop(
            settings,
            "import_source_unit",
            text="File Units",
        )

        import_row = layout.row()
        import_row.scale_y = 1.7
        studio_operator(
            import_row,
            "moldsizer.import_auto_prepare",
            "Import Model...",
            icon_name="prepare",
            fallback_icon="IMPORT",
        )

        layout.label(
            text="Analyze, repair, center, and ground automatically",
            icon="CHECKMARK",
        )
        return

    pick_row = layout.row()
    pick_row.scale_y = 1.7
    studio_operator(
        pick_row,
        "moldsizer.pick_ground_surface",
        "Pick Ground Surface...",
        icon_name="orient",
        fallback_icon="ORIENTATION_GLOBAL",
    )

    layout.label(
        text="Select the surface that should face the ground",
        icon="INFO",
    )

    utility_row = layout.row(align=True)
    utility_row.operator(
        "moldsizer.center_ground",
        text="Center & Ground",
        icon="SNAP_ON",
    )
    utility_row.operator(
        "moldsizer.frame_active",
        text="Frame",
        icon="VIEWZOOM",
    )

    units = layout.row(align=True)
    units.label(text="Display Units")
    units.prop(
        settings,
        "display_unit",
        expand=True,
    )

    if settings.workflow_stage in {"SIZE", "EXPORT", "DONE"}:
        new_row = layout.row()
        studio_operator(
            new_row,
            "moldsizer.import_auto_prepare",
            "Import New Model...",
            icon_name="prepare",
            fallback_icon="IMPORT",
        )


def draw_size_content(layout, context, settings):
    layout.use_property_split = True
    layout.use_property_decorate = False

    layout.label(
        text="Resize By",
        icon="FULLSCREEN_ENTER",
    )
    mode = layout.row(align=True)
    mode.prop(
        settings,
        "resize_mode",
        expand=True,
    )

    if settings.resize_mode == "VOLUME":
        target = layout.box()
        studio_label(
            target,
            "Target Volume",
            icon_name="volume",
            fallback_icon="MATFLUID",
        )

        volume_row = target.row()
        volume_row.scale_y = 2.2
        volume_row.prop(
            settings,
            "target_volume_ml",
            text="Volume (ml)",
        )

    elif settings.resize_mode == "WEIGHT":
        target = layout.box()
        studio_label(
            target,
            "Target Weight",
            icon_name="volume",
            fallback_icon="MATFLUID",
        )

        weight_row = target.row()
        weight_row.scale_y = 2.2
        weight_row.prop(
            settings,
            "target_weight_g",
            text="Weight (g)",
        )

        target.prop(
            settings,
            "material_preset",
            text="Material",
        )

        if settings.material_preset == "CUSTOM":
            target.prop(
                settings,
                "custom_material_name",
                text="Name",
            )

        if settings.material_preset == "SELECT":
            warning = target.row()
            warning.alert = True
            warning.label(
                text="Choose a material or skip Weight mode",
                icon="ERROR",
            )
        else:
            density_row = target.row()
            density_row.prop(
                settings,
                "material_density_g_ml",
                text="Density (g/ml)",
            )

            try:
                calculated_volume = target_weight_volume_ml(settings)
                calculated = target.box()
                calculated.scale_y = 1.35
                studio_label(
                    calculated,
                    "Calculated Volume: {:.3f} ml".format(
                        calculated_volume
                    ),
                    icon_name="volume",
                    fallback_icon="MATFLUID",
                )
            except Exception:
                calculated_volume = 0.0

            target.label(
                text="Estimated only — edit density or calibrate a sample",
                icon="INFO",
            )

        advanced = target.row()
        advanced.prop(
            settings,
            "show_weight_advanced",
            text="Advanced Density Settings",
            toggle=True,
            icon=(
                "TRIA_DOWN"
                if settings.show_weight_advanced
                else "TRIA_RIGHT"
            ),
        )

        if settings.show_weight_advanced:
            calibration = target.box()
            calibration.label(
                text="Calibrate From a Measured Sample",
                icon="EXPERIMENTAL",
            )
            calibration.prop(
                settings,
                "calibration_sample_weight_g",
                text="Sample Weight (g)",
            )
            calibration.prop(
                settings,
                "calibration_sample_volume_ml",
                text="Sample Volume (ml)",
            )
            calibration.operator(
                "moldsizer.calibrate_material_density",
                text="Use Sample Calibration",
                icon="CHECKMARK",
            )

        skip = target.row()
        skip.scale_y = 1.2
        skip.operator(
            "moldsizer.skip_weight_setup",
            text="Skip Weight — Use Volume",
            icon="BACK",
        )

    else:
        dimensions = layout.box()
        studio_label(
            dimensions,
            "Target Dimensions",
            icon_name="size",
            fallback_icon="EMPTY_ARROWS",
        )
        dimensions.prop(
            settings,
            "dimension_scaling",
            expand=True,
        )

        if settings.dimension_scaling == "UNIFORM":
            dimensions.prop(
                settings,
                "uniform_axis",
                expand=True,
            )

        unit = display_unit_suffix(settings)
        dimensions.prop(
            settings,
            "target_x",
            text="X ({})".format(unit),
        )
        dimensions.prop(
            settings,
            "target_y",
            text="Y ({})".format(unit),
        )
        dimensions.prop(
            settings,
            "target_z",
            text="Z ({})".format(unit),
        )

    actions = layout.row(align=True)
    actions.scale_y = 1.4
    actions.operator(
        "moldsizer.preview_resize",
        text="Preview",
        icon="HIDE_OFF",
    )
    actions.operator(
        "moldsizer.clear_preview",
        text="Clear Preview",
        icon="X",
    )

    apply_row = layout.row()
    apply_row.scale_y = 1.7
    studio_operator(
        apply_row,
        "moldsizer.apply_resize",
        "Apply Size",
        icon_name="size",
        fallback_icon="CHECKMARK",
    )

    if settings.has_preview:
        if settings.resize_mode == "WEIGHT":
            preview_text = (
                "Preview: {:.3f} ml • estimated {:.3f} g"
                .format(
                    settings.predicted_volume_ml,
                    settings.predicted_weight_g,
                )
            )
        else:
            preview_text = "Preview: {:.3f} ml".format(
                settings.predicted_volume_ml
            )

        studio_label(
            layout,
            preview_text,
            icon_name="volume",
            fallback_icon="MATFLUID",
        )

    placement = layout.box()
    placement.label(
        text="Placement",
        icon="SNAP_ON",
    )
    placement.prop(
        settings,
        "auto_place_result",
        text="Place Beside Original",
    )

    if settings.auto_place_result:
        placement.prop(
            settings,
            "result_gap_mm",
            text="Gap (mm)",
        )

    placement.prop(
        settings,
        "keep_original",
        text="Keep Original Visible",
    )


def draw_export_content(layout, context, settings):
    latest = get_latest_master(context)

    if latest is None:
        layout.label(
            text="No final master is available",
            icon="ERROR",
        )
        return

    # Lightweight live dimensions from the final object's world-space bounds.
    # This avoids evaluating every face whenever the sidebar redraws.
    bounds = object_world_bounds(latest)

    if bounds is not None:
        x_mm = (
            bounds["max_x"] - bounds["min_x"]
        ) * 10.0
        y_mm = (
            bounds["max_y"] - bounds["min_y"]
        ) * 10.0
        z_mm = (
            bounds["max_z"] - bounds["min_z"]
        ) * 10.0
    else:
        x_mm = settings.current_x_mm
        y_mm = settings.current_y_mm
        z_mm = settings.current_z_mm

    volume_ml = float(
        latest.get(
            "moldsizer_capacity_ml",
            settings.current_volume_ml,
        )
    )

    unit = display_unit_suffix(settings)
    x_value = display_dimension(x_mm, settings)
    y_value = display_dimension(y_mm, settings)
    z_value = display_dimension(z_mm, settings)

    summary = layout.box()
    studio_label(
        summary,
        "Final Export Summary",
        icon_name="check",
        fallback_icon="CHECKMARK",
    )

    dimensions_title = summary.row()
    dimensions_title.label(
        text="Dimensions ({})".format(unit),
        icon="EMPTY_ARROWS",
    )

    dimensions = summary.grid_flow(
        columns=3,
        even_columns=True,
        even_rows=True,
        align=True,
    )

    for axis, value in (
        ("X", x_value),
        ("Y", y_value),
        ("Z", z_value),
    ):
        column = dimensions.column(align=True)
        column.label(text=axis)
        column.label(text="{:.3f}".format(value))

    volume_row = summary.row()
    volume_row.scale_y = 1.55
    studio_label(
        volume_row,
        "Volume: {:.3f} ml".format(volume_ml),
        icon_name="volume",
        fallback_icon="MATFLUID",
    )

    if latest.get("moldsizer_resize_mode") == "WEIGHT":
        material_name = latest.get(
            "moldsizer_material_name",
            "Custom Material",
        )
        density = float(
            latest.get(
                "moldsizer_material_density_g_ml",
                0.0,
            )
        )
        estimated_weight = volume_ml * density

        weight_box = summary.box()
        weight_box.label(
            text="Weight Estimate",
            icon="INFO",
        )
        weight_box.label(
            text="Material: {}".format(material_name),
        )
        weight_box.label(
            text="Density: {:.4f} g/ml".format(density),
        )

        estimated_row = weight_box.row()
        estimated_row.scale_y = 1.4
        estimated_row.label(
            text="Estimated Weight: {:.3f} g".format(
                estimated_weight
            ),
            icon="CHECKMARK",
        )

    filename = "{}.stl".format(
        master_export_basename(
            latest,
            type(
                "ExportSummaryStats",
                (),
                {
                    "x_mm": x_mm,
                    "y_mm": y_mm,
                    "z_mm": z_mm,
                    "volume_ml": volume_ml,
                },
            )(),
        )
    )
    summary.label(
        text="File: {}".format(filename),
        icon="FILE",
    )

    export_row = layout.row()
    export_row.scale_y = 1.75
    studio_operator(
        export_row,
        "moldsizer.export_final_stl",
        "Export STL...",
        icon_name="export",
        fallback_icon="EXPORT",
    )

    layout.label(
        text="Millimeter STL with XYZ center at zero",
        icon="INFO",
    )

    clear_row = layout.row()
    clear_row.alert = True
    clear_row.scale_y = 1.4
    clear_row.operator(
        "moldsizer.clear_all_keep_latest",
        text="Clear All — Keep Latest",
        icon="TRASH",
    )

    layout.label(
        text="Keeps one master, centers X/Y, and grounds Z",
        icon="INFO",
    )


class MOLDSIZER_PT_MainPanel(Panel):
    bl_label = "MasterMoldSizer"
    bl_idname = "MOLDSIZER_PT_main"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "MasterMoldSizer"

    def draw_header(self, context):
        studio_label(
            self.layout,
            "",
            icon_name="logo",
            fallback_icon="MOD_LENGTH",
        )

    def draw(self, context):
        pass


class MOLDSIZER_PT_Workflow(Panel):
    bl_label = "Studio Workflow"
    bl_idname = "MOLDSIZER_PT_workflow"
    bl_parent_id = "MOLDSIZER_PT_main"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "MasterMoldSizer"

    def draw(self, context):
        layout = self.layout
        settings = context.scene.moldsizer_settings
        stage = settings.workflow_stage

        prepare_icon = (
            "orient"
            if stage == "ORIENT"
            else "prepare"
        )
        prepare, prepare_open = draw_workflow_header(
            layout,
            settings,
            "PREPARE",
            "ui_prepare_open",
            "1. Prepare",
            prepare_icon,
            active=stage in {"IMPORT", "ORIENT"},
            completed=stage in {"SIZE", "EXPORT", "DONE"},
        )
        if prepare_open:
            draw_prepare_content(
                prepare.column(align=True),
                context,
                settings,
            )

        size, size_open = draw_workflow_header(
            layout,
            settings,
            "SIZE",
            "ui_size_open",
            "2. Size",
            "size",
            active=stage == "SIZE",
            completed=stage in {"EXPORT", "DONE"},
        )
        if size_open:
            draw_size_content(
                size.column(align=True),
                context,
                settings,
            )

        output, output_open = draw_workflow_header(
            layout,
            settings,
            "EXPORT",
            "ui_export_open",
            "3. Export",
            "export",
            active=stage in {"EXPORT", "DONE"},
            completed=stage == "DONE",
        )
        if output_open:
            draw_export_content(
                output.column(align=True),
                context,
                settings,
            )


class MOLDSIZER_PT_AdvancedSetup(Panel):
    bl_label = "Advanced Analysis & Repair"
    bl_idname = "MOLDSIZER_PT_advanced_setup"
    bl_parent_id = "MOLDSIZER_PT_main"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "MasterMoldSizer"
    bl_options = {"DEFAULT_CLOSED"}

    def draw_header(self, context):
        studio_label(
            self.layout,
            "",
            icon_name="repair",
            fallback_icon="TOOL_SETTINGS",
        )

    def draw(self, context):
        layout = self.layout
        layout.use_property_split = True
        layout.use_property_decorate = False
        settings = context.scene.moldsizer_settings

        auto = layout.box()
        auto.label(
            text="Automatic Import Options",
            icon="PREFERENCES",
        )
        auto.prop(settings, "auto_repair_after_import")
        if settings.auto_repair_after_import:
            auto.prop(settings, "auto_fill_holes_after_import")
            auto.prop(settings, "auto_hide_raw_after_repair")

        analyze = layout.box()
        analyze.operator(
            "moldsizer.analyze",
            text="Analyze Active Object",
            icon="VIEWZOOM",
        )

        if settings.has_analysis:
            analyze.label(
                text="Faces {:,} • Vertices {:,}".format(
                    settings.current_faces,
                    settings.current_vertices,
                )
            )
            analyze.label(
                text="Non-manifold {:,} • Boundary {:,}".format(
                    settings.current_non_manifold_edges,
                    settings.current_boundary_edges,
                )
            )
            analyze.label(
                text="Loose {:,} • Degenerate {:,}".format(
                    settings.current_loose_vertices,
                    settings.current_degenerate_faces,
                )
            )

        repair = layout.box()
        studio_label(
            repair,
            "Manual Repair Copy",
            icon_name="repair",
            fallback_icon="TOOL_SETTINGS",
        )
        repair.prop(settings, "repair_merge_vertices")
        if settings.repair_merge_vertices:
            repair.prop(
                settings,
                "repair_merge_distance_mm",
                text="Merge Distance (mm)",
            )
        repair.prop(settings, "repair_degenerate")
        repair.prop(settings, "repair_remove_loose")
        repair.prop(settings, "repair_recalculate_normals")
        repair.prop(settings, "repair_fill_holes")

        repair_row = repair.row()
        repair_row.scale_y = 1.3
        studio_operator(
            repair_row,
            "moldsizer.repair_copy",
            "Repair Copy",
            icon_name="repair",
            fallback_icon="MODIFIER",
        )

        if settings.last_repair_report:
            draw_wrapped_log(
                repair,
                [settings.last_repair_report],
                width=42,
            )


class MOLDSIZER_PT_Log(Panel):
    bl_label = "Log"
    bl_idname = "MOLDSIZER_PT_log"
    bl_parent_id = "MOLDSIZER_PT_main"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "MasterMoldSizer"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        layout = self.layout
        settings = context.scene.moldsizer_settings

        row = layout.row(align=True)
        row.operator(
            "moldsizer.toggle_log",
            text="Hide Log" if settings.show_log else "View Log",
            icon="HIDE_ON" if settings.show_log else "HIDE_OFF",
        )
        row.operator(
            "moldsizer.copy_log",
            text="Copy",
            icon="COPYDOWN",
        )
        row.operator(
            "moldsizer.clear_log",
            text="Clear",
            icon="TRASH",
        )

        if settings.show_log:
            recent = LOG_LINES[-12:]
            if recent:
                draw_wrapped_log(
                    layout,
                    recent,
                    width=42,
                )
            else:
                layout.label(text="No log entries yet.")


classes = (
    MOLDSIZER_PG_Settings,
    MOLDSIZER_OT_ToggleWorkflowSection,
    MOLDSIZER_OT_SkipWeightSetup,
    MOLDSIZER_OT_CalibrateMaterialDensity,
    MOLDSIZER_OT_ImportAutoPrepare,
    MOLDSIZER_OT_PrepareImportedMaster,
    MOLDSIZER_OT_CenterGround,
    MOLDSIZER_OT_FrameActive,
    MOLDSIZER_OT_PickGroundSurface,
    MOLDSIZER_OT_RepairCopy,
    MOLDSIZER_OT_Analyze,
    MOLDSIZER_OT_PreviewResize,
    MOLDSIZER_OT_ClearPreview,
    MOLDSIZER_OT_ApplyResize,
    MOLDSIZER_OT_ToggleLog,
    MOLDSIZER_OT_CopyLog,
    MOLDSIZER_OT_ClearLog,
    MOLDSIZER_OT_ClearAllKeepLatest,
    MOLDSIZER_OT_ExportFinalSTL,
    MOLDSIZER_OT_FinalizeForMoldboxer,
    MOLDSIZER_PT_MainPanel,
    MOLDSIZER_PT_Workflow,
    MOLDSIZER_PT_AdvancedSetup,
    MOLDSIZER_PT_Log,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)

    try:
        register_studio_icons()
    except Exception as error:
        print(
            "[MasterMoldSizer] Custom icons could not be loaded: {}"
            .format(error)
        )

    bpy.types.Scene.moldsizer_settings = PointerProperty(
        type=MOLDSIZER_PG_Settings
    )

    # Blender Extensions register in a restricted-data context. The requested
    # centimeter default is already defined on the EnumProperty itself, so no
    # scene migration is required while the extension is registering.
    log(
        "Registered successfully. Fixed scene standard: "
        "1 Blender Unit = 1 cm; mm/cm is display-only."
    )


def unregister():
    if hasattr(bpy.types.Scene, "moldsizer_settings"):
        del bpy.types.Scene.moldsizer_settings

    unregister_studio_icons()

    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)

    log("Unregistered.")


if __name__ == "__main__":
    register()

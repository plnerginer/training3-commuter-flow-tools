"""Training 3.3: display all four alternatives using a common map legend."""

import math
import os
from bisect import bisect_left
import arcpy

SCENARIOS = [("Straight", "STR"), ("Economic", "ECON"),
             ("Natural", "NAT"), ("Built up", "BUILT")]
GROUP_NAME = "Flow Change Maps"
LAYER_NAMES = [f"{name} - {change}" for name, _ in SCENARIOS
               for change in ("Increase", "Decrease")]


def parse_layers(text):
    chosen = {v.strip().strip("'\"") for v in text.split(";") if v.strip()}
    if not chosen:
        raise ValueError("Select at least one layer to display.")
    if not chosen.issubset(LAYER_NAMES):
        raise ValueError("Choose layers from the Layers to Display list.")
    return chosen


def parse_breaks(text):
    try:
        breaks = [float(value.strip()) for value in text.split(";")]
    except ValueError:
        raise ValueError("Enter numeric class upper values.")
    if not 3 <= len(breaks) <= 10:
        raise ValueError("Enter between 3 and 10 class upper values.")
    if any(not math.isfinite(v) or v <= 1 for v in breaks):
        raise ValueError("All upper values must be greater than 1.")
    if any(a >= b for a, b in zip(breaks, breaks[1:])):
        raise ValueError("Enter the upper values in strictly increasing order.")
    return breaks


def line_widths(count, minimum, maximum):
    if not (math.isfinite(minimum) and math.isfinite(maximum)
            and 0 < minimum < maximum):
        raise ValueError("Minimum width must be positive and less than maximum width.")
    return [minimum + i * (maximum - minimum) / (count - 1)
            for i in range(count)]


def format_value(value):
    return f"{value:,.6f}".rstrip("0").rstrip(".")


def class_query(field, lower, upper, first):
    # Every road with a change >= 1 belongs to exactly one class.
    operator = ">=" if first else ">"
    return f"{field} {operator} {lower!r} AND {field} <= {upper!r}"


def class_label(lower, upper, first):
    prefix = "" if first else ">"
    return f"{prefix}{format_value(lower)} - {format_value(upper)}"


def style_layer(layer, color, width, query):
    # Use the native Single Symbol renderer for each filtered class.
    layer.definitionQuery = query
    sym = layer.symbology
    if sym.renderer.type != "SimpleRenderer":
        sym.updateRenderer("SimpleRenderer")
        layer.symbology = sym
        sym = layer.symbology
    sym.renderer.symbol.color = {"RGB": color}
    sym.renderer.symbol.size = width
    sym.renderer.symbol.useRealWorldUnits = False
    layer.symbology = sym


def create_maps(roads, breaks, widths, visible_layers):
    project = arcpy.mp.ArcGISProject("CURRENT")
    map_view = project.activeMap
    if map_view is None:
        raise ValueError("Open a map view in ArcGIS Pro before running this tool.")
    source = arcpy.Describe(roads).catalogPath
    fields = [prefix + "_" + sign for _, prefix in SCENARIOS
              for sign in ("INC", "DEC")]
    if not set(fields).issubset({f.name for f in arcpy.ListFields(source)}):
        raise ValueError("Run Compare Commuter Assignment first.")
    if map_view.listLayers(GROUP_NAME):
        raise ValueError("Remove the existing Flow Change Maps group from Contents before running again.")

    maximum = 0.0
    counts = {field: [0] * len(breaks) for field in fields}
    with arcpy.da.SearchCursor(source, fields) as rows:
        for row in rows:
            if any(v is None or not math.isfinite(v) or v < 0 for v in row):
                raise ValueError("Flow change fields must contain valid nonnegative values.")
            maximum = max(maximum, *row)
            for field, value in zip(fields, row):
                if 1 <= value <= breaks[-1]:
                    counts[field][bisect_left(breaks, value)] += 1
    arcpy.AddMessage(f"Largest absolute flow change: {maximum:,.6f}.")
    if breaks[-1] < maximum:
        raise ValueError(f"The last upper value must be at least {maximum:.6f}. "
                         "Choose a higher value to include all roads.")
    arcpy.AddMessage("Common upper class limits: " + ", ".join(format_value(v) for v in breaks))
    arcpy.AddMessage(f"Blue: increase; red: decrease; line widths: {widths[0]:g} to {widths[-1]:g} pt.")
    arcpy.AddMessage("Visible layers: " + ", ".join(name for name in LAYER_NAMES if name in visible_layers))

    previous_layers = [layer for layer in map_view.listLayers()
                       if layer.isFeatureLayer and layer.supports("DATASOURCE")
                       and os.path.normcase(layer.dataSource) == os.path.normcase(source)]
    parent = map_view.createGroupLayer(GROUP_NAME)
    temporary = None
    try:
        # Insert in reverse order because new groups appear at the top.
        for name, prefix in reversed(SCENARIOS):
            group = map_view.createGroupLayer(name, parent)
            group_visible = any(f"{name} - {title}" in visible_layers
                                for title in ("Increase", "Decrease"))
            for title, sign, color in [("Increase", "INC", [0, 80, 225, 100]),
                                         ("Decrease", "DEC", [225, 25, 25, 100])]:
                layer_name = f"{name} - {title}"
                field = f"{prefix}_{sign}"
                direction_group = map_view.createGroupLayer(layer_name, group)
                for i, (upper, width) in enumerate(zip(breaks, widths)):
                    lower = 1.0 if i == 0 else breaks[i - 1]
                    label = class_label(lower, upper, i == 0)
                    query = class_query(field, lower, upper, i == 0)
                    temporary = map_view.addDataFromPath(source)
                    temporary.name = label
                    style_layer(temporary, color, width, query)
                    temporary.visible = True
                    map_view.addLayerToGroup(direction_group, temporary, "BOTTOM")
                    map_view.removeLayer(temporary)
                    temporary = None
                    direction_group.listLayers(label)[0].visible = True
                direction_group.visible = layer_name in visible_layers or not group_visible
                arcpy.AddMessage(f"{layer_name}: {sum(counts[field]):,} roads in "
                                 f"{len(breaks)} classes; counts: {counts[field]}.")
            group.visible = group_visible
            arcpy.AddMessage(f"Created {name} flow change layers.")
        # Keep any earlier copies, but hide them to show the new comparison.
        for layer in previous_layers:
            layer.visible = False
        arcpy.AddMessage("The selected layers are visible. Change visibility in Contents to explore the other scenarios.")
    except Exception:
        if temporary is not None:
            map_view.removeLayer(temporary)
        map_view.removeLayer(parent)
        raise


if __name__ == "__main__":
    try:
        breaks = parse_breaks(arcpy.GetParameterAsText(1))
        minimum = float(arcpy.GetParameterAsText(2) or "1")
        maximum = float(arcpy.GetParameterAsText(3) or "4")
        visible_layers = parse_layers(arcpy.GetParameterAsText(4))
        create_maps(arcpy.GetParameterAsText(0), breaks,
                    line_widths(len(breaks), minimum, maximum), visible_layers)
    except Exception as error:
        arcpy.AddError(str(error))
        raise

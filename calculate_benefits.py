import arcpy
import math
import os

# Route labels in Roads14 and the corresponding assignment fields.
scenarios = [
    ("Straight", "Straight", "STRASSIGN", "STRTOTAL"),
    ("Economic", "LanduseMin", "ECONASSIGN", "ECONTOTAL"),
    ("Natural", "LanduseBasic", "NATASSIGN", "NATTOTAL"),
    ("Built up", "LanduseExtra", "BUILTASSIGN", "BUILTTOTAL")
]
flow_fields = ["OLDASSIGN"] + [s[2] for s in scenarios]
total_fields = ["OLDTOTAL"] + [s[3] for s in scenarios]


def road_totals(length_m, speed, flows):
    minutes = (length_m / 1000.0) / (speed / 60.0)
    return [minutes * flow for flow in flows]


def calculate_benefits(roads, output_roads, output_table):
    desc = arcpy.Describe(roads)
    if getattr(desc, "FIDSet", None) or getattr(desc, "whereClause", None):
        raise ValueError("Use the complete road layer without selections or definition queries.")
    roads = desc.catalogPath
    if desc.shapeType != "Polyline" or desc.spatialReference.factoryCode != 28992:
        raise ValueError("Use the road network in Amersfoort / RD New (EPSG:28992).")
    if any(arcpy.Exists(path) for path in (output_roads, output_table)):
        raise ValueError("Choose new output names. An output already exists.")
    if os.path.normcase(output_roads) == os.path.normcase(output_table):
        raise ValueError("The output roads and table must have different names.")

    fields = ["ROAD_OID", "Route", "SPEED"] + flow_fields
    available = {f.name.lower() for f in arcpy.ListFields(roads)}
    missing = [f for f in fields if f.lower() not in available]
    if missing:
        raise ValueError("Missing fields: " + ", ".join(missing))

    arcpy.AddMessage("1/3 - Calculate road travel times and new-road attraction.")
    contributions = {}
    new_road_counts = {s[1]: 0 for s in scenarios}
    maximum_flow = {s[0]: 0.0 for s in scenarios}
    with arcpy.da.SearchCursor(roads, fields + ["SHAPE@"]) as rows:
        for road_id, route, speed, *values in rows:
            flows = values[:-1]
            geometry = values[-1]
            if road_id is None or road_id in contributions:
                raise ValueError("ROAD_OID must be unique and complete.")
            if geometry is None or geometry.pointCount == 0:
                raise ValueError(f"Missing road geometry: ROAD_OID {road_id}")
            length_m = geometry.getLength("PLANAR", "METERS")
            if (not math.isfinite(length_m) or length_m <= 0 or speed is None
                    or not math.isfinite(speed) or speed <= 0):
                raise ValueError(f"Invalid road length or speed: ROAD_OID {road_id}")
            if any(v is None or not math.isfinite(v) or v < 0 for v in flows):
                raise ValueError(f"Invalid assignment: ROAD_OID {road_id}")
            if route in new_road_counts:
                new_road_counts[route] += 1
                for i, (name, route_label, _, _) in enumerate(scenarios, 1):
                    if route == route_label:
                        if any(v > 0.000001 for j, v in enumerate(flows) if j != i):
                            raise ValueError(f"Unexpected scenario flow on new road {road_id}.")
                        maximum_flow[name] = max(maximum_flow[name], flows[i])
            contributions[road_id] = [length_m] + road_totals(length_m, speed, flows)

    if not contributions or any(count == 0 for count in new_road_counts.values()):
        raise ValueError("Input must include the complete network and all four new roads.")
    totals = [math.fsum(row[i] for row in contributions.values())
              for i in range(1, 6)]

    arcpy.AddMessage("2/3 - Save the road-level time contributions.")
    arcpy.management.CopyFeatures(roads, output_roads)
    output_fields = ["GEOM_M"] + total_fields
    existing = {f.name.lower() for f in arcpy.ListFields(output_roads)}
    for field in output_fields:
        if field.lower() not in existing:
            arcpy.management.AddField(output_roads, field, "DOUBLE")
    with arcpy.da.UpdateCursor(output_roads, ["ROAD_OID"] + output_fields) as rows:
        for row in rows:
            rows.updateRow([row[0]] + contributions[row[0]])

    arcpy.AddMessage("3/3 - Write the benefit comparison table.")
    arcpy.management.CreateTable(os.path.dirname(output_table), os.path.basename(output_table))
    arcpy.management.AddField(output_table, "SCENARIO", "TEXT", field_length=32)
    arcpy.management.AddField(output_table, "LENGTH_SOURCE", "TEXT", field_length=32)
    metrics = ["MAX_NEW_FLOW", "OLD_TOTAL_MIN", "NEW_TOTAL_MIN", "MINUTES_GAINED"]
    for field in metrics:
        arcpy.management.AddField(output_table, field, "DOUBLE")

    arcpy.AddMessage(f"Road records: {len(contributions):,}")
    arcpy.AddMessage("Length source: GEOM_M (measured road geometry in metres).")
    arcpy.AddMessage(f"Original total: {totals[0]:,.2f} flow-minutes.")
    with arcpy.da.InsertCursor(output_table, ["SCENARIO", "LENGTH_SOURCE"] + metrics) as rows:
        for i, (name, route_label, _, _) in enumerate(scenarios, 1):
            gained = totals[0] - totals[i]
            rows.insertRow([name, "GEOM_M", maximum_flow[name], totals[0], totals[i], gained])
            arcpy.AddMessage(f"{name}: {new_road_counts[route_label]} new-road segments; "
                             f"maximum flow {maximum_flow[name]:,.2f}; "
                             f"total {totals[i]:,.2f}; minutes gained {gained:,.2f}.")
    arcpy.AddMessage("Time totals are full-segment, demand-weighted estimates.")
    arcpy.AddMessage(f"Output roads: {output_roads}")
    arcpy.AddMessage(f"Benefits table: {output_table}")


if __name__ == "__main__":
    try:
        input_roads = arcpy.GetParameterAsText(0)
        output_roads = arcpy.GetParameterAsText(1)
        output_table = arcpy.GetParameterAsText(2)
        with arcpy.EnvManager(overwriteOutput=False, extent=None):
            calculate_benefits(input_roads, output_roads, output_table)
        arcpy.SetParameterAsText(1, output_roads)
        arcpy.SetParameterAsText(2, output_table)
    except Exception as error:
        arcpy.AddError(str(error))
        raise

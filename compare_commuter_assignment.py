"""Training 3.3: Compare the four road scenarios with the Original network."""

import arcpy
import math
import os

SCENARIOS = [("STR", "STRASSIGN"), ("ECON", "ECONASSIGN"),
             ("NAT", "NATASSIGN"), ("BUILT", "BUILTASSIGN")]
INPUT_FIELDS = ["OLDASSIGN"] + [field for _, field in SCENARIOS]
CHANGE_FIELDS = [prefix + "_" + suffix for prefix, _ in SCENARIOS
                 for suffix in ("DELTA", "INC", "DEC")]


def flow_change(original, alternative):
    delta = alternative - original
    return delta, max(delta, 0.0), max(-delta, 0.0)


def compare_flows(roads, output):
    desc = arcpy.Describe(roads)
    if getattr(desc, "FIDSet", None) or getattr(desc, "whereClause", None):
        raise ValueError("Clear selections and definition queries before running.")
    roads = desc.catalogPath
    if arcpy.Exists(output):
        raise ValueError("The output already exists. Choose a new output feature class.")
    if desc.shapeType != "Polyline":
        raise ValueError("Input Roads must be a polyline feature layer.")
    if not set(INPUT_FIELDS + ["ROAD_OID"]).issubset({f.name for f in arcpy.ListFields(roads)}):
        raise ValueError("Run Assign Commuter Flows for all five scenarios first.")

    # Validate the complete assignment before creating the output.
    road_ids = set()
    with arcpy.da.SearchCursor(roads, ["ROAD_OID"] + INPUT_FIELDS) as rows:
        for oid, *flows in rows:
            if oid is None or oid in road_ids:
                raise ValueError("Each road must have a unique ROAD_OID.")
            if any(v is None or not math.isfinite(v) or v < 0 for v in flows):
                raise ValueError(f"Missing or invalid assignment on road {oid}.")
            road_ids.add(oid)
    if not road_ids:
        raise ValueError("Input Roads is empty.")

    arcpy.management.CopyFeatures(roads, output)
    existing = {f.name for f in arcpy.ListFields(output)}
    for field in CHANGE_FIELDS:
        if field not in existing:
            arcpy.management.AddField(output, field, "DOUBLE")

    # Delta is signed; increase and decrease are positive magnitudes.
    stats = {prefix: [0, 0, 0.0, 0.0] for prefix, _ in SCENARIOS}
    with arcpy.da.UpdateCursor(output, INPUT_FIELDS + CHANGE_FIELDS) as rows:
        for row in rows:
            base = row[0]
            changes = []
            for i, (prefix, _) in enumerate(SCENARIOS, 1):
                delta, inc, dec = flow_change(base, row[i])
                changes.extend((delta, inc, dec))
                s = stats[prefix]
                s[0] += int(inc > 0.000001)
                s[1] += int(dec > 0.000001)
                s[2] = max(s[2], inc)
                s[3] = max(s[3], dec)
            rows.updateRow(list(row[:len(INPUT_FIELDS)]) + changes)

    arcpy.AddMessage(f"Roads compared: {len(road_ids):,}")
    arcpy.AddMessage("DELTA = scenario assignment - OLDASSIGN")
    arcpy.AddMessage("INC = max(DELTA, 0); DEC = max(-DELTA, 0)")
    for prefix, _ in SCENARIOS:
        inc_count, dec_count, inc_max, dec_max = stats[prefix]
        arcpy.AddMessage(f"{prefix}: {inc_count:,} increases; {dec_count:,} decreases; "
                         f"maximum increase {inc_max:,.2f}; maximum decrease {dec_max:,.2f}")
    arcpy.AddMessage(f"Output roads: {output}")
    return output


if __name__ == "__main__":
    try:
        with arcpy.EnvManager(overwriteOutput=False, extent=None):
            result = compare_flows(arcpy.GetParameterAsText(0), arcpy.GetParameterAsText(1))
        arcpy.SetParameterAsText(1, result)
    except Exception as error:
        arcpy.AddError(str(error))
        raise

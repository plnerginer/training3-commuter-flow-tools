import arcpy
import math
import os


def postal_code(value):
    if value is None:
        raise ValueError("A postal code is missing.")
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    code = str(value).strip()
    if not code:
        raise ValueError("A postal code is empty.")
    return code


def prepare_od_locations(flows, points, out_stops):
    spatial_ref = arcpy.Describe(points).spatialReference
    if spatial_ref.name == "Unknown":
        raise ValueError("The postal code points have no defined coordinate system.")

    locations = {}
    with arcpy.da.SearchCursor(points, ["LABEL", "SHAPE@XY"]) as cursor:
        for label, xy in cursor:
            label = postal_code(label)
            if label in locations:
                raise ValueError(f"Duplicate postal code: {label}")
            if xy is None or any(v is None or not math.isfinite(v) for v in xy):
                raise ValueError(f"Invalid coordinates for postal code {label}.")
            locations[label] = xy

    # Check all OD records before creating the output.
    records = []
    with arcpy.da.SearchCursor(flows, ["OID@", "LABEL1", "LABEL2", "SCORE"]) as cursor:
        for oid, label1, label2, score in cursor:
            origin = postal_code(label1)
            destination = postal_code(label2)

            if origin not in locations or destination not in locations:
                raise ValueError(f"Unmatched postal code in OD record {oid}.")

            if score is None or not math.isfinite(float(score)) or float(score) < 0:
                raise ValueError(f"Invalid SCORE in OD record {oid}.")

            records.append((str(oid), origin, destination, float(score)))

    if not records:
        raise ValueError("The flow table contains no records.")
    if arcpy.Exists(out_stops):
        raise ValueError("The output already exists. Choose a new output name.")

    workspace, name = os.path.split(out_stops)
    arcpy.management.CreateFeatureclass(
        workspace, name, "POINT", spatial_reference=spatial_ref
    )

    arcpy.management.AddField(out_stops, "RouteName", "TEXT", field_length=32)
    arcpy.management.AddField(out_stops, "Sequence", "SHORT")
    for field in ("LABEL", "LABEL1", "LABEL2"):
        arcpy.management.AddField(out_stops, field, "TEXT", field_length=32)
    arcpy.management.AddField(out_stops, "SCORE", "DOUBLE")

    fields = ["SHAPE@XY", "RouteName", "Sequence", "LABEL",
              "LABEL1", "LABEL2", "SCORE"]

    # One route has two stops: an origin and a destination.
    with arcpy.da.InsertCursor(out_stops, fields) as cursor:
        for route, origin, destination, score in records:
            cursor.insertRow((locations[origin], route, 1, origin,
                              origin, destination, score))
            cursor.insertRow((locations[destination], route, 2, destination,
                              origin, destination, score))

    stop_count = int(arcpy.management.GetCount(out_stops)[0])
    if stop_count != 2 * len(records):
        raise ValueError("The number of stops is not twice the number of OD records.")

    arcpy.AddMessage(f"Postal code locations: {len(locations):,}")
    arcpy.AddMessage(f"OD records: {len(records):,}")
    arcpy.AddMessage(f"Created OD stops: {stop_count:,}")
    arcpy.AddMessage("All OD records matched to postal code locations.")


if __name__ == "__main__":
    flows = arcpy.GetParameterAsText(0)
    points = arcpy.GetParameterAsText(1)
    out_stops = arcpy.GetParameterAsText(2)

    try:
        prepare_od_locations(flows, points, out_stops)
        arcpy.SetParameterAsText(2, out_stops)
    except Exception as error:
        arcpy.AddError(str(error))
        raise

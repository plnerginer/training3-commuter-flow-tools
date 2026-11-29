"""Training 3: assign OD commuter demand to the roads of a local network.

Each OD pair follows its least-time route in the selected travel mode.
A road receives SCORE once for each distinct route that uses that road.
The same input stops and source-road identifiers are used in every scenario.
"""

import os
import math
import time
from collections import defaultdict
import arcpy


# Travel mode: output suffix, cost, restriction, along, against, flow, new road
SCENARIOS = {
    "Original": ("ORG", "TravelTime", "ExistingProhibited",
                 "TIME_FORTH", "TIME_BACK", "OLDASSIGN", None),
    "Straight": ("STR", "TravelTimeStraight", "StraightProhibited",
                 "STR_FORTH", "STR_BACK", "STRASSIGN", "Straight"),
    "Economic": ("ECON", "TravelTimeEconomic", "EconomicProhibited",
                 "MIN_FORTH", "MIN_BACK", "ECONASSIGN", "LanduseMin"),
    "Natural": ("NAT", "TravelTimeNatural", "NaturalProhibited",
                "BAS_FORTH", "BAS_BACK", "NATASSIGN", "LanduseBasic"),
    "Built up": ("BUILT", "TravelTimeBuiltUp", "BuiltUpProhibited",
                 "LAX_FORTH", "LAX_BACK", "BUILTASSIGN", "LanduseExtra"),
}
TIME_FIELDS = ["TIME_FORTH", "TIME_BACK", "STR_FORTH", "STR_BACK",
               "MIN_FORTH", "MIN_BACK", "BAS_FORTH", "BAS_BACK",
               "LAX_FORTH", "LAX_BACK"]
ROAD_FIELDS = ["Route", "BN2000_", "ACCESS", "LENGTH", "SPEED"] + TIME_FIELDS
FLOW_FIELDS = [item[5] for item in SCENARIOS.values()]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def number(value):
    return isinstance(value, (int, float)) and math.isfinite(value)


def count(dataset):
    return int(arcpy.management.GetCount(dataset)[0])


def normalized(name):
    return "".join(c for c in str(name).lower() if c.isalnum())


def complete_path(dataset):
    desc = arcpy.Describe(dataset)
    require(not getattr(desc, "FIDSet", None), "Clear all selections before running.")
    require(not getattr(desc, "whereClause", None), "Remove the input definition query.")
    return desc.catalogPath


def get_demand(stops, roads, source_id):
    demand = {}
    pairs = {}
    fields = ["RouteName", "Sequence", "SCORE", "LABEL", "LABEL1", "LABEL2",
              "SourceID", "SourceOID", "PosAlong", "SideOfEdge"]
    with arcpy.da.SearchCursor(stops, fields) as rows:
        for name, seq, score, label, origin, destination, sid, oid, pos, side in rows:
            require(name and seq in (1, 2), "Invalid RouteName or Sequence.")
            require(number(score) and score >= 0, f"Invalid SCORE for route {name}.")
            require(label == (origin if seq == 1 else destination),
                    f"Postal code does not match Sequence for route {name}.")
            require(sid == source_id and oid in roads and number(pos)
                    and 0 <= pos <= 1 and side in (1, 2),
                    f"Invalid network location for route {name}.")
            require(roads[oid]["ACCESS"] >= 0,
                    f"Route {name} is located on an inaccessible road.")
            pair = pairs.setdefault(name, {})
            require(seq not in pair, f"Duplicate stop for route {name}.")
            pair[seq] = (score, origin, destination)
            if seq == 1:
                demand[name] = float(score)
    require(demand and len(demand) == len(pairs), "Missing origin stops.")
    for name, pair in pairs.items():
        require(set(pair) == {1, 2} and pair[1] == pair[2],
                f"Route {name} must have two stops with matching OD fields and SCORE.")
    return demand


def check_mode(network, modes, road_data, scenario):
    suffix, cost, restriction, forward, backward, field, owner = SCENARIOS[scenario]
    matches = [mode for name, mode in modes.items()
               if normalized(name) == normalized(scenario)]
    require(len(matches) == 1,
            f"Travel mode {scenario} not found. Available modes: {', '.join(modes)}")
    mode = matches[0]
    require(mode.impedance == cost and mode.timeAttributeName == cost,
            f"Set the {scenario} impedance and time cost to {cost}.")
    require(set(mode.restrictions) == {restriction},
            f"Enable only {restriction} in {scenario}.")
    require(mode.uTurns == "ALLOW_UTURNS"
            and str(mode.useHierarchy).upper() in ("NO_HIERARCHY", "FALSE", "0"),
            f"Set {scenario} to allow all U-turns and disable hierarchy.")
    attr = [a for a in arcpy.Describe(network).attributes if a.name == cost]
    require(len(attr) == 1 and str(attr[0].units).lower() == "seconds",
            f"The units of {cost} must be Seconds.")
    for oid, road in road_data.items():
        f, b = road[forward], road[backward]
        if road["Route"] == "Current":
            require(math.isclose(f, road["TIME_FORTH"], rel_tol=1e-10, abs_tol=1e-8)
                    and math.isclose(b, road["TIME_BACK"], rel_tol=1e-10, abs_tol=1e-8)
                    and (f < 0) == (road["TIME_FORTH"] < 0)
                    and (b < 0) == (road["TIME_BACK"] < 0),
                    f"{scenario} changes the existing road costs or directions at OID {oid}.")
        elif road["Route"] == owner:
            require(f >= 0 and b >= 0,
                    f"{scenario} has a closed segment of its new road, OID {oid}.")
        else:
            require(f < 0 and b < 0,
                    f"{scenario} must exclude other new roads, OID {oid}.")
    return mode


def sum_road_demand(edge_rows, route_demand, roads, forward, backward):
    """Count a route only once per source-road OID, including split edges."""
    used = defaultdict(set)
    repeats = 0
    zero_length = 0
    edge_count = 0
    for route_id, source, oid, start, end in edge_rows:
        edge_count += 1
        require(route_id in route_demand, f"Unknown RouteID: {route_id}.")
        require(source == "Roads14" and oid in roads,
                f"Unexpected source road: {source}, {oid}.")
        require(number(start) and number(end) and 0 <= start <= 1 and 0 <= end <= 1,
                f"Invalid network edge positions for road {oid}.")
        if start == end:
            zero_length += 1
            continue
        direction = forward if start < end else backward
        require(roads[oid][direction] >= 0,
                f"Route {route_id} used a prohibited direction on road {oid}.")
        seen = used[oid]
        if route_id in seen:
            repeats += 1
        else:
            seen.add(route_id)
    flows = {oid: math.fsum(route_demand[rid] for rid in used.get(oid, ()))
             for oid in roads}
    return flows, edge_count, repeats, zero_length


def check_output(out_roads, road_data):
    """Ensure subsequent scenarios use the same set of source roads."""
    if not arcpy.Exists(out_roads):
        return
    with arcpy.da.SearchCursor(out_roads, ["ROAD_OID"] + ROAD_FIELDS) as rows:
        seen = set()
        for oid, *values in rows:
            require(oid not in seen and oid in road_data,
                    "Output roads do not match the network. Use another geodatabase.")
            require(tuple(road_data[oid][f] for f in ROAD_FIELDS) == tuple(values),
                    "Network road attributes changed. Use a new output geodatabase.")
            seen.add(oid)
    require(seen == set(road_data), "Output roads do not match the complete network.")


def make_output_roads(source, output_gdb, out_roads):
    """Copy road shape and attributes while retaining the network's original OID."""
    if arcpy.Exists(out_roads):
        return
    desc = arcpy.Describe(source)
    arcpy.management.CreateFeatureclass(output_gdb, os.path.basename(out_roads),
                                       "POLYLINE", template=source,
                                       has_m="SAME_AS_TEMPLATE", has_z="SAME_AS_TEMPLATE",
                                       spatial_reference=desc.spatialReference)
    if "ROAD_OID" not in {f.name.upper() for f in arcpy.ListFields(out_roads)}:
        arcpy.management.AddField(out_roads, "ROAD_OID", "LONG")
    excluded = {"ROAD_OID", *FLOW_FIELDS}
    fields = [f.name for f in arcpy.ListFields(source)
              if f.editable and f.type not in ("OID", "Geometry", "GlobalID")
              and f.name.upper() not in excluded]
    with arcpy.da.SearchCursor(source, ["OID@", "SHAPE@"] + fields) as source_rows:
        with arcpy.da.InsertCursor(out_roads, ["ROAD_OID", "SHAPE@"] + fields) as target:
            for row in source_rows:
                target.insertRow(row)


def solve_scenario(network, stops, demand, road_data, mode, scenario,
                   output_gdb, out_roads, source, keep_edges):
    suffix, _, _, forward, backward, flow_field, _ = SCENARIOS[scenario]
    started = time.perf_counter()
    arcpy.AddMessage(f"\n{scenario}: {mode.impedance}; {', '.join(mode.restrictions)}")
    arcpy.AddMessage("1/4 - Load OD stops using their saved network locations.")
    route = arcpy.nax.Route(network)
    route.travelMode = mode
    route.timeUnits = arcpy.nax.TimeUnits.Seconds
    route.distanceUnits = arcpy.nax.DistanceUnits.Meters
    route.findBestSequence = False
    route.returnToStart = False
    route.ignoreInvalidLocations = False
    route.allowAutoRelocate = False
    route.routeShapeType = arcpy.nax.RouteShapeType.TrueShapeWithMeasures
    route.returnDirections = False
    route.returnRouteEdges = True
    route.returnRouteJunctions = False
    route.returnRouteTurns = False
    route.allowSaveRouteData = False
    route.allowSaveLayerFile = False
    input_type = arcpy.nax.RouteInputDataType.Stops
    mapping = route.fieldMappings(input_type, True, arcpy.ListFields(stops))
    for field in ("RouteName", "Sequence", "SourceID", "SourceOID", "PosAlong", "SideOfEdge"):
        mapping[field].mappedFieldName = field
    mapping["Name"].mappedFieldName = "LABEL"
    mapping["CurbApproach"].defaultValue = 0
    route.load(input_type, stops, mapping)

    arcpy.AddMessage(f"2/4 - Solve {len(demand):,} least-time routes.")
    result = route.solve()
    for code, message in result.solverMessages(arcpy.nax.MessageSeverity.All):
        arcpy.AddMessage(message)
    require(result.solveSucceeded and not result.isPartialSolution,
            f"{scenario} failed or returned a partial solution.")
    types = arcpy.nax.RouteOutputDataType
    statuses = [row[0] for row in result.searchCursor(types.Stops, ["Status"])]
    require(len(statuses) == 2 * len(demand) and all(s == 0 for s in statuses),
            "The route solution contains missing or invalid stops.")

    route_demand = {}
    names = {}
    route_fields = ["ObjectID", "Name", "StopCount", "Total_Seconds"]
    for rid, name, stop_count, seconds in result.searchCursor(types.Routes, route_fields):
        require(name in demand and name not in names and rid not in route_demand
                and stop_count == 2 and number(seconds) and seconds >= 0,
                f"Invalid result for route {name}.")
        names[name] = rid
        route_demand[rid] = demand[name]
    require(set(names) == set(demand), "Some OD routes are missing from the solution.")
    arcpy.AddMessage(f"Solved routes: {len(names):,}.")

    arcpy.AddMessage("3/4 - Sum SCORE for distinct route/source-road pairs.")
    fields = ["RouteID", "SourceName", "SourceOID", "FromPosition", "ToPosition"]
    flows, edge_count, repeats, zero_length = sum_road_demand(
        result.searchCursor(types.RouteEdges, fields),
        route_demand, road_data, forward, backward)
    require(edge_count > 0, "No traversed network edges were returned.")
    arcpy.AddMessage(f"Traversed edge records: {edge_count:,}.")
    arcpy.AddMessage(f"Repeated route/road records counted once: {repeats:,}.")
    arcpy.AddMessage(f"Zero-length traversals excluded: {zero_length:,}.")

    arcpy.AddMessage("4/4 - Save routes and write road flows.")
    routes_path = arcpy.CreateUniqueName("Routes_" + suffix, output_gdb)
    result.export(types.Routes, routes_path)
    arcpy.management.AddField(routes_path, "SOLVED_ID", "LONG")
    arcpy.management.AddField(routes_path, "SCORE", "DOUBLE")
    # Keep the solver route ID for joining optional traversed edges later.
    with arcpy.da.UpdateCursor(routes_path, ["Name", "SOLVED_ID", "SCORE"]) as rows:
        for name, _, _ in rows:
            rows.updateRow((name, names[name], demand[name]))
    if keep_edges:
        edges_path = arcpy.CreateUniqueName("TraversedEdges_" + suffix, output_gdb)
        result.export(types.RouteEdges, edges_path)
        arcpy.AddMessage(f"Traversed edges: {edges_path}")
    make_output_roads(source, output_gdb, out_roads)
    check_output(out_roads, road_data)
    if flow_field not in {f.name.upper() for f in arcpy.ListFields(out_roads)}:
        arcpy.management.AddField(out_roads, flow_field, "DOUBLE")
    with arcpy.da.UpdateCursor(out_roads, ["ROAD_OID", flow_field]) as rows:
        for oid, _ in rows:
            rows.updateRow((oid, flows[oid]))
    arcpy.AddMessage(f"Roads with positive flow: {sum(v > 0 for v in flows.values()):,} / {len(flows):,}.")
    arcpy.AddMessage(f"Maximum {flow_field}: {max(flows.values()):,.2f}.")
    arcpy.AddMessage(f"Routes: {routes_path}")
    arcpy.AddMessage(f"{scenario} completed in {(time.perf_counter() - started) / 60:.1f} minutes.")


def assign_commuter_flows(network, stops, scenario, output_gdb, keep_edges=False):
    network = complete_path(network)
    stops = complete_path(stops)
    output_gdb = arcpy.Describe(output_gdb).catalogPath
    require(output_gdb.lower().endswith(".gdb"), "Choose an existing file geodatabase.")
    require(arcpy.Describe(network).dataType == "NetworkDataset", "Choose MyNetworkDataset.")
    source = os.path.join(os.path.dirname(network), "Roads14")
    require(arcpy.Exists(source), "Roads14 was not found in the network feature dataset.")
    sources = [s for s in arcpy.Describe(network).edgeSources if s.name == "Roads14"]
    require(len(sources) == 1, "Roads14 must be an edge source of MyNetworkDataset.")
    out_roads = os.path.join(output_gdb, "Roads_FlowComparison")
    require(os.path.normcase(output_gdb) != os.path.normcase(os.path.dirname(os.path.dirname(network))),
            "Choose Training3.gdb rather than the network's transport.gdb.")

    road_data = {}
    with arcpy.da.SearchCursor(source, ["OID@"] + ROAD_FIELDS) as rows:
        for oid, *values in rows:
            road = dict(zip(ROAD_FIELDS, values))
            require(road["Route"] in ("Current", "Straight", "LanduseMin", "LanduseBasic", "LanduseExtra"),
                    f"Unexpected Route value on road {oid}.")
            require(all(number(road[f]) for f in TIME_FIELDS + ["ACCESS", "LENGTH", "SPEED"])
                    and road["LENGTH"] > 0 and road["SPEED"] > 0,
                    f"Correct road length, speed or times on OID {oid}.")
            road_data[oid] = road
    require(road_data, "The road network is empty.")
    demand = get_demand(stops, road_data, sources[0].sourceID)
    check_output(out_roads, road_data)
    if scenario == "All scenarios":
        chosen = list(SCENARIOS)
    elif scenario == "All alternatives":
        chosen = [name for name in SCENARIOS if name != "Original"]
    else:
        chosen = [scenario]
    require(all(name in SCENARIOS for name in chosen), f"Unknown scenario: {scenario}.")
    modes = arcpy.nax.GetTravelModes(network)
    selected = [(name, check_mode(network, modes, road_data, name)) for name in chosen]
    arcpy.AddMessage(f"Input roads: {len(road_data):,} | OD pairs: {len(demand):,} | Stops: {2 * len(demand):,}")
    arcpy.AddMessage("Flow = sum of each journey's SCORE once per road used.")
    for name, mode in selected:
        solve_scenario(network, stops, demand, road_data, mode, name,
                       output_gdb, out_roads, source, keep_edges)
    arcpy.AddMessage(f"Output roads: {out_roads}")
    return out_roads


if __name__ == "__main__":
    checked_out = False
    try:
        status = arcpy.CheckExtension("network")
        require(status in ("Available", "CheckedOut"), "Network Analyst is not available.")
        if status == "Available":
            require(arcpy.CheckOutExtension("network") == "CheckedOut", "Network Analyst checkout failed.")
            checked_out = True
        with arcpy.EnvManager(overwriteOutput=False, extent=None, addOutputsToMap=False):
            output = assign_commuter_flows(arcpy.GetParameterAsText(0),
                                           arcpy.GetParameterAsText(1),
                                           arcpy.GetParameterAsText(2),
                                           arcpy.GetParameterAsText(3),
                                           arcpy.GetParameterAsText(4).lower() == "true")
        arcpy.SetParameterAsText(5, output)
    except Exception as error:
        arcpy.AddError(str(error))
        raise
    finally:
        if checked_out:
            arcpy.CheckInExtension("network")

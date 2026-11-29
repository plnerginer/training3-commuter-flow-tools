# Training 3 — Commuter Flow Tools for ArcGIS Pro

Five ArcPy script tools for the Training 3 commuter-flow exercise. They prepare
origin–destination stops, assign demand to least-time routes, compare four road
alternatives with the Original network, display changes and calculate benefits.

## Requirements

- ArcGIS Pro with its Python environment (ArcPy); Network Analyst for assignment.
- The course's local network dataset with its Roads14 source and configured cost
  attributes, restrictions and travel modes.
- The course OD table and postal-code points. Data and project files are not
  included here.
- An active ArcGIS Pro map for Create Flow Change Maps.

## Script tools

| Tool | Script | Main output |
| --- | --- | --- |
| Prepare OD Locations | [prepare_od_locations.py](prepare_od_locations.py) | OD_RouteStops |
| Assign Commuter Flows | [assign_commuter_flows.py](assign_commuter_flows.py) | Roads_FlowComparison and solved routes |
| Compare Commuter Assignment | [compare_commuter_assignment.py](compare_commuter_assignment.py) | Roads_FlowChanges |
| Create Flow Change Maps | [create_flow_change_maps.py](create_flow_change_maps.py) | Flow Change Maps group |
| Calculate Benefits | [calculate_benefits.py](calculate_benefits.py) | Roads_Benefits and T3_4_Benefits |

## Install in ArcGIS Pro

If the course supplies the tested Training3.atbx toolbox, save it locally and
add it via Catalog > Toolboxes > Add Toolbox. These files are the corresponding
Python sources. To recreate the tools from source, download the repository,
create a toolbox in ArcGIS Pro, then right-click the toolbox and choose
New > Script for each tool. Set the name and label, point its Execution tab
to the corresponding .py file (or embed the script), and define the parameters
in the order below. Keep external scripts and the toolbox together.

All inputs are single values unless marked Multiple. Parameter indices are
zero-based. R = Required, O = Optional, D = Derived.

### Prepare OD Locations

| Index | Label | Data type | Direction / type |
| --- | --- | --- | --- |
| 0 | Input Flow Table | Table View | Input / R |
| 1 | Input Postal Code Points | Feature Layer | Input / R |
| 2 | Output OD Stops | Feature Class | Output / R |

Use AllFlow2 and PC4_Points. Before assignment, configure and build the
network, then use Calculate Locations on PC4_Points and Join Field by LABEL
to transfer SourceID, SourceOID, PosAlong and SideOfEdge to OD_RouteStops.

### Assign Commuter Flows

| Index | Label | Data type | Direction / type |
| --- | --- | --- | --- |
| 0 | Input Network Dataset | Network Dataset Layer | Input / R |
| 1 | Input OD Stops | Feature Layer | Input / R |
| 2 | Scenario | String | Input / R |
| 3 | Output Geodatabase | Workspace | Input / R |
| 4 | Save Traversed Road Segments | Boolean | Input / O |
| 5 | Output Roads | Feature Class | Output / D |

Set the Scenario Value List to Original, Straight, Economic, Natural, Built up,
All alternatives, All scenarios. Default: Original. Save Traversed Road Segments
defaults to False. Run All scenarios for the full comparison. The solver uses
the existing saved network locations and sums SCORE once per distinct
route/source-road pair, excluding zero-length traversals.

| Mode | Cost (seconds) | Restriction | Assignment |
| --- | --- | --- | --- |
| Original | TravelTime | ExistingProhibited | OLDASSIGN |
| Straight | TravelTimeStraight | StraightProhibited | STRASSIGN |
| Economic | TravelTimeEconomic | EconomicProhibited | ECONASSIGN |
| Natural | TravelTimeNatural | NaturalProhibited | NATASSIGN |
| Built up | TravelTimeBuiltUp | BuiltUpProhibited | BUILTASSIGN |

### Compare Commuter Assignment

| Index | Label | Data type | Direction / type |
| --- | --- | --- | --- |
| 0 | Input Roads | Feature Layer | Input / R |
| 1 | Output Roads | Feature Class | Output / R |

Use Roads_FlowComparison. For each alternative, DELTA = alternative minus
Original, INC = max(DELTA, 0), DEC = max(-DELTA, 0).

### Create Flow Change Maps

| Index | Label | Data type | Direction / type |
| --- | --- | --- | --- |
| 0 | Input Roads | Feature Layer | Input / R |
| 1 | Class Upper Values | Double (Multiple) | Input / R |
| 2 | Minimum Line Width | Double | Input / O |
| 3 | Maximum Line Width | Double | Input / O |
| 4 | Layers to Display | String (Multiple) | Input / R |

Enter 3–10 increasing upper limits greater than 1, with the final limit at
least the largest change. Example: 1600, 3200, 4800, 6400, 8000. Default line
widths: 1 and 4 pt. Set the Layers to Display Value List to the eight labels:
Straight - Increase, Straight - Decrease, Economic - Increase, Economic - Decrease,
Natural - Increase, Natural - Decrease, Built up - Increase, Built up - Decrease.
The tool creates all four scenario groups with common class intervals.

### Calculate Benefits

| Index | Label | Data type | Direction / type |
| --- | --- | --- | --- |
| 0 | Input Roads | Feature Layer | Input / R |
| 1 | Output Roads | Feature Class | Output / R |
| 2 | Benefits Table | Table | Output / R |

Use Roads_FlowChanges in RD New (EPSG:28992). This calculates the maximum flow
on each alternative's new road, demand-weighted full-segment minutes using
geometry length and speed, and minutes gained relative to Original.

## References and validation

The script sources correspond to the final Training 3 pilot on 29 November
2026. The pilot processed 76,155 OD pairs (152,310 stops) and 13,531 road
features, completing all five assignments in 45 minutes and 52 seconds.
Timings depend on machine, data and settings. The source scripts require the
course schema and network configuration; they are not generic traffic models.

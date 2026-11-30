# Travel-Time-Prediction
Travel time prediction on a route from point A to point B.

## Getting started

Install [Node.js](https://nodejs.org/), [.NET 10 SDK](https://dotnet.microsoft.com/download), and Python 3, then open this repository in VS Code and run:

**Terminal > Run Task... > Setup: install project dependencies**

The task installs the locked frontend packages with `npm ci`, restores the .NET packages, and creates `ml/.venv` with the Python dependencies.

## Route planning and the aSTEP database

`PostgresRoadGraphLoader` reads the aSTEP PostgreSQL/PostGIS database into a `RoadGraph`.
The aSTEP migrations and data import must already have run. This project does not create
or modify the shared dataset tables.

- `osm_nodes.osmid` becomes the node ID; geometry Y/X becomes latitude/longitude.
- `osm_edges.fid` becomes the segment ID; `u` and `v` define its direction.
  Existing reverse and parallel edges retain their own IDs. No reverse edges are invented.
- `trajectories.road_points` is interpreted as arrays of
  `[segment ID, entry Unix timestamp, speed in m/s, duration in seconds]`.
  The duration is the fourth value, not the timestamp or speed.
- Only `traj_train_100` contributes observations. Smaller training datasets overlap it,
  and validation/test datasets must not influence the routing weights.
- A segment's historical weight is the arithmetic mean of its positive, finite durations.
  Missing, nonnumeric, zero and negative durations are ignored.
- Without usable history, the weight is `length / (fallbackSpeedKmh / 3.6)`.
  The caller must supply a fallback speed. It is an explicit modelling assumption,
  not an observed speed or an automatically selected speed limit.
- Invalid node coordinates, missing endpoints, and unusable fallback lengths fail the load.
  `RoadGraphLoadResult` reports how many segments use history and fallback.

The API loads the graph once at startup when the routing environment variables below are set.
It registers that graph as a singleton: every request can receive the same `RoadGraph`
through dependency injection without another database load. Startup waits until loading
finishes, so concurrent requests cannot trigger duplicate loads. The database connection
and data source are disposed after loading; the graph remains in application memory.

With neither setting supplied, the API starts without routing. Supplying only one setting,
invalid settings, or a failed database load prevents startup rather than serving an incomplete graph.
The graph is loaded again after a backend restart, once per running backend process.
There is no automatic refresh: restart the backend when the underlying data or chosen
fallback speed changes, and avoid modifying a graph while requests use it.
Loading uses a read-only, repeatable-read transaction so nodes and segments come from one snapshot.

Supply a **Npgsql connection string**, not a Python/SQLAlchemy database URL. Keep credentials
in environment variables or your application's secret configuration, outside source control:

```bash
export ROUTING_CONNECTION_STRING='Host=localhost;Port=5432;Database=your_database;Username=your_user;Password=your_password'
export ROUTING_FALLBACK_SPEED_KMH='36' # Example assumption; agree on a suitable value for the project.
```

Start the API from the same terminal after setting these variables:

```bash
dotnet run --project backend/TravelTime.Api/TravelTime.Api.csproj
```

Endpoints receive the loaded network through dependency injection and must not call the
loader for every request. See [How the API snaps and routes](#how-the-api-snaps-and-routes).

For a separate console application, the equivalent manual loading code is:

```csharp
using System.Globalization;
using Npgsql;
using TravelTime.PathFinding;

var connectionString = Environment.GetEnvironmentVariable("ROUTING_CONNECTION_STRING")
    ?? throw new InvalidOperationException("Set ROUTING_CONNECTION_STRING.");
var fallbackSpeedKmh = double.Parse(
    Environment.GetEnvironmentVariable("ROUTING_FALLBACK_SPEED_KMH")
        ?? throw new InvalidOperationException("Set ROUTING_FALLBACK_SPEED_KMH."),
    CultureInfo.InvariantCulture);

await using var dataSource = NpgsqlDataSource.Create(connectionString);
RoadGraphLoadResult loaded;
await using (var connection = await dataSource.OpenConnectionAsync())
{
    loaded = await PostgresRoadGraphLoader.LoadAsync(connection, fallbackSpeedKmh);
}

var graph = loaded.Graph;
// Use graph with RoutePlanner.ShortestPath (and NodeSnapper.FindNearest to pick nodes).
```

The loader is in the [routing library](backend/TravelTime.PathFinding/PostgresRoadGraphLoader.cs).
Geocoding and the ML handoff are separate integrations. The resulting weights
are static historical averages/fallback estimates, not departure-time-dependent predictions.

### How the API snaps and routes

With the routing variables set, the API also loads each segment's geometry and name from
`osm_edges` ([`OsmRoadNetwork`](backend/TravelTime.Api/OsmRoadNetwork.cs)) and uses the
real network for `/snap` and `/travel-time`. Without them, it falls back to 10 hand-made
mock roads ([`RoadNetwork`](backend/TravelTime.Api/RoadNetwork.cs)), straight-line routes
and a mock prediction. Both implement `IRoadNetwork`, so the endpoints do not change.

Pins snap to a **segment**, not to a node. Travel time exists per segment
(intersection to intersection), and intersections can be hundreds of meters apart, so
snapping to the nearest node would move the pin and drop part of the trip.

1. `/snap` projects the clicked point onto the nearest segment geometry. A spatial grid
   limits the search to nearby segments. Points more than 1 km from every road return 404.
2. That gives the segment and `t`, how far along it the point lies (0 = start, 1 = end).
3. `/travel-time` adds the driven part of each end segment to Dijkstra between them,
   assuming constant speed along a single segment:

   ```text
   time = (1 - t_origin) * origin_segment.weight
        + ShortestPath(origin_segment.to, destination_segment.from)
        + t_destination * destination_segment.weight
   ```

4. A two-way road is two segments with the same geometry. Both directions are tried at
   each end (at most four combinations), and the fastest route wins.
5. When both points lie on the same segment and the destination is ahead of the origin,
   the route is just that part of the segment.

The returned route follows the segment geometry, and `distance_km` uses `osm_edges.length`.
`/roads` returns an empty list with the real network: ~311,000 segments are too many for the
browser, and the map tiles already show the roads. `NodeSnapper` is not used by the API.

Known limitations: the departure time does not affect the result yet, unobserved segments
use the fallback speed, and on divided roads (two separate one-way carriageways) only the
nearest carriageway is tried, which can produce a detour.

### Database integration tests

Normal test runs skip the PostgreSQL integration tests unless a connection is supplied:

```bash
dotnet test backend/TravelTime.PathFinding.Tests/TravelTime.PathFinding.Tests.csproj
```

To include the integration tests against an existing aSTEP PostGIS database:

```bash
export ROUTING_TEST_CONNECTION_STRING="$ROUTING_CONNECTION_STRING"
dotnet test backend/TravelTime.PathFinding.Tests/TravelTime.PathFinding.Tests.csproj
```

These tests require permission to create temporary tables. Fixtures use connection-local
temporary tables that disappear when the connection closes; the shared dataset is untouched.
They cover historical averages, dataset separation, invalid observations, fallback, directed
and parallel IDs, bad graph data, and the path from database rows through snapping to a route.

Connection pooling and resource disposal follow the [Npgsql usage guidance](https://www.npgsql.org/doc/basic-usage.html).

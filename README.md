# Travel-Time-Prediction
Travel time prediction with potential route suggestion feature.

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

Future route endpoints should receive `RoadGraph` through dependency injection and use
it with `NodeSnapper` and `RoutePlanner`. They must not call the loader for every request.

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
// Use graph with NodeSnapper.FindNearest and RoutePlanner.ShortestPath.
```

The loader is in the [routing library](backend/TravelTime.PathFinding/PostgresRoadGraphLoader.cs).
API endpoints, geocoding and the ML handoff are separate integrations. The resulting weights
are static historical averages/fallback estimates, not departure-time-dependent predictions.
The distance from an input coordinate to its snapped node is not included in the travel time.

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

# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

Student project (aSTEP): travel time prediction for Beijing, with possible route suggestions. The team often writes in Danish, and older inline comments (frontend, mock code) are Danish. Newer code, comments and docs are in English.

## Commands

Install everything (frontend `npm ci`, `dotnet restore`, Python venv in `ml/.venv`):
```bash
./scripts/setup-project.sh          # Windows: scripts/setup-project.ps1
```

Backend (.NET 10, solution at `backend/TravelTime.sln`):
```bash
dotnet run --project backend/TravelTime.Api           # serves http://localhost:8000 (mock network)
dotnet build backend/TravelTime.sln
dotnet test backend/TravelTime.sln
dotnet test backend/TravelTime.sln --filter "FullyQualifiedName~ShortestPath_ShouldReturnNoSegments_WhenStartEqualsGoal"
```
To run on the real Beijing network, set these in the same terminal first (see README.md). Loading takes a while; the API only starts listening once the graph is loaded:
```bash
export ROUTING_CONNECTION_STRING='Host=localhost;Port=5432;Database=...;Username=...;Password=...'
export ROUTING_FALLBACK_SPEED_KMH='36'
```
Database integration tests are skipped unless `ROUTING_TEST_CONNECTION_STRING` is set.

OpenAPI spec (Development only): `http://localhost:8000/openapi/v1.json`. Sample requests: `backend/TravelTime.Api/TravelTime.Api.http`.

Frontend (Svelte 5 + Vite, in `frontend/`):
```bash
npm --prefix frontend run dev       # http://localhost:5173
npm --prefix frontend run build
npm --prefix frontend run check     # svelte-check + tsc (type checking; there is no linter)
```

## Architecture

Request flow: the user clicks a Leaflet map (or picks a known place) to set origin pin A and destination pin B → each pin goes through `GET /snap?lat=&lon=`, which returns the nearest point on the road network plus the road name → the pin moves there and the road name fills the field → `POST /travel-time` with `{ origin: {lat, lon}, destination: {lat, lon}, departure_time }` → response `{ travel_time_seconds, distance_km, route: [{lat, lon}] }`, and the route is drawn on the map.

- **`backend/TravelTime.Api/Program.cs`**: an ASP.NET Core minimal API using top-level statements. It contains the endpoints (`/places`, `/roads`, `/snap`, `/travel-time`), the API contract records and a static `MockServices` class (known places, straight-line route, mock prediction). At startup it picks the road network: with the `ROUTING_*` variables it loads `RoadGraph` via `PostgresRoadGraphLoader` and then `OsmRoadNetwork`; without them it uses the mock. Either is registered as the `IRoadNetwork` singleton. A leftover template `/weatherforecast` endpoint is still there.
- **`backend/TravelTime.Api/IRoadNetwork.cs`**: what endpoints need: `Roads`, `Snap` (null when no road is near) and `FindRoute` (returns route points, distance and travel time; null when no route).
- **`backend/TravelTime.Api/OsmRoadNetwork.cs`**: the real network. Loads geometry and names from `osm_edges`, snaps to the nearest **segment** (spatial grid, 1 km limit) and routes as partial origin segment + `RoutePlanner.ShortestPath` + partial destination segment, trying both directions of two-way roads. `Roads` is empty (too large for the browser). The departure time is not used yet: travel time is the static segment weights. README.md explains the formula.
- **`backend/TravelTime.Api/RoadNetwork.cs`**: the mock network (10 hand-made roads from `CreateMock()`), used without a database.
  - JSON is configured as `snake_case`, so C# `TravelTimeSeconds` becomes `travel_time_seconds`. The frontend depends on these names, so keep them in sync.
  - `UseUrls("http://localhost:8000")` overrides the ports in `launchSettings.json`. The frontend defaults to `http://localhost:8000` (override with `VITE_API_URL`), and CORS allows any origin.
- **`frontend/src/lib/api.ts`**: all backend calls and the TypeScript versions of the contract types. **`lib/RouteMap.svelte`** wraps Leaflet. It only displays what it receives as props and reports clicks and drags back. `App.svelte` owns the pin state and does the snapping.
  - EF Core is referenced by the API but not used. Npgsql is used for loading the network.
- **`backend/TravelTime.PathFinding`**: the routing group's class library, referenced by the API. `RoadGraph` holds one-way `Segment`s (weight = travel time in seconds) and node coordinates; `RoutePlanner.ShortestPath` is Dijkstra over node ids and returns segment ids plus total weight; `PostgresRoadGraphLoader` builds the graph from the aSTEP database (`osm_nodes`, `osm_edges`, historical durations from `trajectories` dataset `traj_train_100`, fallback speed otherwise); `NodeSnapper` snaps to nodes but is not used by the API. Its `Route` record is why the API's mock route type is called `MockRoute`.
- **`backend/TravelTime.PathFinding.Tests`**: xUnit tests. Test names follow `Method_ShouldX_WhenY`, and tests use Arrange/Act/Assert sections.
- **`ml/`**: the Python side (pandas, numpy, scikit-learn). `src/train.py`, `src/predict.py` and `src/preprocessing.py` are still empty placeholders.
- `docker-compose.yml` is empty. The aSTEP PostGIS database is run separately (outside this repo).

## Conventions

- Public types in `TravelTime.PathFinding` carry English XML doc comments (`/// <summary>`). Keep adding these for new public APIs there.
- Frontend components use Svelte 5 runes (`$state`, `$props`, `$effect`) and `<script lang="ts">`.

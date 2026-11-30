# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

Student project (aSTEP): travel time prediction for Beijing, with possible route suggestions. The team writes in Danish; most inline code comments are Danish.

## Commands

Install everything (frontend `npm ci`, `dotnet restore`, Python venv in `ml/.venv`):
```bash
./scripts/setup-project.sh          # Windows: scripts/setup-project.ps1
```

Backend (.NET 10, solution at `backend/TravelTime.sln`):
```bash
dotnet run --project backend/TravelTime.Api           # serves http://localhost:8000
dotnet build backend/TravelTime.sln
dotnet test backend/TravelTime.sln
dotnet test backend/TravelTime.sln --filter "FullyQualifiedName~ShortestPath_ShouldReturnNoSegments_WhenStartEqualsGoal"
```
OpenAPI spec (Development only): `http://localhost:8000/openapi/v1.json`. Sample requests: `backend/TravelTime.Api/TravelTime.Api.http`.

Frontend (Svelte 5 + Vite, in `frontend/`):
```bash
npm --prefix frontend run dev       # http://localhost:5173
npm --prefix frontend run build
npm --prefix frontend run check     # svelte-check + tsc (type checking; there is no linter)
```

## Architecture

Request flow: the user clicks a Leaflet map (or picks a known place) to set origin pin A and destination pin B → each pin goes through `GET /snap?lat=&lon=`, which returns the nearest point on the road network plus the road name → the pin moves there and the road name fills the field → `POST /travel-time` with `{ origin: {lat, lon}, destination: {lat, lon}, departure_time }` → response `{ travel_time_seconds, distance_km, route: [{lat, lon}] }`, and the route is drawn on the map.

- **`backend/TravelTime.Api/Program.cs`**: an ASP.NET Core minimal API using top-level statements. It contains the endpoints (`/places`, `/roads`, `/snap`, `/travel-time`), the API contract records and a static `MockServices` class. The `/travel-time` pipeline is **FindRoute → Predict**. Both are mocks that will be replaced by the pathfinding/map-matching group's API and the ML model.
- **`backend/TravelTime.Api/RoadNetwork.cs`**: the road network, registered as a singleton and injected into endpoints. `Snap()` projects a point onto the nearest road piece. The data comes from `RoadNetwork.CreateMock()` (10 hand-made roads) until the other group's map-matched network arrives. Only that factory should need replacing.
  - JSON is configured as `snake_case`, so C# `TravelTimeSeconds` becomes `travel_time_seconds`. The frontend depends on these names, so keep them in sync.
  - `UseUrls("http://localhost:8000")` overrides the ports in `launchSettings.json`. The frontend defaults to `http://localhost:8000` (override with `VITE_API_URL`), and CORS allows any origin.
- **`frontend/src/lib/api.ts`**: all backend calls and the TypeScript versions of the contract types. **`lib/RouteMap.svelte`** wraps Leaflet. It only displays what it receives as props and reports clicks and drags back. `App.svelte` owns the pin state and does the snapping.
  - EF Core and Npgsql (PostgreSQL) packages are referenced but not used yet.
- **`backend/TravelTime.PathFinding`**: a class library with `RoadGraph` (a list of one-way `Segment`s whose weight is historical travel time in seconds) and `RoutePlanner.ShortestPath` (Dijkstra, returns segment ids plus total weight). It is **not referenced by the API project yet**. It defines its own `Route` record, which clashes with `Route` in `Program.cs` once the two are wired together.
- **`backend/TravelTime.PathFinding.Tests`**: xUnit tests. Test names follow `Method_ShouldX_WhenY`, and tests use Arrange/Act/Assert sections.
- **`ml/`**: the Python side (pandas, numpy, scikit-learn). `train.py`, `predict.py` and `preprocessing.py` are still empty placeholders.
- `docker-compose.yml` is empty.

## Conventions

- Public types in `TravelTime.PathFinding` carry English XML doc comments (`/// <summary>`). Keep adding these for new public APIs there.
- Frontend components use Svelte 5 runes (`$state`, `$props`, `$effect`) and `<script lang="ts">`.

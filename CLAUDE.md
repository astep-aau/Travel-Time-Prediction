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

Request flow: `frontend/src/App.svelte` → `GET /places` fills the origin/destination dropdowns → `POST /travel-time` with `{ origin, destination, departure_time }` → response `{ travel_time_seconds, distance_km, route: [{lat, lon}] }`.

- **`backend/TravelTime.Api/Program.cs`**: an ASP.NET Core minimal API in a single file (top-level statements). It contains the endpoints, the API contract records (`TravelRequest`, `TravelResponse`, `Coordinate`, `Route`) and a static `MockServices` class. The `/travel-time` pipeline is **Geocode → FindRoute → Predict**. Each step is a mock that will be replaced by a real service: geocoding, the pathfinding/map-matching group's API, and the ML model.
  - JSON is configured as `snake_case`, so C# `TravelTimeSeconds` becomes `travel_time_seconds`. The frontend depends on these names, so keep them in sync.
  - `UseUrls("http://localhost:8000")` overrides the ports in `launchSettings.json`. The frontend hardcodes `http://localhost:8000`, and CORS allows any origin.
  - EF Core and Npgsql (PostgreSQL) packages are referenced but not used yet.
- **`backend/TravelTime.PathFinding`**: a class library with `RoadGraph` (a list of one-way `Segment`s whose weight is historical travel time in seconds) and `RoutePlanner.ShortestPath` (Dijkstra, returns segment ids plus total weight). It is **not referenced by the API project yet**. It defines its own `Route` record, which clashes with `Route` in `Program.cs` once the two are wired together.
- **`backend/TravelTime.PathFinding.Tests`**: xUnit tests. Test names follow `Method_ShouldX_WhenY`, and tests use Arrange/Act/Assert sections.
- **`ml/`**: the Python side (pandas, numpy, scikit-learn). `train.py`, `predict.py` and `preprocessing.py` are still empty placeholders.
- `docker-compose.yml` is empty.

## Conventions

- Public types in `TravelTime.PathFinding` carry English XML doc comments (`/// <summary>`). Keep adding these for new public APIs there.
- `App.svelte` currently uses Svelte 4-style syntax (`on:click`, plain `let` reactivity) while `main.ts` uses Svelte 5 `mount`. Svelte 5 accepts both, so don't mix styles further within one component.

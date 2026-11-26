// Mock-backend til travel time prediction (ASP.NET Core minimal API).
//
// Brugeren sætter origin- og destination-pins på kortet. Hver pin snappes til det
// nærmeste punkt på vejnettet (RoadNetwork.cs), og /travel-time får koordinaterne.
//
// To "services" er stadig mocks i MockServices nederst:
//   1. FindRoute() -> erstattes senere af pathfinding/map matching-gruppens API
//   2. Predict()   -> erstattes senere af jeres rigtige ML-model
// Vejnettet selv er også mock indtil videre (RoadNetwork.CreateMock()).
//
// Start:  dotnet run
// Test:   http://localhost:8000/roads
//         http://localhost:8000/openapi/v1.json  (API-beskrivelse)

using System.Text.Json;

var builder = WebApplication.CreateBuilder(args);
builder.WebHost.UseUrls("http://localhost:8000");

// OpenAPI-beskrivelse af API'et (fra jeres skabelon)
builder.Services.AddOpenApi();

// JSON med snake_case (travel_time_seconds, departure_time), så det matcher frontenden
builder.Services.ConfigureHttpJsonOptions(o =>
    o.SerializerOptions.PropertyNamingPolicy = JsonNamingPolicy.SnakeCaseLower);

// Så Svelte (localhost:5173) må kalde backend (localhost:8000)
builder.Services.AddCors(o => o.AddDefaultPolicy(p =>
    p.AllowAnyOrigin().AllowAnyHeader().AllowAnyMethod()));

// Én fælles instans af vejnettet, som endpoints får "injected" som parameter
builder.Services.AddSingleton(RoadNetwork.CreateMock());

var app = builder.Build();

if (app.Environment.IsDevelopment())
{
    app.MapOpenApi();
}

app.UseCors();

app.MapGet("/health", () => new { Status = "ok" });

// Faste steder, som frontenden viser som genveje ved siden af kortet
app.MapGet("/places", () => MockServices.Places);

// Hele vejnettet, så kortet kan tegne de blå linjer
app.MapGet("/roads", (RoadNetwork network) => network.Roads);

// Nærmeste punkt på vejnettet, fx /snap?lat=39.91&lon=116.40
app.MapGet("/snap", (double lat, double lon, RoadNetwork network) =>
    network.Snap(new Coordinate(lat, lon)));

app.MapPost("/travel-time", (TravelRequest req) =>
{
    if (req.Origin is null || req.Destination is null)
        return Results.BadRequest(new { Error = "origin og destination skal angives som { lat, lon }" });

    var route = MockServices.FindRoute(req.Origin, req.Destination);
    var seconds = MockServices.Predict(route, req.DepartureTime);

    return Results.Ok(new TravelResponse(
        TravelTimeSeconds: (int)Math.Round(seconds),
        DistanceKm: Math.Round(route.DistanceKm, 2),
        Route: route.Points));
});

app.Run();


// ---------- Datatyper (API-kontrakten) ----------
record TravelRequest(Coordinate Origin, Coordinate Destination, DateTime DepartureTime);
record TravelResponse(int TravelTimeSeconds, double DistanceKm, List<Coordinate> Route);
record Coordinate(double Lat, double Lon);
record Place(string Name, Coordinate Location);
record Route(List<Coordinate> Points, double DistanceKm);


static class MockServices
{
    // ---------- Faste steder i Beijing (genveje i UI'et) ----------
    public static readonly List<Place> Places =
    [
        new("Tiananmen Square", new(39.9055, 116.3976)),
        new("Peking University", new(39.9869, 116.3059)),
        new("Tsinghua University", new(39.9997, 116.3264)),
        new("Olympic Park", new(39.9929, 116.3965)),
        new("Sanlitun", new(39.9334, 116.4547)),
        new("Beijing West Railway Station", new(39.8949, 116.3220)),
        new("Beijing Capital Airport", new(40.0799, 116.6031)),
    ];

    // ---------- 1. Mock pathfinding: lige linje + omvejsfaktor ----------
    public static Route FindRoute(Coordinate start, Coordinate end, int steps = 10)
    {
        var points = Enumerable.Range(0, steps + 1)
            .Select(i => new Coordinate(
                start.Lat + (end.Lat - start.Lat) * i / steps,
                start.Lon + (end.Lon - start.Lon) * i / steps))
            .ToList();
        var distanceKm = Geo.HaversineKm(start, end) * 1.3; // veje er ikke snorlige
        return new Route(points, distanceKm);
    }

    // ---------- 2. Mock ML-model: afstand / hastighed, langsommere i myldretid ----------
    public static double Predict(Route route, DateTime departure)
    {
        bool rushHour = departure.Hour is 7 or 8 or 17 or 18;
        double speedKmh = rushHour ? 18 : 30;
        return route.DistanceKm / speedKmh * 3600; // sekunder
    }
}

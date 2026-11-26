// Mock-backend til travel time prediction (ASP.NET Core minimal API).
//
// Tre "services" er her bare metoder i MockServices nederst:
//   1. Geocode()   -> erstattes senere af den rigtige geocoding/adresse-service
//   2. FindRoute() -> erstattes senere af pathfinding/map matching-gruppens API
//   3. Predict()   -> erstattes senere af jeres rigtige ML-model
//
// Start:  dotnet run
// Test:   http://localhost:8000/places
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

var app = builder.Build();

if (app.Environment.IsDevelopment())
{
    app.MapOpenApi();
}

app.UseCors();

app.MapGet("/health", () => new { Status = "ok" });

app.MapGet("/places", () => MockServices.Places.Keys);

app.MapPost("/travel-time", (TravelRequest req) =>
{
    var start = MockServices.Geocode(req.Origin);
    var end = MockServices.Geocode(req.Destination);
    if (start is null || end is null)
        return Results.NotFound(new { Error = "Ukendt sted" });

    var route = MockServices.FindRoute(start, end);
    var seconds = MockServices.Predict(route, req.DepartureTime);

    return Results.Ok(new TravelResponse(
        TravelTimeSeconds: (int)Math.Round(seconds),
        DistanceKm: Math.Round(route.DistanceKm, 2),
        Route: route.Points));
});

app.Run();


// ---------- Datatyper (API-kontrakten) ----------
record TravelRequest(string Origin, string Destination, DateTime DepartureTime);
record TravelResponse(int TravelTimeSeconds, double DistanceKm, List<Coordinate> Route);
record Coordinate(double Lat, double Lon);
record Route(List<Coordinate> Points, double DistanceKm);


static class MockServices
{
    // ---------- 1. Mock geocoding: et par faste steder i Beijing ----------
    public static readonly Dictionary<string, Coordinate> Places = new()
    {
        ["Tiananmen Square"] = new(39.9055, 116.3976),
        ["Peking University"] = new(39.9869, 116.3059),
        ["Tsinghua University"] = new(39.9997, 116.3264),
        ["Olympic Park"] = new(39.9929, 116.3965),
        ["Sanlitun"] = new(39.9334, 116.4547),
        ["Beijing West Railway Station"] = new(39.8949, 116.3220),
        ["Beijing Capital Airport"] = new(40.0799, 116.6031),
    };

    public static Coordinate? Geocode(string name) =>
        Places.TryGetValue(name, out var c) ? c : null;

    // ---------- 2. Mock pathfinding: lige linje + omvejsfaktor ----------
    public static Route FindRoute(Coordinate start, Coordinate end, int steps = 10)
    {
        var points = Enumerable.Range(0, steps + 1)
            .Select(i => new Coordinate(
                start.Lat + (end.Lat - start.Lat) * i / steps,
                start.Lon + (end.Lon - start.Lon) * i / steps))
            .ToList();
        var distanceKm = HaversineKm(start, end) * 1.3; // veje er ikke snorlige
        return new Route(points, distanceKm);
    }

    // ---------- 3. Mock ML-model: afstand / hastighed, langsommere i myldretid ----------
    public static double Predict(Route route, DateTime departure)
    {
        bool rushHour = departure.Hour is 7 or 8 or 17 or 18;
        double speedKmh = rushHour ? 18 : 30;
        return route.DistanceKm / speedKmh * 3600; // sekunder
    }

    static double HaversineKm(Coordinate a, Coordinate b)
    {
        double ToRad(double d) => d * Math.PI / 180;
        double dLat = ToRad(b.Lat - a.Lat), dLon = ToRad(b.Lon - a.Lon);
        double h = Math.Pow(Math.Sin(dLat / 2), 2)
                 + Math.Cos(ToRad(a.Lat)) * Math.Cos(ToRad(b.Lat)) * Math.Pow(Math.Sin(dLon / 2), 2);
        return 2 * 6371 * Math.Asin(Math.Sqrt(h));
    }
}
using System.Globalization;
using System.Text.Json;
using Npgsql;
using TravelTime.PathFinding;

var builder = WebApplication.CreateBuilder(args);
builder.WebHost.UseUrls("http://localhost:8000");

builder.Services.AddOpenApi();

// Match the JSON field names expected by the frontend.
builder.Services.ConfigureHttpJsonOptions(options =>
    options.SerializerOptions.PropertyNamingPolicy = JsonNamingPolicy.SnakeCaseLower);

builder.Services.AddCors(options => options.AddDefaultPolicy(policy =>
    policy.AllowAnyOrigin().AllowAnyHeader().AllowAnyMethod()));

// The frontend still uses mock roads, snapping and prediction.
builder.Services.AddSingleton(RoadNetwork.CreateMock());

var routingConnectionString = builder.Configuration["ROUTING_CONNECTION_STRING"];
var routingFallbackSpeed = builder.Configuration["ROUTING_FALLBACK_SPEED_KMH"];
RoadGraphLoadResult? loadedRoadGraph = null;

// Routing is enabled when database settings are supplied. Both values are required.
if (!string.IsNullOrWhiteSpace(routingConnectionString) || !string.IsNullOrWhiteSpace(routingFallbackSpeed))
{
    if (string.IsNullOrWhiteSpace(routingConnectionString))
        throw new InvalidOperationException("Set ROUTING_CONNECTION_STRING to enable routing.");

    if (!double.TryParse(routingFallbackSpeed, NumberStyles.Float, CultureInfo.InvariantCulture, out var fallbackSpeedKmh)
        || !double.IsFinite(fallbackSpeedKmh) || fallbackSpeedKmh <= 0)
        throw new InvalidOperationException("Set ROUTING_FALLBACK_SPEED_KMH to a finite number greater than zero.");

    await using var dataSource = NpgsqlDataSource.Create(routingConnectionString);
    await using var connection = await dataSource.OpenConnectionAsync();
    loadedRoadGraph = await PostgresRoadGraphLoader.LoadAsync(connection, fallbackSpeedKmh);

    // Every request receives this same graph. Finish loading before accepting requests.
    builder.Services.AddSingleton(loadedRoadGraph.Graph);
}

var app = builder.Build();

if (loadedRoadGraph is not null)
    app.Logger.LogInformation(
        "Road graph loaded once: {Nodes} nodes, {Segments} segments ({Historical} historical, {Fallback} fallback).",
        loadedRoadGraph.Graph.NodeCoordinates.Count, loadedRoadGraph.Graph.Segments.Count,
        loadedRoadGraph.HistoricalSegments, loadedRoadGraph.FallbackSegments);

// Configure the HTTP request pipeline.
if (app.Environment.IsDevelopment())
{
    app.MapOpenApi();
}

app.UseCors();

app.MapGet("/health", () => new { Status = "ok" });

app.MapGet("/places", () => MockServices.Places);

app.MapGet("/roads", (RoadNetwork network) => network.Roads);

app.MapGet("/snap", (double lat, double lon, RoadNetwork network) =>
    network.Snap(new Coordinate(lat, lon)));

app.MapPost("/travel-time", IResult (TravelRequest request) =>
{
    if (request.Origin is null || request.Destination is null)
        return TypedResults.BadRequest(new { Error = "origin og destination skal angives som { lat, lon }" });

    var route = MockServices.FindRoute(request.Origin, request.Destination);
    var seconds = MockServices.Predict(route, request.DepartureTime);

    return TypedResults.Ok(new TravelResponse(
        TravelTimeSeconds: (int)Math.Round(seconds),
        DistanceKm: Math.Round(route.DistanceKm, 2),
        Route: route.Points));
})
.Produces<TravelResponse>()
.Produces(StatusCodes.Status400BadRequest);

var summaries = new[]
{
    "Freezing", "Bracing", "Chilly", "Cool", "Mild", "Warm", "Balmy", "Hot", "Sweltering", "Scorching"
};

app.MapGet("/weatherforecast", () =>
{
    var forecast =  Enumerable.Range(1, 5).Select(index =>
        new WeatherForecast
        (
            DateOnly.FromDateTime(DateTime.Now.AddDays(index)),
            Random.Shared.Next(-20, 55),
            summaries[Random.Shared.Next(summaries.Length)]
        ))
        .ToArray();
    return forecast;
})
.WithName("GetWeatherForecast");

app.Run();

record WeatherForecast(DateOnly Date, int TemperatureC, string? Summary)
{
    public int TemperatureF => 32 + (int)(TemperatureC / 0.5556);
}

sealed record TravelRequest(Coordinate Origin, Coordinate Destination, DateTime DepartureTime);
sealed record TravelResponse(int TravelTimeSeconds, double DistanceKm, List<Coordinate> Route);
sealed record Coordinate(double Lat, double Lon);
sealed record Place(string Name, Coordinate Location);

// Keep the mock's coordinates separate from the routing library's segment-based Route.
sealed record MockRoute(List<Coordinate> Points, double DistanceKm);

static class MockServices
{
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

    // Temporary straight-line route with an estimated detour factor.
    public static MockRoute FindRoute(Coordinate start, Coordinate destination, int steps = 10)
    {
        var points = Enumerable.Range(0, steps + 1)
            .Select(i => new Coordinate(
                start.Lat + (destination.Lat - start.Lat) * i / steps,
                start.Lon + (destination.Lon - start.Lon) * i / steps))
            .ToList();

        var distanceKm = Geo.HaversineKm(start, destination) * 1.3;
        return new MockRoute(points, distanceKm);
    }

    // Temporary prediction until the ML model is connected.
    public static double Predict(MockRoute route, DateTime departure)
    {
        var rushHour = departure.Hour is 7 or 8 or 17 or 18;
        var speedKmh = rushHour ? 18 : 30;
        return route.DistanceKm / speedKmh * 3600;
    }
}

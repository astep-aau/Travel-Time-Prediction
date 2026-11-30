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

    // Segment geometry and names, so pins snap to real roads and routes follow their curves.
    builder.Services.AddSingleton<IRoadNetwork>(await OsmRoadNetwork.LoadAsync(connection, loadedRoadGraph.Graph));
}
else
{
    // No database: the frontend gets the 10 mock roads, straight-line routes and mock prediction.
    builder.Services.AddSingleton<IRoadNetwork>(RoadNetwork.CreateMock());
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

app.MapGet("/roads", (IRoadNetwork network) => network.Roads);

app.MapGet("/snap", IResult (double lat, double lon, IRoadNetwork network) =>
    network.Snap(new Coordinate(lat, lon)) is { } snapped
        ? TypedResults.Ok(snapped)
        : TypedResults.NotFound(new { Error = "No road within 1 km of this point." }))
.Produces<SnapResult>()
.Produces(StatusCodes.Status404NotFound);

app.MapPost("/travel-time", IResult (TravelRequest request, IRoadNetwork network) =>
{
    if (request.Origin is null || request.Destination is null)
        return TypedResults.BadRequest(new { Error = "origin og destination skal angives som { lat, lon }" });

    var estimate = network.FindRoute(request.Origin, request.Destination, request.DepartureTime);
    if (estimate is null)
        return TypedResults.UnprocessableEntity(new { Error = "No route found between these two points." });

    return TypedResults.Ok(new TravelResponse(
        TravelTimeSeconds: (int)Math.Round(estimate.TravelTimeSeconds),
        DistanceKm: Math.Round(estimate.DistanceKm, 2),
        Route: estimate.Points));
})
.Produces<TravelResponse>()
.Produces(StatusCodes.Status400BadRequest)
.Produces(StatusCodes.Status422UnprocessableEntity);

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

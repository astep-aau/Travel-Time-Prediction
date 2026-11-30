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

if (string.IsNullOrWhiteSpace(routingConnectionString))
    throw new InvalidOperationException("Set ROUTING_CONNECTION_STRING to connect to the road network database.");

if (!double.TryParse(routingFallbackSpeed, NumberStyles.Float, CultureInfo.InvariantCulture, out var fallbackSpeedKmh)
    || !double.IsFinite(fallbackSpeedKmh) || fallbackSpeedKmh <= 0)
    throw new InvalidOperationException("Set ROUTING_FALLBACK_SPEED_KMH to a finite number greater than zero.");

RoadGraphLoadResult loadedRoadGraph;
await using (var dataSource = NpgsqlDataSource.Create(routingConnectionString))
await using (var connection = await dataSource.OpenConnectionAsync())
{
    loadedRoadGraph = await PostgresRoadGraphLoader.LoadAsync(connection, fallbackSpeedKmh);

    // Segment geometry and names, so pins snap to real roads and routes follow their curves.
    builder.Services.AddSingleton<IRoadNetwork>(await OsmRoadNetwork.LoadAsync(connection, loadedRoadGraph.Graph));
}

var app = builder.Build();

app.Logger.LogInformation(
    "Road graph loaded once: {Nodes} nodes, {Segments} segments ({Historical} historical, {Fallback} fallback).",
    loadedRoadGraph.Graph.NodeCount, loadedRoadGraph.Graph.Segments.Count,
    loadedRoadGraph.HistoricalSegments, loadedRoadGraph.FallbackSegments);

// Configure the HTTP request pipeline.
if (app.Environment.IsDevelopment())
{
    app.MapOpenApi();
}

app.UseCors();

app.MapGet("/health", () => new { Status = "ok" });

app.MapGet("/places", () => KnownPlaces.All);

app.MapGet("/roads", (IRoadNetwork network) => network.Roads);

app.MapGet("/snap", IResult (double lat, double lon, IRoadNetwork network) =>
{
    var position = new Coordinate(lat, lon);
    if (!position.IsValid())
        return TypedResults.BadRequest(new { Error = "Latitude must be between -90 and 90, and longitude between -180 and 180." });

    return network.Snap(position) is { } snapped
        ? TypedResults.Ok(snapped)
        : TypedResults.NotFound(new { Error = "No road within 1 km of this point." });
})
.Produces<SnapResult>()
.Produces(StatusCodes.Status400BadRequest)
.Produces(StatusCodes.Status404NotFound);

app.MapPost("/travel-time", IResult (TravelRequest request, IRoadNetwork network) =>
{
    if (request.Origin is null || request.Destination is null)
        return TypedResults.BadRequest(new { Error = "origin og destination skal angives som { lat, lon }" });

    if (!request.Origin.IsValid() || !request.Destination.IsValid())
        return TypedResults.BadRequest(new { Error = "Latitude must be between -90 and 90, and longitude between -180 and 180." });

    var estimate = network.FindRoute(request.Origin, request.Destination, request.DepartureTime);
    if (estimate is null)
        return TypedResults.UnprocessableEntity(new { Error = "No route found between these two points." });

    return TypedResults.Ok(new TravelResponse(
        TravelTimeSeconds: (int)Math.Round(estimate.TravelTimeSeconds),
        DistanceKm: Math.Round(estimate.DistanceKm, 2),
        Route: estimate.Points,
        Segments: estimate.Segments));
})
.Produces<TravelResponse>()
.Produces(StatusCodes.Status400BadRequest)
.Produces(StatusCodes.Status422UnprocessableEntity);

app.Run();

sealed record TravelRequest(Coordinate Origin, Coordinate Destination, DateTime DepartureTime);
sealed record TravelResponse(int TravelTimeSeconds, double DistanceKm, List<Coordinate> Route,
    IReadOnlyList<RouteSegment> Segments);
sealed record Coordinate(double Lat, double Lon)
{
    public bool IsValid() => Lat is >= -90 and <= 90 && Lon is >= -180 and <= 180;
}
sealed record Place(string Name, Coordinate Location);

static class KnownPlaces
{
    public static readonly List<Place> All =
    [
        new("Tiananmen Square", new(39.9055, 116.3976)),
        new("Peking University", new(39.9869, 116.3059)),
        new("Tsinghua University", new(39.9997, 116.3264)),
        new("Olympic Park", new(39.9929, 116.3965)),
        new("Sanlitun", new(39.9334, 116.4547)),
        new("Beijing West Railway Station", new(39.8949, 116.3220)),
        new("Beijing Capital Airport", new(40.0799, 116.6031)),
    ];
}

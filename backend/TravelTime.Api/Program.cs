using System.Globalization;
using Npgsql;
using TravelTime.PathFinding;

var builder = WebApplication.CreateBuilder(args);

// Add services to the container.
// Learn more about configuring OpenAPI at https://aka.ms/aspnet/openapi
builder.Services.AddOpenApi();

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

app.UseHttpsRedirection();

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

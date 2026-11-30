using Npgsql;

namespace TravelTime.PathFinding.Tests;

public class PostgresRoadGraphLoaderTests
{
    [Theory]
    [InlineData(0)]
    [InlineData(-1)]
    [InlineData(double.NaN)]
    [InlineData(double.PositiveInfinity)]
    public async Task LoadAsync_ShouldRejectInvalidFallbackSpeed(double speedKmh)
    {
        // Arrange
        await using var connection = new NpgsqlConnection();

        // Act and assert
        await Assert.ThrowsAsync<ArgumentOutOfRangeException>(() =>
            PostgresRoadGraphLoader.LoadAsync(connection, speedKmh));
    }

    [Fact]
    public async Task LoadAsync_ShouldRejectNullConnection()
    {
        // Act and assert
        await Assert.ThrowsAsync<ArgumentNullException>(() => PostgresRoadGraphLoader.LoadAsync(null!, 36));
    }

    [PostgresFact]
    [Trait("Category", "Database")]
    public async Task LoadAsync_ShouldUseValidTrainingDurationsAndFallbackForUnobservedSegments()
    {
        // Arrange
        await using var connection = await OpenFixtureAsync();

        // Act
        var result = await PostgresRoadGraphLoader.LoadAsync(connection, 36);

        // Assert
        Assert.Equal(2, result.HistoricalSegments);
        Assert.Equal(3, result.FallbackSegments);
        Assert.Equal(20, result.Graph.Segments.Single(segment => segment.Id == "10").Weight);
        Assert.Equal(2, result.Graph.Segments.Single(segment => segment.Id == "11").Weight);
        Assert.Equal(30, result.Graph.Segments.Single(segment => segment.Id == "12").Weight);
        Assert.Equal(new GeoCoordinate(39.920, 116.300), result.Graph.NodeCoordinates["1"]);
    }

    [PostgresFact]
    [Trait("Category", "Database")]
    public async Task LoadAsync_ShouldPreserveDirectedAndParallelSegmentIds()
    {
        // Arrange
        await using var connection = await OpenFixtureAsync();

        // Act
        var result = await PostgresRoadGraphLoader.LoadAsync(connection, 36);
        var reverseRoute = RoutePlanner.ShortestPath(result.Graph, "2", "1");
        var unreachableRoute = RoutePlanner.ShortestPath(result.Graph, "3", "1");

        // Assert
        Assert.Equal(new[] { "10", "11", "12", "13", "14" }, result.Graph.Segments.Select(segment => segment.Id).Order());
        Assert.NotNull(reverseRoute);
        Assert.Equal(new[] { "13" }, reverseRoute.SegmentIds);
        Assert.Null(unreachableRoute);
    }

    [PostgresFact]
    [Trait("Category", "Database")]
    public async Task LoadedGraph_ShouldSnapCoordinatesAndReturnOrderedRoute()
    {
        // Arrange
        await using var connection = await OpenFixtureAsync();
        var result = await PostgresRoadGraphLoader.LoadAsync(connection, 36);

        // Act
        var start = NodeSnapper.FindNearest(result.Graph, new GeoCoordinate(39.920, 116.300), NodeRole.Start, 250);
        var destination = NodeSnapper.FindNearest(result.Graph, new GeoCoordinate(39.920, 116.3015), NodeRole.Destination, 250);

        // Assert
        Assert.NotNull(start);
        Assert.NotNull(destination);
        var route = RoutePlanner.ShortestPath(result.Graph, start.NodeId, destination.NodeId);
        Assert.NotNull(route);
        Assert.Equal(new[] { "10", "11" }, route.SegmentIds);
        Assert.Equal(22, route.TotalWeight);
    }

    [PostgresFact]
    [Trait("Category", "Database")]
    public async Task LoadAsync_ShouldRejectSegmentWithMissingEndpoint()
    {
        // Arrange
        await using var connection = await OpenFixtureAsync();
        await using var command = new NpgsqlCommand("INSERT INTO osm_edges VALUES (15, 1, 999, 100)", connection);
        await command.ExecuteNonQueryAsync();

        // Act and assert
        await Assert.ThrowsAsync<InvalidDataException>(() => PostgresRoadGraphLoader.LoadAsync(connection, 36));
    }

    [PostgresFact]
    [Trait("Category", "Database")]
    public async Task LoadAsync_ShouldRejectInvalidLengthWhenFallbackIsNeeded()
    {
        // Arrange
        await using var connection = await OpenFixtureAsync();
        await using var command = new NpgsqlCommand("UPDATE osm_edges SET length = 0 WHERE fid = 12", connection);
        await command.ExecuteNonQueryAsync();

        // Act and assert
        await Assert.ThrowsAsync<InvalidDataException>(() => PostgresRoadGraphLoader.LoadAsync(connection, 36));
    }

    private static async Task<NpgsqlConnection> OpenFixtureAsync()
    {
        // Temporary tables belong to this connection and never replace the shared dataset.
        var settings = new NpgsqlConnectionStringBuilder(Environment.GetEnvironmentVariable("ROUTING_TEST_CONNECTION_STRING"))
        {
            Pooling = false
        };
        var connection = new NpgsqlConnection(settings.ConnectionString);
        try
        {
            await connection.OpenAsync();
            await using var command = new NpgsqlCommand("""
                CREATE TEMP TABLE osm_nodes (osmid bigint, geometry geometry(Point, 4326));
                CREATE TEMP TABLE osm_edges (fid bigint, u bigint, v bigint, length double precision);
                CREATE TEMP TABLE trajectories (dataset text, road_points jsonb);

                INSERT INTO osm_nodes VALUES
                    (1, ST_SetSRID(ST_MakePoint(116.300, 39.920), 4326)),
                    (2, ST_SetSRID(ST_MakePoint(116.301, 39.920), 4326)),
                    (3, ST_SetSRID(ST_MakePoint(116.3015, 39.920), 4326)),
                    (4, ST_SetSRID(ST_MakePoint(116.310, 39.930), 4326));
                INSERT INTO osm_edges VALUES
                    (10, 1, 2, 100), (11, 2, 3, 50), (12, 1, 3, 300),
                    (13, 2, 1, 100), (14, 1, 2, 400);
                INSERT INTO trajectories VALUES
                    ('traj_train_100', '[[10,1000,5,10],[11,1010,5,2],[10,1012,5,0],[10,1012,5,-1],[10,1012,5,"invalid"],[10,1012,5,null]]'),
                    ('traj_train_100', '[[10,2000,5,30]]'),
                    ('traj_train_20', '[[10,1000,5,1000]]'),
                    ('traj_valid', '[[10,3000,5,900]]'),
                    ('traj_test', '[[11,3000,5,900]]');
                """, connection);
            await command.ExecuteNonQueryAsync();
            return connection;
        }
        catch
        {
            await connection.DisposeAsync();
            throw;
        }
    }
}

public sealed class PostgresFactAttribute : FactAttribute
{
    public PostgresFactAttribute()
    {
        if (string.IsNullOrWhiteSpace(Environment.GetEnvironmentVariable("ROUTING_TEST_CONNECTION_STRING")))
            Skip = "Set ROUTING_TEST_CONNECTION_STRING to run PostgreSQL integration tests.";
    }
}

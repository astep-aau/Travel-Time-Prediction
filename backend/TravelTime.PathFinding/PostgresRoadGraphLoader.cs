using System.Data;
using Npgsql;

namespace TravelTime.PathFinding;

public record RoadGraphLoadResult(RoadGraph Graph, int HistoricalSegments, int FallbackSegments);

public static class PostgresRoadGraphLoader
{
    public static async Task<RoadGraphLoadResult> LoadAsync(
        NpgsqlConnection connection, double fallbackSpeedKmh, CancellationToken cancellationToken = default)
    {
        ArgumentNullException.ThrowIfNull(connection);

        var fallbackSpeedMetersPerSecond = fallbackSpeedKmh / 3.6;
        if (!double.IsFinite(fallbackSpeedKmh) || fallbackSpeedMetersPerSecond <= 0)
            throw new ArgumentOutOfRangeException(nameof(fallbackSpeedKmh), "Fallback speed must be finite and greater than zero.");

        if (connection.State != ConnectionState.Open)
            throw new ArgumentException("The database connection must be open.", nameof(connection));

        // Read nodes and segments from the same snapshot, without changing the database.
        await using var transaction = await connection.BeginTransactionAsync(IsolationLevel.RepeatableRead, cancellationToken);
        await using (var command = new NpgsqlCommand("SET TRANSACTION READ ONLY", connection, transaction))
            await command.ExecuteNonQueryAsync(cancellationToken);

        var graph = new RoadGraph();

        await using (var command = new NpgsqlCommand("SELECT osmid::text, ST_Y(geometry), ST_X(geometry) FROM osm_nodes", connection, transaction))
        await using (var reader = await command.ExecuteReaderAsync(cancellationToken))
        {
            while (await reader.ReadAsync(cancellationToken))
            {
                var id = reader.GetString(0);
                if (reader.IsDBNull(1) || reader.IsDBNull(2))
                    throw new InvalidDataException($"Node '{id}' has no coordinates.");

                graph.AddNode(id, new GeoCoordinate(reader.GetDouble(1), reader.GetDouble(2)));
            }
        }

        if (graph.NodeCoordinates.Count == 0)
            throw new InvalidDataException("The database contains no road nodes. Check the aSTEP import.");

        var historicalSegments = 0;
        var fallbackSegments = 0;

        // road_points: [segment ID, entry timestamp, speed in m/s, duration in seconds].
        // Only the full training dataset is used: smaller training files overlap it.
        const string historyQuery = """
            WITH observations AS (
                SELECT p.value->>0 AS segment_id,
                       CASE WHEN jsonb_typeof(p.value->3) = 'number'
                            THEN (p.value->>3)::double precision END AS duration_s
                FROM trajectories t
                CROSS JOIN LATERAL jsonb_array_elements(
                    CASE WHEN jsonb_typeof(t.road_points) = 'array'
                         THEN t.road_points ELSE '[]'::jsonb END
                ) AS p(value)
                WHERE t.dataset = 'traj_train_100'
                  AND jsonb_typeof(p.value->0) = 'number'
            )
            SELECT segment_id, AVG(duration_s)
            FROM observations
            WHERE duration_s > 0 AND duration_s < 'Infinity'::double precision
            GROUP BY segment_id
            """;

        // Read the averages once. A dictionary avoids an expensive database join with poorly estimated JSON data.
        var historicalTimes = new Dictionary<string, double>();
        await using (var command = new NpgsqlCommand(historyQuery, connection, transaction) { CommandTimeout = 300 })
        await using (var reader = await command.ExecuteReaderAsync(cancellationToken))
        {
            while (await reader.ReadAsync(cancellationToken))
                historicalTimes.Add(reader.GetString(0), reader.GetDouble(1));
        }

        const string segmentQuery = "SELECT fid::text, u::text, v::text, length FROM osm_edges ORDER BY fid";
        await using (var command = new NpgsqlCommand(segmentQuery, connection, transaction) { CommandTimeout = 300 })
        await using (var reader = await command.ExecuteReaderAsync(cancellationToken))
        {
            while (await reader.ReadAsync(cancellationToken))
            {
                var id = reader.GetString(0);
                var from = reader.GetString(1);
                var to = reader.GetString(2);
                if (!graph.ContainsNode(from) || !graph.ContainsNode(to))
                    throw new InvalidDataException($"Segment '{id}' references a missing node.");

                if (historicalTimes.TryGetValue(id, out var seconds))
                {
                    historicalSegments++;
                }
                else
                {
                    if (reader.IsDBNull(3))
                        throw new InvalidDataException($"Segment '{id}' needs fallback but has no length.");

                    var lengthMeters = reader.GetDouble(3);
                    if (!double.IsFinite(lengthMeters) || lengthMeters <= 0)
                        throw new InvalidDataException($"Segment '{id}' needs fallback but has an invalid length.");

                    seconds = lengthMeters / fallbackSpeedMetersPerSecond;
                    fallbackSegments++;
                }

                if (!double.IsFinite(seconds) || seconds <= 0)
                    throw new InvalidDataException($"Segment '{id}' has an invalid calculated travel time.");

                // Each row already represents a direction. Preserve its fid and do not invent reverse edges.
                graph.AddSegment(id, from, to, seconds);
            }
        }

        if (graph.Segments.Count == 0)
            throw new InvalidDataException("The database contains no road segments. Check the aSTEP import.");

        await transaction.CommitAsync(cancellationToken);
        return new RoadGraphLoadResult(graph, historicalSegments, fallbackSegments);
    }
}

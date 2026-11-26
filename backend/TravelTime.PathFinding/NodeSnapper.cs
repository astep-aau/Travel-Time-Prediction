namespace TravelTime.PathFinding;

public enum NodeRole
{
    Start,
    Destination
}

public record SnappedNode(string NodeId, GeoCoordinate Position, double DistanceMeters);

public static class NodeSnapper
{
    public static SnappedNode? FindNearest(RoadGraph graph, GeoCoordinate position, NodeRole role, double maxDistanceMeters)
    {
        ArgumentNullException.ThrowIfNull(graph);

        if (role != NodeRole.Start && role != NodeRole.Destination)
            throw new ArgumentOutOfRangeException(nameof(role), "The node role must be Start or Destination.");

        if (!double.IsFinite(maxDistanceMeters) || maxDistanceMeters <= 0)
            throw new ArgumentOutOfRangeException(nameof(maxDistanceMeters), "Maximum distance must be finite and greater than zero.");

        // A route must be able to leave its start node and enter its destination node.
        var eligibleNodeIds = graph.Segments
            .Select(segment => role == NodeRole.Start ? segment.From : segment.To)
            .ToHashSet();

        SnappedNode? nearest = null;

        foreach (var (nodeId, nodePosition) in graph.NodeCoordinates)
        {
            if (!eligibleNodeIds.Contains(nodeId))
                continue;

            var distance = CalculateDistanceMeters(position, nodePosition);
            if (distance > maxDistanceMeters)
                continue;

            // Equal distances use the node ID so insertion order does not affect the result.
            if (nearest is null || distance < nearest.DistanceMeters
                || (distance == nearest.DistanceMeters && string.CompareOrdinal(nodeId, nearest.NodeId) < 0))
            {
                nearest = new SnappedNode(nodeId, nodePosition, distance);
            }
        }

        return nearest;
    }

    private static double CalculateDistanceMeters(GeoCoordinate from, GeoCoordinate to)
    {
        const double earthRadiusMeters = 6_371_000;
        const double degreesToRadians = Math.PI / 180;

        var fromLatitudeRadians = from.Latitude * degreesToRadians;
        var toLatitudeRadians = to.Latitude * degreesToRadians;
        var latitudeDifference = (to.Latitude - from.Latitude) * degreesToRadians;
        var longitudeDifference = (to.Longitude - from.Longitude) * degreesToRadians;

        // The Haversine formula estimates straight-line distance along the Earth's surface.
        var latitudeSine = Math.Sin(latitudeDifference / 2);
        var longitudeSine = Math.Sin(longitudeDifference / 2);
        var haversine = latitudeSine * latitudeSine
            + Math.Cos(fromLatitudeRadians) * Math.Cos(toLatitudeRadians) * longitudeSine * longitudeSine;

        // Rounding can otherwise put the value just outside the valid range for Asin.
        haversine = Math.Clamp(haversine, 0, 1);

        return 2 * earthRadiusMeters * Math.Asin(Math.Sqrt(haversine));
    }
}

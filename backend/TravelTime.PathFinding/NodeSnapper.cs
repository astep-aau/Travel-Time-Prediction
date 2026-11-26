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

            var distance = position.DistanceTo(nodePosition);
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
}

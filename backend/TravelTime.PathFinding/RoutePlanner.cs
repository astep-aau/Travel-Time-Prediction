namespace TravelTime.PathFinding;

public static class RoutePlanner
{
    // Uses Dijkstra's algorithm to minimise total travel time.
    public static Route? ShortestPath(RoadGraph graph, string start, string destination)
    {
        ArgumentNullException.ThrowIfNull(graph);

        if (!graph.ContainsNode(start))
            throw new ArgumentException("The start node does not exist in the graph.", nameof(start));

        if (!graph.ContainsNode(destination))
            throw new ArgumentException("The destination node does not exist in the graph.", nameof(destination));

        var cost = new Dictionary<string, double> { [start] = 0 };
        var cameFrom = new Dictionary<string, Segment>();
        var queue = new PriorityQueue<string, double>();

        queue.Enqueue(start, 0);

        while (queue.TryDequeue(out var node, out var queuedCost))
        {
            // A cheaper entry may have been queued after this one.
            if (queuedCost > cost[node])
                continue;

            if (node == destination)
                break;

            // Segments are directed, so only follow edges leaving this node.
            foreach (var segment in graph.GetOutgoingSegments(node))
            {
                var newCost = cost[node] + segment.Weight;

                if (!cost.TryGetValue(segment.To, out var knownCost) || newCost < knownCost)
                {
                    cost[segment.To] = newCost;
                    cameFrom[segment.To] = segment;
                    queue.Enqueue(segment.To, newCost);
                }
            }
        }

        // An unreachable destination has no route to reconstruct.
        if (!cost.TryGetValue(destination, out var totalWeight))
            return null;

        // Walk backwards through the selected segments, then reverse their order.
        var segmentIds = new List<string>();
        var current = destination;

        while (current != start)
        {
            var segment = cameFrom[current];
            segmentIds.Add(segment.Id);
            current = segment.From;
        }

        segmentIds.Reverse();

        return new Route(segmentIds, totalWeight);
    }
}

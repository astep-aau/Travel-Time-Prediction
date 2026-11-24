namespace TravelTime.PathFinding;
/// <summary>
/// Plans routes through a road network by finding the route with the lowest total travel time.
/// </summary>
/// <remarks>
/// Currently implemented with Dijkstra's algorithm.
/// </remarks>
public static class RoutePlanner
{
    /// <summary>
    /// Finds the route with the lowest total weight from start to goal.
    /// </summary>
    /// <param name="graph">The road network to search.</param>
    /// <param name="start">The node the route starts at.</param>
    /// <param name="goal">The node the route ends at.</param>
    /// <returns>
    /// The segment ids in travel order and their total weight.
    /// An empty route with weight 0 if start equals goal.
    /// </returns>
    public static Route ShortestPath(RoadGraph graph, string start, string goal)
    {
        var cost = new Dictionary<string, double> { [start] = 0 };
        var cameFrom = new Dictionary<string, Segment>();
        var queue = new PriorityQueue<string, double>();
        queue.Enqueue(start, 0);

        // Tag hele tiden den billigste knude i køen
        while (queue.TryDequeue(out var node, out _))
        {
            if (node == goal)
                break;

            // Kig på alle segmenter, der går ud fra knuden
            foreach (var segment in graph.Segments.Where(s => s.From == node))
            {
                var newCost = cost[node] + segment.Weight;

                // Ny knude, eller en billigere vej end den kendte? Så opdater
                if (!cost.TryGetValue(segment.To, out var knownCost) || newCost < knownCost)
                {
                    cost[segment.To] = newCost;
                    cameFrom[segment.To] = segment;
                    queue.Enqueue(segment.To, newCost);
                }
            }
        }

        // Følg vejen baglæns fra mål til start
        var segmentIds = new List<string>();
        var current = goal;
        while (current != start)
        {
            var segment = cameFrom[current];
            segmentIds.Add(segment.Id);
            current = segment.From;
        }
        segmentIds.Reverse();

        return new Route(segmentIds, cost[goal]);
    }
}
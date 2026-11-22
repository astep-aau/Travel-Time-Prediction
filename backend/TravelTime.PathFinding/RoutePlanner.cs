namespace TravelTime.PathFinding;

public static class RoutePlanner
{
    public static Route ShortestPath(RoadGraph graph, string start, string goal)
    {
        if (start == goal)
            return new Route([], 0);
        
        var segment = graph.Segments.First(s => s.From == start && s.To == goal);
        return new Route([segment.Id], segment.Weight);
    }
}
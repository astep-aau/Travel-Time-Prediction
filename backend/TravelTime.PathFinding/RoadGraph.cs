namespace TravelTime.PathFinding;

public record Segment(string Id, string From, string To, double Weight);

public class RoadGraph
{
    private readonly List<Segment> _segments = new();

    public IReadOnlyList<Segment> Segments => _segments;

    public void AddNode(string id)
    {
    }

    public void AddSegment(string id, string from, string to, double weight)
    {
        _segments.Add(new Segment(id, from, to, weight));
    }
}
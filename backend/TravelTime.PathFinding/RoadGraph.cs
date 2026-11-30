namespace TravelTime.PathFinding;

// A directed road segment with travel time measured in seconds.
public record Segment(string Id, string From, string To, double Weight);

public class RoadGraph
{
    // A set stores each node ID only once, even when several segments share it.
    private readonly HashSet<string> _nodes = new();
    private readonly List<Segment> _segments = new();
    private readonly HashSet<string> _segmentIds = new();
    private readonly Dictionary<string, List<Segment>> _outgoingSegments = new();
    private readonly Dictionary<string, GeoCoordinate> _nodeCoordinates = new();

    public IReadOnlyList<Segment> Segments => _segments;
    public IReadOnlyDictionary<string, GeoCoordinate> NodeCoordinates => _nodeCoordinates;

    public void AddNode(string id)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(id);

        _nodes.Add(id);
    }

    public void AddNode(string id, GeoCoordinate position)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(id);

        // One node ID must refer to the same position throughout the graph.
        if (_nodeCoordinates.TryGetValue(id, out var existingPosition) && existingPosition != position)
            throw new ArgumentException("The node already has different coordinates.", nameof(position));

        AddNode(id);
        _nodeCoordinates[id] = position;
    }

    public bool ContainsNode(string id)
    {
        return _nodes.Contains(id);
    }

    public IReadOnlyList<Segment> GetOutgoingSegments(string nodeId)
    {
        return _outgoingSegments.TryGetValue(nodeId, out var segments) ? segments : Array.Empty<Segment>();
    }

    public void AddSegment(string id, string from, string to, double weight)
    {
        // Validate all values before changing the graph.
        ArgumentException.ThrowIfNullOrWhiteSpace(id);
        ArgumentException.ThrowIfNullOrWhiteSpace(from);
        ArgumentException.ThrowIfNullOrWhiteSpace(to);

        // Travel times must be positive seconds; NaN and infinity are invalid.
        if (!double.IsFinite(weight) || weight <= 0)
            throw new ArgumentOutOfRangeException(nameof(weight), "Travel time must be finite and greater than zero.");

        // Each ID must identify exactly one segment in the returned route.
        if (_segmentIds.Contains(id))
            throw new ArgumentException("A segment with this ID already exists in the graph.", nameof(id));

        // Register both endpoints so segments can be added without separate node calls.
        AddNode(from);
        AddNode(to);

        var segment = new Segment(id, from, to, weight);
        _segments.Add(segment);
        _segmentIds.Add(id);

        // Index outgoing segments once so routing does not scan the whole road network at every node.
        if (!_outgoingSegments.TryGetValue(from, out var outgoing))
        {
            outgoing = new List<Segment>();
            _outgoingSegments[from] = outgoing;
        }

        outgoing.Add(segment);
    }
}

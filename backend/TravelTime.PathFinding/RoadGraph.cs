namespace TravelTime.PathFinding;
/// <summary>
/// Stores the Id and Weight of a segment between two connected nodes.
/// </summary>
/// <param name="Id">The unique identifier of the segment.</param>
/// <param name="From">Start node for the segment.</param>
/// <param name="To">End node for the segment.</param>
/// <param name="Weight">The historical travel time for driving the segment, in seconds. Must be positive.</param>
public record Segment(string Id, string From, string To, double Weight);
/// <summary>
/// Represents a road network as a set of one-way segments.
/// </summary>
public class RoadGraph
{
    private readonly List<Segment> _segments = new(); // grafens egen liste over segmenter.

    public IReadOnlyList<Segment> Segments => _segments; // lader andre læse listen.

    public void AddNode(string id)
    {
    }
    /// <summary>
    /// Adds a one-way segment to the graph, driveable from 'from' to 'to' only.
    /// </summary>
    /// <param name="id">The unique identifier of the segment.</param>
    /// <param name="from">Start node for the segment.</param>
    /// <param name="to">End node for the segment.</param>
    /// <param name="weight">The historical travel time for driving the segment, in seconds. Must be positive.</param>
    public void AddSegment(string id, string from, string to, double weight)
    {
        _segments.Add(new Segment(id, from, to, weight)); // laver et segment og lægger det i listen.
    }
}
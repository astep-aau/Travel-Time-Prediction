namespace TravelTime.PathFinding;

// Segment IDs in driving order and total travel time in seconds, based on the graph's weights.
public record Route(IReadOnlyList<string> SegmentIds, double TotalWeight);

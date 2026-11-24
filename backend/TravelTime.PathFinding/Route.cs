namespace TravelTime.PathFinding;
/// <summary>
/// Stores the segment Ids and the total weight of a route in the order they are driven.
/// </summary>
/// <param name="SegmentIds">A list of segment Ids.</param>
/// <param name="TotalWeight">The sum of the weights of the segments in the route.</param>
public record Route(IReadOnlyList<string> SegmentIds, double TotalWeight);
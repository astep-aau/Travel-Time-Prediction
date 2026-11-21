namespace TravelTime.PathFinding;

public record Route(IReadOnlyList<string> SegmentIds, double TotalWeight);
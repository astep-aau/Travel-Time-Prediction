// Program.cs registers OsmRoadNetwork at startup using the aSTEP database.

/// <summary>A road network the API can draw, snap pins to and route on.</summary>
interface IRoadNetwork
{
    /// <summary>Roads for the map to draw. May be empty when the network is too large to send.</summary>
    IReadOnlyList<Road> Roads { get; }

    /// <summary>The closest point on a road, or <c>null</c> when no road is near enough.</summary>
    SnapResult? Snap(Coordinate position);

    /// <summary>A route from origin to destination, or <c>null</c> when none exists.</summary>
    TravelEstimate? FindRoute(Coordinate origin, Coordinate destination, DateTime departureTime);
}

/// <summary>A route to draw, with its length and expected travel time.</summary>
record TravelEstimate(List<Coordinate> Points, double DistanceKm, double TravelTimeSeconds,
    IReadOnlyList<RouteSegment> Segments);

// Fractions follow the segment's driving direction: 0 is its start and 1 is its end.
record RouteSegment(string SegmentId, double FromFraction, double ToFraction);

record Road(string Id, string Name, List<Coordinate> Points);

record SnapResult(string RoadId, string RoadName, Coordinate Point, double DistanceM);

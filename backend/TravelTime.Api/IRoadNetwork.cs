// What the endpoints need from a road network. There are two implementations:
// - RoadNetwork (RoadNetwork.cs): 10 hand-made roads, used when no database is configured.
// - OsmRoadNetwork (OsmRoadNetwork.cs): the real Beijing network from the aSTEP database.
// Program.cs registers one of them at startup, so the endpoints don't care which one runs.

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
record TravelEstimate(List<Coordinate> Points, double DistanceKm, double TravelTimeSeconds);

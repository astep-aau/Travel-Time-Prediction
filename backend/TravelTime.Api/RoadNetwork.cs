// The mock road network: a handful of simplified roads around the known places.
// Used when the API runs without a database. With ROUTING_CONNECTION_STRING set,
// Program.cs uses OsmRoadNetwork (the real Beijing network) instead.

/// <summary>A named road drawn as a polyline (the points in driving order).</summary>
record Road(string Id, string Name, List<Coordinate> Points);

/// <summary>The point on the road network closest to a clicked position.</summary>
/// <param name="RoadId">The road the point lies on.</param>
/// <param name="RoadName">Name shown in the origin/destination field.</param>
/// <param name="Point">The snapped position on the road.</param>
/// <param name="DistanceM">Distance in meters from the clicked position to <paramref name="Point"/>.</param>
record SnapResult(string RoadId, string RoadName, Coordinate Point, double DistanceM);

class RoadNetwork(List<Road> roads) : IRoadNetwork
{
    public IReadOnlyList<Road> Roads => roads;

    /// <summary>A straight line with a detour factor, timed by the mock prediction.</summary>
    public TravelEstimate FindRoute(Coordinate origin, Coordinate destination, DateTime departureTime)
    {
        var route = MockServices.FindRoute(origin, destination);
        var seconds = MockServices.Predict(route, departureTime);
        return new TravelEstimate(route.Points, route.DistanceKm, seconds);
    }

    /// <summary>Finds the point on any road that is closest to <paramref name="position"/>.</summary>
    public SnapResult Snap(Coordinate position)
    {
        SnapResult? best = null;

        // Gå alle vejstykker igennem (to naboer i en vejs punktliste) og behold det nærmeste
        foreach (var road in roads)
        {
            for (int i = 0; i < road.Points.Count - 1; i++)
            {
                var candidate = ClosestPointOnSegment(position, road.Points[i], road.Points[i + 1]);
                var distanceM = Geo.HaversineKm(position, candidate) * 1000;

                if (best is null || distanceM < best.DistanceM)
                    best = new SnapResult(road.Id, road.Name, candidate, distanceM);
            }
        }

        return best ?? throw new InvalidOperationException("The road network has no roads.");
    }

    /// <summary>Projects <paramref name="p"/> onto the straight line from a to b, clamped to the ends.</summary>
    static Coordinate ClosestPointOnSegment(Coordinate p, Coordinate a, Coordinate b)
    {
        // Regn i en flad projektion: ved Beijings breddegrad er en længdegrad kortere end
        // en breddegrad, så længdegrader skaleres med cos(breddegrad). Fint på bykort-afstande.
        double k = Math.Cos(p.Lat * Math.PI / 180);
        double dx = (b.Lon - a.Lon) * k, dy = b.Lat - a.Lat;
        double px = (p.Lon - a.Lon) * k, py = p.Lat - a.Lat;

        double lengthSquared = dx * dx + dy * dy;
        // t = hvor langt ad stykket (0 = a, 1 = b) det nærmeste punkt ligger
        double t = lengthSquared == 0 ? 0 : Math.Clamp((px * dx + py * dy) / lengthSquared, 0, 1);

        return new Coordinate(a.Lat + (b.Lat - a.Lat) * t, a.Lon + (b.Lon - a.Lon) * t);
    }

    /// <summary>A few simplified Beijing roads around the mock places. Coordinates are approximate.</summary>
    public static RoadNetwork CreateMock() => new(
    [
        new("r1", "长安街 (Chang'an Avenue)",
            [new(39.9070, 116.3000), new(39.9072, 116.3500), new(39.9075, 116.3976), new(39.9078, 116.4400), new(39.9080, 116.4800)]),
        new("r2", "二环路 (2nd Ring Road)",
            [new(39.9480, 116.3560), new(39.9480, 116.4330), new(39.8710, 116.4330), new(39.8710, 116.3560), new(39.9480, 116.3560)]),
        new("r3", "三环路 (3rd Ring Road)",
            [new(39.9670, 116.3100), new(39.9670, 116.4610), new(39.8580, 116.4610), new(39.8580, 116.3100), new(39.9670, 116.3100)]),
        new("r4", "机场高速 (Airport Expressway)",
            [new(39.9480, 116.4330), new(39.9600, 116.4610), new(39.9900, 116.5050), new(40.0300, 116.5550), new(40.0700, 116.5900), new(40.0799, 116.6031)]),
        new("r5", "中关村大街 (Zhongguancun Street)",
            [new(39.9480, 116.3200), new(39.9670, 116.3170), new(39.9860, 116.3130), new(40.0050, 116.3110)]),
        new("r6", "成府路 (Chengfu Road)",
            [new(39.9925, 116.3030), new(39.9930, 116.3260), new(39.9935, 116.3600), new(39.9930, 116.3965)]),
        new("r7", "北辰路 (Beichen Road)",
            [new(39.9480, 116.3880), new(39.9670, 116.3900), new(39.9929, 116.3930), new(40.0100, 116.3930)]),
        new("r8", "工体北路 (Gongti North Road)",
            [new(39.9334, 116.4330), new(39.9334, 116.4547), new(39.9334, 116.4610)]),
        new("r9", "三里屯路 (Sanlitun Road)",
            [new(39.9200, 116.4547), new(39.9334, 116.4547), new(39.9450, 116.4547)]),
        new("r10", "莲花池东路 (Lianhuachi East Road)",
            [new(39.8960, 116.3000), new(39.8955, 116.3220), new(39.8950, 116.3560)]),
    ]);
}

static class Geo
{
    /// <summary>Great-circle distance between two coordinates, in kilometers.</summary>
    public static double HaversineKm(Coordinate a, Coordinate b)
    {
        double ToRad(double d) => d * Math.PI / 180;
        double dLat = ToRad(b.Lat - a.Lat), dLon = ToRad(b.Lon - a.Lon);
        double h = Math.Pow(Math.Sin(dLat / 2), 2)
                 + Math.Cos(ToRad(a.Lat)) * Math.Cos(ToRad(b.Lat)) * Math.Pow(Math.Sin(dLon / 2), 2);
        return 2 * 6371 * Math.Asin(Math.Sqrt(h));
    }
}

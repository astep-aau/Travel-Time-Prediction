namespace TravelTime.PathFinding;

public readonly record struct GeoCoordinate
{
    // WGS84 latitude and longitude in degrees.
    public double Latitude { get; }
    public double Longitude { get; }

    public GeoCoordinate(double latitude, double longitude)
    {
        if (!double.IsFinite(latitude) || latitude < -90 || latitude > 90)
            throw new ArgumentOutOfRangeException(nameof(latitude), "Latitude must be finite and between -90 and 90 degrees.");

        if (!double.IsFinite(longitude) || longitude < -180 || longitude > 180)
            throw new ArgumentOutOfRangeException(nameof(longitude), "Longitude must be finite and between -180 and 180 degrees.");

        Latitude = latitude;
        Longitude = longitude;
    }

    public double DistanceTo(GeoCoordinate other)
    {
        const double earthRadiusMeters = 6_371_000;
        const double degreesToRadians = Math.PI / 180;

        var latitudeRadians = Latitude * degreesToRadians;
        var otherLatitudeRadians = other.Latitude * degreesToRadians;
        var latitudeDifference = (other.Latitude - Latitude) * degreesToRadians;
        var longitudeDifference = (other.Longitude - Longitude) * degreesToRadians;

        // The Haversine formula estimates straight-line distance along the Earth's surface.
        var latitudeSine = Math.Sin(latitudeDifference / 2);
        var longitudeSine = Math.Sin(longitudeDifference / 2);
        var haversine = latitudeSine * latitudeSine
            + Math.Cos(latitudeRadians) * Math.Cos(otherLatitudeRadians) * longitudeSine * longitudeSine;

        // Rounding can otherwise put the value just outside the valid range for Asin.
        haversine = Math.Clamp(haversine, 0, 1);

        return 2 * earthRadiusMeters * Math.Asin(Math.Sqrt(haversine));
    }
}

namespace TravelTime.PathFinding.Tests;

public class GeoCoordinateTests
{
    [Theory]
    [InlineData(-90, -180)]
    [InlineData(90, 180)]
    public void Constructor_ShouldAcceptCoordinates_WhenWithinValidLimits(double latitude, double longitude)
    {
        // Act
        var coordinate = new GeoCoordinate(latitude, longitude);

        // Assert
        Assert.Equal(latitude, coordinate.Latitude);
        Assert.Equal(longitude, coordinate.Longitude);
    }

    [Theory]
    [InlineData(-91, 0)]
    [InlineData(91, 0)]
    [InlineData(0, -181)]
    [InlineData(0, 181)]
    [InlineData(double.NaN, 0)]
    [InlineData(0, double.NaN)]
    [InlineData(double.PositiveInfinity, 0)]
    [InlineData(0, double.NegativeInfinity)]
    public void Constructor_ShouldThrowArgumentOutOfRangeException_WhenCoordinateIsInvalid(double latitude, double longitude)
    {
        // Act and assert
        Assert.Throws<ArgumentOutOfRangeException>(() => new GeoCoordinate(latitude, longitude));
    }

    [Fact]
    public void DistanceTo_ShouldReturnZero_WhenCoordinatesAreEqual()
    {
        // Arrange
        var coordinate = new GeoCoordinate(39.92, 116.30);

        // Act
        var distance = coordinate.DistanceTo(coordinate);

        // Assert
        Assert.Equal(0, distance);
    }

    [Fact]
    public void DistanceTo_ShouldReturnMetres_WhenPointsAreOneDegreeApartAtEquator()
    {
        // Arrange
        var start = new GeoCoordinate(0, 0);
        var destination = new GeoCoordinate(0, 1);

        // Act
        var distance = start.DistanceTo(destination);

        // Assert
        Assert.InRange(distance, 111_000, 111_300);
        Assert.Equal(distance, destination.DistanceTo(start), 6);
    }

    [Fact]
    public void DistanceTo_ShouldUseShortDistance_WhenPointsCrossDateLine()
    {
        // Arrange
        var start = new GeoCoordinate(0, 179.999);
        var destination = new GeoCoordinate(0, -179.999);

        // Act
        var distance = start.DistanceTo(destination);

        // Assert
        Assert.InRange(distance, 222, 223);
    }
}

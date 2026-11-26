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
}

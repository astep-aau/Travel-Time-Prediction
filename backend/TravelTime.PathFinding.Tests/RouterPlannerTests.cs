namespace TravelTime.PathFinding.Tests; 

public class RoutePlannerTests
{
    [Fact]
    public void ShortestPath_ShouldReturnNoSegments_WhenStartEqualsGoal()
    {
        // Arrange
        var graph = new RoadGraph();
        graph.AddNode("A");

        // Act
        var route = RoutePlanner.ShortestPath(graph, "A", "A");

        // Assert
        Assert.Empty(route.SegmentIds);
        Assert.Equal(0, route.TotalWeight);
    }

}


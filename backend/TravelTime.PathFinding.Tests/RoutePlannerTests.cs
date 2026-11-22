namespace TravelTime.PathFinding.Tests; 

public class RoutePlannerTests
{
    [Fact] //noget der SKAL stå ved hver test-funktion, ligesom "test_zzz" i Python.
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


    [Fact]
    public void ShortestPath_ShouldReturnTheSegment_WhenOneSegmentConnectsStartAndGoal()
    {
        // Arrange
        var graph = new RoadGraph();
        graph.AddNode("A");
        graph.AddNode("B");
        graph.AddSegment("s1", "A", "B", 5);

        // Act
        var route = RoutePlanner.ShortestPath(graph, "A", "B");

        // Assert
        Assert.Equal(new[] {"s1"}, route.SegmentIds);
        Assert.Equal(5, route.TotalWeight);
    }
}
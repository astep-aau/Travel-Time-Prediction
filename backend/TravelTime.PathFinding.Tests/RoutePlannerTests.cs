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
        //En test for at få Dijkstra frem. Dijkstra illustration nedenunder:
    /*       s1 (5)       s2 (2)
        A ---------> B ---------> D
        |                         ^
        | s3 (3)       s4 (9)     |
        +----------> C -----------+  */
    [Fact]
    public void ShortestPath_ShouldChooseCheapestRoute_WhenTwoRoutesExist()
    {
        // Arrange
        var graph = new RoadGraph();
        graph.AddSegment("s1", "A", "B", 5);
        graph.AddSegment("s2", "B", "D", 2);
        graph.AddSegment("s3", "A", "C", 3);
        graph.AddSegment("s4", "C", "D", 9);

        // Act
        var route = RoutePlanner.ShortestPath(graph, "A", "D");

        // Assert
        Assert.Equal(new[] {"s1", "s2"}, route.SegmentIds);
        Assert.Equal(7, route.TotalWeight); 
    }

}
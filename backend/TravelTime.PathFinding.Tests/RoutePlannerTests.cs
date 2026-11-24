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
        Assert.Equal(7, route.TotalWeight); /* Okay husk, at Asserts'ene ikke er en beskrivelse af den kode,
        der står der nu. De er kravet til den kode, vi skal til at skrive (TDD). Derfor er denne test 3 lavet
        således at den motiverer os til at ændre vores ShortestPath metode, så Dijkstra bliver implementeret.
        For lige nu, gav vi ShortestPath, knuderne A og D som start og goal. Derfor burde den returnerer
        segmenterne s1 og s2 og prisen 7. Men den fejlede, fordi den nuværende kode ikke kan gøre det. First
        linjen leder efter ét segment, der går direkte fra A til D. Det findes ikke, så den crasher. Den kan
        aldrig returnere to segmenter. Så i næste test, skal vi skifte First-koden ud med Dijkstra.
        Okay, shit man. Så jeg skal huske at vi ikke laver en ny test, men at vi laver denne her test til 
        green. Nemlig ved at ændre i First-koden.  */
    }

}
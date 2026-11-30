namespace TravelTime.PathFinding.Tests;

public class NodeSnapperTests
{
    [Fact]
    public void FindNearest_ShouldReturnZeroDistance_WhenPointMatchesNodeCoordinates()
    {
        // Arrange
        var graph = new RoadGraph();
        var position = new GeoCoordinate(39.92, 116.30);
        graph.AddNode("A", position);
        graph.AddSegment("s1", "A", "B", 5);

        // Act
        var node = NodeSnapper.FindNearest(graph, position, NodeRole.Start, 250);

        // Assert
        Assert.NotNull(node);
        Assert.Equal(0, node.DistanceMeters);
    }

    [Fact]
    public void FindNearest_ShouldReturnDistanceInMetres_WhenPointAndNodeAreOneDegreeApartAtEquator()
    {
        // Arrange
        var graph = new RoadGraph();
        var firstPosition = new GeoCoordinate(0, 0);
        var secondPosition = new GeoCoordinate(0, 1);
        graph.AddNode("A", firstPosition);
        graph.AddNode("B", secondPosition);
        graph.AddSegment("s1", "A", "B", 5);

        // Act
        var start = NodeSnapper.FindNearest(graph, secondPosition, NodeRole.Start, 120_000);
        var destination = NodeSnapper.FindNearest(graph, firstPosition, NodeRole.Destination, 120_000);

        // Assert
        Assert.NotNull(start);
        Assert.NotNull(destination);
        Assert.InRange(start.DistanceMeters, 111_000, 111_300);
        Assert.Equal(start.DistanceMeters, destination.DistanceMeters, 6);
    }

    [Fact]
    public void FindNearest_ShouldUseShortDistance_WhenPointAndNodeCrossDateLine()
    {
        // Arrange
        var graph = new RoadGraph();
        graph.AddNode("A", new GeoCoordinate(0, -179.999));
        graph.AddSegment("s1", "A", "B", 5);
        var position = new GeoCoordinate(0, 179.999);

        // Act
        var node = NodeSnapper.FindNearest(graph, position, NodeRole.Start, 250);

        // Assert
        Assert.NotNull(node);
        Assert.InRange(node.DistanceMeters, 222, 223);
    }

    [Fact]
    public void FindNearest_ShouldReturnClosestEligibleNodeAndDistance()
    {
        // Arrange
        var graph = new RoadGraph();
        graph.AddNode("A", new GeoCoordinate(39.920, 116.300));
        graph.AddNode("B", new GeoCoordinate(39.920, 116.310));
        graph.AddNode("C", new GeoCoordinate(39.920, 116.320));
        graph.AddSegment("s1", "A", "C", 5);
        graph.AddSegment("s2", "B", "C", 2);
        var point = new GeoCoordinate(39.920, 116.3099);

        // Act
        var node = NodeSnapper.FindNearest(graph, point, NodeRole.Start, 2_000);

        // Assert
        Assert.NotNull(node);
        Assert.Equal("B", node.NodeId);
        Assert.Equal(new GeoCoordinate(39.920, 116.310), node.Position);
        Assert.InRange(node.DistanceMeters, 0, 20);
    }

    [Fact]
    public void FindNearest_ShouldRequireOutgoingSegmentsForStartAndIncomingSegmentsForDestination()
    {
        // Arrange
        var graph = new RoadGraph();
        graph.AddNode("A", new GeoCoordinate(39.920, 116.300));
        graph.AddNode("B", new GeoCoordinate(39.920, 116.301));
        graph.AddSegment("s1", "A", "B", 5);

        // Act
        var start = NodeSnapper.FindNearest(graph, new GeoCoordinate(39.920, 116.301), NodeRole.Start, 250);
        var destination = NodeSnapper.FindNearest(graph, new GeoCoordinate(39.920, 116.300), NodeRole.Destination, 250);

        // Assert
        Assert.NotNull(start);
        Assert.NotNull(destination);
        Assert.Equal("A", start.NodeId);
        Assert.Equal("B", destination.NodeId);
    }

    [Fact]
    public void FindNearest_ShouldIgnoreIsolatedNodesAndNodesWithoutCoordinates()
    {
        // Arrange
        var graph = new RoadGraph();
        graph.AddNode("isolated", new GeoCoordinate(39.920, 116.300));
        graph.AddNode("A", new GeoCoordinate(39.920, 116.301));
        graph.AddSegment("s1", "A", "B", 5);
        graph.AddSegment("s2", "unpositioned", "B", 2);

        // Act
        var node = NodeSnapper.FindNearest(graph, new GeoCoordinate(39.920, 116.300), NodeRole.Start, 250);

        // Assert
        Assert.NotNull(node);
        Assert.Equal("A", node.NodeId);
    }

    [Fact]
    public void FindNearest_ShouldReturnNull_WhenNoEligibleNodeIsWithinMaximumDistance()
    {
        // Arrange
        var graph = new RoadGraph();
        graph.AddNode("A", new GeoCoordinate(39.920, 116.300));
        graph.AddSegment("s1", "A", "B", 5);

        // Act
        var node = NodeSnapper.FindNearest(graph, new GeoCoordinate(0, 0), NodeRole.Start, 250);

        // Assert
        Assert.Null(node);
    }

    [Fact]
    public void FindNearest_ShouldReturnNull_WhenGraphHasNoConnectedPositionedNodes()
    {
        // Arrange
        var graph = new RoadGraph();
        graph.AddNode("isolated", new GeoCoordinate(39.920, 116.300));

        // Act
        var node = NodeSnapper.FindNearest(graph, new GeoCoordinate(39.920, 116.300), NodeRole.Start, 250);

        // Assert
        Assert.Null(node);
    }

    [Theory]
    [InlineData(false)]
    [InlineData(true)]
    public void FindNearest_ShouldChooseSmallestOrdinalNodeId_WhenDistancesAreEqual(bool reverseOrder)
    {
        // Arrange
        var graph = new RoadGraph();
        var nodeIds = reverseOrder ? new[] { "B", "A" } : new[] { "A", "B" };
        foreach (var id in nodeIds)
        {
            graph.AddNode(id, new GeoCoordinate(39.920, 116.300));
            graph.AddSegment(id + "-D", id, "D", 5);
        }

        // Act
        var node = NodeSnapper.FindNearest(graph, new GeoCoordinate(39.920, 116.300), NodeRole.Start, 250);

        // Assert
        Assert.NotNull(node);
        Assert.Equal("A", node.NodeId);
    }

    [Theory]
    [InlineData(0)]
    [InlineData(-1)]
    [InlineData(double.NaN)]
    [InlineData(double.PositiveInfinity)]
    public void FindNearest_ShouldThrowArgumentOutOfRangeException_WhenMaximumDistanceIsInvalid(double maximumDistance)
    {
        // Arrange
        var graph = new RoadGraph();
        var point = new GeoCoordinate(39.920, 116.300);

        // Act and assert
        Assert.Throws<ArgumentOutOfRangeException>(() => NodeSnapper.FindNearest(graph, point, NodeRole.Start, maximumDistance));
    }

    [Fact]
    public void FindNearest_ShouldThrowArgumentNullException_WhenGraphIsNull()
    {
        // Arrange
        var point = new GeoCoordinate(39.920, 116.300);

        // Act and assert
        Assert.Throws<ArgumentNullException>(() => NodeSnapper.FindNearest(null!, point, NodeRole.Start, 250));
    }

    [Fact]
    public void FindNearest_ShouldThrowArgumentOutOfRangeException_WhenNodeRoleIsInvalid()
    {
        // Arrange
        var graph = new RoadGraph();
        var point = new GeoCoordinate(39.920, 116.300);

        // Act and assert
        Assert.Throws<ArgumentOutOfRangeException>(() => NodeSnapper.FindNearest(graph, point, (NodeRole)99, 250));
    }

    [Fact]
    public void SnappedNodes_ShouldProduceOrderedRoute_WhenPassedToRoutePlanner()
    {
        // Arrange
        var graph = new RoadGraph();
        graph.AddSegment("s2", "B", "D", 2);
        graph.AddSegment("s3", "A", "D", 10);
        graph.AddSegment("s1", "A", "B", 5);
        graph.AddNode("A", new GeoCoordinate(39.920, 116.300));
        graph.AddNode("B", new GeoCoordinate(39.920, 116.301));
        graph.AddNode("D", new GeoCoordinate(39.921, 116.301));

        // Act
        var start = NodeSnapper.FindNearest(graph, new GeoCoordinate(39.920, 116.300), NodeRole.Start, 250);
        var destination = NodeSnapper.FindNearest(graph, new GeoCoordinate(39.921, 116.301), NodeRole.Destination, 250);

        // Assert
        Assert.NotNull(start);
        Assert.NotNull(destination);

        var route = RoutePlanner.ShortestPath(graph, start.NodeId, destination.NodeId);

        Assert.NotNull(route);
        Assert.Equal(new[] { "s1", "s2" }, route.SegmentIds);
        Assert.Equal(7, route.TotalWeight);
    }
}

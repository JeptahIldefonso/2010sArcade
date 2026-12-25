using System.Text.Json;
using CityVille.Arcade.Host.Amf;
using Xunit;

namespace CityVille.Arcade.Tests;

public sealed class AmfConverterShimTests
{
    [Fact]
    public void Normalize_ConvertsRuffleDenseIndexedObjectToList()
    {
        // ruffle-rs/ruffle#22965: Flash sends [{}], Ruffle sends {"0": {}}
        var input = new Dictionary<string, object?>
        {
            ["0"] = new Dictionary<string, object?> { ["item"] = "house" }
        };

        var result = AmfConverterShim.Normalize(input);
        var list = Assert.IsType<List<object?>>(result);
        Assert.Single(list);
        var item = Assert.IsType<Dictionary<string, object?>>(list[0]);
        Assert.Equal("house", item["item"]);
    }

    [Fact]
    public void Normalize_ConvertsMultiElementDenseJsonObjectAndWholeFloats()
    {
        using var doc = JsonDocument.Parse("{\"params\":{\"0\":{\"x\":10.0,\"y\":2.5},\"1\":{\"name\":\"bakery\"}}}");
        var normalized = AmfConverterShim.NormalizeJsonElement(doc.RootElement);
        var root = Assert.IsType<Dictionary<string, object?>>(normalized);
        var @params = Assert.IsType<List<object?>>(root["params"]);
        Assert.Equal(2, @params.Count);

        var first = Assert.IsType<Dictionary<string, object?>>(@params[0]);
        Assert.Equal(10L, first["x"]);
        Assert.Equal(2.5d, first["y"]);
    }

    [Fact]
    public void Normalize_PreservesSparseOrNonSequentialDictionaries()
    {
        var sparse = new Dictionary<string, object?>
        {
            ["0"] = "a",
            ["2"] = "b"
        };

        var result = AmfConverterShim.Normalize(sparse);
        Assert.IsType<Dictionary<string, object?>>(result);
    }

    [Fact]
    public void Normalize_RejectsNonFiniteFloatsAndCyclicGraphs()
    {
        Assert.Throws<ArgumentException>(() => AmfConverterShim.Normalize(double.NaN));
        Assert.Throws<ArgumentException>(() => AmfConverterShim.Normalize(double.PositiveInfinity));

        var cyclic = new Dictionary<string, object?>();
        cyclic["self"] = cyclic;
        Assert.Throws<InvalidOperationException>(() => AmfConverterShim.Normalize(cyclic));
    }

    [Fact]
    public void Normalize_RejectsExcessiveNestingDepth()
    {
        var root = new Dictionary<string, object?>();
        var current = root;
        for (var i = 0; i < 40; i++)
        {
            var next = new Dictionary<string, object?>();
            current["n"] = next;
            current = next;
        }

        Assert.Throws<InvalidOperationException>(() => AmfConverterShim.Normalize(root));
    }
}

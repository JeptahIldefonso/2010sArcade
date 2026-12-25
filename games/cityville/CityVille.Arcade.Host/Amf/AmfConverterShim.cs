using System.Collections;
using System.Globalization;
using System.Text.Json;

namespace CityVille.Arcade.Host.Amf;

/// <summary>
/// Mitigates ruffle-rs/ruffle#22965 where Flash sends AMF arrays like `[{}]`
/// while Ruffle serializes them as dense 0-indexed objects `{"0": {}}`.
/// Enforces finite numeric bounds, nesting depth, and cycle guards.
/// </summary>
public static class AmfConverterShim
{
    public const int DefaultMaxDepth = 32;
    private const double MaxSafeInteger = 9_007_199_254_740_992d;

    public static object? Normalize(object? value, int maxDepth = DefaultMaxDepth)
    {
        var active = new HashSet<object>(ReferenceEqualityComparer.Instance);
        return NormalizeInternal(value, 0, maxDepth, active);
    }

    public static object? NormalizeJsonElement(JsonElement element, int maxDepth = DefaultMaxDepth) =>
        NormalizeJsonInternal(element, 0, maxDepth);

    private static object? NormalizeInternal(object? value, int depth, int maxDepth, HashSet<object> active)
    {
        if (depth > maxDepth)
            throw new InvalidOperationException($"AMF normalization exceeded max depth ({maxDepth}).");

        if (value is null)
            return null;

        if (value is JsonElement jsonEl)
            return NormalizeJsonInternal(jsonEl, depth, maxDepth);

        if (value is double d)
        {
            if (!double.IsFinite(d))
                throw new ArgumentException("Non-finite floating-point value is not allowed in AMF payloads.");
            if (Math.Abs(d) <= MaxSafeInteger && d == Math.Truncate(d))
                return (long)d;
            return d;
        }

        if (value is float f)
        {
            if (!float.IsFinite(f))
                throw new ArgumentException("Non-finite floating-point value is not allowed in AMF payloads.");
            var fd = (double)f;
            if (Math.Abs(fd) <= MaxSafeInteger && fd == Math.Truncate(fd))
                return (long)fd;
            return fd;
        }

        if (value is string or bool or byte or sbyte or short or ushort or int or uint or long or ulong or decimal)
            return value;

        if (value is IDictionary dict)
        {
            if (!active.Add(dict))
                throw new InvalidOperationException("Cyclic object graph detected during AMF normalization.");

            try
            {
                var normalized = new Dictionary<string, object?>(StringComparer.Ordinal);
                foreach (DictionaryEntry entry in dict)
                {
                    var key = Convert.ToString(entry.Key, CultureInfo.InvariantCulture) ?? string.Empty;
                    normalized[key] = NormalizeInternal(entry.Value, depth + 1, maxDepth, active);
                }
                return CollapseDenseIndexedDictionary(normalized);
            }
            finally
            {
                active.Remove(dict);
            }
        }

        if (value is IEnumerable enumerable)
        {
            if (!active.Add(enumerable))
                throw new InvalidOperationException("Cyclic collection detected during AMF normalization.");

            try
            {
                var list = new List<object?>();
                foreach (var item in enumerable)
                {
                    list.Add(NormalizeInternal(item, depth + 1, maxDepth, active));
                }
                return list;
            }
            finally
            {
                active.Remove(enumerable);
            }
        }

        return value;
    }

    private static object? NormalizeJsonInternal(JsonElement element, int depth, int maxDepth)
    {
        if (depth > maxDepth)
            throw new InvalidOperationException($"AMF JSON normalization exceeded max depth ({maxDepth}).");

        return element.ValueKind switch
        {
            JsonValueKind.Null or JsonValueKind.Undefined => null,
            JsonValueKind.True => true,
            JsonValueKind.False => false,
            JsonValueKind.String => element.GetString(),
            JsonValueKind.Number => NormalizeJsonNumber(element),
            JsonValueKind.Array => element.EnumerateArray()
                .Select(item => NormalizeJsonInternal(item, depth + 1, maxDepth))
                .ToList(),
            JsonValueKind.Object => NormalizeJsonObject(element, depth, maxDepth),
            _ => null
        };
    }

    private static object NormalizeJsonNumber(JsonElement element)
    {
        var raw = element.GetRawText();
        if (!raw.Contains('.') && !raw.Contains('e') && !raw.Contains('E') && element.TryGetInt64(out var intVal))
            return intVal;

        var d = element.GetDouble();
        if (!double.IsFinite(d))
            throw new ArgumentException("Non-finite floating-point value is not allowed in AMF payloads.");
        if (Math.Abs(d) <= MaxSafeInteger && d == Math.Truncate(d))
            return (long)d;
        return d;
    }

    private static object NormalizeJsonObject(JsonElement element, int depth, int maxDepth)
    {
        var normalized = new Dictionary<string, object?>(StringComparer.Ordinal);
        foreach (var prop in element.EnumerateObject())
        {
            normalized[prop.Name] = NormalizeJsonInternal(prop.Value, depth + 1, maxDepth);
        }
        return CollapseDenseIndexedDictionary(normalized);
    }

    private static object CollapseDenseIndexedDictionary(Dictionary<string, object?> dict)
    {
        if (dict.Count == 0)
            return dict;

        var list = new List<object?>(dict.Count);
        for (var i = 0; i < dict.Count; i++)
        {
            if (!dict.TryGetValue(i.ToString(CultureInfo.InvariantCulture), out var item))
                return dict;
            list.Add(item);
        }
        return list;
    }
}

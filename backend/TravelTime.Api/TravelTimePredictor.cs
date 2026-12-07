using System.Net.Http.Json;
using System.Text.Json;

/// <summary>Predicts how long a fixed route takes at a given departure time.</summary>
interface ITravelTimePredictor
{
    /// <summary>
    /// The predicted travel time for the route's segments, or <c>null</c> when no prediction
    /// is available (service down, slow or returning an error). The caller then falls back
    /// to the static estimate.
    /// </summary>
    Task<TravelTimePrediction?> PredictAsync(IReadOnlyList<RouteSegment> segments, DateTime departureTime,
        CancellationToken cancellationToken = default);
}

/// <summary>A prediction and the name of the model that made it, such as "mlp".</summary>
record TravelTimePrediction(double TravelTimeSeconds, string Model);

/// <summary>
/// Calls the Python ML service (<c>ml/src/api.py</c>, <c>POST /predict</c>). Its base address
/// comes from <c>ML_PREDICTION_URL</c> (default http://localhost:8001), set in Program.cs.
/// </summary>
sealed class HttpTravelTimePredictor(HttpClient http, ILogger<HttpTravelTimePredictor> logger) : ITravelTimePredictor
{
    // The Python service uses snake_case field names, like our own API.
    static readonly JsonSerializerOptions Json = new() { PropertyNamingPolicy = JsonNamingPolicy.SnakeCaseLower };

    public async Task<TravelTimePrediction?> PredictAsync(IReadOnlyList<RouteSegment> segments,
        DateTime departureTime, CancellationToken cancellationToken = default)
    {
        // A departure time without a time zone (from the browser's datetime-local field) is read
        // as Beijing time by the ML service, which is what the user means.
        var request = new PredictRequest(departureTime, segments);
        try
        {
            using var response = await http.PostAsJsonAsync("predict", request, Json, cancellationToken);
            if (!response.IsSuccessStatusCode)
            {
                logger.LogWarning("ML service returned {Status}: {Body}", (int)response.StatusCode,
                    await response.Content.ReadAsStringAsync(cancellationToken));
                return null;
            }

            var body = await response.Content.ReadFromJsonAsync<PredictResponse>(Json, cancellationToken);
            if (body is null || !double.IsFinite(body.TravelTimeSeconds) || body.TravelTimeSeconds < 0)
            {
                logger.LogWarning("ML service returned an unusable prediction.");
                return null;
            }

            return new TravelTimePrediction(body.TravelTimeSeconds, body.Model ?? "unknown");
        }
        catch (Exception e) when (e is HttpRequestException or TaskCanceledException or JsonException)
        {
            // Connection refused, timeout or malformed JSON: the service is not usable right now.
            logger.LogWarning("ML service unavailable ({Message}); using the static estimate.", e.Message);
            return null;
        }
    }

    sealed record PredictRequest(DateTime DepartureTime, IReadOnlyList<RouteSegment> Segments);

    sealed record PredictResponse(double TravelTimeSeconds, string? Model);
}

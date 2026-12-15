using System.Text.Json;
using MkpKit.Diagnostics;

namespace MkpKit.Models;

/// <summary>
/// Motion profiles: the mkp-motion-profile/1 artifact produced by
/// trajectory-collector, parsed and replayed as m10 step sequences.
///
/// The synthesis semantics mirror trajectory-collector/js/mkp-synth.js so every
/// language port produces the same hand from the same profile.
/// </summary>
public static class MotionProfileFormats
{
    /// <summary>The only accepted format tag.</summary>
    public const string V1 = "mkp-motion-profile/1";
}

/// <summary>Carries the Fitts-law fit that sets each move's duration.</summary>
public sealed record MotionProfileFitts(double AMs = 0, double BMsPerBit = 0);

/// <summary>Holds custom punch-curve breakpoints. Absent means the built-in breakpoints apply.</summary>
public sealed record MotionProfilePunch(double RiseT = 0.18, double Cruise = 0.75, double RampT = 0.68, double End = 1.0);

/// <summary>Carries the normalized speed template every move follows.</summary>
public sealed record MotionProfileSpeed(
    IReadOnlyList<double> Template,
    int TemplatePoints = 0,
    double? MeanTerminalRatio = null,
    MotionProfilePunch? Punch = null);

/// <summary>One {mean, std, count} shaping statistic.</summary>
public sealed record MotionProfileStat(double Mean = 0, double Std = 0, int Count = 0);

/// <summary>Carries the per-move shaping statistics.</summary>
public sealed record MotionProfileStyle(
    MotionProfileStat? DetourRatio = null,
    MotionProfileStat? Reversals = null,
    MotionProfileStat? JitterPx = null);

/// <summary>One parsed mkp-motion-profile/1 document.</summary>
public sealed record MotionProfile(
    string Format,
    MotionProfileFitts Fitts,
    MotionProfileSpeed Speed,
    string Unit = "",
    MotionProfileStyle? Style = null);

/// <summary>
/// One synthesized m10 step: an integer displacement from the previous point and
/// the delay to wait after sending it.
/// </summary>
public sealed record MotionProfileStep(int RelX, int RelY, double DelayMs);

public static class MotionProfileParser
{
    internal const double DefaultPunchRiseT = 0.18;
    internal const double DefaultPunchCruise = 0.75;
    internal const double DefaultPunchRampT = 0.68;

    /// <summary>Decode and validate a mkp-motion-profile/1 document.</summary>
    public static MotionProfile Parse(string json)
    {
        using var document = JsonDocument.Parse(json);
        var root = document.RootElement;
        var format = root.TryGetProperty("format", out var formatElement) ? formatElement.GetString() ?? "" : "";
        if (format != MotionProfileFormats.V1)
        {
            throw new MkpException($"motion profile: format \"{format}\", want \"{MotionProfileFormats.V1}\"");
        }

        var unit = root.TryGetProperty("unit", out var unitElement) ? unitElement.GetString() ?? "" : "";
        var fitts = root.TryGetProperty("fitts", out var fittsElement) ? fittsElement : default;
        var speed = root.TryGetProperty("speed", out var speedElement) ? speedElement : default;

        var template = new List<double>();
        if (speed.ValueKind == JsonValueKind.Object && speed.TryGetProperty("template", out var templateElement) && templateElement.ValueKind == JsonValueKind.Array)
        {
            foreach (var value in templateElement.EnumerateArray())
            {
                template.Add(value.GetDouble());
            }
        }

        MotionProfilePunch? punch = null;
        if (speed.ValueKind == JsonValueKind.Object && speed.TryGetProperty("punch", out var punchElement) && punchElement.ValueKind == JsonValueKind.Object)
        {
            punch = new MotionProfilePunch(
                punchElement.TryGetProperty("riseT", out var riseT) ? riseT.GetDouble() : DefaultPunchRiseT,
                punchElement.TryGetProperty("cruise", out var cruise) ? cruise.GetDouble() : DefaultPunchCruise,
                punchElement.TryGetProperty("rampT", out var rampT) ? rampT.GetDouble() : DefaultPunchRampT,
                punchElement.TryGetProperty("end", out var end) ? end.GetDouble() : 1.0);
        }

        var positive = 0;
        foreach (var value in template)
        {
            if (double.IsNaN(value) || value < 0)
            {
                throw new MkpException("motion profile: template value is negative or NaN");
            }

            if (value > 0)
            {
                positive++;
            }
        }

        if (template.Count < 4 || positive == 0)
        {
            throw new MkpException("motion profile: template needs at least 4 non-negative values with one positive");
        }

        MotionProfileStat? Stat(string key)
        {
            if (root.TryGetProperty("style", out var styleElement) && styleElement.ValueKind == JsonValueKind.Object &&
                styleElement.TryGetProperty(key, out var block) && block.ValueKind == JsonValueKind.Object)
            {
                return new MotionProfileStat(
                    block.TryGetProperty("mean", out var mean) ? mean.GetDouble() : 0,
                    block.TryGetProperty("std", out var std) ? std.GetDouble() : 0,
                    block.TryGetProperty("count", out var count) ? count.GetInt32() : 0);
            }

            return null;
        }

        return new MotionProfile(
            format,
            new MotionProfileFitts(
                fitts.ValueKind == JsonValueKind.Object && fitts.TryGetProperty("a_ms", out var aMs) ? aMs.GetDouble() : 0,
                fitts.ValueKind == JsonValueKind.Object && fitts.TryGetProperty("b_ms_per_bit", out var bMs) ? bMs.GetDouble() : 0),
            new MotionProfileSpeed(
                template,
                speed.ValueKind == JsonValueKind.Object && speed.TryGetProperty("templatePoints", out var points) ? points.GetInt32() : 0,
                speed.ValueKind == JsonValueKind.Object && speed.TryGetProperty("meanTerminalRatio", out var ratio) ? ratio.GetDouble() : null,
                punch),
            unit,
            new MotionProfileStyle(Stat("detourRatio"), Stat("reversals"), Stat("jitterPx")));
    }

    /// <summary>Read and parse a profile from disk.</summary>
    public static MotionProfile Load(string path) => Parse(File.ReadAllText(path));
}

public static class MotionProfileSynth
{
    private const double ProfilePi = Math.PI;

    /// <summary>
    /// Resample the profile's template to n points, or sample the punch curve
    /// when the profile carries one.
    /// </summary>
    public static IReadOnlyList<double> Template(MotionProfile profile, int n)
    {
        if (n < 2)
        {
            n = 2;
        }

        var outValues = new double[n];
        var src = profile.Speed.Template;
        if (profile.Speed.Punch is MotionProfilePunch punch)
        {
            for (var k = 0; k < n; k++)
            {
                outValues[k] = Math.Max(0.02, PunchShape(k / (double)(n - 1), punch));
            }

            return outValues;
        }

        for (var k = 0; k < n; k++)
        {
            var t = k / (double)(n - 1);
            var pos = t * (src.Count - 1);
            var i0 = (int)Math.Floor(pos);
            var i1 = Math.Min(i0 + 1, src.Count - 1);
            var frac = pos - i0;
            outValues[k] = Math.Max(0.02, src[i0] + (src[i1] - src[i0]) * frac);
        }

        return outValues;
    }

    /// <summary>
    /// Fitts-law duration for an index of difficulty, clamped to the same
    /// 80-3000 ms window the browser synthesizer uses.
    /// </summary>
    public static double MoveTime(MotionProfile profile, double indexOfDifficulty) =>
        Math.Clamp(profile.Fitts.AMs + profile.Fitts.BMsPerBit * indexOfDifficulty, 80, 3000);

    /// <summary>
    /// Build the m10 step sequence for one from -> to move. Delays split the
    /// move time evenly while displacements follow the speed template, so a
    /// rising template tail accelerates into the target. Integer steps always
    /// sum exactly to the rounded pixel delta.
    /// </summary>
    public static IReadOnlyList<MotionProfileStep> Steps(MotionProfile profile, double fromX, double fromY, double toX, double toY, double width = 28)
    {
        const int n = 24;
        var dx0 = toX - fromX;
        var dy0 = toY - fromY;
        var d = Math.Sqrt(dx0 * dx0 + dy0 * dy0);
        if (width <= 0)
        {
            width = 28;
        }

        var mtMs = MoveTime(profile, Math.Log2(d / width + 1));
        if (d < 2)
        {
            return new[] { new MotionProfileStep(Round(dx0), Round(dy0), 16) };
        }

        var tpl = Template(profile, n);
        var cum = new double[n];
        var dtau = 1.0 / (n - 1);
        var area = 0.0;
        for (var k = 1; k < n; k++)
        {
            area += ((tpl[k - 1] + tpl[k]) / 2) * dtau;
            cum[k] = area;
        }

        var sum = cum[n - 1];
        if (sum == 0)
        {
            sum = 1;
        }

        var ratio = profile.Style?.DetourRatio?.Mean ?? 1.0;
        if (ratio < 1 || ratio > 2.2)
        {
            ratio = 1;
        }

        var bulge = 0.0;
        if (ratio > 1.02 && d >= 8)
        {
            bulge = SolveBulgeAmplitude(d, ratio);
        }

        var revs = profile.Style?.Reversals is MotionProfileStat reversals ? Round(reversals.Mean) : 0.0;
        var weave = revs > 0 && d >= 24 ? Math.Min(revs * 1.2, 5.0) : 0.0;
        var jitter = profile.Style?.JitterPx?.Mean ?? 0.0;
        jitter = Math.Clamp(jitter, 0, 6);

        var nx = -dy0 / d;
        var ny = dx0 / d;
        var stepMs = mtMs / (n - 1);
        var outSteps = new List<MotionProfileStep>(n - 1);
        var px = Round(fromX);
        var py = Round(fromY);
        var totalDx = Round(toX) - px;
        var totalDy = Round(toY) - py;
        for (var k = 1; k < n; k++)
        {
            var t = cum[k] / sum;
            var off = bulge * Math.Sin(ProfilePi * t) + weave * Math.Sin(revs * ProfilePi * t);
            if (jitter > 0)
            {
                // Tapers to zero at both ends, like the browser synthesizer's tremor.
                off += jitter * PseudoNoise(k) * Math.Sin(ProfilePi * t);
            }

            var x = Round(fromX + totalDx * t + nx * off);
            var y = Round(fromY + totalDy * t + ny * off);
            outSteps.Add(new MotionProfileStep(x - px, y - py, stepMs));
            px = x;
            py = y;
        }

        return outSteps;
    }

    // Punch shape: rise to cruise by riseT, hold to rampT, then ramp to end
    // over the tail. Out-of-range breakpoints fall back to the built-ins.
    private static double PunchShape(double t, MotionProfilePunch punch)
    {
        var riseT = punch.RiseT;
        var rampT = punch.RampT;
        if (riseT <= 0.02 || riseT >= 0.98)
        {
            riseT = MotionProfileParser.DefaultPunchRiseT;
        }

        if (rampT <= riseT || rampT > 1)
        {
            rampT = MotionProfileParser.DefaultPunchRampT;
        }

        var cruise = punch.Cruise;
        var end = punch.End;
        if (cruise < 0 || cruise > 1)
        {
            cruise = MotionProfileParser.DefaultPunchCruise;
        }

        if (end < 0 || end > 1)
        {
            end = 1;
        }

        if (t < riseT)
        {
            return (t / riseT) * cruise;
        }

        if (t < rampT)
        {
            return cruise;
        }

        return cruise + (end - cruise) * ((t - rampT) / (1 - rampT));
    }

    // Binary-search the bow amplitude whose arc length is ratio x chord.
    private static double SolveBulgeAmplitude(double d, double ratio)
    {
        var target = ratio * d;
        var lo = 0.0;
        var hi = 2 * d;
        for (var i = 0; i < 18; i++)
        {
            var mid = (lo + hi) / 2;
            if (BulgeArcLength(d, mid) < target)
            {
                lo = mid;
            }
            else
            {
                hi = mid;
            }
        }

        return (lo + hi) / 2;
    }

    private static double BulgeArcLength(double d, double a)
    {
        const int samples = 48;
        var length = 0.0;
        var prevX = 0.0;
        var prevY = 0.0;
        for (var k = 0; k <= samples; k++)
        {
            var t = k / (double)samples;
            var x = d * t;
            var y = a * Math.Sin(ProfilePi * t);
            if (k > 0)
            {
                length += Math.Sqrt((x - prevX) * (x - prevX) + (y - prevY) * (y - prevY));
            }

            prevX = x;
            prevY = y;
        }

        return length;
    }

    // A deterministic [-1,1] draw per step index, standing in for the
    // browser's per-step Gaussian tremor so a profile replays identically.
    private static double PseudoNoise(int k)
    {
        var x = Math.Sin(k * 12.9898) * 43758.5453;
        return (x - Math.Floor(x)) * 2 - 1;
    }

    private static int Round(double value) => (int)Math.Round(value, MidpointRounding.AwayFromZero);
}

/// <summary>
/// Holds loaded profiles and which one is default. A missing id resolves to null
/// rather than throwing, so callers can fall back to a plain move.
/// </summary>
public sealed class MotionProfileRegistry
{
    private readonly object _gate = new();
    private readonly Dictionary<string, MotionProfile> _profiles = new();
    private readonly List<string> _order = new();
    private string? _default;

    /// <summary>Store a profile under id, replacing any previous one.</summary>
    public void Add(string id, MotionProfile profile)
    {
        lock (_gate)
        {
            if (!_profiles.ContainsKey(id))
            {
                _order.Add(id);
            }

            _profiles[id] = profile;
        }
    }

    /// <summary>Read a profile from path and store it under id.</summary>
    public void Load(string id, string path) => Add(id, MotionProfileParser.Load(path));

    /// <summary>The stored ids in insertion order.</summary>
    public IReadOnlyList<string> List()
    {
        lock (_gate)
        {
            return _order.ToList();
        }
    }

    /// <summary>
    /// Mark id as the default. A null id clears the default, and an unknown id throws.
    /// </summary>
    public void SetDefault(string? id)
    {
        lock (_gate)
        {
            if (id is null)
            {
                _default = null;
                return;
            }

            if (!_profiles.ContainsKey(id))
            {
                throw new MkpException($"motion profile registry: no profile \"{id}\"");
            }

            _default = id;
        }
    }

    /// <summary>Drop a profile, clearing the default when it was the one removed.</summary>
    public bool Remove(string id)
    {
        lock (_gate)
        {
            if (!_profiles.Remove(id))
            {
                return false;
            }

            _order.Remove(id);
            if (_default == id)
            {
                _default = null;
            }

            return true;
        }
    }

    /// <summary>The profile for id, or null when it is absent.</summary>
    public MotionProfile? Resolve(string? id)
    {
        lock (_gate)
        {
            return id is null ? null : _profiles.GetValueOrDefault(id);
        }
    }

    /// <summary>The default profile, or null when none is set.</summary>
    public MotionProfile? DefaultProfile()
    {
        lock (_gate)
        {
            return _default is null ? null : _profiles.GetValueOrDefault(_default);
        }
    }
}
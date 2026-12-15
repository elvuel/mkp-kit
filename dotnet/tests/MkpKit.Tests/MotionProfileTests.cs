using MkpKit.Diagnostics;
using MkpKit.Models;
using Xunit;

namespace MkpKit.Tests;

public class MotionProfileTests
{
    private const string ProbeProfile = """
    {
      "format": "mkp-motion-profile/1",
      "unit": "px",
      "fitts": { "a_ms": 120, "b_ms_per_bit": 2 },
      "speed": { "templatePoints": 24, "template": [0.02,0.14,0.38,0.72,0.95,1,0.92,0.78,0.6,0.44,0.32,0.24,0.18,0.13,0.1,0.08,0.06,0.05,0.04,0.03,0.02,0.02,0.01,0.01] },
      "style": { "detourRatio": { "mean": 1.06, "count": 12 } }
    }
    """;

    [Fact]
    public void ParseRejectsABadFormatTag()
    {
        Assert.Throws<MkpException>(() => MotionProfileParser.Parse("""{"format":"other","speed":{"template":[1,2,3,4]}}"""));
    }

    [Fact]
    public void ParseRejectsAShortTemplate()
    {
        Assert.Throws<MkpException>(() => MotionProfileParser.Parse("""{"format":"mkp-motion-profile/1","speed":{"template":[1,2]}}"""));
    }

    [Fact]
    public void StepsLandExactlyOnTheTarget()
    {
        var profile = MotionProfileParser.Parse(ProbeProfile);
        var steps = MotionProfileSynth.Steps(profile, 10, 20, 310, 220, 28);
        Assert.Equal(300, steps.Sum(step => step.RelX));
        Assert.Equal(200, steps.Sum(step => step.RelY));
    }

    [Fact]
    public void RegistryResolvesMissingIdsToNullAndClearsTheDefaultOnRemove()
    {
        var registry = new MotionProfileRegistry();
        registry.Add("a", MotionProfileParser.Parse(ProbeProfile));
        Assert.Null(registry.Resolve("missing"));
        registry.SetDefault("a");
        Assert.NotNull(registry.DefaultProfile());
        Assert.True(registry.Remove("a"));
        Assert.Null(registry.DefaultProfile());
        Assert.Empty(registry.List());
    }
}
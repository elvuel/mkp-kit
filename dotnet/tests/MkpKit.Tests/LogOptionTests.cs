using MkpKit.Models;
using Xunit;

namespace MkpKit.Tests;

// ../directives.md freezes the four alog device flags as --width / --heigh / --stposx /
// --stposy, and go is the baseline (go/types_cli.go:55-61). This port answered with
// --w / --h and --stx / --sty for long enough that both were silently dropped by the
// device, so the exact wire text is pinned here rather than left to review.
public sealed class LogOptionTests
{
    [Fact]
    public void CliArgsSpellTheDeviceCommandLikeGo()
    {
        var option = new LogOption { Width = 1920, Height = 1080, StPosX = 10, StPosY = 20 };

        Assert.Equal(
            "--width 1920 --heigh 1080 --stposx 10 --stposy 20",
            string.Join(' ', option.CliArgs()));
    }

    [Fact]
    public void CliArgsOmitNonPositiveAxesAndSentinelStartPoints()
    {
        Assert.Empty(new LogOption { Width = 0, Height = -1, StPosX = -1, StPosY = -1 }.CliArgs());
    }
}

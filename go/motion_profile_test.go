package mkpgo

import (
	"math"
	"testing"
)

const probeProfile = `{
  "format": "mkp-motion-profile/1",
  "unit": "px",
  "fitts": { "a_ms": 120, "b_ms_per_bit": 2 },
  "speed": { "templatePoints": 24, "template": [0.02,0.14,0.38,0.72,0.95,1,0.92,0.78,0.6,0.44,0.32,0.24,0.18,0.13,0.1,0.08,0.06,0.05,0.04,0.03,0.02,0.02,0.01,0.01] },
  "style": { "detourRatio": { "mean": 1.06, "count": 12 } }
}`

func TestParseMotionProfileRejectsBadFormat(t *testing.T) {
	if _, err := ParseMotionProfile([]byte(`{"format":"other","speed":{"template":[1,2,3,4]}}`)); err == nil {
		t.Fatal("expected a format error")
	}
}

func TestParseMotionProfileRejectsShortTemplate(t *testing.T) {
	if _, err := ParseMotionProfile([]byte(`{"format":"mkp-motion-profile/1","speed":{"template":[1,2]}}`)); err == nil {
		t.Fatal("expected a template error")
	}
}

func TestStepsLandExactlyOnTarget(t *testing.T) {
	p, err := ParseMotionProfile([]byte(probeProfile))
	if err != nil {
		t.Fatal(err)
	}
	from, to := [2]float64{10, 20}, [2]float64{310, 220}
	steps := p.Steps(from, to, 28)
	var sx, sy float64
	for _, s := range steps {
		sx += s.RelX
		sy += s.RelY
	}
	if sx != math.Round(to[0]-from[0]) || sy != math.Round(to[1]-from[1]) {
		t.Fatalf("steps sum to (%v,%v), want (%v,%v)", sx, sy, to[0]-from[0], to[1]-from[1])
	}
}

func TestStepsDurationSumsToMoveTime(t *testing.T) {
	p, _ := ParseMotionProfile([]byte(probeProfile))
	steps := p.Steps([2]float64{0, 0}, [2]float64{200, 0}, 28)
	var total float64
	for _, s := range steps {
		total += s.Duration.Seconds() * 1000
	}
	want := p.MoveTime(math.Log2(200.0/28.0 + 1))
	if math.Abs(total-want) > 1 {
		t.Fatalf("step durations sum to %v ms, want %v ms", total, want)
	}
}

func TestPunchTemplateAcceleratesAtEnd(t *testing.T) {
	p, _ := ParseMotionProfile([]byte(probeProfile))
	p.Speed.Punch = &MotionProfilePunch{RiseT: 0.18, Cruise: 0.75, RampT: 0.68, End: 1}
	tpl := p.Template(24)
	for k := 17; k < 24; k++ {
		if tpl[k] < tpl[k-1] {
			t.Fatalf("punch tail is not rising at %d: %v then %v", k, tpl[k-1], tpl[k])
		}
	}
}

func TestRegistryResolveAndRemove(t *testing.T) {
	r := NewMotionProfileRegistry()
	p, _ := ParseMotionProfile([]byte(probeProfile))
	r.Add("a", p)
	if r.Resolve("missing") != nil {
		t.Fatal("expected nil for a missing id")
	}
	if err := r.SetDefault("a"); err != nil {
		t.Fatal(err)
	}
	if r.DefaultProfile() == nil {
		t.Fatal("expected the default profile")
	}
	if !r.Remove("a") {
		t.Fatal("expected Remove to report success")
	}
	if r.DefaultProfile() != nil {
		t.Fatal("removing the default should clear it")
	}
	if len(r.List()) != 0 {
		t.Fatal("expected an empty registry")
	}
}
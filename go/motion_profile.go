package mkpgo

/* Motion profiles: the mkp-motion-profile/1 artifact produced by
   trajectory-collector, parsed and replayed as m10 step sequences.

   The synthesis semantics mirror trajectory-collector/js/mkp-synth.js so every
   language port produces the same hand from the same profile. */

import (
	"encoding/json"
	"fmt"
	"math"
	"os"
	"sync"
	"time"
)

/* MotionProfileFormat is the only accepted format tag. */
const MotionProfileFormat = "mkp-motion-profile/1"

/* Default punch breakpoints, matching js/mkp-generator.js. */
const (
	defaultPunchRiseT  = 0.18
	defaultPunchCruise = 0.75
	defaultPunchRampT  = 0.68
)

/* MotionProfileFitts carries the Fitts-law fit that sets each move's duration. */
type MotionProfileFitts struct {
	AMS        float64 `json:"a_ms"`
	BMSPerBit  float64 `json:"b_ms_per_bit"`
}

/* MotionProfilePunch holds custom punch-curve breakpoints. Absent means the
   built-in breakpoints apply. */
type MotionProfilePunch struct {
	RiseT  float64 `json:"riseT"`
	Cruise float64 `json:"cruise"`
	RampT  float64 `json:"rampT"`
	End    float64 `json:"end"`
}

/* MotionProfileSpeed carries the normalized speed template every move follows. */
type MotionProfileSpeed struct {
	Template         []float64          `json:"template"`
	TemplatePoints   int                `json:"templatePoints,omitempty"`
	MeanTerminalRatio float64           `json:"meanTerminalRatio,omitempty"`
	Punch            *MotionProfilePunch `json:"punch,omitempty"`
}

/* MotionProfileStat is one {mean, std, count} shaping statistic. */
type MotionProfileStat struct {
	Mean  float64 `json:"mean"`
	Std   float64 `json:"std,omitempty"`
	Count int     `json:"count,omitempty"`
}

/* MotionProfileStyle carries the per-move shaping statistics. */
type MotionProfileStyle struct {
	DetourRatio *MotionProfileStat `json:"detourRatio,omitempty"`
	Reversals   *MotionProfileStat `json:"reversals,omitempty"`
	JitterPx    *MotionProfileStat `json:"jitterPx,omitempty"`
}

/* MotionProfile is one parsed mkp-motion-profile/1 document. */
type MotionProfile struct {
	Format string              `json:"format"`
	Unit   string              `json:"unit,omitempty"`
	Fitts  MotionProfileFitts  `json:"fitts"`
	Speed  MotionProfileSpeed  `json:"speed"`
	Style  MotionProfileStyle  `json:"style,omitempty"`
}

/* ParseMotionProfile decodes and validates a profile document. It rejects a
   wrong format tag and a template that cannot shape a move. */
func ParseMotionProfile(data []byte) (*MotionProfile, error) {
	var p MotionProfile
	if err := json.Unmarshal(data, &p); err != nil {
		return nil, fmt.Errorf("motion profile: %w", err)
	}
	if p.Format != MotionProfileFormat {
		return nil, fmt.Errorf("motion profile: format %q, want %q", p.Format, MotionProfileFormat)
	}
	positive := 0
	for _, v := range p.Speed.Template {
		if math.IsNaN(v) || v < 0 {
			return nil, fmt.Errorf("motion profile: template value %v is negative or NaN", v)
		}
		if v > 0 {
			positive++
		}
	}
	if len(p.Speed.Template) < 4 || positive == 0 {
		return nil, fmt.Errorf("motion profile: template needs at least 4 non-negative values with one positive")
	}
	return &p, nil
}

/* LoadMotionProfile reads and parses a profile from disk. */
func LoadMotionProfile(path string) (*MotionProfile, error) {
	data, err := os.ReadFile(path)
	if err != nil {
		return nil, err
	}
	return ParseMotionProfile(data)
}

/* punchShape samples the punch curve: rise to cruise by RiseT, hold to RampT,
   then ramp to End over the tail. */
func punchShape(t float64, pu MotionProfilePunch) float64 {
	riseT, rampT := pu.RiseT, pu.RampT
	if riseT <= 0.02 || riseT >= 0.98 {
		riseT = defaultPunchRiseT
	}
	if rampT <= riseT || rampT > 1 {
		rampT = defaultPunchRampT
	}
	cruise, end := pu.Cruise, pu.End
	if cruise < 0 || cruise > 1 {
		cruise = defaultPunchCruise
	}
	if end < 0 || end > 1 {
		end = 1
	}
	if t < riseT {
		return (t / riseT) * cruise
	}
	if t < rampT {
		return cruise
	}
	return cruise + (end-cruise)*((t-rampT)/(1-rampT))
}

/* Template resamples the profile's template to n points, or samples the punch
   curve when the profile carries one. */
func (p *MotionProfile) Template(n int) []float64 {
	if n < 2 {
		n = 2
	}
	out := make([]float64, n)
	src := p.Speed.Template
	if p.Speed.Punch != nil {
		for k := 0; k < n; k++ {
			t := float64(k) / float64(n-1)
			out[k] = math.Max(0.02, punchShape(t, *p.Speed.Punch))
		}
		return out
	}
	for k := 0; k < n; k++ {
		t := float64(k) / float64(n-1)
		pos := t * float64(len(src)-1)
		i0 := int(math.Floor(pos))
		i1 := i0 + 1
		if i1 > len(src)-1 {
			i1 = len(src) - 1
		}
		frac := pos - float64(i0)
		v := src[i0] + (src[i1]-src[i0])*frac
		if v < 0.02 {
			v = 0.02
		}
		out[k] = v
	}
	return out
}

/* MoveTime is the Fitts-law duration for an index of difficulty, clamped to the
   same 80-3000 ms window the browser synthesizer uses. */
func (p *MotionProfile) MoveTime(id float64) float64 {
	mt := p.Fitts.AMS + p.Fitts.BMSPerBit*id
	if mt < 80 {
		mt = 80
	}
	if mt > 3000 {
		mt = 3000
	}
	return mt
}

/* Steps builds the m10 step sequence for one from -> to move. Delays split the
   move time evenly while displacements follow the speed template, so a rising
   template tail accelerates into the target. Integer steps always sum exactly
   to the rounded pixel delta. */
func (p *MotionProfile) Steps(from, to [2]float64, width float64) []MouseMovementPoint {
	const n = 24
	dx0, dy0 := to[0]-from[0], to[1]-from[1]
	d := math.Hypot(dx0, dy0)
	if width <= 0 {
		width = 28
	}
	id := math.Log2(d/width + 1)
	mtMs := p.MoveTime(id)
	if d < 2 {
		return []MouseMovementPoint{{RelX: math.Round(dx0), RelY: math.Round(dy0), Duration: ms(16)}}
	}

	tpl := p.Template(n)
	cum := make([]float64, n)
	dtau := 1 / float64(n-1)
	area := 0.0
	for k := 1; k < n; k++ {
		area += ((tpl[k-1] + tpl[k]) / 2) * dtau
		cum[k] = area
	}
	sum := cum[n-1]
	if sum == 0 {
		sum = 1
	}

	ratio := 1.0
	if p.Style.DetourRatio != nil {
		ratio = p.Style.DetourRatio.Mean
	}
	if ratio < 1 || ratio > 2.2 {
		ratio = 1
	}
	bulge := 0.0
	if ratio > 1.02 && d >= 8 {
		bulge = solveBulgeAmplitude(d, ratio)
	}
	revs := 0.0
	if p.Style.Reversals != nil {
		revs = math.Round(p.Style.Reversals.Mean)
	}
	weave := 0.0
	if revs > 0 && d >= 24 {
		weave = math.Min(revs*1.2, 5)
	}
	jitter := 0.0
	if p.Style.JitterPx != nil {
		jitter = p.Style.JitterPx.Mean
	}
	if jitter < 0 {
		jitter = 0
	}
	if jitter > 6 {
		jitter = 6
	}

	nx, ny := -dy0/d, dx0/d
	stepMs := mtMs / float64(n-1)
	out := make([]MouseMovementPoint, 0, n-1)
	px, py := math.Round(from[0]), math.Round(from[1])
	totalDx, totalDy := math.Round(to[0])-px, math.Round(to[1])-py
	for k := 1; k < n; k++ {
		t := cum[k] / sum
		off := bulge*math.Sin(math.Pi*t) + weave*math.Sin(revs*math.Pi*t)
		if jitter > 0 {
			/* Tapers to zero at both ends, like the browser synthesizer's tremor. */
			off += jitter * pseudoNoise(k) * math.Sin(math.Pi*t)
		}
		x := math.Round(from[0] + totalDx*t + nx*off)
		y := math.Round(from[1] + totalDy*t + ny*off)
		out = append(out, MouseMovementPoint{
			RelX:    x - px,
			RelY:    y - py,
			Duration: ms(stepMs),
		})
		px, py = x, y
	}
	return out
}

/* solveBulgeAmplitude binary-searches the bow amplitude whose arc length is
   ratio x chord, matching js/mkp-synth.js. */
func solveBulgeAmplitude(d, ratio float64) float64 {
	target := ratio * d
	lo, hi := 0.0, 2*d
	for i := 0; i < 18; i++ {
		mid := (lo + hi) / 2
		if bulgeArcLength(d, mid) < target {
			lo = mid
		} else {
			hi = mid
		}
	}
	return (lo + hi) / 2
}

func bulgeArcLength(d, a float64) float64 {
	const samples = 48
	length := 0.0
	prevX, prevY := 0.0, 0.0
	for k := 0; k <= samples; k++ {
		t := float64(k) / samples
		x, y := d*t, a*math.Sin(math.Pi*t)
		if k > 0 {
			length += math.Hypot(x-prevX, y-prevY)
		}
		prevX, prevY = x, y
	}
	return length
}

func ms(v float64) time.Duration { return time.Duration(v * float64(time.Millisecond)) }

/* pseudoNoise is a deterministic [-1,1] draw per step index, standing in for
   the browser's per-step Gaussian tremor so a profile replays identically. */
func pseudoNoise(k int) float64 {
	x := math.Sin(float64(k)*12.9898) * 43758.5453
	return (x - math.Floor(x)) * 2 - 1
}

/* MotionProfileRegistry holds loaded profiles and which one is default. A
   missing id resolves to nil rather than an error, so callers can fall back to
   a plain move. */
type MotionProfileRegistry struct {
	mu        sync.RWMutex
	profiles  map[string]*MotionProfile
	order     []string
	defaultID string
}

/* NewMotionProfileRegistry returns an empty registry. */
func NewMotionProfileRegistry() *MotionProfileRegistry {
	return &MotionProfileRegistry{profiles: map[string]*MotionProfile{}}
}

/* Add stores a profile under id, replacing any previous one. */
func (r *MotionProfileRegistry) Add(id string, p *MotionProfile) {
	r.mu.Lock()
	defer r.mu.Unlock()
	if r.profiles == nil {
		r.profiles = map[string]*MotionProfile{}
	}
	if _, ok := r.profiles[id]; !ok {
		r.order = append(r.order, id)
	}
	r.profiles[id] = p
}

/* Load reads a profile from path and stores it under id. */
func (r *MotionProfileRegistry) Load(id, path string) error {
	p, err := LoadMotionProfile(path)
	if err != nil {
		return err
	}
	r.Add(id, p)
	return nil
}

/* List returns the stored ids in insertion order. */
func (r *MotionProfileRegistry) List() []string {
	r.mu.RLock()
	defer r.mu.RUnlock()
	out := make([]string, len(r.order))
	copy(out, r.order)
	return out
}

/* SetDefault marks id as the default. An empty id clears the default. */
func (r *MotionProfileRegistry) SetDefault(id string) error {
	r.mu.Lock()
	defer r.mu.Unlock()
	if id == "" {
		r.defaultID = ""
		return nil
	}
	if _, ok := r.profiles[id]; !ok {
		return fmt.Errorf("motion profile registry: no profile %q", id)
	}
	r.defaultID = id
	return nil
}

/* Remove drops a profile, clearing the default when it was the one removed. */
func (r *MotionProfileRegistry) Remove(id string) bool {
	r.mu.Lock()
	defer r.mu.Unlock()
	if _, ok := r.profiles[id]; !ok {
		return false
	}
	delete(r.profiles, id)
	for i, v := range r.order {
		if v == id {
			r.order = append(r.order[:i], r.order[i+1:]...)
			break
		}
	}
	if r.defaultID == id {
		r.defaultID = ""
	}
	return true
}

/* Resolve returns the profile for id, or nil when it is absent. */
func (r *MotionProfileRegistry) Resolve(id string) *MotionProfile {
	r.mu.RLock()
	defer r.mu.RUnlock()
	return r.profiles[id]
}

/* DefaultProfile returns the default profile, or nil when none is set. */
func (r *MotionProfileRegistry) DefaultProfile() *MotionProfile {
	r.mu.RLock()
	defer r.mu.RUnlock()
	if r.defaultID == "" {
		return nil
	}
	return r.profiles[r.defaultID]
}
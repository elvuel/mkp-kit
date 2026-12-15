#include "mkp/models.hpp"

#include <algorithm>
#include <cmath>
#include <fstream>
#include <iterator>
#include <mutex>
#include <sstream>

#include "mkp/error.hpp"
#include "mkp/keycodes.hpp"

namespace mkp {

namespace {

std::mutex g_kpad_mutex;
std::vector<std::string> g_pressed_mod_keys;
std::vector<std::string> g_pressed_keys;

void append_once(std::vector<std::string> &items, const std::string &value) {
  if (std::find(items.begin(), items.end(), value) == items.end()) {
    items.push_back(value);
  }
}

void remove_once(std::vector<std::string> &items, const std::string &value) {
  const auto it = std::find(items.begin(), items.end(), value);
  if (it != items.end()) {
    items.erase(it);
  }
}

std::array<std::string, 6> empty_keys() {
  return {"", "", "", "", "", ""};
}

template <typename T>
void push_if(std::vector<std::string> &args, const std::string &flag, const std::optional<T> &value) {
  if (value.has_value()) {
    args.push_back(flag);
    args.push_back(std::to_string(*value));
  }
}

} // namespace

std::vector<std::string> LogOption::cli_args() const {
  std::vector<std::string> args;
  if (width > 0) {
    args.insert(args.end(), {"--width", std::to_string(width)});
  }
  if (height > 0) {
    args.insert(args.end(), {"--heigh", std::to_string(height)});
  }
  if (stposx > -1) {
    args.insert(args.end(), {"--stposx", std::to_string(stposx)});
  }
  if (stposy > -1) {
    args.insert(args.end(), {"--stposy", std::to_string(stposy)});
  }
  return args;
}

std::vector<std::string> JoinOption::cli_args() const {
  std::vector<std::string> args;
  if (!ssid.empty()) {
    args.push_back(ssid);
  }
  if (!password.empty()) {
    args.push_back(password);
  }
  return args;
}

std::vector<std::string> WifiAutoOption::cli_args() const { return state.empty() ? std::vector<std::string>{} : std::vector<std::string>{state}; }
std::vector<std::string> AGetOption::cli_args() const { return filepath.empty() ? std::vector<std::string>{} : std::vector<std::string>{filepath}; }
std::vector<std::string> APutOption::cli_args() const { return filepath.empty() ? std::vector<std::string>{} : std::vector<std::string>{filepath}; }

std::vector<std::string> AJSON2LogOption::cli_args() const {
  std::vector<std::string> args;
  if (!jsonpath.empty()) {
    args.push_back(jsonpath);
  }
  if (!savepath.empty()) {
    args.insert(args.end(), {"-o", savepath});
  }
  return args;
}

std::vector<std::string> AHTTPBaseOption::cli_args() const { return ahttpbase.empty() ? std::vector<std::string>{} : std::vector<std::string>{ahttpbase}; }

namespace {

constexpr double PROFILE_PI = 3.14159265358979323846;

/* Default punch breakpoints, matching js/mkp-generator.js. */
constexpr double DEFAULT_PUNCH_RISE_T = 0.18;
constexpr double DEFAULT_PUNCH_CRUISE = 0.75;
constexpr double DEFAULT_PUNCH_RAMP_T = 0.68;

/* punch_shape samples the punch curve: rise to cruise by rise_t, hold to ramp_t,
   then ramp to end over the tail. */
double punch_shape(double t, const MotionProfilePunch &punch) {
  auto rise_t = punch.rise_t;
  auto ramp_t = punch.ramp_t;
  if (rise_t <= 0.02 || rise_t >= 0.98) {
    rise_t = DEFAULT_PUNCH_RISE_T;
  }
  if (ramp_t <= rise_t || ramp_t > 1) {
    ramp_t = DEFAULT_PUNCH_RAMP_T;
  }
  auto cruise = punch.cruise;
  auto end = punch.end;
  if (cruise < 0 || cruise > 1) {
    cruise = DEFAULT_PUNCH_CRUISE;
  }
  if (end < 0 || end > 1) {
    end = 1;
  }
  if (t < rise_t) {
    return (t / rise_t) * cruise;
  }
  if (t < ramp_t) {
    return cruise;
  }
  return cruise + (end - cruise) * ((t - ramp_t) / (1 - ramp_t));
}

/* bulge_arc_length is the sampled length of the bow of amplitude a over a chord
   of length d. */
double bulge_arc_length(double d, double a) {
  constexpr int samples = 48;
  double length = 0;
  double prev_x = 0;
  double prev_y = 0;
  for (int k = 0; k <= samples; ++k) {
    const auto t = static_cast<double>(k) / samples;
    const auto x = d * t;
    const auto y = a * std::sin(PROFILE_PI * t);
    if (k > 0) {
      length += std::hypot(x - prev_x, y - prev_y);
    }
    prev_x = x;
    prev_y = y;
  }
  return length;
}

/* solve_bulge_amplitude binary-searches the bow amplitude whose arc length is
   ratio x chord, matching js/mkp-synth.js. */
double solve_bulge_amplitude(double d, double ratio) {
  const auto target = ratio * d;
  auto lo = 0.0;
  auto hi = 2 * d;
  for (int i = 0; i < 18; ++i) {
    const auto mid = (lo + hi) / 2;
    if (bulge_arc_length(d, mid) < target) {
      lo = mid;
    } else {
      hi = mid;
    }
  }
  return (lo + hi) / 2;
}

/* pseudo_noise is a deterministic [-1,1] draw per step index, standing in for
   the browser's per-step Gaussian tremor so a profile replays identically. */
double pseudo_noise(int k) {
  const auto x = std::sin(static_cast<double>(k) * 12.9898) * 43758.5453;
  return (x - std::floor(x)) * 2 - 1;
}

double round_half_away(double v) { return v < 0 ? std::ceil(v - 0.5) : std::floor(v + 0.5); }

} // namespace

MotionProfile parse_motion_profile(const std::string &data) {
  nlohmann::json document;
  try {
    document = nlohmann::json::parse(data);
  } catch (const nlohmann::json::exception &error) {
    throw MkpError(std::string{"motion profile: "} + error.what());
  }
  MotionProfile profile;
  profile.format = document.value("format", "");
  if (profile.format != MOTION_PROFILE_FORMAT) {
    throw MkpError("motion profile: format \"" + profile.format + "\", want \"" + MOTION_PROFILE_FORMAT + "\"");
  }
  profile.unit = document.value("unit", "");
  const auto fitts = document.contains("fitts") ? document["fitts"] : nlohmann::json::object();
  profile.fitts.a_ms = fitts.value("a_ms", 0.0);
  profile.fitts.b_ms_per_bit = fitts.value("b_ms_per_bit", 0.0);
  const auto speed = document.contains("speed") ? document["speed"] : nlohmann::json::object();
  if (speed.contains("template") && speed["template"].is_array()) {
    for (const auto &value : speed["template"]) {
      profile.speed.template_values.push_back(value.get<double>());
    }
  }
  profile.speed.template_points = speed.value("templatePoints", 0);
  if (speed.contains("meanTerminalRatio") && !speed["meanTerminalRatio"].is_null()) {
    profile.speed.mean_terminal_ratio = speed["meanTerminalRatio"].get<double>();
  }
  if (speed.contains("punch") && speed["punch"].is_object()) {
    const auto &punch = speed["punch"];
    MotionProfilePunch parsed;
    parsed.rise_t = punch.value("riseT", DEFAULT_PUNCH_RISE_T);
    parsed.cruise = punch.value("cruise", DEFAULT_PUNCH_CRUISE);
    parsed.ramp_t = punch.value("rampT", DEFAULT_PUNCH_RAMP_T);
    parsed.end = punch.value("end", 1.0);
    profile.speed.punch = parsed;
  }
  int positive = 0;
  for (const auto value : profile.speed.template_values) {
    if (std::isnan(value) || value < 0) {
      throw MkpError("motion profile: template value is negative or NaN");
    }
    if (value > 0) {
      ++positive;
    }
  }
  if (profile.speed.template_values.size() < 4 || positive == 0) {
    throw MkpError("motion profile: template needs at least 4 non-negative values with one positive");
  }
  if (document.contains("style") && document["style"].is_object()) {
    const auto &style = document["style"];
    const auto read_stat = [&style](const char *key) -> std::optional<MotionProfileStat> {
      if (!style.contains(key) || !style[key].is_object()) {
        return std::nullopt;
      }
      const auto &block = style[key];
      MotionProfileStat stat;
      stat.mean = block.value("mean", 0.0);
      stat.std_dev = block.value("std", 0.0);
      stat.count = block.value("count", 0);
      return stat;
    };
    profile.style.detour_ratio = read_stat("detourRatio");
    profile.style.reversals = read_stat("reversals");
    profile.style.jitter_px = read_stat("jitterPx");
  }
  return profile;
}

MotionProfile load_motion_profile(const std::string &path) {
  std::ifstream stream(path);
  if (!stream) {
    throw MkpError("motion profile: cannot read " + path);
  }
  const auto data = std::string{std::istreambuf_iterator<char>{stream}, std::istreambuf_iterator<char>{}};
  return parse_motion_profile(data);
}

std::vector<double> motion_profile_template(const MotionProfile &profile, int n) {
  if (n < 2) {
    n = 2;
  }
  std::vector<double> out(static_cast<std::size_t>(n));
  const auto &src = profile.speed.template_values;
  if (profile.speed.punch) {
    for (int k = 0; k < n; ++k) {
      const auto t = static_cast<double>(k) / (n - 1);
      out[static_cast<std::size_t>(k)] = std::max(0.02, punch_shape(t, *profile.speed.punch));
    }
    return out;
  }
  for (int k = 0; k < n; ++k) {
    const auto t = static_cast<double>(k) / (n - 1);
    const auto pos = t * static_cast<double>(src.size() - 1);
    auto i0 = static_cast<int>(std::floor(pos));
    auto i1 = i0 + 1;
    if (i1 > static_cast<int>(src.size()) - 1) {
      i1 = static_cast<int>(src.size()) - 1;
    }
    const auto frac = pos - static_cast<double>(i0);
    auto v = src[static_cast<std::size_t>(i0)] + (src[static_cast<std::size_t>(i1)] - src[static_cast<std::size_t>(i0)]) * frac;
    if (v < 0.02) {
      v = 0.02;
    }
    out[static_cast<std::size_t>(k)] = v;
  }
  return out;
}

double motion_profile_move_time(const MotionProfile &profile, double index_of_difficulty) {
  auto mt = profile.fitts.a_ms + profile.fitts.b_ms_per_bit * index_of_difficulty;
  if (mt < 80) {
    mt = 80;
  }
  if (mt > 3000) {
    mt = 3000;
  }
  return mt;
}

std::vector<MotionProfileStep> motion_profile_steps(const MotionProfile &profile, double from_x, double from_y, double to_x, double to_y,
                                                    double width) {
  constexpr int n = 24;
  const auto dx0 = to_x - from_x;
  const auto dy0 = to_y - from_y;
  const auto d = std::hypot(dx0, dy0);
  if (width <= 0) {
    width = 28;
  }
  const auto id = std::log2(d / width + 1);
  const auto mt_ms = motion_profile_move_time(profile, id);
  if (d < 2) {
    return {MotionProfileStep{static_cast<int>(round_half_away(dx0)), static_cast<int>(round_half_away(dy0)), 16}};
  }

  const auto tpl = motion_profile_template(profile, n);
  std::vector<double> cum(static_cast<std::size_t>(n), 0);
  const auto dtau = 1.0 / (n - 1);
  double area = 0;
  for (int k = 1; k < n; ++k) {
    area += ((tpl[static_cast<std::size_t>(k - 1)] + tpl[static_cast<std::size_t>(k)]) / 2) * dtau;
    cum[static_cast<std::size_t>(k)] = area;
  }
  auto sum = cum[static_cast<std::size_t>(n - 1)];
  if (sum == 0) {
    sum = 1;
  }

  auto ratio = profile.style.detour_ratio ? profile.style.detour_ratio->mean : 1.0;
  if (ratio < 1 || ratio > 2.2) {
    ratio = 1;
  }
  auto bulge = 0.0;
  if (ratio > 1.02 && d >= 8) {
    bulge = solve_bulge_amplitude(d, ratio);
  }
  auto revs = profile.style.reversals ? round_half_away(profile.style.reversals->mean) : 0.0;
  auto weave = 0.0;
  if (revs > 0 && d >= 24) {
    weave = std::min(revs * 1.2, 5.0);
  }
  auto jitter = profile.style.jitter_px ? profile.style.jitter_px->mean : 0.0;
  if (jitter < 0) {
    jitter = 0;
  }
  if (jitter > 6) {
    jitter = 6;
  }

  const auto nx = -dy0 / d;
  const auto ny = dx0 / d;
  const auto step_ms = mt_ms / (n - 1);
  std::vector<MotionProfileStep> out;
  out.reserve(static_cast<std::size_t>(n - 1));
  auto px = round_half_away(from_x);
  auto py = round_half_away(from_y);
  const auto total_dx = round_half_away(to_x) - px;
  const auto total_dy = round_half_away(to_y) - py;
  for (int k = 1; k < n; ++k) {
    const auto t = cum[static_cast<std::size_t>(k)] / sum;
    auto off = bulge * std::sin(PROFILE_PI * t) + weave * std::sin(revs * PROFILE_PI * t);
    if (jitter > 0) {
      /* Tapers to zero at both ends, like the browser synthesizer's tremor. */
      off += jitter * pseudo_noise(k) * std::sin(PROFILE_PI * t);
    }
    const auto x = round_half_away(from_x + total_dx * t + nx * off);
    const auto y = round_half_away(from_y + total_dy * t + ny * off);
    out.push_back(MotionProfileStep{static_cast<int>(x - px), static_cast<int>(y - py), step_ms});
    px = x;
    py = y;
  }
  return out;
}

void MotionProfileRegistry::add(const std::string &id, const MotionProfile &profile) {
  std::lock_guard<std::mutex> lock(mutex_);
  if (profiles_.find(id) == profiles_.end()) {
    order_.push_back(id);
  }
  profiles_[id] = profile;
}

void MotionProfileRegistry::load(const std::string &id, const std::string &path) { add(id, load_motion_profile(path)); }

std::vector<std::string> MotionProfileRegistry::list() const {
  std::lock_guard<std::mutex> lock(mutex_);
  return order_;
}

void MotionProfileRegistry::set_default(const std::string &id) {
  std::lock_guard<std::mutex> lock(mutex_);
  if (id.empty()) {
    default_id_.clear();
    return;
  }
  if (profiles_.find(id) == profiles_.end()) {
    throw MkpError("motion profile registry: no profile \"" + id + "\"");
  }
  default_id_ = id;
}

bool MotionProfileRegistry::remove(const std::string &id) {
  std::lock_guard<std::mutex> lock(mutex_);
  if (profiles_.find(id) == profiles_.end()) {
    return false;
  }
  profiles_.erase(id);
  const auto it = std::find(order_.begin(), order_.end(), id);
  if (it != order_.end()) {
    order_.erase(it);
  }
  if (default_id_ == id) {
    default_id_.clear();
  }
  return true;
}

const MotionProfile *MotionProfileRegistry::resolve(const std::string &id) const {
  std::lock_guard<std::mutex> lock(mutex_);
  const auto it = profiles_.find(id);
  return it == profiles_.end() ? nullptr : &it->second;
}

const MotionProfile *MotionProfileRegistry::default_profile() const {
  std::lock_guard<std::mutex> lock(mutex_);
  if (default_id_.empty()) {
    return nullptr;
  }
  const auto it = profiles_.find(default_id_);
  return it == profiles_.end() ? nullptr : &it->second;
}

int mouse_button_mask(const std::string &name) {
  std::string normalized;
  normalized.reserve(name.size());
  for (char ch : name) {
    normalized.push_back(static_cast<char>(std::tolower(static_cast<unsigned char>(ch))));
  }
  if (normalized == "left") return 1;
  if (normalized == "right") return 2;
  if (normalized == "both") return 3;
  if (normalized == "middle") return 4;
  if (normalized == "backward" || normalized == "backword") return 8;
  if (normalized == "forward" || normalized == "forword") return 16;
  return 0;
}

MouseMoveOffset &MouseMoveOffset::with_wheel(int value) {
  wheel = value;
  return *this;
}
MouseMoveOffset &MouseMoveOffset::without_wheel() {
  wheel.reset();
  return *this;
}
MouseMoveOffset &MouseMoveOffset::with_pause(int pause_ms) {
  pause = pause_ms;
  return *this;
}
MouseMoveOffset &MouseMoveOffset::without_pause() {
  pause.reset();
  return *this;
}
MouseMoveOffset &MouseMoveOffset::with_button(const std::string &button_name) {
  button = mouse_button_mask(button_name);
  return *this;
}
MouseMoveOffset &MouseMoveOffset::with_button_mask(int mask) {
  button = mask;
  return *this;
}
MouseMoveOffset &MouseMoveOffset::without_button() {
  button = 0;
  return *this;
}

M10Option &M10Option::set_button(int value) { button = value; return *this; }
M10Option &M10Option::with_button(int value) { return set_button(value); }
M10Option &M10Option::without_button() { button.reset(); return *this; }
M10Option &M10Option::set_x(int value) { x = value; return *this; }
M10Option &M10Option::set_y(int value) { y = value; return *this; }
M10Option &M10Option::set_wheel(int value) { wheel = value; return *this; }
M10Option &M10Option::with_async(bool value) { async_mode = value; sync_ignore_output = !value; return *this; }
M10Option &M10Option::with_sync_ignore_output(bool value) { sync_ignore_output = value; async_mode = !value; return *this; }
M10Option &M10Option::with_sync_output_timeout(int timeout_ms) { sync_output_timeout_ms = timeout_ms; return *this; }
bool M10Option::is_async() const { return async_mode && !sync_ignore_output; }

std::string M10Option::to_cli_fragment() const {
  std::vector<std::string> args;
  push_if(args, "--b", button);
  push_if(args, "--x", x);
  push_if(args, "--y", y);
  push_if(args, "--w", wheel);
  std::ostringstream out;
  for (std::size_t i = 0; i < args.size(); ++i) {
    if (i > 0) out << ' ';
    out << args[i];
  }
  return out.str();
}

KpadOption &KpadOption::with_keys(const std::vector<std::string> &value) {
  const auto [mods, normals] = split_keys(value);
  mod_keys = mods;
  keys = empty_keys();
  for (std::size_t i = 0; i < normals.size() && i < keys.size(); ++i) {
    keys[i] = normalize_kpad_key(normals[i]);
  }
  return *this;
}

KpadOption &KpadOption::with_key(const std::string &key) {
  keys = empty_keys();
  keys[0] = normalize_kpad_key(key);
  return *this;
}

KpadOption &KpadOption::with_mod_keys(const std::vector<std::string> &value) { mod_keys = value; return *this; }
KpadOption &KpadOption::with_delay(int value) { delay = value; return *this; }
KpadOption &KpadOption::with_release(int value) { release = value; return *this; }
KpadOption &KpadOption::with_hold() { release = 0; return *this; }
KpadOption &KpadOption::with_auto_release() { release = 1; return *this; }
KpadOption &KpadOption::with_duration(int value) { if (value > 1) release = value; return *this; }
KpadOption &KpadOption::with_verbose(bool value) { verbose = value; return *this; }
KpadOption &KpadOption::with_async(bool value) { async_mode = value; sync_ignore_output = !value; return *this; }
KpadOption &KpadOption::with_sync_ignore_output(bool value) { sync_ignore_output = value; async_mode = !value; return *this; }
KpadOption &KpadOption::with_sync_output_timeout(int timeout_ms) { sync_output_timeout_ms = timeout_ms; return *this; }
bool KpadOption::is_async() const { return async_mode && !sync_ignore_output; }

std::string KpadOption::to_cli_fragment() const {
  std::vector<std::string> args;
  const auto status = mod_status(mod_keys);
  if (!status.empty()) {
    args.insert(args.end(), {"--s", status});
  }
  for (std::size_t i = 0; i < keys.size(); ++i) {
    if (keys[i].empty()) continue;
    const auto code = key_name_to_hexcode(keys[i]);
    if (code.empty()) {
      throw std::runtime_error("unknown key name: " + keys[i]);
    }
    args.insert(args.end(), {"--x" + std::to_string(i + 1), code});
  }
  args.insert(args.end(), {"--rel", std::to_string(release), "--d", std::to_string(delay)});
  if (verbose) {
    args.insert(args.end(), {"--v", "1"});
  }
  std::ostringstream out;
  for (std::size_t i = 0; i < args.size(); ++i) {
    if (i > 0) out << ' ';
    out << args[i];
  }
  return out.str();
}

KpadOption &KpadOption::key_down(const std::string &key) {
  const auto commit = expand_kpad_input_key(key);
  if (commit.empty()) {
    return *this;
  }
  std::lock_guard<std::mutex> lock(g_kpad_mutex);
  auto next_mod = g_pressed_mod_keys;
  auto next_keys = g_pressed_keys;
  for (const auto &item : commit) {
    if (is_mod_key(item)) {
      append_once(next_mod, item);
    } else {
      append_once(next_keys, item);
    }
  }
  with_keys([&] {
    auto all = next_mod;
    all.insert(all.end(), next_keys.begin(), next_keys.end());
    return all;
  }());
  with_mod_keys(next_mod).with_hold();
  commit_keys_ = commit;
  commit_is_down_ = true;
  return *this;
}

std::pair<std::optional<KpadOption>, std::optional<KpadOption>> KpadOption::key_up(const std::string &key) const {
  const auto release_keys = expand_kpad_input_key(key);
  if (release_keys.empty()) {
    return {std::nullopt, std::nullopt};
  }
  std::lock_guard<std::mutex> lock(g_kpad_mutex);
  auto release_mod = g_pressed_mod_keys;
  auto next_mod = g_pressed_mod_keys;
  auto next_keys = g_pressed_keys;
  for (const auto &item : release_keys) {
    if (is_mod_key(item)) {
      remove_once(next_mod, item);
    } else {
      remove_once(next_keys, item);
    }
  }

  KpadOption release_opt;
  release_opt.with_delay(delay).with_verbose(verbose).with_async(async_mode).with_keys(release_keys).with_auto_release();
  release_opt.sync_ignore_output = sync_ignore_output;
  release_opt.sync_output_timeout_ms = sync_output_timeout_ms;
  if (std::any_of(release_keys.begin(), release_keys.end(), [](const auto &value) { return is_mod_key(value); })) {
    release_opt.with_mod_keys(release_mod);
  }

  KpadOption remain_opt;
  remain_opt.with_delay(delay).with_verbose(verbose).with_async(async_mode);
  remain_opt.sync_ignore_output = sync_ignore_output;
  remain_opt.sync_output_timeout_ms = sync_output_timeout_ms;
  auto remain = next_mod;
  remain.insert(remain.end(), next_keys.begin(), next_keys.end());
  if (!remain.empty()) {
    remain_opt.with_keys(remain);
    if (std::any_of(release_keys.begin(), release_keys.end(), [](const auto &value) { return is_mod_key(value); })) {
      remain_opt.with_mod_keys(next_mod);
    }
  } else {
    remain_opt.with_key("NONE").with_hold();
  }
  remain_opt.commit_keys_ = release_keys;
  remain_opt.commit_is_down_ = false;
  return {release_opt, remain_opt};
}

void KpadOption::commit_state() {
  std::lock_guard<std::mutex> lock(g_kpad_mutex);
  for (const auto &item : commit_keys_) {
    if (is_mod_key(item)) {
      if (commit_is_down_) append_once(g_pressed_mod_keys, item); else remove_once(g_pressed_mod_keys, item);
    } else {
      if (commit_is_down_) append_once(g_pressed_keys, item); else remove_once(g_pressed_keys, item);
    }
  }
  commit_keys_.clear();
}

void reset_kpad_pressed_caches() {
  std::lock_guard<std::mutex> lock(g_kpad_mutex);
  g_pressed_mod_keys.clear();
  g_pressed_keys.clear();
}

void from_json(const nlohmann::json &j, SN &value) { value.sn = j.value("sn", ""); }
void to_json(nlohmann::json &j, const SN &value) { j = nlohmann::json{{"sn", value.sn}}; }
void from_json(const nlohmann::json &j, Heartbeat &value) { value.timetamp = j.value("timetamp", 0LL); }
void to_json(nlohmann::json &j, const Heartbeat &value) { j = nlohmann::json{{"timetamp", value.timetamp}}; }
void from_json(const nlohmann::json &j, MKPVersion &value) {
  if (j.contains("app")) value.app = j["app"].get<std::string>();
  if (j.contains("boot")) value.boot = j["boot"].get<std::string>();
  if (j.contains("hw")) value.hw = j["hw"].get<std::string>();
  if (j.contains("aver") && !value.app) value.app = j["aver"].get<std::string>();
  if (j.contains("uver") && !value.boot) value.boot = j["uver"].get<std::string>();
  value.raw = j;
}
void to_json(nlohmann::json &j, const MKPVersion &value) {
  j = value.raw.is_null() ? nlohmann::json::object() : value.raw;
  if (value.app) j["app"] = *value.app;
  if (value.boot) j["boot"] = *value.boot;
  if (value.hw) j["hw"] = *value.hw;
}
void from_json(const nlohmann::json &j, LogLength &value) { value.seconds = j.value("seconds", 0); value.milsec = j.value("milsec", 0); }
void to_json(nlohmann::json &j, const LogLength &value) { j = nlohmann::json{{"seconds", value.seconds}, {"milsec", value.milsec}}; }
void from_json(const nlohmann::json &j, LogInfo &value) {
  value.name = j.contains("name") ? std::optional<std::string>(j["name"].get<std::string>()) : std::nullopt;
  value.path = j.contains("path") ? std::optional<std::string>(j["path"].get<std::string>()) : std::nullopt;
  value.size = j.value("size", 0);
  value.seconds = j.value("seconds", 0);
  value.milsec = j.value("milsec", 0);
  value.width = j.value("width", 0);
  value.heigh = j.value("heigh", 0);
  value.stpos = j.contains("stpos") ? j["stpos"] : nlohmann::json::object();
  value.raw = j;
}
void to_json(nlohmann::json &j, const LogInfo &value) {
  j = value.raw.is_null() ? nlohmann::json::object() : value.raw;
  if (value.name) j["name"] = *value.name;
  if (value.path) j["path"] = *value.path;
  j["size"] = value.size;
  j["seconds"] = value.seconds;
  j["milsec"] = value.milsec;
  j["width"] = value.width;
  j["heigh"] = value.heigh;
  j["stpos"] = value.stpos;
}
void from_json(const nlohmann::json &j, AHTTPBase &value) { value.ahttpbase = j.value("ahttpbase", ""); }
void to_json(nlohmann::json &j, const AHTTPBase &value) { j = nlohmann::json{{"ahttpbase", value.ahttpbase}}; }
void from_json(const nlohmann::json &j, FileNode &value) {
  value.name = j.value("name", "");
  value.path = j.value("path", "");
  value.type = j.value("type", "");
  value.size = j.value("size", 0);
  value.display_name = j.value("displayName", "");
  value.contents.clear();
  if (j.contains("contents") && j["contents"].is_array()) {
    value.contents = j["contents"].get<std::vector<FileNode>>();
  }
}
void to_json(nlohmann::json &j, const FileNode &value) {
  j = nlohmann::json{{"name", value.name}, {"path", value.path}, {"type", value.type}, {"size", value.size}, {"displayName", value.display_name}, {"contents", value.contents}};
}
void from_json(const nlohmann::json &j, FileSystem &value) {
  if (j.contains("rootDir") && j["rootDir"].is_object()) {
    value.root_dir = j["rootDir"].get<FileNode>();
  }
  value.error = j.value("error", "");
  value.raw = j;
}
void to_json(nlohmann::json &j, const FileSystem &value) {
  j = value.raw.is_null() ? nlohmann::json::object() : value.raw;
  if (value.root_dir) j["rootDir"] = *value.root_dir;
  j["error"] = value.error;
}
void from_json(const nlohmann::json &j, ActionDump &value) {
  value.actions = j.contains("actions") ? j["actions"] : (j.contains("events") ? j["events"] : nlohmann::json::array());
  value.meta = j.contains("meta") ? j["meta"] : nlohmann::json::object();
  value.raw = j;
}
void to_json(nlohmann::json &j, const ActionDump &value) {
  j = value.raw.is_null() ? nlohmann::json::object() : value.raw;
  j["actions"] = value.actions;
  j["meta"] = value.meta;
}

} // namespace mkp

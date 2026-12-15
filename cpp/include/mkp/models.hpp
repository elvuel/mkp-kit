#pragma once

#include <array>
#include <map>
#include <mutex>
#include <optional>
#include <string>
#include <utility>
#include <vector>

#include <nlohmann/json.hpp>

namespace mkp {

struct SN {
  std::string sn;
};

struct Heartbeat {
  long long timetamp = 0;
};

struct MKPVersion {
  std::optional<std::string> app;
  std::optional<std::string> boot;
  std::optional<std::string> hw;
  nlohmann::json raw;
};

struct LogLength {
  int seconds = 0;
  int milsec = 0;
};

struct LogInfo {
  std::optional<std::string> name;
  std::optional<std::string> path;
  int size = 0;
  int seconds = 0;
  int milsec = 0;
  int width = 0;
  int heigh = 0;
  nlohmann::json stpos;
  nlohmann::json raw;
};

struct AHTTPBase {
  std::string ahttpbase;
};

struct FileNode {
  std::string name;
  std::string path;
  std::string type;
  int size = 0;
  std::string display_name;
  std::vector<FileNode> contents;
};

struct FileSystem {
  std::optional<FileNode> root_dir;
  std::string error;
  nlohmann::json raw;
};

struct ActionDump {
  nlohmann::json actions;
  nlohmann::json meta;
  nlohmann::json raw;
};

struct SerialPortStatus {
  std::string name;
  bool port_open = false;
  int sync_output_timeout_ms = 10000;
  bool transport_configured = false;
};

struct LogOption {
  int width = 0;
  int height = 0;
  int stposx = -1;
  int stposy = -1;
  std::vector<std::string> cli_args() const;
};

struct JoinOption {
  std::string ssid;
  std::string password;
  std::vector<std::string> cli_args() const;
};

struct WifiAutoOption {
  std::string state;
  std::vector<std::string> cli_args() const;
};

struct AGetOption {
  std::string filepath;
  std::vector<std::string> cli_args() const;
};

struct APutOption {
  std::string filepath;
  std::vector<std::string> cli_args() const;
};

struct AJSON2LogOption {
  std::string jsonpath;
  std::string savepath;
  std::vector<std::string> cli_args() const;
};

struct AHTTPBaseOption {
  std::string ahttpbase;
  std::vector<std::string> cli_args() const;
};

/* Motion profiles: the mkp-motion-profile/1 artifact produced by
   trajectory-collector, parsed and replayed as m10 step sequences.

   The synthesis semantics mirror trajectory-collector/js/mkp-synth.js so every
   language port produces the same hand from the same profile. */

/* MOTION_PROFILE_FORMAT is the only accepted format tag. */
inline constexpr const char *MOTION_PROFILE_FORMAT = "mkp-motion-profile/1";

/* MotionProfileFitts carries the Fitts-law fit that sets each move's duration. */
struct MotionProfileFitts {
  double a_ms = 0;
  double b_ms_per_bit = 0;
};

/* MotionProfilePunch holds custom punch-curve breakpoints. Absent means the
   built-in breakpoints apply. */
struct MotionProfilePunch {
  double rise_t = 0.18;
  double cruise = 0.75;
  double ramp_t = 0.68;
  double end = 1;
};

/* MotionProfileSpeed carries the normalized speed template every move follows. */
struct MotionProfileSpeed {
  std::vector<double> template_values;
  int template_points = 0;
  std::optional<double> mean_terminal_ratio;
  std::optional<MotionProfilePunch> punch;
};

/* MotionProfileStat is one {mean, std, count} shaping statistic. */
struct MotionProfileStat {
  double mean = 0;
  double std_dev = 0;
  int count = 0;
};

/* MotionProfileStyle carries the per-move shaping statistics. */
struct MotionProfileStyle {
  std::optional<MotionProfileStat> detour_ratio;
  std::optional<MotionProfileStat> reversals;
  std::optional<MotionProfileStat> jitter_px;
};

/* MotionProfile is one parsed mkp-motion-profile/1 document. */
struct MotionProfile {
  std::string format;
  std::string unit;
  MotionProfileFitts fitts;
  MotionProfileSpeed speed;
  MotionProfileStyle style;
};

/* MotionProfileStep is one synthesized m10 step: an integer displacement from
   the previous point and the delay to wait after sending it. */
struct MotionProfileStep {
  int rel_x = 0;
  int rel_y = 0;
  double delay_ms = 0;
};

/* parse_motion_profile decodes and validates a profile document. It throws
   MkpError on a wrong format tag and on a template that cannot shape a move. */
MotionProfile parse_motion_profile(const std::string &data);

/* load_motion_profile reads and parses a profile from disk. */
MotionProfile load_motion_profile(const std::string &path);

/* motion_profile_template resamples the profile's template to n points, or
   samples the punch curve when the profile carries one. */
std::vector<double> motion_profile_template(const MotionProfile &profile, int n);

/* motion_profile_move_time is the Fitts-law duration for an index of
   difficulty, clamped to the same 80-3000 ms window the browser synthesizer uses. */
double motion_profile_move_time(const MotionProfile &profile, double index_of_difficulty);

/* motion_profile_steps builds the m10 step sequence for one from -> to move.
   Delays split the move time evenly while displacements follow the speed
   template, so a rising template tail accelerates into the target. Integer
   steps always sum exactly to the rounded pixel delta. */
std::vector<MotionProfileStep> motion_profile_steps(const MotionProfile &profile, double from_x, double from_y, double to_x, double to_y,
                                                    double width = 28);

/* MotionProfileRegistry holds loaded profiles and which one is default. A
   missing id resolves to nullptr rather than an error, so callers can fall back
   to a plain move. */
class MotionProfileRegistry {
public:
  /* add stores a profile under id, replacing any previous one. */
  void add(const std::string &id, const MotionProfile &profile);
  /* load reads a profile from path and stores it under id. */
  void load(const std::string &id, const std::string &path);
  /* list returns the stored ids in insertion order. */
  std::vector<std::string> list() const;
  /* set_default marks id as the default. An empty id clears the default, and an
     unknown id throws MkpError. */
  void set_default(const std::string &id);
  /* remove drops a profile, clearing the default when it was the one removed. */
  bool remove(const std::string &id);
  /* resolve returns the profile for id, or nullptr when it is absent. */
  const MotionProfile *resolve(const std::string &id) const;
  /* default_profile returns the default profile, or nullptr when none is set. */
  const MotionProfile *default_profile() const;

private:
  mutable std::mutex mutex_;
  std::map<std::string, MotionProfile> profiles_;
  std::vector<std::string> order_;
  std::string default_id_;
};

int mouse_button_mask(const std::string &name);

struct MouseMoveOffset {
  int x = 0;
  int y = 0;
  std::optional<int> wheel;
  std::optional<int> button;
  std::optional<int> pause;

  MouseMoveOffset &with_wheel(int value);
  MouseMoveOffset &without_wheel();
  MouseMoveOffset &with_pause(int pause_ms);
  MouseMoveOffset &without_pause();
  MouseMoveOffset &with_button(const std::string &button_name);
  MouseMoveOffset &with_button_mask(int mask);
  MouseMoveOffset &without_button();
};

struct M10Option {
  std::optional<int> button;
  std::optional<int> x;
  std::optional<int> y;
  std::optional<int> wheel;
  bool async_mode = true;
  bool sync_ignore_output = false;
  std::optional<int> sync_output_timeout_ms;

  M10Option &set_button(int value);
  M10Option &with_button(int value);
  M10Option &without_button();
  M10Option &set_x(int value);
  M10Option &set_y(int value);
  M10Option &set_wheel(int value);
  M10Option &with_async(bool value);
  M10Option &with_sync_ignore_output(bool value);
  M10Option &with_sync_output_timeout(int timeout_ms);
  bool is_async() const;
  std::string to_cli_fragment() const;
};

struct KpadOption {
  std::vector<std::string> mod_keys;
  std::array<std::string, 6> keys{};
  int release = 0;
  int delay = 0;
  bool verbose = false;
  bool async_mode = true;
  bool sync_ignore_output = false;
  std::optional<int> sync_output_timeout_ms;

  KpadOption &with_keys(const std::vector<std::string> &value);
  KpadOption &with_key(const std::string &key);
  KpadOption &with_mod_keys(const std::vector<std::string> &value);
  KpadOption &with_delay(int value);
  KpadOption &with_release(int value);
  KpadOption &with_hold();
  KpadOption &with_auto_release();
  KpadOption &with_duration(int value);
  KpadOption &with_verbose(bool value);
  KpadOption &with_async(bool value);
  KpadOption &with_sync_ignore_output(bool value);
  KpadOption &with_sync_output_timeout(int timeout_ms);
  bool is_async() const;
  std::string to_cli_fragment() const;
  KpadOption &key_down(const std::string &key);
  std::pair<std::optional<KpadOption>, std::optional<KpadOption>> key_up(const std::string &key) const;
  void commit_state();

private:
  std::vector<std::string> commit_keys_;
  bool commit_is_down_ = false;
};

void reset_kpad_pressed_caches();

void from_json(const nlohmann::json &j, SN &value);
void to_json(nlohmann::json &j, const SN &value);
void from_json(const nlohmann::json &j, Heartbeat &value);
void to_json(nlohmann::json &j, const Heartbeat &value);
void from_json(const nlohmann::json &j, MKPVersion &value);
void to_json(nlohmann::json &j, const MKPVersion &value);
void from_json(const nlohmann::json &j, LogLength &value);
void to_json(nlohmann::json &j, const LogLength &value);
void from_json(const nlohmann::json &j, LogInfo &value);
void to_json(nlohmann::json &j, const LogInfo &value);
void from_json(const nlohmann::json &j, AHTTPBase &value);
void to_json(nlohmann::json &j, const AHTTPBase &value);
void from_json(const nlohmann::json &j, FileNode &value);
void to_json(nlohmann::json &j, const FileNode &value);
void from_json(const nlohmann::json &j, FileSystem &value);
void to_json(nlohmann::json &j, const FileSystem &value);
void from_json(const nlohmann::json &j, ActionDump &value);
void to_json(nlohmann::json &j, const ActionDump &value);

} // namespace mkp

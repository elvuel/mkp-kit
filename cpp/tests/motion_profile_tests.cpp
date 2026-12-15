#include <catch2/catch_test_macros.hpp>

#include <cmath>

#include "mkp/error.hpp"
#include "mkp/models.hpp"

namespace {

const char *probe_profile = R"({
  "format": "mkp-motion-profile/1",
  "unit": "px",
  "fitts": { "a_ms": 120, "b_ms_per_bit": 2 },
  "speed": { "templatePoints": 24, "template": [0.02,0.14,0.38,0.72,0.95,1,0.92,0.78,0.6,0.44,0.32,0.24,0.18,0.13,0.1,0.08,0.06,0.05,0.04,0.03,0.02,0.02,0.01,0.01] },
  "style": { "detourRatio": { "mean": 1.06, "count": 12 } }
})";

/* Hoisted out of the assertion macros: the preprocessor splits macro arguments
   on commas inside R"(...)" raw strings. */
const char *bad_format_profile = "{\"format\":\"other\",\"speed\":{\"template\":[1,2,3,4]}}";
const char *short_template_profile = "{\"format\":\"mkp-motion-profile/1\",\"speed\":{\"template\":[1,2]}}";

} // namespace

TEST_CASE("parse_motion_profile rejects a bad format tag", "[motion-profile]") {
  REQUIRE_THROWS_AS(mkp::parse_motion_profile(bad_format_profile), mkp::MkpError);
}

TEST_CASE("parse_motion_profile rejects a short template", "[motion-profile]") {
  REQUIRE_THROWS_AS(mkp::parse_motion_profile(short_template_profile), mkp::MkpError);
}

TEST_CASE("motion profile steps land exactly on the target", "[motion-profile]") {
  const auto profile = mkp::parse_motion_profile(probe_profile);
  const auto steps = mkp::motion_profile_steps(profile, 10, 20, 310, 220, 28);
  int sum_x = 0;
  int sum_y = 0;
  for (const auto &step : steps) {
    sum_x += step.rel_x;
    sum_y += step.rel_y;
  }
  REQUIRE(sum_x == 300);
  REQUIRE(sum_y == 200);
}

TEST_CASE("motion profile registry resolves missing ids to null and clears the default on remove", "[motion-profile]") {
  mkp::MotionProfileRegistry registry;
  const auto profile = mkp::parse_motion_profile(probe_profile);
  registry.add("a", profile);
  REQUIRE(registry.resolve("missing") == nullptr);
  registry.set_default("a");
  REQUIRE(registry.default_profile() != nullptr);
  REQUIRE(registry.remove("a"));
  REQUIRE(registry.default_profile() == nullptr);
  REQUIRE(registry.list().empty());
}
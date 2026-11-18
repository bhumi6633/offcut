#include "contour_search.hpp"
#include <stdexcept>

#include <catch2/catch_test_macros.hpp>

using namespace offcut;

static NestingRequest interlocking() {
    return {{100, 100}, 0, 0, {
        {"A", {{0, 0}, {100, 0}, {100, 40}, {40, 40}, {40, 100}, {0, 100}}, 1, false},
        {"B", {{0, 0}, {60, 0}, {60, 60}, {0, 60}}, 1, false},
    }};
}

TEST_CASE("Contour interlocking improves independently validated utilization") {
    const auto result = compare_layouts(interlocking(), {2000, 24000, 5000});
    CHECK(result.shelf.validation.violations.empty());
    CHECK(result.contour.validation.violations.empty());
    CHECK(result.shelf.validation.metrics.placed_area_mm2 == 6400);
    CHECK(result.contour.validation.metrics.placed_area_mm2 == 10000);
    CHECK(result.contour.validation.metrics.utilization_percent == 100);
    REQUIRE(result.contour.layout.placements.size() == 2);
    CHECK(result.contour.layout.placements[1].instance_id == "B:1");
    CHECK(result.contour.layout.placements[1].x_mm == 40);
    CHECK(result.contour.layout.placements[1].y_mm == 40);
    CHECK(result.recommended_algorithm == "contour_candidate_v1");
    CHECK(result.contour.search_complete);

    const auto repeated = compare_layouts(interlocking(), {2000, 24000, 5000});
    CHECK(repeated.contour.layout.placements == result.contour.layout.placements);
    CHECK(repeated.contour.candidate_evaluations == result.contour.candidate_evaluations);
}

TEST_CASE("Bounded contour search preserves a valid shelf fallback") {
    SearchBudget budget{2000, 24000, 5000};
    std::string reason;
    auto request = interlocking();
    SECTION("Evaluation limit") { budget.candidate_evaluations = 0; reason = "evaluation_budget"; }
    SECTION("Construction limit") { budget.candidate_constructions = 0; reason = "construction_budget"; }
    SECTION("Deadline") { budget.deadline_ms = 0; reason = "deadline"; }
    SECTION("Geometry limit") { request.parts[1].quantity = 24; reason = "geometry_limit"; }
    const auto result = compare_layouts(request, budget);
    CHECK(result.contour.stop_reason == reason);
    CHECK_FALSE(result.contour.search_complete);
    CHECK(result.contour.validation.violations.empty());
    CHECK(result.shelf.validation.violations.empty());
    CHECK(result.recommended_algorithm == "shelf_baseline_v1");
}

TEST_CASE("Contour spacing, partial fits and rotation retain honest recommendations") {
    const Part rect{"R", {{0, 0}, {100, 0}, {100, 60}, {0, 60}}, 3, false};
    NestingRequest request{{205, 60}, 0, 5, {rect}};
    const auto spaced = compare_layouts(request, {2000, 24000, 5000});
    CHECK(spaced.contour.validation.violations.empty());
    REQUIRE(spaced.contour.layout.placements.size() == 2);
    CHECK(spaced.contour.layout.placements[1].x_mm == 105);
    REQUIRE(spaced.contour.layout.unplaced.size() == 1);
    CHECK(spaced.contour.layout.unplaced[0].reason == "not_placed_by_contour");
    CHECK(spaced.recommended_algorithm == "shelf_baseline_v1");

    request.sheet = {60, 100};
    request.parts[0].quantity = 1;
    request.parts[0].allow_rotation = true;
    const auto rotated = compare_layouts(request, {2000, 24000, 5000});
    REQUIRE(rotated.contour.layout.placements.size() == 1);
    CHECK(rotated.contour.layout.placements[0].rotation_deg == 90);
    CHECK(rotated.contour.validation.violations.empty());
    CHECK(rotated.recommended_algorithm == "shelf_baseline_v1");
}

TEST_CASE("Native solve control reports work and cooperatively stops a cancelled solve") {
    SolveControl control;
    const auto result = compare_layouts(interlocking(), {2000, 24000, 5000}, &control);
    CHECK(control.candidate_evaluations() == result.contour.candidate_evaluations);
    CHECK(control.completed_strategy_passes() == 4);  // Shelf and the three contour orders.
    control.request_cancel();
    CHECK_THROWS_AS(compare_layouts(interlocking(), {}, &control), std::runtime_error);
    CHECK_THROWS_AS(solve_shelves(interlocking(), &control), std::runtime_error);
}

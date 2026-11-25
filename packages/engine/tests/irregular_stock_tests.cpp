#include "nesting.hpp"
#include "contour_search.hpp"
#include "remnants.hpp"

#include <algorithm>
#include <stdexcept>
#include <catch2/catch_test_macros.hpp>

using namespace offcut;

static std::vector<Point> rect(double w, double h, double x = 0, double y = 0) {
    return {{x, y}, {x+w, y}, {x+w, y+h}, {x, y+h}};
}

static NestingRequest l_stock(double w, double h, double margin = 0) {
    return {{100,100}, margin, 0, {{"part", rect(w,h), 1, false}},
            {{0,0},{100,0},{100,40},{40,40},{40,100},{0,100}}};
}

static Layout placed(double w, double h, double x, double y) {
    return {{{"part", "part:1", 0, x, y, rect(w,h,x,y)}}, {}};
}

static bool has(const LayoutValidation& validation, const char* code) {
    return std::ranges::any_of(validation.violations, [&](const auto& issue) { return issue.code == code; });
}

TEST_CASE("Irregular validation distinguishes stock area from its bounding box") {
    const auto stock = l_stock(100,40);
    const auto checked = validate_layout(stock, placed(100,40,0,0));
    CHECK(checked.violations.empty());
    CHECK(checked.metrics.sheet_area_mm2 == 6400);
    CHECK(checked.metrics.utilization_percent == 62.5);
    CHECK_THROWS_AS(solve_shelves(stock), std::invalid_argument);
    CHECK(has(validate_layout(l_stock(60,60), placed(60,60,40,40)), "outside_stock_region"));
}

TEST_CASE("Irregular validation checks the complete polygon and edge margin") {
    CHECK(has(validate_layout(l_stock(100,40,1), placed(100,40,0,0)), "edge_margin_violation"));
    CHECK(validate_layout(l_stock(98,38,1), placed(98,38,1,1)).violations.empty());
    auto corrupted = placed(98,38,1,1);
    corrupted.placements[0].outline_mm[0].x += 1;
    CHECK(has(validate_layout(l_stock(98,38,1), corrupted), "outline_mismatch"));

    NestingRequest u{{100,100},0,0,{{"part",rect(80,10),1,false}},
        {{0,0},{100,0},{100,100},{70,100},{70,30},{30,30},{30,100},{0,100}}};
    CHECK(has(validate_layout(u, placed(80,10,10,60)), "outside_stock_region"));
    CHECK(validate_layout(u, placed(80,10,10,10)).violations.empty());
}

TEST_CASE("Irregular candidates find complete, partial and empty layouts under fixed budgets") {
    const SearchBudget budget{2000, 24000, 5000};
    auto request = l_stock(100,40);
    const auto solved = solve_irregular(request, budget);
    REQUIRE(solved.layout.placements.size() == 1);
    CHECK(solved.validation.violations.empty());
    CHECK(solved.validation.metrics.utilization_percent == 62.5);
    const auto repeated = solve_irregular(request, budget);
    CHECK(repeated.layout.placements == solved.layout.placements);
    CHECK(repeated.candidate_evaluations == solved.candidate_evaluations);

    request.parts[0].quantity = 2;
    const auto partial = solve_irregular(request, budget);
    CHECK(partial.layout.placements.size() == 1);
    REQUIRE(partial.layout.unplaced.size() == 1);
    CHECK(partial.layout.unplaced[0].reason == "not_placed_by_search");
    const auto empty = solve_irregular(l_stock(60,60), budget);
    CHECK(empty.layout.placements.empty());
    CHECK(empty.validation.violations.empty());
}

TEST_CASE("Stock boundary candidates work with an exterior bounding-box origin and allowed rotation") {
    const SearchBudget budget{2000, 24000, 5000};
    NestingRequest triangle{{100,100},0,0,{{"part",rect(10,10),1,false}},
        {{0,70},{70,0},{100,100}}};
    const auto result = solve_irregular(triangle, budget);
    REQUIRE(result.layout.placements.size() == 1);
    CHECK(result.layout.placements[0].x_mm + result.layout.placements[0].y_mm > 0);
    CHECK(result.validation.violations.empty());

    NestingRequest arm{{100,40},0,0,{{"part",rect(40,100),1,true}},
        {{0,0},{100,0},{100,40},{0,40}}};
    const auto rotated = solve_irregular(arm, budget);
    REQUIRE(rotated.layout.placements.size() == 1);
    CHECK(rotated.layout.placements[0].rotation_deg == 90);
    CHECK(rotated.validation.violations.empty());
}

TEST_CASE("Irregular search respects positive margin, spacing and work stops") {
    auto request = l_stock(20,20,5);
    request.part_spacing_mm = 5;
    request.parts[0].quantity = 2;
    const auto result = solve_irregular(request, {2000, 24000, 5000});
    CHECK(result.layout.placements.size() == 2);
    CHECK(result.validation.violations.empty());

    for (const auto budget : {SearchBudget{1,24000,5000}, SearchBudget{2000,1,5000}, SearchBudget{2000,24000,0}}) {
        const auto stopped = solve_irregular(request, budget);
        CHECK_FALSE(stopped.search_complete);
        CHECK(stopped.stop_reason != "completed");
        CHECK(stopped.validation.violations.empty());
        CHECK(stopped.layout.placements.size() + stopped.layout.unplaced.size() == 2);
    }
}

TEST_CASE("Irregular remainder subtracts parts from actual stock and preserves local coordinates") {
    const auto request = l_stock(100,40);
    const auto remainder = nominal_remainder(request, placed(100,40,0,0));
    CHECK(remainder.stock_area_mm2 == 6400);
    CHECK(remainder.occupied_area_mm2 == 4000);
    CHECK(remainder.remainder_area_mm2 == 2400);
    REQUIRE(remainder.components.size() == 1);
    CHECK(remainder.components[0].outer == rect(40,60,0,40));
    CHECK(remainder.components[0].holes.empty());
    const auto child = validate_retained(remainder.components, {{rect(40,60), 0, {0,40}}});
    REQUIRE(child.size() == 1);
    CHECK(child[0].outline == rect(40,60));
    CHECK(child[0].placed == rect(40,60,0,40));
}

TEST_CASE("Fixed placements preserve validity under winding and source translation") {
    for (const auto shift : {Point{0, 0}, Point{100000, -200000}, Point{-1000000, 500000}}) {
        CAPTURE(shift.x, shift.y);
        auto request = l_stock(10, 10, 1);
        request.parts[0].quantity = 2;
        std::ranges::reverse(request.stock_outline_mm);
        std::ranges::reverse(request.parts[0].outline_mm);
        for (auto& point : request.parts[0].outline_mm) {
            point.x += shift.x;
            point.y += shift.y;
        }
        Layout fixed{{{"part", "part:1", 0, 1, 1, rect(10, 10, 1, 1)},
                      {"part", "part:2", 0, 13, 1, rect(10, 10, 13, 1)}}, {}};
        for (auto& placement : fixed.placements) std::ranges::reverse(placement.outline_mm);
        request.part_spacing_mm = 2;
        const auto contact = validate_layout(request, fixed);
        CHECK(contact.violations.empty());
        CHECK(contact.metrics.placed_area_mm2 == 200);
        CHECK(contact.metrics.sheet_area_mm2 == 6400);
        for (const auto spacing : {2.0001, 3.0, 20.0}) {
            CAPTURE(spacing);
            request.part_spacing_mm = spacing;
            CHECK(has(validate_layout(request, fixed), "part_spacing_violation"));
        }
    }
}

TEST_CASE("Validation diagnostics retain canonical affected instances and bounded evidence") {
    NestingRequest request{{100, 100}, 2, 3, {{"part", rect(10, 10), 2, true}}};
    Layout layout{{{"part", "part:1", 90, 1, 2, {{11,2},{11,12},{1,12},{1,2}}},
                   {"part", "part:2", 0, 12, 2, rect(10, 10, 12, 2)}}, {}};
    const auto checked = validate_layout(request, layout);
    REQUIRE(checked.violations.size() == 2);
    CHECK(checked.violations[0].code == "edge_margin_violation");
    CHECK(checked.violations[0].instance_ids == std::vector<std::string>{"part:1"});
    CHECK(checked.violations[0].required_mm == 2);
    CHECK(checked.violations[0].measured_mm == 1);
    CHECK(checked.violations[1].code == "part_spacing_violation");
    CHECK(checked.violations[1].instance_ids == std::vector<std::string>{"part:1", "part:2"});
    CHECK(checked.violations[1].required_mm == 3);
    CHECK_FALSE(checked.violations[1].measured_mm.has_value());

    layout.placements[0].outline_mm[0] = {-1, -1};
    const auto corrupt = validate_layout(request, layout);
    CHECK(has(corrupt, "outline_mismatch"));
    REQUIRE(corrupt.diagnostic_placements.size() == 2);
    CHECK(corrupt.diagnostic_placements[0].outline_mm.front() == Point{11, 2});
    request.parts[0].allow_rotation = false;
    CHECK(has(validate_layout(request, layout), "forbidden_rotation"));
    layout.placements[1].part_id = "unknown";
    layout.placements[1].instance_id = "part:1";
    const auto broken = validate_layout(request, layout);
    CHECK(has(broken, "duplicate_instance_id"));
    CHECK(has(broken, "unknown_part_id"));
    REQUIRE(broken.violations.back().code == "count_mismatch");
    CHECK(broken.violations.back().instance_ids == std::vector<std::string>{"part:2"});

    layout.placements[1].part_id = "part";
    layout.placements[1].instance_id = "part:99";
    CHECK(has(validate_layout(request, layout), "invalid_instance_id"));

    request.parts[0].quantity = 40;
    layout.placements.clear();
    for (int i = 1; i <= 40; ++i) {
        layout.placements.push_back({"part", "part:" + std::to_string(i), 0, 3, 3, rect(10, 10, 3, 3)});
    }
    const auto crowded = validate_layout(request, layout);
    REQUIRE(crowded.violations.size() == 64);
    CHECK(crowded.violations_truncated);
    CHECK(crowded.diagnostic_placements.size() == 32);
    CHECK(crowded.preview_truncated);
}

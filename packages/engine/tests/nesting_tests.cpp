#include "nesting.hpp"

#include <algorithm>
#include <catch2/catch_test_macros.hpp>

using namespace offcut;

static Part rectangle(std::string id = "rect", std::size_t quantity = 1, bool rotate = false) {
    return {id, {{0, 0}, {100, 0}, {100, 60}, {0, 60}}, quantity, rotate};
}

TEST_CASE("Shelf accepts exact fits with zero spacing and margins") {
    NestingRequest request{{200, 120}, 0, 0, {rectangle("rect", 4)}};
    SECTION("Edge margin") {
        request.sheet = {210, 130};
        request.edge_margin_mm = 5;
    }
    SECTION("Spacing and margin") {
        request.sheet = {213, 133};
        request.edge_margin_mm = 5;
        request.part_spacing_mm = 3;
    }

    const auto layout = solve_shelves(request);
    REQUIRE(layout.placements.size() == 4);
    CHECK(layout.unplaced.empty());
    CHECK(layout.placements[0].x_mm == request.edge_margin_mm);
    CHECK(layout.placements[0].y_mm == request.edge_margin_mm);
    CHECK(layout.placements[3].x_mm == 100 + request.edge_margin_mm + request.part_spacing_mm);
    CHECK(layout.placements[3].y_mm == 60 + request.edge_margin_mm + request.part_spacing_mm);
}

TEST_CASE("Rotation-only fit uses an exact counterclockwise transform") {
    NestingRequest request{{60, 100}, 0, 0, {rectangle()}};
    const auto disabled = solve_shelves(request);
    CHECK(disabled.placements.empty());
    REQUIRE(disabled.unplaced.size() == 1);
    CHECK(disabled.unplaced[0].reason == "exceeds_sheet_bounds");

    request.parts[0].allow_rotation = true;
    const auto layout = solve_shelves(request);
    REQUIRE(layout.placements.size() == 1);
    const auto& placement = layout.placements[0];
    CHECK(placement.rotation_deg == 90);
    CHECK(placement.outline_mm == std::vector<Point>{{60, 0}, {60, 100}, {0, 100}, {0, 0}});
}

TEST_CASE("Shelf continues after oversized instances and packs concave boxes conservatively") {
    const Part concave{"L", {{0, 0}, {40, 0}, {40, 10}, {10, 10}, {10, 30}, {0, 30}}, 3, false};
    NestingRequest request{{80, 30}, 0, 0, {rectangle(), concave}};
    const auto result = solve_shelves(request);
    REQUIRE(result.placements.size() == 2);
    REQUIRE(result.unplaced.size() == 2);
    CHECK(result.placements[1].x_mm == 40);
    CHECK(result.placements[1].instance_id == "L:2");
    CHECK(result.unplaced[0].reason == "exceeds_sheet_bounds");
    CHECK(result.unplaced[1].reason == "not_placed_by_baseline");
}

TEST_CASE("Nesting placement order is reproducible and independent of input order") {
    NestingRequest request{{300, 120}, 0, 0, {rectangle("Z", 2), rectangle("A", 2)}};
    const auto first = solve_shelves(request);
    const auto second = solve_shelves(request);
    std::ranges::reverse(request.parts);
    const auto reversed = solve_shelves(request);
    CHECK(first.placements == second.placements);
    CHECK(first.unplaced == second.unplaced);
    CHECK(first.placements == reversed.placements);
    CHECK(first.unplaced == reversed.unplaced);
    REQUIRE(first.placements.size() == 4);
    CHECK(first.placements[0].instance_id == "A:1");
}

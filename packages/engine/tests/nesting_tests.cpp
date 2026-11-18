#include "nesting.hpp"

#include <algorithm>
#include <limits>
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

TEST_CASE("Validator derives metrics from polygon area and full sheet area") {
    NestingRequest request{{200, 120}, 0, 0, {rectangle("rect", 4)}};
    double area = 24000;
    std::size_t placed = 4;
    SECTION("Margin is included in full sheet area") {
        request.sheet = {210, 130};
        request.edge_margin_mm = 5;
    }
    SECTION("Concave partial layout uses actual area") {
        request.sheet = {80, 30};
        request.parts = {{"L", {{0, 0}, {40, 0}, {40, 10}, {10, 10}, {10, 30}, {0, 30}}, 3, false}};
        area = 1200;
        placed = 2;
    }
    SECTION("Empty layout can be valid") {
        request.sheet = {18, 12};
        area = 0;
        placed = 0;
    }

    const auto layout = solve_shelves(request);
    const auto checked = validate_layout(request, layout);
    REQUIRE(checked.violations.empty());
    const auto& metrics = checked.metrics;
    const auto sheet_area = request.sheet.width_mm * request.sheet.height_mm;
    CHECK(metrics.requested_count == request.parts[0].quantity);
    CHECK(metrics.placed_count == placed);
    CHECK(metrics.unplaced_count == request.parts[0].quantity - placed);
    CHECK(metrics.placed_area_mm2 == area);
    CHECK(metrics.sheet_area_mm2 == sheet_area);
    CHECK(metrics.utilization_percent == 100 * area / sheet_area);
    CHECK(metrics.unoccupied_area_mm2 == sheet_area - area);
    CHECK(layout.solve_duration_ms >= 0);
    CHECK(checked.validation_duration_ms >= 0);
}

TEST_CASE("Independent validator rejects corrupted layouts") {
    const NestingRequest request{{220, 130}, 5, 5, {rectangle("rect", 2)}};
    auto layout = solve_shelves(request);
    REQUIRE(layout.placements.size() == 2);
    REQUIRE(validate_layout(request, layout).violations.empty());
    std::string code;

    const auto shift_x = [&](std::size_t index, double offset) {
        auto& placement = layout.placements[index];
        placement.x_mm += offset;
        for (auto& point : placement.outline_mm) point.x += offset;
    };
    SECTION("Out of bounds") {
        shift_x(0, -6);
        code = "out_of_bounds";
    }
    SECTION("Margin") {
        shift_x(0, -1);
        code = "edge_margin_violation";
    }
    SECTION("Overlap") {
        shift_x(1, -6);
        code = "overlap";
    }
    SECTION("Spacing") {
        shift_x(1, -1);
        code = "part_spacing_violation";
    }
    SECTION("Duplicate ID") {
        layout.placements[1].instance_id = layout.placements[0].instance_id;
        code = "duplicate_instance_id";
    }
    SECTION("Unknown part") {
        layout.placements[0].part_id = "unknown";
        code = "unknown_part_id";
    }
    SECTION("Excess quantity") {
        layout.placements.push_back(layout.placements[0]);
        code = "excess_quantity";
    }
    SECTION("Forbidden rotation") {
        layout.placements[0].rotation_deg = 90;
        code = "forbidden_rotation";
    }
    SECTION("Incorrect outline") {
        layout.placements[0].outline_mm[0].x += 1;
        code = "outline_mismatch";
    }
    SECTION("Missing instance") {
        layout.placements.pop_back();
        code = "count_mismatch";
    }
    SECTION("Nonfinite position") {
        layout.placements[0].x_mm = std::numeric_limits<double>::infinity();
        code = "nonfinite_transform";
    }
    const auto result = validate_layout(request, layout);
    CHECK(std::ranges::any_of(result.violations, [&](const auto& violation) {
        return violation.code == code && !violation.instance_ids.empty();
    }));
}

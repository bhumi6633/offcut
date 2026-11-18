#include "remnants.hpp"

#include <stdexcept>
#include <catch2/catch_test_macros.hpp>

using namespace offcut;

static std::vector<Point> rectangle(double width, double height, double x = 0, double y = 0) {
    return {{x, y}, {x + width, y}, {x + width, y + height}, {x, y + height}};
}

static NominalRemainder example(double width, double height, double x, double y) {
    const NestingRequest request{{100, 100}, 0, 0, {{"part", rectangle(width, height), 1, false}}};
    const Layout layout{{{"part", "part:1", 0, x, y, rectangle(width, height, x, y)}}, {}};
    return nominal_remainder(request, layout);
}

TEST_CASE("Nominal remainder preserves connected components and holes") {
    const auto edge = example(40, 100, 0, 0);
    REQUIRE(edge.components.size() == 1);
    CHECK(edge.remainder_area_mm2 == 6000);
    CHECK(edge.components.front().bounds_mm.min == Point{40, 0});

    const auto center = example(20, 20, 40, 40);
    REQUIRE(center.components.size() == 1);
    CHECK(center.components.front().holes.size() == 1);
    CHECK(center.occupied_area_mm2 == 400);
    CHECK(center.remainder_area_mm2 == 9600);
    CHECK(center.stock_area_mm2 == center.occupied_area_mm2 + center.remainder_area_mm2);

    const auto divided = example(20, 100, 40, 0);
    REQUIRE(divided.components.size() == 2);
    CHECK(divided.components[0].area_mm2 == 4000);
    CHECK(divided.components[1].area_mm2 == 4000);
    CHECK(divided.components[0].outer.front() == Point{0, 0});
    CHECK(divided.components[1].outer.front() == Point{60, 0});
    CHECK(divided.components[1].outer == example(20, 100, 40, 0).components[1].outer);

    const auto full = example(100, 100, 0, 0);
    CHECK(full.components.empty());
    CHECK(full.occupied_area_mm2 == 10000);
}

TEST_CASE("Retained validation accounts for holes, shared borders, and concavity") {
    const auto nominal = example(20, 20, 40, 40);
    const RetainedInput left{rectangle(40, 100), 0, {0, 0}};
    const RetainedInput right{rectangle(40, 100), 0, {60, 0}};
    const RetainedInput crossing{rectangle(100, 20), 0, {0, 40}};
    CHECK(validate_retained(nominal.components, {left, right}).size() == 2);
    CHECK_THROWS_AS(validate_retained(nominal.components, {left, left}), std::invalid_argument);
    CHECK_THROWS_AS(validate_retained(nominal.components, {crossing}), std::invalid_argument);

    const RetainedInput concave{{{0,0},{100,0},{100,40},{40,40},{40,100},{0,100}}, 0, {0,0}};
    const auto pieces = validate_retained(nominal.components, {concave});
    REQUIRE(pieces.size() == 1);
    CHECK(pieces[0].area_mm2 == 6400);
    CHECK(validate_retained(nominal.components, {{rectangle(40, 100), 0, {0.0000001, 0}}}).size() == 1);
    CHECK_THROWS_AS(validate_retained(nominal.components, {{rectangle(40, 100), 0, {0.000002, 0}}}), std::invalid_argument);
}

TEST_CASE("Invalid saved placement cannot generate a nominal remainder") {
    const NestingRequest request{{100, 100}, 0, 0, {{"part", rectangle(40, 100), 1, false}}};
    auto layout = solve_shelves(request);
    layout.placements[0].x_mm = 1;
    CHECK_THROWS_AS(nominal_remainder(request, layout), std::invalid_argument);
}

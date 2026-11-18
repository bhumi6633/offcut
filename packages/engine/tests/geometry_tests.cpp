#include "geometry.hpp"

#include <algorithm>
#include <limits>
#include <stdexcept>
#include <vector>

#include <catch2/catch_test_macros.hpp>

using offcut::Point;
using offcut::inspect_polygon;

TEST_CASE("Rectangle measurements survive normalization, winding and translation") {
    std::vector<Point> points{{0, 0}, {100, 0}, {100, 60}, {0, 60}};
    Point offset{0, 0};

    SECTION("Clockwise") {
        std::reverse(points.begin(), points.end());
    }
    SECTION("Closed") {
        points.push_back(points.front());
    }
    SECTION("Translated") {
        offset = {-900000, 800000};
        for (auto& point : points) {
            point.x += offset.x;
            point.y += offset.y;
        }
    }

    const auto result = inspect_polygon(points);
    CHECK(result.area_mm2 == 6000);
    CHECK(result.bounds_mm.min == offset);
    CHECK(result.bounds_mm.max == Point{100 + offset.x, 60 + offset.y});
    CHECK(result.vertex_count == 4);
}

TEST_CASE("Concave polygon") {
    const std::vector<Point> points{{0, 0}, {40, 0}, {40, 10}, {10, 10}, {10, 30}, {0, 30}};
    const auto result = inspect_polygon(points);
    CHECK(result.area_mm2 == 600);
    CHECK(result.bounds_mm.min == Point{0, 0});
    CHECK(result.bounds_mm.max == Point{40, 30});
    CHECK(result.vertex_count == 6);
}

TEST_CASE("Invalid polygons raise invalid_argument") {
    std::vector<Point> points;
    SECTION("Too few distinct vertices") { points = {{0, 0}, {1, 1}, {0, 0}}; }
    SECTION("Collinear") { points = {{0, 0}, {1, 1}, {2, 2}}; }
    SECTION("Area below tolerance") { points = {{0, 0}, {1e-5, 0}, {0, 1e-5}}; }
    SECTION("Crossing") { points = {{0, 0}, {4, 4}, {0, 4}, {4, 0}}; }
    SECTION("Nonadjacent touch") { points = {{0, 0}, {4, 0}, {4, 4}, {2, 0}, {0, 4}}; }
    SECTION("Adjacent backtrack") { points = {{0, 0}, {4, 0}, {2, 0}, {4, 4}, {0, 4}}; }
    SECTION("Repeated interior vertex") { points = {{0, 0}, {4, 0}, {4, 0}, {0, 4}}; }
    SECTION("Non-finite") { points = {{0, 0}, {1, 0}, {0, std::numeric_limits<double>::infinity()}}; }
    CHECK_THROWS_AS(inspect_polygon(points), std::invalid_argument);
}

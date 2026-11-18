#include "contour_geometry.hpp"
#include "nesting.hpp"

#include <stdexcept>
#include <catch2/catch_test_macros.hpp>

using namespace offcut;

static Contour square(double size) {
    return make_contour({{0, 0}, {size, 0}, {size, size}, {0, size}});
}

TEST_CASE("Contour clearance checks intersection, containment and contact") {
    const auto box = square(10);
    CHECK(clearance(box, translate_contour(box, {5, 5}), 0) == Clearance::overlap);
    CHECK(clearance(box, translate_contour(square(2), {2, 2}), 0) == Clearance::overlap);
    const auto contact = translate_contour(box, {10, 0});
    CHECK(clearance(box, contact, 0) == Clearance::sufficient);
    CHECK(clearance(box, contact, 0.1) == Clearance::spacing);
    const auto diagonal = translate_contour(box, {13, 14});
    CHECK(clearance(box, diagonal, 5) == Clearance::sufficient);
    CHECK(clearance(box, diagonal, 5 + 2e-9) == Clearance::spacing);
    CHECK(clearance(box, translate_contour(box, {11 - 0.5e-9, 0}), 1) == Clearance::sufficient);
    CHECK(clearance(box, translate_contour(box, {11 - 2e-9, 0}), 1) == Clearance::spacing);
}

TEST_CASE("Overlapping bounding boxes permit interlocking polygon contact") {
    const std::vector<Point> a{{0, 0}, {100, 0}, {100, 40}, {40, 40}, {40, 100}, {0, 100}};
    const std::vector<Point> b{{0, 0}, {60, 0}, {60, 60}, {0, 60}};
    auto placed = translate_contour(square(60), {40, 40});
    CHECK(clearance(make_contour(a), placed, 0) == Clearance::sufficient);
    CHECK(clearance(make_contour(a), placed, 1) == Clearance::spacing);

    const NestingRequest request{{100, 100}, 0, 0, {{"A", a, 1, false}, {"B", b, 1, false}}};
    const Layout layout{{{"A", "A:1", 0, 0, 0, a}, {"B", "B:1", 0, 40, 40, placed.points}}, {}};
    CHECK(validate_layout(request, layout).violations.empty());
    CHECK(validate_layout(request, layout).metrics.utilization_percent == 100);
}

TEST_CASE("Precision rejects a native-valid outline that collapses on the grid") {
    const std::vector<Point> thin{{0, 0}, {1, 0}, {1, 2e-7}, {0, 2e-7}};
    CHECK(inspect_polygon(thin).area_mm2 > 0);
    CHECK_THROWS_AS(make_contour(thin), std::invalid_argument);
    const NestingRequest limit{{1e6, 1e6}, 0, 0, {{"A", square(1e6).points, 1, false}}};
    CHECK(validate_layout(limit, solve_shelves(limit)).violations.empty());
}

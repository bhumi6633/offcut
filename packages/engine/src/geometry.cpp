#include "geometry.hpp"

#include <algorithm>
#include <cmath>
#include <stdexcept>

namespace offcut {
namespace {

constexpr long double distance_tolerance_mm = 1e-9L;
constexpr long double area_tolerance_mm2 = 1e-9L;

long double dx(Point from, Point to) {
    return static_cast<long double>(to.x) - from.x;
}

long double dy(Point from, Point to) {
    return static_cast<long double>(to.y) - from.y;
}

long double cross(Point origin, Point a, Point b) {
    return dx(origin, a) * dy(origin, b) - dy(origin, a) * dx(origin, b);
}

bool near_line(Point a, Point b, long double determinant) {
    return std::abs(determinant) <= distance_tolerance_mm * std::hypot(dx(a, b), dy(a, b));
}

bool in_bounds(Point a, Point b, Point p) {
    return p.x >= std::min(a.x, b.x) - distance_tolerance_mm &&
           p.x <= std::max(a.x, b.x) + distance_tolerance_mm &&
           p.y >= std::min(a.y, b.y) - distance_tolerance_mm &&
           p.y <= std::max(a.y, b.y) + distance_tolerance_mm;
}

bool intersect(Point a, Point b, Point c, Point d) {
    const auto abc = cross(a, b, c);
    const auto abd = cross(a, b, d);
    const auto cda = cross(c, d, a);
    const auto cdb = cross(c, d, b);
    const auto opposite = [](long double lhs, long double rhs) {
        return (lhs < 0 && rhs > 0) || (lhs > 0 && rhs < 0);
    };
    return (opposite(abc, abd) && opposite(cda, cdb)) ||
           (in_bounds(a, b, c) && near_line(a, b, abc)) ||
           (in_bounds(a, b, d) && near_line(a, b, abd)) ||
           (in_bounds(c, d, a) && near_line(c, d, cda)) ||
           (in_bounds(c, d, b) && near_line(c, d, cdb));
}

}  // namespace

Inspection inspect_polygon(std::span<const Point> vertices) {
    if (vertices.size() > max_vertices) {
        throw std::invalid_argument("Polygon exceeds the vertex limit.");
    }
    for (const auto point : vertices) {
        if (!std::isfinite(point.x) || !std::isfinite(point.y) ||
            std::abs(point.x) > max_coordinate_mm || std::abs(point.y) > max_coordinate_mm) {
            throw std::invalid_argument("Coordinates must be finite and within ±1000000 mm.");
        }
    }
    if (vertices.size() > 1 && vertices.front() == vertices.back()) {
        vertices = vertices.first(vertices.size() - 1);
    }
    const auto count = vertices.size();
    if (count < 3) {
        throw std::invalid_argument("Polygon requires at least three distinct vertices.");
    }

    Bounds bounds{vertices.front(), vertices.front()};
    long double double_area = 0;
    for (std::size_t i = 0; i < count; ++i) {
        const Point a = vertices[i];
        const Point b = vertices[(i + 1) % count];
        const Point c = vertices[(i + 2) % count];
        for (std::size_t j = i + 1; j < count; ++j) {
            if (a == vertices[j]) {
                throw std::invalid_argument("Polygon vertices must be distinct after closing vertex removal.");
            }
        }
        if (std::hypot(dx(a, b), dy(a, b)) <= distance_tolerance_mm) {
            throw std::invalid_argument("Polygon contains an edge at or below the distance tolerance.");
        }
        if (dx(b, a) * dx(b, c) + dy(b, a) * dy(b, c) > 0 &&
            (near_line(a, b, cross(a, b, c)) || near_line(c, b, cross(c, b, a)))) {
            throw std::invalid_argument("Adjacent polygon edges overlap or backtrack.");
        }
        bounds.min.x = std::min(bounds.min.x, a.x);
        bounds.min.y = std::min(bounds.min.y, a.y);
        bounds.max.x = std::max(bounds.max.x, a.x);
        bounds.max.y = std::max(bounds.max.y, a.y);
        double_area += cross(vertices.front(), a, b);
    }

    for (std::size_t i = 0; i < count; ++i) {
        for (std::size_t j = i + 2; j < count; ++j) {
            if (i == 0 && j == count - 1) {
                continue;  // First and last edges share a vertex.
            }
            if (intersect(vertices[i], vertices[i + 1], vertices[j], vertices[(j + 1) % count])) {
                throw std::invalid_argument("Nonadjacent polygon edges intersect or touch.");
            }
        }
    }

    const auto area = std::abs(double_area) / 2;
    if (area <= area_tolerance_mm2) {
        throw std::invalid_argument("Polygon area must exceed 0.000000001 mm².");
    }
    return {static_cast<double>(area), bounds, count};
}

}  // namespace offcut

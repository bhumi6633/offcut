#pragma once

#include <cstddef>
#include <span>

namespace offcut {

struct Point {
    double x;
    double y;
    bool operator==(const Point&) const = default;
};

struct Bounds {
    Point min;
    Point max;
};

struct Inspection {
    double area_mm2;
    Bounds bounds_mm;
    std::size_t vertex_count;
};

inline constexpr std::size_t max_vertices = 1024;
inline constexpr double max_coordinate_mm = 1e6;

Inspection inspect_polygon(std::span<const Point> vertices);

}  // namespace offcut

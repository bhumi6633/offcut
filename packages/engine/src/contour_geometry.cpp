#include "contour_geometry.hpp"
#include "nesting.hpp"

#include <algorithm>
#include <cmath>
#include <stdexcept>

#include <clipper2/clipper.engine.h>

namespace offcut {
namespace {

long double cross(Point a, Point b, Point p) {
    return (static_cast<long double>(b.x) - a.x) * (static_cast<long double>(p.y) - a.y) -
           (static_cast<long double>(b.y) - a.y) * (static_cast<long double>(p.x) - a.x);
}

double point_segment_distance(Point p, Point a, Point b) {
    const double x = b.x - a.x;
    const double y = b.y - a.y;
    const double length_squared = x * x + y * y;
    const double t = length_squared == 0 ? 0 : std::clamp(
        ((p.x - a.x) * x + (p.y - a.y) * y) / length_squared, 0.0, 1.0);
    return std::hypot((p.x - a.x) - t * x, (p.y - a.y) - t * y);
}

double segment_distance(Point a, Point b, Point c, Point d) {
    const auto opposite = [](long double first, long double second) {
        return (first < 0 && second > 0) || (first > 0 && second < 0);
    };
    if (opposite(cross(a, b, c), cross(a, b, d)) &&
        opposite(cross(c, d, a), cross(c, d, b))) return 0;
    return std::min({
        point_segment_distance(a, c, d), point_segment_distance(b, c, d),
        point_segment_distance(c, a, b), point_segment_distance(d, a, b),
    });
}

}  // namespace

Bounds bounds_of(std::span<const Point> points) {
    Bounds bounds{points.front(), points.front()};
    for (const auto point : points) {
        bounds.min.x = std::min(bounds.min.x, point.x);
        bounds.min.y = std::min(bounds.min.y, point.y);
        bounds.max.x = std::max(bounds.max.x, point.x);
        bounds.max.y = std::max(bounds.max.y, point.y);
    }
    return bounds;
}

Contour make_contour(std::vector<Point> local_points) {
    Clipper2Lib::Path64 path;
    std::vector<Point> snapped;
    // Normalize about the first point for the topology check so a valid
    // source polygon may still span up to twice the coordinate limit.
    for (const auto point : local_points) {
        const auto x = std::llround(point.x * contour_scale);
        const auto y = std::llround(point.y * contour_scale);
        path.emplace_back(x, y);
        snapped.push_back({x / contour_scale, y / contour_scale});
    }
    const auto bounds = bounds_of(local_points);
    const auto snapped_bounds = bounds_of(snapped);
    const Point center{(snapped_bounds.min.x + snapped_bounds.max.x) / 2,
                       (snapped_bounds.min.y + snapped_bounds.max.y) / 2};
    for (auto& p : snapped) {
        p.x -= center.x;
        p.y -= center.y;
    }
    try {
        if (inspect_polygon(snapped).vertex_count != local_points.size()) {
            throw std::invalid_argument("Quantization merged vertices.");
        }
    } catch (const std::invalid_argument&) {
        throw std::invalid_argument("Outline is invalid at the 0.000001 mm contour precision.");
    }
    return {std::move(local_points), bounds, std::move(path)};
}

Contour translate_contour(const Contour& local, Point at) {
    auto result = local;
    const auto x = std::llround(at.x * contour_scale);
    const auto y = std::llround(at.y * contour_scale);
    for (std::size_t i = 0; i < result.points.size(); ++i) {
        result.points[i].x += at.x;
        result.points[i].y += at.y;
        result.path[i].x += x;
        result.path[i].y += y;
    }
    result.bounds = bounds_of(result.points);
    return result;
}

Clearance clearance(const Contour& a, const Contour& b, double spacing_mm) {
    const double gap_x = std::max(b.bounds.min.x - a.bounds.max.x, a.bounds.min.x - b.bounds.max.x);
    const double gap_y = std::max(b.bounds.min.y - a.bounds.max.y, a.bounds.min.y - b.bounds.max.y);
    if (gap_x < 0 && gap_y < 0) {
        Clipper2Lib::Clipper64 clipper;
        clipper.AddSubject({a.path});
        clipper.AddClip({b.path});
        Clipper2Lib::Paths64 intersection;
        if (!clipper.Execute(Clipper2Lib::ClipType::Intersection, Clipper2Lib::FillRule::NonZero, intersection)) {
            throw std::runtime_error("Clipper2 polygon intersection failed.");
        }
        if (std::abs(Clipper2Lib::Area(intersection)) > contour_area_tolerance_mm2 * contour_scale * contour_scale) {
            return Clearance::overlap;
        }
    }

    const auto required = spacing_mm - layout_tolerance_mm;
    if (std::hypot(std::max(0.0, gap_x), std::max(0.0, gap_y)) >= required) {
        return Clearance::sufficient;
    }
    for (std::size_t i = 0; i < a.points.size(); ++i) {
        for (std::size_t j = 0; j < b.points.size(); ++j) {
            if (segment_distance(a.points[i], a.points[(i + 1) % a.points.size()],
                                 b.points[j], b.points[(j + 1) % b.points.size()]) < required) {
                return Clearance::spacing;
            }
        }
    }
    return Clearance::sufficient;
}

}  // namespace offcut

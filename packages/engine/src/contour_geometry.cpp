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

bool boundary_closer_than(const Contour& a, const Contour& b, double required) {
    for (std::size_t i = 0; i < a.points.size(); ++i) {
        for (std::size_t j = 0; j < b.points.size(); ++j) {
            if (segment_distance(a.points[i], a.points[(i + 1) % a.points.size()],
                                 b.points[j], b.points[(j + 1) % b.points.size()]) < required) {
                return true;
            }
        }
    }
    return false;
}

double intersection_area_mm2(const Clipper2Lib::Paths64& paths) {
    long double total = 0;
    for (const auto& path : paths) {
        if (path.size() < 3) continue;
        const auto origin = path.front();
        for (std::size_t i = 1; i + 1 < path.size(); ++i) {
            const auto a = path[i];
            const auto b = path[i + 1];
            total += static_cast<long double>(a.x - origin.x) * (b.y - origin.y) -
                     static_cast<long double>(a.y - origin.y) * (b.x - origin.x);
        }
    }
    return std::abs(total) / (2 * contour_scale * contour_scale);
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

std::optional<StockBoundary> stock_boundary(const NestingRequest& request) {
    if (request.stock_outline_mm.empty()) return std::nullopt;
    const auto inspected = inspect_polygon(request.stock_outline_mm);
    const auto& bounds = inspected.bounds_mm;
    if (bounds.min != Point{0, 0} ||
        std::abs(bounds.max.x - request.sheet.width_mm) > layout_tolerance_mm ||
        std::abs(bounds.max.y - request.sheet.height_mm) > layout_tolerance_mm) {
        throw std::invalid_argument("Stock outline must use its exact local bounds with minimum (0,0).");
    }
    const auto& outline = request.stock_outline_mm;
    return StockBoundary{make_contour({outline.begin(), outline.begin() + inspected.vertex_count}),
                         inspected.area_mm2};
}

StockFit stock_fit(const StockBoundary& stock, const Contour& part, double margin_mm) {
    Clipper2Lib::Clipper64 clipper;
    clipper.AddSubject({part.path});
    clipper.AddClip({stock.contour.path});
    Clipper2Lib::Paths64 outside;
    if (!clipper.Execute(Clipper2Lib::ClipType::Difference, Clipper2Lib::FillRule::NonZero, outside)) {
        throw std::runtime_error("Clipper2 stock containment failed.");
    }
    if (intersection_area_mm2(outside) > contour_area_tolerance_mm2) return StockFit::outside;
    if (margin_mm > layout_tolerance_mm &&
        boundary_closer_than(stock.contour, part, margin_mm - layout_tolerance_mm)) return StockFit::margin;
    return StockFit::inside;
}

namespace {

std::optional<Clipper2Lib::Rect64> grid_rectangle(const Clipper2Lib::Path64& path) {
    if (path.size() != 4) return std::nullopt;
    const auto& [x0, y0] = path[0];
    const auto& [x1, y1] = path[1];
    const auto& [x2, y2] = path[2];
    const auto& [x3, y3] = path[3];
    if (x0 == x2 || y0 == y2) return std::nullopt;
    const bool horizontal_first = x0 == x3 && x1 == x2 && y0 == y1 && y2 == y3;
    const bool vertical_first = x0 == x1 && x2 == x3 && y0 == y3 && y1 == y2;
    if (!horizontal_first && !vertical_first) return std::nullopt;
    return Clipper2Lib::Rect64{std::min(x0, x2), std::min(y0, y2), std::max(x0, x2), std::max(y0, y2)};
}

bool definite_rectangle_overlap(const Contour& a, const Contour& b) {
    const auto first = grid_rectangle(a.path);
    const auto second = grid_rectangle(b.path);
    if (!first || !second) return false;
    // Two ticks on both axes imply at least four square ticks, safely
    // above the one-square-tick tolerance. Contacts and thin slivers use Clipper.
    return std::min(first->right, second->right) - std::max(first->left, second->left) >= 2 &&
           std::min(first->bottom, second->bottom) - std::max(first->top, second->top) >= 2;
}

template <bool search>
Clearance check_clearance(const Contour& a, const Contour& b, double spacing_mm) {
    const double gap_x = std::max(b.bounds.min.x - a.bounds.max.x, a.bounds.min.x - b.bounds.max.x);
    const double gap_y = std::max(b.bounds.min.y - a.bounds.max.y, a.bounds.min.y - b.bounds.max.y);
    if (gap_x < 0 && gap_y < 0) {
        if constexpr (search) {
            if (definite_rectangle_overlap(a, b)) return Clearance::overlap;
        }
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
    return boundary_closer_than(a, b, required) ? Clearance::spacing : Clearance::sufficient;
}

}  // namespace

Clearance clearance(const Contour& a, const Contour& b, double spacing_mm) {
    return check_clearance<false>(a, b, spacing_mm);
}

Clearance search_clearance(const Contour& a, const Contour& b, double spacing_mm) {
    return check_clearance<true>(a, b, spacing_mm);
}

}  // namespace offcut

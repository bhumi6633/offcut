#pragma once

#include "nesting.hpp"

#include <clipper2/clipper.core.h>

#include <optional>
#include <vector>

namespace offcut {

inline constexpr double contour_scale = 1'000'000;
inline constexpr double contour_area_tolerance_mm2 = 1e-12;

struct Contour {
    std::vector<Point> points;
    Bounds bounds;
    Clipper2Lib::Path64 path;
};

Bounds bounds_of(std::span<const Point> points);
Contour make_contour(std::vector<Point> local_points);
Contour translate_contour(const Contour& local, Point at);

struct StockBoundary {
    Contour contour;
    double area_mm2;
};

std::optional<StockBoundary> stock_boundary(const NestingRequest& request);

enum class StockFit { inside, outside, margin };
StockFit stock_fit(const StockBoundary& stock, const Contour& part, double margin_mm);

enum class Clearance { sufficient, overlap, spacing };
Clearance clearance(const Contour& a, const Contour& b, double spacing_mm);
Clearance search_clearance(const Contour& a, const Contour& b, double spacing_mm);

}  // namespace offcut

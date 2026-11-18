#pragma once

#include "nesting.hpp"

namespace offcut {

struct MaterialRegion {
    std::vector<Point> outer;
    std::vector<std::vector<Point>> holes;
    double area_mm2 = 0;
    Bounds bounds_mm{};
};

struct NominalRemainder {
    std::vector<MaterialRegion> components;
    double stock_area_mm2 = 0;
    double occupied_area_mm2 = 0;
    double remainder_area_mm2 = 0;
    double area_tolerance_mm2 = 0;
};

struct RetainedInput {
    std::vector<Point> outline;
    int rotation;
    Point at;
};

struct RetainedPiece {
    std::vector<Point> outline;
    std::vector<Point> placed;
    double area_mm2;
    Bounds bounds_mm;
};

NominalRemainder nominal_remainder(const NestingRequest& request, const Layout& layout);
std::vector<RetainedPiece> validate_retained(
    const std::vector<MaterialRegion>& regions, const std::vector<RetainedInput>& pieces);

}  // namespace offcut

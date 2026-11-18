#pragma once

#include "geometry.hpp"

#include <string>
#include <vector>

namespace offcut {

inline constexpr std::size_t max_part_types = 64;
inline constexpr std::size_t max_instances = 256;
inline constexpr std::size_t max_input_vertices = 8192;
inline constexpr std::size_t max_expanded_vertices = 65536;
inline constexpr std::size_t max_part_id_length = 64;
inline constexpr double layout_tolerance_mm = 1e-9;

struct Sheet {
    double width_mm;
    double height_mm;
};

struct Part {
    std::string part_id;
    std::vector<Point> outline_mm;
    std::size_t quantity;
    bool allow_rotation;
};

struct NestingRequest {
    Sheet sheet;
    double edge_margin_mm;
    double part_spacing_mm;
    std::vector<Part> parts;
};

struct Placement {
    std::string part_id;
    std::string instance_id;
    int rotation_deg;
    double x_mm;
    double y_mm;
    std::vector<Point> outline_mm;

    bool operator==(const Placement&) const = default;
};

struct Unplaced {
    std::string part_id;
    std::string instance_id;
    std::string reason;

    bool operator==(const Unplaced&) const = default;
};

struct Layout {
    std::vector<Placement> placements;
    std::vector<Unplaced> unplaced;
    double solve_duration_ms = 0;
};

Layout solve_shelves(const NestingRequest& request);

}  // namespace offcut

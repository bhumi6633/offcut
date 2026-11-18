#include "nesting_internal.hpp"

#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <set>
#include <stdexcept>

namespace offcut {

std::vector<InspectedPart> inspect_request(const NestingRequest& request) {
    const auto dimension = [](double value) {
        return std::isfinite(value) && value > 0 && value <= max_coordinate_mm;
    };
    const auto gap = [](double value) {
        return std::isfinite(value) && value >= 0 && value <= max_coordinate_mm;
    };
    if (!dimension(request.sheet.width_mm) || !dimension(request.sheet.height_mm) ||
        request.sheet.width_mm * request.sheet.height_mm == 0 ||
        !gap(request.edge_margin_mm) || !gap(request.part_spacing_mm) ||
        request.sheet.width_mm <= 2 * request.edge_margin_mm ||
        request.sheet.height_mm <= 2 * request.edge_margin_mm) {
        throw std::invalid_argument("Sheet dimensions, margin and spacing must leave a positive usable interior.");
    }
    if (request.parts.empty() || request.parts.size() > max_part_types) {
        throw std::invalid_argument("Request must contain 1–64 part types.");
    }

    std::set<std::string> ids;
    std::size_t instances = 0;
    std::size_t vertices = 0;
    std::size_t expanded_vertices = 0;
    for (const auto& part : request.parts) {
        if (part.part_id.find_first_not_of(" \t\r\n") == std::string::npos ||
            part.part_id.size() > max_part_id_length || !ids.insert(part.part_id).second) {
            throw std::invalid_argument("Part IDs must be unique, nonblank and at most 64 bytes.");
        }
        if (part.quantity == 0 || part.quantity > max_instances - instances) {
            throw std::invalid_argument("Request must contain 1–256 total instances.");
        }
        if (part.outline_mm.size() > max_vertices) {
            throw std::invalid_argument("A part exceeds the polygon vertex limit.");
        }
        instances += part.quantity;
        vertices += part.outline_mm.size();
        expanded_vertices += part.outline_mm.size() * part.quantity;
    }
    if (vertices > max_input_vertices || expanded_vertices > max_expanded_vertices) {
        throw std::invalid_argument("Request exceeds the total geometry vertex limit.");
    }

    std::vector<InspectedPart> parts;
    parts.reserve(request.parts.size());
    for (const auto& part : request.parts) {
        try {
            parts.push_back({part, inspect_polygon(part.outline_mm)});
        } catch (const std::invalid_argument& error) {
            throw std::invalid_argument("Part " + part.part_id + ": " + error.what());
        }
    }
    return parts;
}

std::string instance_id(const Part& part, std::size_t index) {
    return part.part_id + ":" + std::to_string(index);
}

std::vector<Point> transform_outline(const InspectedPart& part, int rotation, Point placement) {
    const auto& bounds = part.geometry.bounds_mm;
    std::vector<Point> transformed;
    transformed.reserve(part.geometry.vertex_count);
    for (std::size_t i = 0; i < part.geometry.vertex_count; ++i) {
        const auto p = part.source.outline_mm[i];
        const Point local = rotation == 0
            ? Point{p.x - bounds.min.x, p.y - bounds.min.y}
            : Point{bounds.max.y - p.y, p.x - bounds.min.x};
        transformed.push_back({local.x + placement.x, local.y + placement.y});
    }
    return transformed;
}

namespace {

struct Orientation {
    double width;
    double height;
    int rotation;
};

struct Shelf {
    double y;
    double height;
    double right;
};

std::array<Orientation, 2> orientations(const InspectedPart& part) {
    const auto& bounds = part.geometry.bounds_mm;
    const auto width = bounds.max.x - bounds.min.x;
    const auto height = bounds.max.y - bounds.min.y;
    return {{{width, height, 0}, {height, width, 90}}};
}

bool fits(double extent, double available) {
    return extent <= available + layout_tolerance_mm;
}

}  // namespace

Layout solve_shelves(const NestingRequest& request, SolveControl* control) {
    if (control) control->checkpoint();
    if (!request.stock_outline_mm.empty()) throw std::invalid_argument("Shelf baseline requires rectangular stock.");
    const auto start = std::chrono::steady_clock::now();
    const auto parts = inspect_request(request);
    struct Instance {
        const InspectedPart* part;
        std::size_t index;
    };
    std::vector<Instance> instances;
    for (const auto& part : parts) {
        for (std::size_t i = 1; i <= part.source.quantity; ++i) {
            instances.push_back({&part, i});
        }
    }
    std::ranges::sort(instances, [](const Instance& a, const Instance& b) {
        const auto first = orientations(*a.part)[0];
        const auto second = orientations(*b.part)[0];
        if (first.height != second.height) return first.height > second.height;
        if (first.width != second.width) return first.width > second.width;
        if (a.part->source.part_id != b.part->source.part_id) return a.part->source.part_id < b.part->source.part_id;
        return a.index < b.index;
    });

    const auto margin = request.edge_margin_mm;
    const auto spacing = request.part_spacing_mm;
    const auto right = request.sheet.width_mm - margin;
    const auto top = request.sheet.height_mm - margin;
    std::vector<Shelf> shelves;
    Layout result;
    for (const auto& instance : instances) {
        if (control) control->checkpoint();
        const auto& part = *instance.part;
        const auto id = instance_id(part.source, instance.index);
        const auto candidates = orientations(part);
        const auto allowed = std::span(candidates).first(part.source.allow_rotation ? 2 : 1);
        const auto choose = [&](double width, double height, bool new_shelf) {
            const Orientation* best = nullptr;
            for (const auto& candidate : allowed) {
                if (!fits(candidate.width, width) || !fits(candidate.height, height)) continue;
                const auto score = [new_shelf](const Orientation& o) {
                    return new_shelf ? std::pair(o.height, o.width) : std::pair(o.width, 0.0);
                };
                if (!best || score(candidate) < score(*best)) best = &candidate;
            }
            return best;
        };
        const auto place = [&](const Orientation& o, Point at) {
            result.placements.push_back({part.source.part_id, id, o.rotation, at.x, at.y,
                                         transform_outline(part, o.rotation, at)});
        };

        bool placed = false;
        for (auto& shelf : shelves) {
            const auto x = shelf.right + spacing;
            if (const auto* o = choose(right - x, shelf.height, false)) {
                place(*o, {x, shelf.y});
                shelf.right = x + o->width;
                placed = true;
                break;
            }
        }
        if (placed) continue;

        const auto y = shelves.empty() ? margin : shelves.back().y + shelves.back().height + spacing;
        if (const auto* o = choose(right - margin, top - y, true)) {
            place(*o, {margin, y});
            shelves.push_back({y, o->height, margin + o->width});
        } else {
            const bool fits_empty = choose(right - margin, top - margin, true) != nullptr;
            result.unplaced.push_back({part.source.part_id, id,
                fits_empty ? "not_placed_by_baseline" : "exceeds_sheet_bounds"});
        }
    }
    if (control) {
        control->checkpoint();
        control->record_pass();
    }
    result.solve_duration_ms = std::chrono::duration<double, std::milli>(
        std::chrono::steady_clock::now() - start).count();
    return result;
}

}  // namespace offcut

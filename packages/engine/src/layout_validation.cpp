#include "nesting_internal.hpp"
#include "contour_geometry.hpp"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <map>
#include <set>

namespace offcut {
namespace {

bool finite(Point point) {
    return std::isfinite(point.x) && std::isfinite(point.y);
}

bool same_point(Point expected, Point actual) {
    return finite(actual) &&
           std::abs(expected.x - actual.x) <= layout_tolerance_mm &&
           std::abs(expected.y - actual.y) <= layout_tolerance_mm;
}

}  // namespace

LayoutValidation validate_layout(const NestingRequest& request, const Layout& layout) {
    const auto start = std::chrono::steady_clock::now();
    const auto parts = inspect_request(request);
    const auto boundary = stock_boundary(request);
    std::map<std::string, const InspectedPart*> expected;
    std::map<std::string, const InspectedPart*> by_part_id;
    std::map<std::pair<std::string, int>, Contour> orientations;
    for (const auto& part : parts) {
        try {
            orientations.emplace(std::pair(part.source.part_id, 0),
                make_contour(transform_outline(part, 0, {0, 0})));
            if (part.source.allow_rotation) {
                orientations.emplace(std::pair(part.source.part_id, 90),
                    make_contour(transform_outline(part, 90, {0, 0})));
            }
        } catch (const std::invalid_argument& error) {
            throw std::invalid_argument("Part " + part.source.part_id + ": " + error.what());
        }
        by_part_id.emplace(part.source.part_id, &part);
        for (std::size_t i = 1; i <= part.source.quantity; ++i) {
            expected.emplace(instance_id(part.source, i), &part);
        }
    }

    LayoutValidation result;
    const auto record = [&](std::string code, std::vector<std::string> ids = {},
                            std::optional<double> required = {}, std::optional<double> measured = {}) {
        if (result.violations.size() == 64) {
            result.violations_truncated = true;
            return;
        }
        result.violations.push_back({std::move(code), std::move(ids), required, measured});
    };
    auto& metrics = result.metrics;
    metrics.requested_count = expected.size();
    metrics.placed_count = layout.placements.size();
    metrics.unplaced_count = layout.unplaced.size();
    metrics.sheet_area_mm2 = boundary ? boundary->area_mm2 : request.sheet.width_mm * request.sheet.height_mm;

    std::set<std::string> accounted;
    const auto check_reference = [&](const std::string& part_id, const std::string& id) {
        if (!accounted.insert(id).second) record("duplicate_instance_id", {id});
        const auto part = by_part_id.find(part_id);
        if (part == by_part_id.end()) {
            record("unknown_part_id", {id});
            return static_cast<const InspectedPart*>(nullptr);
        }
        const auto instance = expected.find(id);
        if (instance == expected.end() || instance->second != part->second) {
            record("invalid_instance_id", {id});
        }
        return part->second;
    };

    struct CheckedBounds {
        const std::string& id;
        Contour contour;
    };
    std::vector<CheckedBounds> checked;
    std::map<std::string, std::size_t> placed_by_part;
    for (const auto& placement : layout.placements) {
        const auto& id = placement.instance_id;
        const auto* part = check_reference(placement.part_id, id);
        if (!part) continue;
        if (++placed_by_part[placement.part_id] > part->source.quantity) {
            record("excess_quantity", {id});
        }
        if (placement.rotation_deg != 0 &&
            !(placement.rotation_deg == 90 && part->source.allow_rotation)) {
            record("forbidden_rotation", {id});
            continue;
        }
        const Point at{placement.x_mm, placement.y_mm};
        if (!finite(at) || !std::ranges::all_of(placement.outline_mm, finite)) {
            record("nonfinite_transform", {id});
            continue;
        }

        const auto transformed = transform_outline(*part, placement.rotation_deg, at);
        if (!std::ranges::equal(transformed, placement.outline_mm, same_point)) {
            record("outline_mismatch", {id});
        }
        const auto bounds = bounds_of(transformed);
        const auto sheet_x_gap = std::min(bounds.min.x, request.sheet.width_mm - bounds.max.x);
        const auto sheet_y_gap = std::min(bounds.min.y, request.sheet.height_mm - bounds.max.y);
        if (std::min(sheet_x_gap, sheet_y_gap) < -layout_tolerance_mm) {
            record("out_of_bounds", {id});
            continue;
        } else if (!boundary && std::min(sheet_x_gap, sheet_y_gap) < request.edge_margin_mm - layout_tolerance_mm) {
            record("edge_margin_violation", {id}, request.edge_margin_mm, std::min(sheet_x_gap, sheet_y_gap));
        }
        metrics.occupied_height_mm = std::max(metrics.occupied_height_mm, bounds.max.y);
        auto contour = translate_contour(orientations.at({placement.part_id, placement.rotation_deg}), at);
        if (boundary) {
            switch (stock_fit(*boundary, contour, request.edge_margin_mm)) {
                case StockFit::outside: record("outside_stock_region", {id}); break;
                case StockFit::margin: record("edge_margin_violation", {id}, request.edge_margin_mm); break;
                case StockFit::inside: break;
            }
        }
        checked.push_back({id, std::move(contour)});
    }

    for (std::size_t i = 0; i < checked.size(); ++i) {
        const auto& [first_id, a] = checked[i];
        for (std::size_t j = i + 1; j < checked.size(); ++j) {
            const auto& [second_id, b] = checked[j];
            switch (clearance(a, b, request.part_spacing_mm)) {
                case Clearance::overlap: record("overlap", {first_id, second_id}); break;
                case Clearance::spacing: record("part_spacing_violation", {first_id, second_id}, request.part_spacing_mm); break;
                case Clearance::sufficient: break;
            }
        }
    }

    for (const auto& unplaced : layout.unplaced) {
        check_reference(unplaced.part_id, unplaced.instance_id);
        if (unplaced.reason != "exceeds_sheet_bounds" && unplaced.reason != "not_placed_by_baseline" &&
            unplaced.reason != "not_placed_by_contour" && unplaced.reason != "not_placed_by_search") {
            record("invalid_unplaced_reason", {unplaced.instance_id});
        }
    }
    std::vector<std::string> missing;
    for (const auto& [id, part] : expected) {
        if (!accounted.contains(id)) missing.push_back(id);
    }
    if (!missing.empty() || accounted.size() != expected.size() ||
        metrics.placed_count + metrics.unplaced_count != expected.size()) {
        record("count_mismatch", std::move(missing));
    }
    for (const auto& [part_id, count] : placed_by_part)
        metrics.placed_area_mm2 += count * by_part_id.at(part_id)->geometry.area_mm2;
    metrics.utilization_percent = 100 * metrics.placed_area_mm2 / metrics.sheet_area_mm2;
    metrics.unoccupied_area_mm2 = metrics.sheet_area_mm2 - metrics.placed_area_mm2;
    if (!result.violations.empty()) {
        std::set<std::string> affected;
        for (const auto& issue : result.violations)
            affected.insert(issue.instance_ids.begin(), issue.instance_ids.end());
        std::size_t remaining_vertices = 2048;
        for (const auto& placement : layout.placements) {
            if (!affected.contains(placement.instance_id)) continue;
            const auto part = expected.find(placement.instance_id);
            const Point at{placement.x_mm, placement.y_mm};
            if (part == expected.end() || part->second->source.part_id != placement.part_id ||
                !finite(at) || std::abs(at.x) > max_coordinate_mm || std::abs(at.y) > max_coordinate_mm ||
                (placement.rotation_deg != 0 && placement.rotation_deg != 90)) continue;
            if (result.diagnostic_placements.size() == 32 ||
                part->second->geometry.vertex_count > remaining_vertices) {
                result.preview_truncated = true;
                continue;
            }
            auto outline = transform_outline(*part->second, placement.rotation_deg, at);
            remaining_vertices -= outline.size();
            result.diagnostic_placements.push_back({placement.part_id, placement.instance_id,
                placement.rotation_deg, at.x, at.y, std::move(outline)});
        }
    }
    result.validation_duration_ms = std::chrono::duration<double, std::milli>(
        std::chrono::steady_clock::now() - start).count();
    return result;
}

}  // namespace offcut

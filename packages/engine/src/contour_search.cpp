#include "contour_search.hpp"
#include "contour_geometry.hpp"
#include "nesting_internal.hpp"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <set>
#include <stdexcept>
#include <tuple>

namespace offcut {
namespace {

using Clock = std::chrono::steady_clock;
using Candidate = std::tuple<std::int64_t, std::int64_t, int>;
constexpr std::size_t instance_limit = 24;
constexpr std::size_t vertex_limit = 64;
constexpr std::size_t vertex_sample = 8;
constexpr std::size_t stock_vertex_sample = 16;
constexpr std::size_t stock_vertex_limit = 128;

struct Work {
    SearchBudget budget;
    Clock::time_point start;
    SolveControl* control;
    std::size_t evaluated = 0;
    std::size_t constructed = 0;
    std::string stop = "completed";

    bool available() {
        if (control) control->checkpoint();
        if (stop != "completed") return false;
        if (std::chrono::duration<double, std::milli>(Clock::now() - start).count() >= budget.deadline_ms) {
            stop = "deadline";
            return false;
        }
        return true;
    }
};

struct Instance {
    const InspectedPart* part;
    std::size_t index;
    std::size_t type;
};

using Orientations = std::vector<std::pair<int, Contour>>;

bool better(const LayoutMetrics& first, const LayoutMetrics& second) {
    return std::tuple(first.placed_area_mm2, first.placed_count, -first.occupied_height_mm) >
           std::tuple(second.placed_area_mm2, second.placed_count, -second.occupied_height_mm);
}

bool fits_sheet(const NestingRequest& request, const Contour& shape, Point at) {
    const auto margin = request.edge_margin_mm;
    return at.x >= margin - layout_tolerance_mm && at.y >= margin - layout_tolerance_mm &&
        at.x + shape.bounds.max.x <= request.sheet.width_mm - margin + layout_tolerance_mm &&
        at.y + shape.bounds.max.y <= request.sheet.height_mm - margin + layout_tolerance_mm;
}

void mark_unplaced(Layout& layout, const Instance& instance, const Orientations& orientations,
                   const NestingRequest& request) {
    const Point origin{request.edge_margin_mm, request.edge_margin_mm};
    const bool can_fit = std::ranges::any_of(orientations, [&](const auto& item) {
        return fits_sheet(request, item.second, origin);
    });
    const auto& part = instance.part->source;
    layout.unplaced.push_back({part.part_id, instance_id(part, instance.index),
                               !can_fit ? "exceeds_sheet_bounds" :
                                   request.stock_outline_mm.empty() ? "not_placed_by_contour" : "not_placed_by_search"});
}

bool place_instance(Layout& layout, std::vector<Contour>& placed, const Instance& instance,
                    const Orientations& orientations, const NestingRequest& request, const StockBoundary* boundary, Work& work) {
    const double margin = request.edge_margin_mm;
    const double spacing = request.part_spacing_mm;
    std::set<Candidate> candidates;
    for (const auto& [rotation, shape] : orientations) {
        const auto add = [&](double x, double y) {
            if (!work.available()) return false;
            if (work.constructed >= work.budget.candidate_constructions) {
                work.stop = "construction_budget";
                return false;
            }
            ++work.constructed;
            if (x < margin - 0.5 / contour_scale || y < margin - 0.5 / contour_scale ||
                x > request.sheet.width_mm || y > request.sheet.height_mm) return true;
            const auto minimum = static_cast<std::int64_t>(std::ceil(margin * contour_scale));
            const auto ix = std::max<std::int64_t>(minimum, std::llround(x * contour_scale));
            const auto iy = std::max<std::int64_t>(minimum, std::llround(y * contour_scale));
            if (fits_sheet(request, shape, {ix / contour_scale, iy / contour_scale}))
                candidates.emplace(iy, ix, rotation);
            return true;
        };
        if (!add(margin, margin)) return false;
        if (boundary) {
            const auto& stock = boundary->contour.points;
            const auto stock_count = std::min(stock_vertex_sample, stock.size());
            const auto shape_count = std::min(vertex_sample, shape.points.size());
            for (std::size_t i = 0; i < stock_count; ++i) {
                const auto a = stock[i * stock.size() / stock_count];
                for (std::size_t j = 0; j < shape_count; ++j) {
                    const auto b = shape.points[j * shape.points.size() / shape_count];
                    const auto x = a.x - b.x;
                    const auto y = a.y - b.y;
                    if (!add(x, y)) return false;
                    if (margin > 0) {
                        for (int dy = -1; dy <= 1; ++dy) {
                            for (int dx = -1; dx <= 1; ++dx) {
                                if ((dx || dy) && !add(x + dx * margin, y + dy * margin)) return false;
                            }
                        }
                    }
                }
            }
            const double remaining_x = request.sheet.width_mm - 2 * margin - shape.bounds.max.x;
            const double remaining_y = request.sheet.height_mm - 2 * margin - shape.bounds.max.y;
            if (remaining_x >= 0 && remaining_y >= 0) {
                for (int row = 0; row < 5; ++row)
                    for (int column = 0; column < 5; ++column)
                        if (!add(margin + remaining_x * column / 4, margin + remaining_y * row / 4)) return false;
            }
        }
        for (const auto& existing : placed) {
            const auto& bounds = existing.bounds;
            if (!add(bounds.max.x + spacing, margin) || !add(margin, bounds.max.y + spacing) ||
                !add(bounds.max.x + spacing, bounds.min.y) || !add(bounds.min.x, bounds.max.y + spacing) ||
                !add(bounds.max.x + spacing, bounds.max.y + spacing)) return false;

            const auto existing_count = std::min(vertex_sample, existing.points.size());
            const auto shape_count = std::min(vertex_sample, shape.points.size());
            for (std::size_t i = 0; i < existing_count; ++i) {
                const auto a = existing.points[i * existing.points.size() / existing_count];
                for (std::size_t j = 0; j < shape_count; ++j) {
                    const auto b = shape.points[j * shape.points.size() / shape_count];
                    const auto x = a.x - b.x;
                    const auto y = a.y - b.y;
                    if (!add(x, y)) return false;
                    if (spacing > 0 &&
                        (!add(x + spacing, y) || !add(x - spacing, y) || !add(x, y + spacing) ||
                         !add(x, y - spacing) || !add(x + spacing, y + spacing))) return false;
                }
            }
        }
    }

    for (const auto& [y, x, rotation] : candidates) {
        if (!work.available()) return false;
        if (work.evaluated >= work.budget.candidate_evaluations) {
            work.stop = "evaluation_budget";
            return false;
        }
        ++work.evaluated;
        if (work.control) work.control->record_candidate();
        const auto& local = orientations[rotation == 0 ? 0 : 1].second;
        const Point at{x / contour_scale, y / contour_scale};
        auto transformed = translate_contour(local, at);
        if (boundary && stock_fit(*boundary, transformed, margin) != StockFit::inside) continue;
        bool feasible = true;
        for (const auto& neighbor : placed) {
            if (!work.available()) return false;
            if (search_clearance(transformed, neighbor, spacing) != Clearance::sufficient) {
                feasible = false;
                break;
            }
        }
        if (!feasible) continue;
        const auto& part = instance.part->source;
        layout.placements.push_back({part.part_id, instance_id(part, instance.index), rotation,
                                     at.x, at.y, transformed.points});
        placed.push_back(std::move(transformed));
        return true;
    }
    return false;
}

Layout try_order(const NestingRequest& request, const std::vector<Instance>& instances,
                 const std::vector<Orientations>& shapes, const StockBoundary* boundary, Work& work) {
    Layout result;
    std::vector<Contour> placed;
    for (const auto& instance : instances) {
        const auto& orientations = shapes[instance.type];
        if (!work.available() || !place_instance(result, placed, instance, orientations, request, boundary, work))
            mark_unplaced(result, instance, orientations, request);
    }
    return result;
}

StrategyResult search(const NestingRequest& request, SearchBudget budget, SolveControl* control) {
    if (control) control->checkpoint();
    StrategyResult contour;
    const auto solve_start = Clock::now();
    const auto boundary = stock_boundary(request);
    const auto parts = inspect_request(request);
    std::vector<Instance> instances;
    std::vector<Orientations> shapes;
    const auto start = Clock::now();
    Work work{budget, start, control};
    std::size_t requested = 0;
    for (const auto& part : parts) requested += part.source.quantity;
    if (requested > instance_limit ||
        (boundary && boundary->contour.points.size() > stock_vertex_limit) ||
        std::ranges::any_of(parts, [](const auto& part) { return part.geometry.vertex_count > vertex_limit; })) {
        work.stop = "geometry_limit";
    }

    for (std::size_t i = 0; i < parts.size(); ++i) {
        const auto& part = parts[i];
        Orientations oriented;
        oriented.emplace_back(0, make_contour(transform_outline(part, 0, {0, 0})));
        if (part.source.allow_rotation) {
            oriented.emplace_back(90, make_contour(transform_outline(part, 90, {0, 0})));
        }
        shapes.push_back(std::move(oriented));
        for (std::size_t index = 1; index <= part.source.quantity; ++index)
            instances.push_back({&part, index, i});
    }

    std::vector<Layout> attempts;
    const auto sort_order = [&](int order) {
        std::ranges::sort(instances, [order](const Instance& a, const Instance& b) {
            const auto key = [order](const Instance& item) {
                const auto& geometry = item.part->geometry;
                const auto& bounds = geometry.bounds_mm;
                const auto width = bounds.max.x - bounds.min.x;
                const auto height = bounds.max.y - bounds.min.y;
                const auto priority = order == 0 ? geometry.area_mm2 : order == 1 ? std::max(width, height) : height;
                return std::tuple(-priority, -height, -width, item.part->source.part_id, item.index);
            };
            return key(a) < key(b);
        });
    };
    for (int order = 0; order < 3; ++order) {
        if (control) control->checkpoint();
        sort_order(order);
        attempts.push_back(try_order(request, instances, shapes, boundary ? &*boundary : nullptr, work));
        if (work.stop == "completed" && control) control->record_pass();
        if (work.stop != "completed" || (order < 2 && !work.available())) break;
    }
    const auto solve_ms = std::chrono::duration<double, std::milli>(Clock::now() - solve_start).count();
    contour.stop_reason = work.stop;
    contour.candidate_evaluations = work.evaluated;
    contour.search_complete = work.stop == "completed";

    bool have_valid = false;
    for (auto& attempt : attempts) {
        if (control) control->checkpoint();
        auto checked = validate_layout(request, attempt);
        contour.internal_validation_duration_ms += checked.validation_duration_ms;
        if (!have_valid || (checked.violations.empty() && better(checked.metrics, contour.validation.metrics))) {
            contour.layout = std::move(attempt);
            contour.validation = std::move(checked);
            have_valid = contour.validation.violations.empty();
        }
    }
    if (!have_valid && boundary) {
        contour.rejected_validation = std::move(contour.validation);
        Layout fallback;
        for (const auto& instance : instances) mark_unplaced(fallback, instance, shapes[instance.type], request);
        contour.layout = std::move(fallback);
        contour.validation = validate_layout(request, contour.layout);
        contour.internal_validation_duration_ms += contour.validation.validation_duration_ms;
        contour.search_complete = false;
        contour.stop_reason = "invalid_candidate_layout";
    }
    if (control) control->checkpoint();
    contour.layout.solve_duration_ms = solve_ms;
    return contour;
}

}  // namespace

LayoutComparison compare_layouts(const NestingRequest& request, SearchBudget budget, SolveControl* control) {
    LayoutComparison result;
    result.shelf.layout = solve_shelves(request, control);
    result.shelf.validation = validate_layout(request, result.shelf.layout);
    result.contour = solve_contour(request, budget, control);
    result.recommended_algorithm = result.contour.validation.violations.empty() &&
        better(result.contour.validation.metrics, result.shelf.validation.metrics)
        ? "contour_candidate_v1" : "shelf_baseline_v1";
    return result;
}

StrategyResult solve_contour(const NestingRequest& request, SearchBudget budget, SolveControl* control) {
    if (!request.stock_outline_mm.empty()) throw std::invalid_argument("Rectangle contour search requires a rectangular sheet.");
    return search(request, budget, control);
}

StrategyResult solve_irregular(const NestingRequest& request, SearchBudget budget, SolveControl* control) {
    if (request.stock_outline_mm.empty()) throw std::invalid_argument("Irregular search requires a stock outline.");
    return search(request, budget, control);
}

}  // namespace offcut

#include "remnants.hpp"
#include "contour_geometry.hpp"
#include "nesting_internal.hpp"

#include <algorithm>
#include <cmath>
#include <limits>
#include <stdexcept>
#include <tuple>
#include <clipper2/clipper.engine.h>

namespace offcut {
namespace {

using namespace Clipper2Lib;
constexpr std::size_t proposal_vertex_limit = 12288;
constexpr std::size_t proposal_placement_limit = 96;
constexpr std::size_t result_ring_limit = 256;

template <typename Result>
void clip(ClipType type, const Paths64& subject, const Paths64& other, Result& output) {
    Clipper64 engine;
    engine.AddSubject(subject);
    engine.AddClip(other);
    if (!engine.Execute(type, FillRule::NonZero, output)) {
        throw std::runtime_error("Material-region boolean operation failed.");
    }
}

long double signed_area(const Path64& path) {
    if (path.size() < 3) return 0;
    const auto origin = path.front();
    long double sum = 0;
    for (std::size_t i = 1; i + 1 < path.size(); ++i) {
        const auto a = path[i];
        const auto b = path[i + 1];
        sum += static_cast<long double>(a.x - origin.x) * (b.y - origin.y) -
               static_cast<long double>(a.y - origin.y) * (b.x - origin.x);
    }
    return sum / (2 * contour_scale * contour_scale);
}

double area(const Paths64& paths) {
    long double sum = 0;
    for (const auto& path : paths) sum += signed_area(path);
    return static_cast<double>(std::abs(sum));
}

Path64 path_of(std::span<const Point> points) {
    Path64 path;
    for (const auto p : points) path.emplace_back(
        std::llround(p.x * contour_scale), std::llround(p.y * contour_scale));
    return path;
}

Path64 canonical(Path64 path, bool outer) {
    if ((signed_area(path) > 0) != outer) std::ranges::reverse(path);
    const auto first = std::ranges::min_element(path, [](const auto& a, const auto& b) {
        return std::tie(a.x, a.y) < std::tie(b.x, b.y);
    });
    std::rotate(path.begin(), first, path.end());
    return path;
}

std::vector<Point> points_of(const Path64& path) {
    std::vector<Point> points;
    for (const auto& p : path) points.push_back({p.x / contour_scale, p.y / contour_scale});
    return points;
}

bool path_order(const Path64& a, const Path64& b) {
    return std::ranges::lexicographical_compare(a, b, [](const auto& first, const auto& second) {
        return std::tie(first.x, first.y) < std::tie(second.x, second.y);
    });
}

void ensure_no_area(ClipType type, const Paths64& a, const Paths64& b, const char* message) {
    Paths64 output;
    clip(type, a, b, output);
    if (area(output) > contour_area_tolerance_mm2) throw std::invalid_argument(message);
}

void collect(const PolyPath64& node, std::vector<Paths64>& components,
             std::size_t& rings, std::size_t& vertices) {
    Paths64 region{canonical(node.Polygon(), true)};
    for (std::size_t i = 0; i < node.Count(); ++i)
        region.push_back(canonical(node.Child(i)->Polygon(), false));
    std::sort(region.begin() + 1, region.end(), path_order);
    rings += region.size();
    for (const auto& ring : region) {
        vertices += ring.size();
        if (rings > result_ring_limit || vertices > proposal_vertex_limit) {
            throw std::invalid_argument("Nominal remainder exceeds the region complexity limit.");
        }
        // Check each ring independently. A touching or very small ring must
        // be reported if the bounded simple-ring representation cannot hold it.
        inspect_polygon(points_of(ring));
    }
    Paths64 holes;
    for (std::size_t i = 1; i < region.size(); ++i) {
        const auto hole = canonical(region[i], true);
        ensure_no_area(ClipType::Difference, {hole}, {region.front()}, "Remainder hole lies outside its outer ring.");
        ensure_no_area(ClipType::Intersection, {hole}, holes, "Remainder holes overlap.");
        holes.push_back(hole);
    }
    components.push_back(std::move(region));
    for (std::size_t i = 0; i < node.Count(); ++i) {
        const auto& hole = *node.Child(i);
        for (std::size_t j = 0; j < hole.Count(); ++j) collect(*hole.Child(j), components, rings, vertices);
    }
}

double perimeter(std::span<const Point> points) {
    double length = 0;
    for (std::size_t i = 0; i < points.size(); ++i) {
        const auto a = points[i];
        const auto b = points[(i + 1) % points.size()];
        length += std::hypot(a.x - b.x, a.y - b.y);
    }
    return length;
}

}  // namespace

NominalRemainder nominal_remainder(const NestingRequest& request, const Layout& layout) {
    std::size_t vertices = 0;
    for (const auto& placed : layout.placements) vertices += placed.outline_mm.size();
    if (layout.placements.size() > proposal_placement_limit || vertices > proposal_vertex_limit) {
        throw std::invalid_argument("Saved layout exceeds the nominal remainder complexity limit.");
    }
    const auto validated = validate_layout(request, layout);
    if (!validated.violations.empty()) throw std::invalid_argument("Saved layout failed independent validation.");

    const auto boundary = stock_boundary(request);
    const auto bed = boundary ? boundary->contour.points :
        std::vector<Point>{{0, 0}, {request.sheet.width_mm, 0},
            {request.sheet.width_mm, request.sheet.height_mm}, {0, request.sheet.height_mm}};
    const auto bed_path = canonical(boundary ? boundary->contour.path : path_of(bed), true);
    if (signed_area(bed_path) <= contour_area_tolerance_mm2) {
        throw std::invalid_argument("The stock outline collapses at contour precision.");
    }
    const Paths64 stock{bed_path};
    Paths64 placed;
    double total_perimeter = perimeter(bed);
    const auto inspected = inspect_request(request);
    for (const auto& placement : layout.placements) {
        const auto part = std::ranges::find_if(inspected, [&](const auto& item) {
            return item.source.part_id == placement.part_id;
        });
        const auto contour = translate_contour(
            make_contour(transform_outline(*part, placement.rotation_deg, {0, 0})),
            {placement.x_mm, placement.y_mm});
        total_perimeter += perimeter(contour.points);
        placed.push_back(canonical(contour.path, true));
    }

    Paths64 occupied;
    clip(ClipType::Union, placed, {}, occupied);
    // Roundoff at a stock edge can move an integer vertex by one tick.
    Paths64 occupied_in_stock;
    clip(ClipType::Intersection, stock, occupied, occupied_in_stock);
    PolyTree64 tree;
    clip(ClipType::Difference, stock, occupied_in_stock, tree);

    std::vector<Paths64> components;
    std::size_t ring_count = 0;
    vertices = 0;
    for (std::size_t i = 0; i < tree.Count(); ++i) collect(*tree.Child(i), components, ring_count, vertices);
    std::ranges::sort(components, [](const auto& a, const auto& b) { return path_order(a.front(), b.front()); });

    NominalRemainder result;
    result.stock_area_mm2 = validated.metrics.sheet_area_mm2;
    result.occupied_area_mm2 = area(occupied_in_stock);
    result.area_tolerance_mm2 = 4 * total_perimeter / contour_scale +
        16 * std::numeric_limits<double>::epsilon() * result.stock_area_mm2 + 1e-12;
    Paths64 processed;
    for (const auto& rings : components) {
        ensure_no_area(ClipType::Difference, rings, stock, "Remainder extends outside stock.");
        ensure_no_area(ClipType::Intersection, rings, occupied_in_stock, "Remainder overlaps placed parts.");
        ensure_no_area(ClipType::Intersection, rings, processed, "Remainder components overlap.");
        MaterialRegion component;
        component.outer = points_of(rings.front());
        component.area_mm2 = area(rings);
        component.bounds_mm = bounds_of(component.outer);
        for (std::size_t i = 1; i < rings.size(); ++i) component.holes.push_back(points_of(rings[i]));
        result.remainder_area_mm2 += component.area_mm2;
        result.components.push_back(std::move(component));
        processed.insert(processed.end(), rings.begin(), rings.end());
    }
    if (std::abs(result.stock_area_mm2 - result.occupied_area_mm2 - result.remainder_area_mm2) >
        result.area_tolerance_mm2) {
        throw std::invalid_argument("Nominal remainder does not conserve stock area.");
    }
    return result;
}

std::vector<RetainedPiece> validate_retained(
    const std::vector<MaterialRegion>& regions, const std::vector<RetainedInput>& pieces) {
    if (pieces.size() > 16) throw std::invalid_argument("unsupported_retained_geometry: At most 16 retained pieces are supported.");
    Paths64 remainder;
    for (const auto& region : regions) {
        remainder.push_back(canonical(path_of(region.outer), true));
        for (const auto& ring : region.holes) remainder.push_back(canonical(path_of(ring), false));
    }
    Paths64 confirmed;
    std::vector<RetainedPiece> result;
    std::size_t vertices = 0;
    for (const auto& piece : pieces) {
        vertices += piece.outline.size();
        if (vertices > 4096 || !std::isfinite(piece.at.x) || !std::isfinite(piece.at.y) ||
            piece.at.x < 0 || piece.at.y < 0 || piece.at.x > max_coordinate_mm || piece.at.y > max_coordinate_mm ||
            (piece.rotation != 0 && piece.rotation != 90)) {
            throw std::invalid_argument("unsupported_retained_geometry: Retained piece exceeds the geometry or alignment limits.");
        }
        Contour placed;
        std::vector<Point> local;
        try {
            const Part source{"retained", piece.outline, 1, true};
            const auto checked = inspect_polygon(piece.outline);
            local = transform_outline({source, checked}, piece.rotation, {0, 0});
            placed = translate_contour(make_contour(local), piece.at);
        } catch (const std::invalid_argument& error) {
            throw std::invalid_argument(std::string("unsupported_retained_geometry: ") + error.what());
        }
        const Paths64 path{canonical(placed.path, true)};
        ensure_no_area(ClipType::Difference, path, remainder,
                       "retained_outside_remainder: A retained outline extends outside nominal material.");
        ensure_no_area(ClipType::Intersection, path, confirmed,
                       "overlapping_retained_pieces: Retained outlines overlap.");
        const auto inspection = inspect_polygon(local);
        confirmed.push_back(path.front());
        result.push_back({std::move(local), std::move(placed.points), inspection.area_mm2, inspection.bounds_mm});
    }
    return result;
}

}  // namespace offcut

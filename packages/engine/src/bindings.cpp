#include "geometry.hpp"
#include "contour_search.hpp"
#include "nesting.hpp"
#include "remnants.hpp"

#include <array>
#include <vector>

#include <pybind11/pybind11.h>
#include <pybind11/stl.h>

namespace py = pybind11;

namespace {

using Coordinates = std::vector<std::array<double, 2>>;

std::vector<offcut::Point> to_points(const Coordinates& coordinates) {
    std::vector<offcut::Point> points;
    points.reserve(coordinates.size());
    for (const auto& [x, y] : coordinates) points.push_back({x, y});
    return points;
}

}  // namespace

PYBIND11_MODULE(offcut_engine, module) {
    using namespace offcut;

    module.attr("COMPILER_ID") = OFFCUT_COMPILER_ID;
    module.attr("COMPILER_VERSION") = OFFCUT_COMPILER_VERSION;
    module.attr("BUILD_CONFIGURATION") = OFFCUT_BUILD_CONFIGURATION;

    module.attr("MAX_VERTICES") = max_vertices;
    module.attr("MAX_COORDINATE_MM") = max_coordinate_mm;
    py::class_<Point>(module, "Point")
        .def_readonly("x", &Point::x)
        .def_readonly("y", &Point::y);
    py::class_<Bounds>(module, "Bounds")
        .def_readonly("min", &Bounds::min)
        .def_readonly("max", &Bounds::max);
    py::class_<Inspection>(module, "Inspection")
        .def_readonly("area_mm2", &Inspection::area_mm2)
        .def_readonly("bounds_mm", &Inspection::bounds_mm)
        .def_readonly("vertex_count", &Inspection::vertex_count);

    module.def("inspect_polygon", [](const Coordinates& coordinates) {
        const auto vertices = to_points(coordinates);
        py::gil_scoped_release release;
        return inspect_polygon(vertices);
    }, py::arg("vertices_mm"));

    module.attr("MAX_PART_TYPES") = max_part_types;
    module.attr("MAX_INSTANCES") = max_instances;
    module.attr("MAX_INPUT_VERTICES") = max_input_vertices;
    module.attr("MAX_EXPANDED_VERTICES") = max_expanded_vertices;
    module.attr("MAX_PART_ID_LENGTH") = max_part_id_length;

    py::class_<Part>(module, "NestingPart")
        .def(py::init([](std::string id, const Coordinates& outline, std::size_t quantity, bool rotate) {
            return Part{std::move(id), to_points(outline), quantity, rotate};
        }), py::arg("part_id"), py::arg("outline_mm"), py::arg("quantity"), py::arg("allow_rotation"));
    py::class_<NestingRequest>(module, "NestingRequest")
        .def(py::init([](double width, double height, double margin, double spacing, std::vector<Part> parts, const Coordinates& stock) {
            return NestingRequest{{width, height}, margin, spacing, std::move(parts), to_points(stock)};
        }), py::arg("width_mm"), py::arg("height_mm"), py::arg("edge_margin_mm"),
            py::arg("part_spacing_mm"), py::arg("parts"), py::arg("stock_outline_mm") = Coordinates{});
    py::class_<Placement>(module, "Placement")
        .def(py::init([](std::string part, std::string instance, int rotation, double x, double y, const Coordinates& points) {
            return Placement{std::move(part), std::move(instance), rotation, x, y, to_points(points)};
        }))
        .def_readonly("part_id", &Placement::part_id)
        .def_readonly("instance_id", &Placement::instance_id)
        .def_readonly("rotation_deg", &Placement::rotation_deg)
        .def_readonly("x_mm", &Placement::x_mm)
        .def_readonly("y_mm", &Placement::y_mm)
        .def_readonly("outline_mm", &Placement::outline_mm);
    py::class_<Unplaced>(module, "Unplaced")
        .def(py::init<std::string, std::string, std::string>())
        .def_readonly("part_id", &Unplaced::part_id)
        .def_readonly("instance_id", &Unplaced::instance_id)
        .def_readonly("reason", &Unplaced::reason);
    py::class_<Layout>(module, "Layout")
        .def(py::init<std::vector<Placement>, std::vector<Unplaced>>())
        .def_readonly("placements", &Layout::placements)
        .def_readonly("unplaced", &Layout::unplaced)
        .def_readonly("solve_duration_ms", &Layout::solve_duration_ms);
    py::class_<LayoutViolation>(module, "LayoutViolation")
        .def_readonly("code", &LayoutViolation::code)
        .def_readonly("instance_ids", &LayoutViolation::instance_ids)
        .def_readonly("required_mm", &LayoutViolation::required_mm)
        .def_readonly("measured_mm", &LayoutViolation::measured_mm);
    py::class_<LayoutMetrics>(module, "LayoutMetrics")
        .def_readonly("requested_count", &LayoutMetrics::requested_count)
        .def_readonly("placed_count", &LayoutMetrics::placed_count)
        .def_readonly("unplaced_count", &LayoutMetrics::unplaced_count)
        .def_readonly("placed_area_mm2", &LayoutMetrics::placed_area_mm2)
        .def_readonly("sheet_area_mm2", &LayoutMetrics::sheet_area_mm2)
        .def_readonly("utilization_percent", &LayoutMetrics::utilization_percent)
        .def_readonly("unoccupied_area_mm2", &LayoutMetrics::unoccupied_area_mm2)
        .def_readonly("occupied_height_mm", &LayoutMetrics::occupied_height_mm);
    py::class_<LayoutValidation>(module, "LayoutValidation")
        .def_readonly("violations", &LayoutValidation::violations)
        .def_readonly("violations_truncated", &LayoutValidation::violations_truncated)
        .def_readonly("diagnostic_placements", &LayoutValidation::diagnostic_placements)
        .def_readonly("preview_truncated", &LayoutValidation::preview_truncated)
        .def_readonly("metrics", &LayoutValidation::metrics)
        .def_readonly("validation_duration_ms", &LayoutValidation::validation_duration_ms);

    py::class_<StrategyResult>(module, "StrategyResult")
        .def_readonly("layout", &StrategyResult::layout)
        .def_readonly("validation", &StrategyResult::validation)
        .def_readonly("rejected_validation", &StrategyResult::rejected_validation)
        .def_readonly("candidate_evaluations", &StrategyResult::candidate_evaluations)
        .def_readonly("internal_validation_duration_ms", &StrategyResult::internal_validation_duration_ms)
        .def_readonly("search_complete", &StrategyResult::search_complete)
        .def_readonly("stop_reason", &StrategyResult::stop_reason);
    py::class_<LayoutComparison>(module, "LayoutComparison")
        .def_readonly("shelf", &LayoutComparison::shelf)
        .def_readonly("contour", &LayoutComparison::contour)
        .def_readonly("recommended_algorithm", &LayoutComparison::recommended_algorithm);
    py::class_<SolveControl>(module, "SolveControl")
        .def(py::init<>())
        .def("request_cancel", &SolveControl::request_cancel)
        .def_property_readonly("candidate_evaluations", &SolveControl::candidate_evaluations)
        .def_property_readonly("completed_strategy_passes", &SolveControl::completed_strategy_passes);
    module.def("compare_layouts", [](const NestingRequest& request, SolveControl* control) {
        return compare_layouts(request, {}, control);
    }, py::arg("request"), py::arg("control") = nullptr, py::call_guard<py::gil_scoped_release>());

    module.def("solve_irregular", [](const NestingRequest& request, SolveControl* control) {
        return solve_irregular(request, {}, control);
    }, py::arg("request"), py::arg("control") = nullptr, py::call_guard<py::gil_scoped_release>());

    module.def("benchmark_contour", [](const NestingRequest& request, std::size_t evaluations,
                                       std::size_t constructions, double deadline_ms) {
        const SearchBudget budget{evaluations, constructions, deadline_ms};
        return request.stock_outline_mm.empty() ? solve_contour(request, budget) : solve_irregular(request, budget);
    }, py::arg("request"), py::arg("evaluations"), py::arg("constructions"), py::arg("deadline_ms"),
       py::call_guard<py::gil_scoped_release>());

    module.def("solve_shelves", &solve_shelves, py::arg("request"), py::arg("control") = nullptr,
               py::call_guard<py::gil_scoped_release>());
    module.def("validate_layout", &validate_layout, py::arg("request"), py::arg("layout"),
               py::call_guard<py::gil_scoped_release>());

    py::class_<MaterialRegion>(module, "MaterialRegion")
        .def(py::init([](const Coordinates& outer, const std::vector<Coordinates>& holes) {
            MaterialRegion result;
            result.outer = to_points(outer);
            for (const auto& hole : holes) result.holes.push_back(to_points(hole));
            return result;
        }))
        .def_readonly("outer", &MaterialRegion::outer)
        .def_readonly("holes", &MaterialRegion::holes)
        .def_readonly("area_mm2", &MaterialRegion::area_mm2)
        .def_readonly("bounds_mm", &MaterialRegion::bounds_mm);
    py::class_<NominalRemainder>(module, "NominalRemainder")
        .def_readonly("components", &NominalRemainder::components)
        .def_readonly("stock_area_mm2", &NominalRemainder::stock_area_mm2)
        .def_readonly("occupied_area_mm2", &NominalRemainder::occupied_area_mm2)
        .def_readonly("remainder_area_mm2", &NominalRemainder::remainder_area_mm2)
        .def_readonly("area_tolerance_mm2", &NominalRemainder::area_tolerance_mm2);
    py::class_<RetainedInput>(module, "RetainedInput")
        .def(py::init([](const Coordinates& outline, int rotation, double x, double y) {
            return RetainedInput{to_points(outline), rotation, {x, y}};
        }));
    py::class_<RetainedPiece>(module, "RetainedPiece")
        .def_readonly("outline", &RetainedPiece::outline)
        .def_readonly("placed", &RetainedPiece::placed)
        .def_readonly("area_mm2", &RetainedPiece::area_mm2)
        .def_readonly("bounds_mm", &RetainedPiece::bounds_mm);
    module.def("nominal_remainder", &nominal_remainder, py::call_guard<py::gil_scoped_release>());
    module.def("validate_retained", &validate_retained, py::call_guard<py::gil_scoped_release>());

}

#include "geometry.hpp"
#include "contour_search.hpp"
#include "nesting.hpp"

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
        .def(py::init([](double width, double height, double margin, double spacing, std::vector<Part> parts) {
            return NestingRequest{{width, height}, margin, spacing, std::move(parts)};
        }), py::arg("width_mm"), py::arg("height_mm"), py::arg("edge_margin_mm"),
            py::arg("part_spacing_mm"), py::arg("parts"));
    py::class_<Placement>(module, "Placement")
        .def_readonly("part_id", &Placement::part_id)
        .def_readonly("instance_id", &Placement::instance_id)
        .def_readonly("rotation_deg", &Placement::rotation_deg)
        .def_readonly("x_mm", &Placement::x_mm)
        .def_readonly("y_mm", &Placement::y_mm)
        .def_readonly("outline_mm", &Placement::outline_mm);
    py::class_<Unplaced>(module, "Unplaced")
        .def_readonly("part_id", &Unplaced::part_id)
        .def_readonly("instance_id", &Unplaced::instance_id)
        .def_readonly("reason", &Unplaced::reason);
    py::class_<Layout>(module, "Layout")
        .def_readonly("placements", &Layout::placements)
        .def_readonly("unplaced", &Layout::unplaced)
        .def_readonly("solve_duration_ms", &Layout::solve_duration_ms);
    py::class_<LayoutViolation>(module, "LayoutViolation")
        .def_readonly("code", &LayoutViolation::code)
        .def_readonly("instance_ids", &LayoutViolation::instance_ids);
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
        .def_readonly("metrics", &LayoutValidation::metrics)
        .def_readonly("validation_duration_ms", &LayoutValidation::validation_duration_ms);

    py::class_<StrategyResult>(module, "StrategyResult")
        .def_readonly("layout", &StrategyResult::layout)
        .def_readonly("validation", &StrategyResult::validation)
        .def_readonly("candidate_evaluations", &StrategyResult::candidate_evaluations)
        .def_readonly("search_complete", &StrategyResult::search_complete)
        .def_readonly("stop_reason", &StrategyResult::stop_reason);
    py::class_<LayoutComparison>(module, "LayoutComparison")
        .def_readonly("shelf", &LayoutComparison::shelf)
        .def_readonly("contour", &LayoutComparison::contour)
        .def_readonly("recommended_algorithm", &LayoutComparison::recommended_algorithm);
    module.def("compare_layouts", [](const NestingRequest& request) {
        return compare_layouts(request);
    }, py::arg("request"), py::call_guard<py::gil_scoped_release>());

    module.def("solve_shelves", &solve_shelves, py::arg("request"), py::call_guard<py::gil_scoped_release>());
    module.def("validate_layout", &validate_layout, py::arg("request"), py::arg("layout"),
               py::call_guard<py::gil_scoped_release>());
}

#include "geometry.hpp"

#include <array>
#include <vector>

#include <pybind11/pybind11.h>
#include <pybind11/stl.h>

namespace py = pybind11;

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

    module.def("inspect_polygon", [](const std::vector<std::array<double, 2>>& coordinates) {
        std::vector<Point> vertices;
        vertices.reserve(coordinates.size());
        for (const auto& [x, y] : coordinates) {
            vertices.push_back({x, y});
        }
        py::gil_scoped_release release;
        return inspect_polygon(vertices);
    }, py::arg("vertices_mm"));
}

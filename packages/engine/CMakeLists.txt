cmake_minimum_required(VERSION 3.20)
project(offcut_engine LANGUAGES CXX)

option(OFFCUT_BUILD_PYTHON "Build the Python extension" ON)
option(OFFCUT_BUILD_TESTS "Build the native tests" OFF)

add_library(offcut_clipper STATIC vendor/clipper2/src/clipper.engine.cpp)
target_include_directories(offcut_clipper SYSTEM PUBLIC vendor/clipper2/include)
target_compile_features(offcut_clipper PUBLIC cxx_std_20)
set_target_properties(offcut_clipper PROPERTIES POSITION_INDEPENDENT_CODE ON)

add_library(offcut_geometry STATIC src/geometry.cpp src/nesting.cpp src/layout_validation.cpp src/contour_geometry.cpp src/contour_search.cpp src/remnants.cpp)
target_link_libraries(offcut_geometry PUBLIC offcut_clipper)
target_include_directories(offcut_geometry PUBLIC src)
target_compile_features(offcut_geometry PUBLIC cxx_std_20)
set_target_properties(offcut_geometry PROPERTIES POSITION_INDEPENDENT_CODE ON CXX_EXTENSIONS OFF)

if(OFFCUT_BUILD_PYTHON)
    find_package(Python REQUIRED COMPONENTS Interpreter Development.Module)
    find_package(pybind11 CONFIG REQUIRED)
    pybind11_add_module(offcut_engine src/bindings.cpp)
    target_compile_definitions(offcut_engine PRIVATE
        OFFCUT_COMPILER_ID="${CMAKE_CXX_COMPILER_ID}"
        OFFCUT_COMPILER_VERSION="${CMAKE_CXX_COMPILER_VERSION}"
        OFFCUT_BUILD_CONFIGURATION="$<CONFIG>")
    target_link_libraries(offcut_engine PRIVATE offcut_geometry)
    install(FILES vendor/clipper2/LICENSE DESTINATION . RENAME OFFCUT-CLIPPER2-LICENSE.txt)
    install(TARGETS offcut_engine LIBRARY DESTINATION . RUNTIME DESTINATION .)
endif()

if(OFFCUT_BUILD_TESTS)
    if(POLICY CMP0135)
        cmake_policy(SET CMP0135 NEW)
    endif()
    include(FetchContent)
    FetchContent_Declare(Catch2
        URL https://codeload.github.com/catchorg/Catch2/tar.gz/refs/tags/v3.8.1
        URL_HASH SHA256=18b3f70ac80fccc340d8c6ff0f339b2ae64944782f8d2fca2bd705cf47cadb79
    )
    FetchContent_MakeAvailable(Catch2)
    enable_testing()
    add_executable(geometry_tests tests/geometry_tests.cpp tests/nesting_tests.cpp tests/contour_geometry_tests.cpp tests/contour_search_tests.cpp tests/remnants_tests.cpp tests/irregular_stock_tests.cpp)
    target_link_libraries(geometry_tests PRIVATE offcut_geometry Catch2::Catch2WithMain)
    add_test(NAME geometry_tests COMMAND geometry_tests)
endif()

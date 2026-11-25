#pragma once

#include "geometry.hpp"

#include <atomic>
#include <optional>
#include <stdexcept>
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
    std::vector<Point> stock_outline_mm{};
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

struct LayoutViolation {
    std::string code;
    std::vector<std::string> instance_ids;
    std::optional<double> required_mm;
    std::optional<double> measured_mm;
};

struct LayoutMetrics {
    std::size_t requested_count = 0;
    std::size_t placed_count = 0;
    std::size_t unplaced_count = 0;
    double placed_area_mm2 = 0;
    double sheet_area_mm2 = 0;
    double utilization_percent = 0;
    double unoccupied_area_mm2 = 0;
    double occupied_height_mm = 0;
};

struct LayoutValidation {
    std::vector<LayoutViolation> violations;
    bool violations_truncated = false;
    std::vector<Placement> diagnostic_placements;
    bool preview_truncated = false;
    LayoutMetrics metrics;
    double validation_duration_ms = 0;
};

class SolveControl {
public:
    void request_cancel() { cancelled_.store(true, std::memory_order_relaxed); }
    void checkpoint() const {
        if (cancelled_.load(std::memory_order_relaxed)) throw std::runtime_error("Solve cancelled.");
    }
    void record_candidate() { candidates_.fetch_add(1, std::memory_order_relaxed); }
    void record_pass() { passes_.fetch_add(1, std::memory_order_relaxed); }
    std::size_t candidate_evaluations() const { return candidates_.load(std::memory_order_relaxed); }
    std::size_t completed_strategy_passes() const { return passes_.load(std::memory_order_relaxed); }

private:
    std::atomic<bool> cancelled_{false};
    std::atomic<std::size_t> candidates_{0};
    std::atomic<std::size_t> passes_{0};
};

LayoutValidation validate_layout(const NestingRequest& request, const Layout& layout);
Layout solve_shelves(const NestingRequest& request, SolveControl* control = nullptr);

}  // namespace offcut

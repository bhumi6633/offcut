#pragma once

#include "nesting.hpp"

namespace offcut {

struct SearchBudget {
    std::size_t candidate_evaluations = 2000;
    std::size_t candidate_constructions = 24000;
    double deadline_ms = 300;
};

struct StrategyResult {
    Layout layout;
    LayoutValidation validation;
    std::optional<LayoutValidation> rejected_validation;
    std::size_t candidate_evaluations = 0;
    double internal_validation_duration_ms = 0;
    bool search_complete = true;
    std::string stop_reason = "completed";
};

struct LayoutComparison {
    StrategyResult shelf;
    StrategyResult contour;
    std::string recommended_algorithm;
};

StrategyResult solve_contour(const NestingRequest& request, SearchBudget budget = {}, SolveControl* control = nullptr);
StrategyResult solve_irregular(const NestingRequest& request, SearchBudget budget = {}, SolveControl* control = nullptr);
LayoutComparison compare_layouts(const NestingRequest& request, SearchBudget budget = {}, SolveControl* control = nullptr);

}  // namespace offcut

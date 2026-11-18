#pragma once

#include "nesting.hpp"

namespace offcut {

struct InspectedPart {
    const Part& source;
    Inspection geometry;
};

std::vector<InspectedPart> inspect_request(const NestingRequest& request);
std::string instance_id(const Part& part, std::size_t index);
std::vector<Point> transform_outline(const InspectedPart& part, int rotation, Point placement);

}  // namespace offcut

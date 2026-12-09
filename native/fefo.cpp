#include <algorithm>
#include <cstddef>
#include <cstdint>

#ifdef _WIN32
#define MEDSTOCK_EXPORT __declspec(dllexport)
#else
#define MEDSTOCK_EXPORT
#endif

// Lots arrive sorted in FEFO order. Update their balances and return unmet demand.
extern "C" MEDSTOCK_EXPORT std::int64_t medstock_allocate(
    std::int64_t* quantities, std::size_t count, std::int64_t demand
) {
    for (std::size_t index = 0; index < count && demand > 0; ++index) {
        const auto issued = std::min(quantities[index], demand);
        quantities[index] -= issued;
        demand -= issued;
    }
    return demand;
}

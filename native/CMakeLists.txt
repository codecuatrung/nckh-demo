cmake_minimum_required(VERSION 3.15)
project(medstock_fefo LANGUAGES CXX)

add_library(medstock_fefo SHARED fefo.cpp)
target_compile_features(medstock_fefo PRIVATE cxx_std_17)
set_target_properties(medstock_fefo PROPERTIES
    LIBRARY_OUTPUT_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}"
    RUNTIME_OUTPUT_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}"
    RUNTIME_OUTPUT_DIRECTORY_RELEASE "${CMAKE_CURRENT_SOURCE_DIR}"
    LIBRARY_OUTPUT_DIRECTORY_RELEASE "${CMAKE_CURRENT_SOURCE_DIR}"
)

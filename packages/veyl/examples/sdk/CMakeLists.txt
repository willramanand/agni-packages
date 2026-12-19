cmake_minimum_required(VERSION 3.21)
project(Settings LANGUAGES CXX)
find_package(Veyl CONFIG REQUIRED)

set(generated "${CMAKE_CURRENT_BINARY_DIR}/generated")
add_custom_command(
    OUTPUT "${generated}/Settings.hpp" "${generated}/settings.uib"
    COMMAND "${CMAKE_COMMAND}" "-DVEYL=$<TARGET_FILE:Veyl::cli>"
        "-DDEST=${generated}" -P "${CMAKE_CURRENT_SOURCE_DIR}/Generate.cmake"
    DEPENDS Veyl::cli Generate.cmake ui/veyl.json ui/Types.uix ui/Settings.uix
    VERBATIM)
add_executable(settings main.cpp "${generated}/Settings.hpp" "${generated}/settings.uib")
target_compile_features(settings PRIVATE cxx_std_17)
target_include_directories(settings PRIVATE "${generated}")
target_link_libraries(settings PRIVATE Veyl::runtime)
# Ship a self-contained native application directory. No SDK path at runtime.
set_target_properties(settings PROPERTIES
    BUILD_WITH_INSTALL_RPATH TRUE INSTALL_RPATH "$ORIGIN"
    MSVC_RUNTIME_LIBRARY "MultiThreaded$<$<CONFIG:Debug>:Debug>")
install(TARGETS settings RUNTIME DESTINATION .)
install(FILES "$<TARGET_FILE:Veyl::runtime>" "${generated}/settings.uib" DESTINATION .)

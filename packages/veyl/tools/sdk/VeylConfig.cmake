# Installed at <prefix>/lib/cmake/Veyl. Resolve relative to this copy.
if(TARGET Veyl::runtime AND TARGET Veyl::cli)
    return()
endif()
get_filename_component(_veyl_root "${CMAKE_CURRENT_LIST_DIR}/../../.." ABSOLUTE)
add_executable(Veyl::cli IMPORTED)
add_library(Veyl::runtime SHARED IMPORTED)
set_target_properties(Veyl::runtime PROPERTIES
    INTERFACE_INCLUDE_DIRECTORIES "${_veyl_root}/include"
    INTERFACE_COMPILE_DEFINITIONS VEYL_SHARED)
if(WIN32)
    set_target_properties(Veyl::cli PROPERTIES IMPORTED_LOCATION "${_veyl_root}/bin/veyl.exe")
    set_target_properties(Veyl::runtime PROPERTIES
        IMPORTED_IMPLIB "${_veyl_root}/lib/veyl.lib"
        IMPORTED_LOCATION "${_veyl_root}/bin/veyl.dll")
elseif(CMAKE_SYSTEM_NAME STREQUAL "Linux")
    set_target_properties(Veyl::cli PROPERTIES IMPORTED_LOCATION "${_veyl_root}/bin/veyl")
    set_target_properties(Veyl::runtime PROPERTIES
        IMPORTED_NO_SONAME TRUE IMPORTED_LOCATION "${_veyl_root}/lib/libveyl.so")
else()
    message(FATAL_ERROR "Use the SDK for the native host platform")
endif()
unset(_veyl_root)

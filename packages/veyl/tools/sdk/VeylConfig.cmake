# Installed at <prefix>/lib/cmake/Veyl. Resolve relative to this copy.
if(TARGET Veyl::runtime AND TARGET Veyl::cli)
    return()
endif()
get_filename_component(_veyl_root "${CMAKE_CURRENT_LIST_DIR}/../../.." ABSOLUTE)
if(EXISTS "${_veyl_root}/bin/veyl.exe")
    if(NOT TARGET Veyl::cli)
        add_executable(Veyl::cli IMPORTED)
        set_target_properties(Veyl::cli PROPERTIES IMPORTED_LOCATION "${_veyl_root}/bin/veyl.exe")
    endif()
elseif(EXISTS "${_veyl_root}/bin/veyl")
    if(NOT TARGET Veyl::cli)
        add_executable(Veyl::cli IMPORTED)
        set_target_properties(Veyl::cli PROPERTIES IMPORTED_LOCATION "${_veyl_root}/bin/veyl")
    endif()
endif()
if(TARGET Veyl::cli AND NOT TARGET Veyl::host_cli)
    add_executable(Veyl::host_cli ALIAS Veyl::cli)
endif()

if(CMAKE_SYSTEM_NAME STREQUAL "Android")
    if(EXISTS "${_veyl_root}/lib/libveyl.a")
        add_library(Veyl::runtime STATIC IMPORTED)
        set_target_properties(Veyl::runtime PROPERTIES
            INTERFACE_INCLUDE_DIRECTORIES "${_veyl_root}/include"
            IMPORTED_LOCATION "${_veyl_root}/lib/libveyl.a")
    elseif(EXISTS "${_veyl_root}/lib/libveyl.so")
        add_library(Veyl::runtime SHARED IMPORTED)
        set_target_properties(Veyl::runtime PROPERTIES
            INTERFACE_INCLUDE_DIRECTORIES "${_veyl_root}/include"
            INTERFACE_COMPILE_DEFINITIONS VEYL_SHARED
            IMPORTED_NO_SONAME TRUE
            IMPORTED_LOCATION "${_veyl_root}/lib/libveyl.so")
    else()
        message(FATAL_ERROR "Missing Android Veyl runtime under ${_veyl_root}/lib")
    endif()
elseif(WIN32)
    add_library(Veyl::runtime SHARED IMPORTED)
    set_target_properties(Veyl::runtime PROPERTIES
        INTERFACE_INCLUDE_DIRECTORIES "${_veyl_root}/include"
        INTERFACE_COMPILE_DEFINITIONS VEYL_SHARED
        IMPORTED_IMPLIB "${_veyl_root}/lib/veyl.lib"
        IMPORTED_LOCATION "${_veyl_root}/bin/veyl.dll")
elseif(CMAKE_SYSTEM_NAME STREQUAL "Linux")
    add_library(Veyl::runtime SHARED IMPORTED)
    set_target_properties(Veyl::runtime PROPERTIES
        INTERFACE_INCLUDE_DIRECTORIES "${_veyl_root}/include"
        INTERFACE_COMPILE_DEFINITIONS VEYL_SHARED
        IMPORTED_NO_SONAME TRUE
        IMPORTED_LOCATION "${_veyl_root}/lib/libveyl.so")
else()
    message(FATAL_ERROR "Use the SDK for a supported platform (Windows, Linux, Android)")
endif()
if(NOT TARGET Veyl::target_runtime)
    add_library(Veyl::target_runtime ALIAS Veyl::runtime)
endif()
unset(_veyl_root)

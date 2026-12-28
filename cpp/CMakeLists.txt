# The C++ BMI for SWAT+: libswatplusbmi, against CSDMS's bmi.hxx. No dependencies beyond a C++17 compiler; Python is
# used while configuring only, for the hash that ties the library to the SWAT+ executable built from the same sources.
#
#     cmake -S cpp -B build/cpp -DCMAKE_BUILD_TYPE=Release && cmake --build build/cpp

cmake_minimum_required(VERSION 3.22)

get_filename_component(REPO "${CMAKE_CURRENT_SOURCE_DIR}/.." ABSOLUTE)
file(STRINGS "${REPO}/pyproject.toml" version_line REGEX "^version = " LIMIT_COUNT 1)
string(REGEX REPLACE "^version = \"([0-9.]+).*" "\\1" version "${version_line}")
project(swatplusbmi VERSION "${version}" LANGUAGES CXX DESCRIPTION "SWAT+ through the Basic Model Interface in C++")

if(WIN32)
  message(FATAL_ERROR "The C++ wrapper runs on macOS and Linux so far; on Windows, use the Python one.")
endif()

string(COMPARE EQUAL "${CMAKE_SOURCE_DIR}" "${CMAKE_CURRENT_SOURCE_DIR}" top_level)
option(SWATPLUS_BMI_TESTS "Build the programs tests/test_cpp.py drives" ${top_level})
option(SWATPLUS_BMI_EXAMPLES "Build the examples" ${top_level})
if(top_level AND NOT CMAKE_BUILD_TYPE AND NOT CMAKE_CONFIGURATION_TYPES)
  set(CMAKE_BUILD_TYPE Release)
endif()

# the sources a SWAT+ executable must have been built from, as the Python wrapper checks (tools/source_hash.py);
# configured again when one of them changes
find_package(Python3 REQUIRED COMPONENTS Interpreter)
execute_process(COMMAND "${Python3_EXECUTABLE}" "${REPO}/tools/source_hash.py" "${REPO}"
                OUTPUT_VARIABLE sources OUTPUT_STRIP_TRAILING_WHITESPACE COMMAND_ERROR_IS_FATAL ANY)
file(GLOB_RECURSE engine_sources CONFIGURE_DEPENDS "${REPO}/fortran/*" "${REPO}/patches/*")
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS
  ${engine_sources} "${REPO}/build.sh" "${REPO}/tools/carried_locals.py" "${REPO}/tools/gen_reads.py"
  "${REPO}/tools/gen_serializer.py" "${REPO}/tools/source_hash.py")

include(GNUInstallDirs)
find_package(Threads REQUIRED)

add_library(swatplusbmi SHARED src/config.cxx src/exchange.cxx src/folders.cxx src/process.cxx
  src/settings.cxx src/swatplus_bmi.cxx)
add_library(swatplusbmi::swatplusbmi ALIAS swatplusbmi)
target_compile_features(swatplusbmi PUBLIC cxx_std_17)
target_compile_definitions(swatplusbmi PRIVATE SWATPLUS_BMI_SOURCES="${sources}"
  SWATPLUS_BMI_VERSION="${PROJECT_VERSION}")
target_compile_options(swatplusbmi PRIVATE -Wall -Wextra -Wpedantic)
target_link_libraries(swatplusbmi PRIVATE Threads::Threads)
target_include_directories(swatplusbmi PUBLIC
  "$<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>"
  "$<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/third_party/bmi-cxx>"
  "$<INSTALL_INTERFACE:${CMAKE_INSTALL_INCLUDEDIR}/swatplusbmi>")
set_target_properties(swatplusbmi PROPERTIES VERSION ${PROJECT_VERSION} SOVERSION ${PROJECT_VERSION_MAJOR}.${PROJECT_VERSION_MINOR})

if(SWATPLUS_BMI_EXAMPLES)
  add_executable(passby examples/passby.cxx)
  target_link_libraries(passby PRIVATE swatplusbmi)
endif()

if(SWATPLUS_BMI_TESTS)
  add_executable(bmi_script tests/bmi_script.cxx)
  target_link_libraries(bmi_script PRIVATE swatplusbmi)
  add_executable(process_end tests/process_end.cxx src/process.cxx)
  target_compile_features(process_end PRIVATE cxx_std_17)
  target_link_libraries(process_end PRIVATE Threads::Threads)
  # loads the library as a framework would, at run time, and isn't linked to it
  add_executable(load_library tests/load_library.cxx)
  target_compile_features(load_library PRIVATE cxx_std_17)
  target_include_directories(load_library PRIVATE third_party/bmi-cxx)
  target_link_libraries(load_library PRIVATE ${CMAKE_DL_LIBS})
  # bmi.hxx as C functions, for CSDMS's bmi-tester (tools/bmi_conformance.py --cpp)
  add_library(bmi_bridge SHARED tests/bmi_bridge.cxx)
  target_compile_features(bmi_bridge PRIVATE cxx_std_17)
  target_include_directories(bmi_bridge PRIVATE third_party/bmi-cxx)
endif()

install(TARGETS swatplusbmi EXPORT swatplusbmiTargets
  LIBRARY DESTINATION ${CMAKE_INSTALL_LIBDIR} RUNTIME DESTINATION ${CMAKE_INSTALL_BINDIR})
install(FILES include/swatplus_bmi.hxx third_party/bmi-cxx/bmi.hxx DESTINATION ${CMAKE_INSTALL_INCLUDEDIR}/swatplusbmi)
install(EXPORT swatplusbmiTargets NAMESPACE swatplusbmi:: FILE swatplusbmiConfig.cmake
  DESTINATION ${CMAKE_INSTALL_LIBDIR}/cmake/swatplusbmi)
include(CMakePackageConfigHelpers)
write_basic_package_version_file(swatplusbmiConfigVersion.cmake COMPATIBILITY SameMinorVersion)
install(FILES "${CMAKE_CURRENT_BINARY_DIR}/swatplusbmiConfigVersion.cmake"
  DESTINATION ${CMAKE_INSTALL_LIBDIR}/cmake/swatplusbmi)

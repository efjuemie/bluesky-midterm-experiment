#----------------------------------------------------------------
# Generated CMake target import file for configuration "Release".
#----------------------------------------------------------------

# Commands may need to know the format version.
set(CMAKE_IMPORT_FILE_VERSION 1)

# Import target "opentelemetry-cpp::otlp_common" for configuration "Release"
set_property(TARGET opentelemetry-cpp::otlp_common APPEND PROPERTY IMPORTED_CONFIGURATIONS RELEASE)
set_target_properties(opentelemetry-cpp::otlp_common PROPERTIES
  IMPORTED_LOCATION_RELEASE "${_IMPORT_PREFIX}/lib/libopentelemetry_otlp_common.dylib"
  IMPORTED_SONAME_RELEASE "@rpath/libopentelemetry_otlp_common.dylib"
  )

list(APPEND _cmake_import_check_targets opentelemetry-cpp::otlp_common )
list(APPEND _cmake_import_check_files_for_opentelemetry-cpp::otlp_common "${_IMPORT_PREFIX}/lib/libopentelemetry_otlp_common.dylib" )

# Import target "opentelemetry-cpp::otlp_recordable" for configuration "Release"
set_property(TARGET opentelemetry-cpp::otlp_recordable APPEND PROPERTY IMPORTED_CONFIGURATIONS RELEASE)
set_target_properties(opentelemetry-cpp::otlp_recordable PROPERTIES
  IMPORTED_LINK_DEPENDENT_LIBRARIES_RELEASE "utf8_range::utf8_validity"
  IMPORTED_LOCATION_RELEASE "${_IMPORT_PREFIX}/lib/libopentelemetry_otlp_recordable.dylib"
  IMPORTED_SONAME_RELEASE "@rpath/libopentelemetry_otlp_recordable.dylib"
  )

list(APPEND _cmake_import_check_targets opentelemetry-cpp::otlp_recordable )
list(APPEND _cmake_import_check_files_for_opentelemetry-cpp::otlp_recordable "${_IMPORT_PREFIX}/lib/libopentelemetry_otlp_recordable.dylib" )

# Import target "opentelemetry-cpp::proto" for configuration "Release"
set_property(TARGET opentelemetry-cpp::proto APPEND PROPERTY IMPORTED_CONFIGURATIONS RELEASE)
set_target_properties(opentelemetry-cpp::proto PROPERTIES
  IMPORTED_LOCATION_RELEASE "${_IMPORT_PREFIX}/lib/libopentelemetry_proto.dylib"
  IMPORTED_SONAME_RELEASE "@rpath/libopentelemetry_proto.dylib"
  )

list(APPEND _cmake_import_check_targets opentelemetry-cpp::proto )
list(APPEND _cmake_import_check_files_for_opentelemetry-cpp::proto "${_IMPORT_PREFIX}/lib/libopentelemetry_proto.dylib" )

# Import target "opentelemetry-cpp::otlp_builder_utils" for configuration "Release"
set_property(TARGET opentelemetry-cpp::otlp_builder_utils APPEND PROPERTY IMPORTED_CONFIGURATIONS RELEASE)
set_target_properties(opentelemetry-cpp::otlp_builder_utils PROPERTIES
  IMPORTED_LOCATION_RELEASE "${_IMPORT_PREFIX}/lib/libopentelemetry_exporter_otlp_builder_utils.dylib"
  IMPORTED_SONAME_RELEASE "@rpath/libopentelemetry_exporter_otlp_builder_utils.dylib"
  )

list(APPEND _cmake_import_check_targets opentelemetry-cpp::otlp_builder_utils )
list(APPEND _cmake_import_check_files_for_opentelemetry-cpp::otlp_builder_utils "${_IMPORT_PREFIX}/lib/libopentelemetry_exporter_otlp_builder_utils.dylib" )

# Commands beyond this point should not need to know the version.
set(CMAKE_IMPORT_FILE_VERSION)

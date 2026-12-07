#----------------------------------------------------------------
# Generated CMake target import file for configuration "Release".
#----------------------------------------------------------------

# Commands may need to know the format version.
set(CMAKE_IMPORT_FILE_VERSION 1)

# Import target "opentelemetry-cpp::ostream_span_exporter" for configuration "Release"
set_property(TARGET opentelemetry-cpp::ostream_span_exporter APPEND PROPERTY IMPORTED_CONFIGURATIONS RELEASE)
set_target_properties(opentelemetry-cpp::ostream_span_exporter PROPERTIES
  IMPORTED_LOCATION_RELEASE "${_IMPORT_PREFIX}/lib/libopentelemetry_exporter_ostream_span.dylib"
  IMPORTED_SONAME_RELEASE "@rpath/libopentelemetry_exporter_ostream_span.dylib"
  )

list(APPEND _cmake_import_check_targets opentelemetry-cpp::ostream_span_exporter )
list(APPEND _cmake_import_check_files_for_opentelemetry-cpp::ostream_span_exporter "${_IMPORT_PREFIX}/lib/libopentelemetry_exporter_ostream_span.dylib" )

# Import target "opentelemetry-cpp::ostream_metrics_exporter" for configuration "Release"
set_property(TARGET opentelemetry-cpp::ostream_metrics_exporter APPEND PROPERTY IMPORTED_CONFIGURATIONS RELEASE)
set_target_properties(opentelemetry-cpp::ostream_metrics_exporter PROPERTIES
  IMPORTED_LOCATION_RELEASE "${_IMPORT_PREFIX}/lib/libopentelemetry_exporter_ostream_metrics.dylib"
  IMPORTED_SONAME_RELEASE "@rpath/libopentelemetry_exporter_ostream_metrics.dylib"
  )

list(APPEND _cmake_import_check_targets opentelemetry-cpp::ostream_metrics_exporter )
list(APPEND _cmake_import_check_files_for_opentelemetry-cpp::ostream_metrics_exporter "${_IMPORT_PREFIX}/lib/libopentelemetry_exporter_ostream_metrics.dylib" )

# Import target "opentelemetry-cpp::ostream_log_record_exporter" for configuration "Release"
set_property(TARGET opentelemetry-cpp::ostream_log_record_exporter APPEND PROPERTY IMPORTED_CONFIGURATIONS RELEASE)
set_target_properties(opentelemetry-cpp::ostream_log_record_exporter PROPERTIES
  IMPORTED_LOCATION_RELEASE "${_IMPORT_PREFIX}/lib/libopentelemetry_exporter_ostream_logs.dylib"
  IMPORTED_SONAME_RELEASE "@rpath/libopentelemetry_exporter_ostream_logs.dylib"
  )

list(APPEND _cmake_import_check_targets opentelemetry-cpp::ostream_log_record_exporter )
list(APPEND _cmake_import_check_files_for_opentelemetry-cpp::ostream_log_record_exporter "${_IMPORT_PREFIX}/lib/libopentelemetry_exporter_ostream_logs.dylib" )

# Import target "opentelemetry-cpp::ostream_span_exporter_builder" for configuration "Release"
set_property(TARGET opentelemetry-cpp::ostream_span_exporter_builder APPEND PROPERTY IMPORTED_CONFIGURATIONS RELEASE)
set_target_properties(opentelemetry-cpp::ostream_span_exporter_builder PROPERTIES
  IMPORTED_LINK_DEPENDENT_LIBRARIES_RELEASE "opentelemetry-cpp::ostream_span_exporter"
  IMPORTED_LOCATION_RELEASE "${_IMPORT_PREFIX}/lib/libopentelemetry_exporter_ostream_span_builder.dylib"
  IMPORTED_SONAME_RELEASE "@rpath/libopentelemetry_exporter_ostream_span_builder.dylib"
  )

list(APPEND _cmake_import_check_targets opentelemetry-cpp::ostream_span_exporter_builder )
list(APPEND _cmake_import_check_files_for_opentelemetry-cpp::ostream_span_exporter_builder "${_IMPORT_PREFIX}/lib/libopentelemetry_exporter_ostream_span_builder.dylib" )

# Import target "opentelemetry-cpp::ostream_metrics_exporter_builder" for configuration "Release"
set_property(TARGET opentelemetry-cpp::ostream_metrics_exporter_builder APPEND PROPERTY IMPORTED_CONFIGURATIONS RELEASE)
set_target_properties(opentelemetry-cpp::ostream_metrics_exporter_builder PROPERTIES
  IMPORTED_LINK_DEPENDENT_LIBRARIES_RELEASE "opentelemetry-cpp::ostream_metrics_exporter"
  IMPORTED_LOCATION_RELEASE "${_IMPORT_PREFIX}/lib/libopentelemetry_exporter_ostream_metrics_builder.dylib"
  IMPORTED_SONAME_RELEASE "@rpath/libopentelemetry_exporter_ostream_metrics_builder.dylib"
  )

list(APPEND _cmake_import_check_targets opentelemetry-cpp::ostream_metrics_exporter_builder )
list(APPEND _cmake_import_check_files_for_opentelemetry-cpp::ostream_metrics_exporter_builder "${_IMPORT_PREFIX}/lib/libopentelemetry_exporter_ostream_metrics_builder.dylib" )

# Import target "opentelemetry-cpp::ostream_log_record_exporter_builder" for configuration "Release"
set_property(TARGET opentelemetry-cpp::ostream_log_record_exporter_builder APPEND PROPERTY IMPORTED_CONFIGURATIONS RELEASE)
set_target_properties(opentelemetry-cpp::ostream_log_record_exporter_builder PROPERTIES
  IMPORTED_LINK_DEPENDENT_LIBRARIES_RELEASE "opentelemetry-cpp::ostream_log_record_exporter"
  IMPORTED_LOCATION_RELEASE "${_IMPORT_PREFIX}/lib/libopentelemetry_exporter_ostream_logs_builder.dylib"
  IMPORTED_SONAME_RELEASE "@rpath/libopentelemetry_exporter_ostream_logs_builder.dylib"
  )

list(APPEND _cmake_import_check_targets opentelemetry-cpp::ostream_log_record_exporter_builder )
list(APPEND _cmake_import_check_files_for_opentelemetry-cpp::ostream_log_record_exporter_builder "${_IMPORT_PREFIX}/lib/libopentelemetry_exporter_ostream_logs_builder.dylib" )

# Commands beyond this point should not need to know the version.
set(CMAKE_IMPORT_FILE_VERSION)

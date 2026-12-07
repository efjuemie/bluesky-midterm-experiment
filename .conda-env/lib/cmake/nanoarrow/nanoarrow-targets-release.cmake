#----------------------------------------------------------------
# Generated CMake target import file for configuration "Release".
#----------------------------------------------------------------

# Commands may need to know the format version.
set(CMAKE_IMPORT_FILE_VERSION 1)

# Import target "nanoarrow::flatccrt" for configuration "Release"
set_property(TARGET nanoarrow::flatccrt APPEND PROPERTY IMPORTED_CONFIGURATIONS RELEASE)
set_target_properties(nanoarrow::flatccrt PROPERTIES
  IMPORTED_LINK_INTERFACE_LANGUAGES_RELEASE "C"
  IMPORTED_LOCATION_RELEASE "${_IMPORT_PREFIX}/lib/libflatccrt.a"
  )

list(APPEND _cmake_import_check_targets nanoarrow::flatccrt )
list(APPEND _cmake_import_check_files_for_nanoarrow::flatccrt "${_IMPORT_PREFIX}/lib/libflatccrt.a" )

# Import target "nanoarrow::nanoarrow_static" for configuration "Release"
set_property(TARGET nanoarrow::nanoarrow_static APPEND PROPERTY IMPORTED_CONFIGURATIONS RELEASE)
set_target_properties(nanoarrow::nanoarrow_static PROPERTIES
  IMPORTED_LINK_INTERFACE_LANGUAGES_RELEASE "C"
  IMPORTED_LOCATION_RELEASE "${_IMPORT_PREFIX}/lib/libnanoarrow_static.a"
  )

list(APPEND _cmake_import_check_targets nanoarrow::nanoarrow_static )
list(APPEND _cmake_import_check_files_for_nanoarrow::nanoarrow_static "${_IMPORT_PREFIX}/lib/libnanoarrow_static.a" )

# Import target "nanoarrow::nanoarrow_shared" for configuration "Release"
set_property(TARGET nanoarrow::nanoarrow_shared APPEND PROPERTY IMPORTED_CONFIGURATIONS RELEASE)
set_target_properties(nanoarrow::nanoarrow_shared PROPERTIES
  IMPORTED_LOCATION_RELEASE "${_IMPORT_PREFIX}/lib/libnanoarrow_shared.dylib"
  IMPORTED_SONAME_RELEASE "@rpath/libnanoarrow_shared.dylib"
  )

list(APPEND _cmake_import_check_targets nanoarrow::nanoarrow_shared )
list(APPEND _cmake_import_check_files_for_nanoarrow::nanoarrow_shared "${_IMPORT_PREFIX}/lib/libnanoarrow_shared.dylib" )

# Import target "nanoarrow::nanoarrow_ipc_static" for configuration "Release"
set_property(TARGET nanoarrow::nanoarrow_ipc_static APPEND PROPERTY IMPORTED_CONFIGURATIONS RELEASE)
set_target_properties(nanoarrow::nanoarrow_ipc_static PROPERTIES
  IMPORTED_LINK_INTERFACE_LANGUAGES_RELEASE "C"
  IMPORTED_LOCATION_RELEASE "${_IMPORT_PREFIX}/lib/libnanoarrow_ipc_static.a"
  )

list(APPEND _cmake_import_check_targets nanoarrow::nanoarrow_ipc_static )
list(APPEND _cmake_import_check_files_for_nanoarrow::nanoarrow_ipc_static "${_IMPORT_PREFIX}/lib/libnanoarrow_ipc_static.a" )

# Import target "nanoarrow::nanoarrow_ipc_shared" for configuration "Release"
set_property(TARGET nanoarrow::nanoarrow_ipc_shared APPEND PROPERTY IMPORTED_CONFIGURATIONS RELEASE)
set_target_properties(nanoarrow::nanoarrow_ipc_shared PROPERTIES
  IMPORTED_LOCATION_RELEASE "${_IMPORT_PREFIX}/lib/libnanoarrow_ipc_shared.dylib"
  IMPORTED_SONAME_RELEASE "@rpath/libnanoarrow_ipc_shared.dylib"
  )

list(APPEND _cmake_import_check_targets nanoarrow::nanoarrow_ipc_shared )
list(APPEND _cmake_import_check_files_for_nanoarrow::nanoarrow_ipc_shared "${_IMPORT_PREFIX}/lib/libnanoarrow_ipc_shared.dylib" )

# Commands beyond this point should not need to know the version.
set(CMAKE_IMPORT_FILE_VERSION)

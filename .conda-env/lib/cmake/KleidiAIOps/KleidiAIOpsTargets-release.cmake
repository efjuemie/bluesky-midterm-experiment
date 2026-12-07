#----------------------------------------------------------------
# Generated CMake target import file for configuration "Release".
#----------------------------------------------------------------

# Commands may need to know the format version.
set(CMAKE_IMPORT_FILE_VERSION 1)

# Import target "KleidiAIOps::kleidiai_ops" for configuration "Release"
set_property(TARGET KleidiAIOps::kleidiai_ops APPEND PROPERTY IMPORTED_CONFIGURATIONS RELEASE)
set_target_properties(KleidiAIOps::kleidiai_ops PROPERTIES
  IMPORTED_LINK_INTERFACE_LANGUAGES_RELEASE "CXX"
  IMPORTED_LOCATION_RELEASE "${_IMPORT_PREFIX}/lib/libkleidiai_ops.a"
  )

list(APPEND _cmake_import_check_targets KleidiAIOps::kleidiai_ops )
list(APPEND _cmake_import_check_files_for_KleidiAIOps::kleidiai_ops "${_IMPORT_PREFIX}/lib/libkleidiai_ops.a" )

# Commands beyond this point should not need to know the version.
set(CMAKE_IMPORT_FILE_VERSION)

#----------------------------------------------------------------
# Generated CMake target import file for configuration "Release".
#----------------------------------------------------------------

# Commands may need to know the format version.
set(CMAKE_IMPORT_FILE_VERSION 1)

# Import target "libleidenalg::libleidenalg" for configuration "Release"
set_property(TARGET libleidenalg::libleidenalg APPEND PROPERTY IMPORTED_CONFIGURATIONS RELEASE)
set_target_properties(libleidenalg::libleidenalg PROPERTIES
  IMPORTED_LOCATION_RELEASE "${_IMPORT_PREFIX}/lib/liblibleidenalg.0.11.1.dylib"
  IMPORTED_SONAME_RELEASE "@rpath/liblibleidenalg.1.dylib"
  )

list(APPEND _cmake_import_check_targets libleidenalg::libleidenalg )
list(APPEND _cmake_import_check_files_for_libleidenalg::libleidenalg "${_IMPORT_PREFIX}/lib/liblibleidenalg.0.11.1.dylib" )

# Commands beyond this point should not need to know the version.
set(CMAKE_IMPORT_FILE_VERSION)

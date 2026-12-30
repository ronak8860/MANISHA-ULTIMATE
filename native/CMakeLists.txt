cmake_minimum_required(VERSION 3.20)
project(manisha_native LANGUAGES CXX)
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)
set(MANISHA_NATIVE_BIN "${CMAKE_CURRENT_SOURCE_DIR}/bin")
add_library(manisha_native SHARED src/native.cpp)
target_include_directories(manisha_native PUBLIC include)
set_target_properties(manisha_native PROPERTIES
  RUNTIME_OUTPUT_DIRECTORY "${MANISHA_NATIVE_BIN}"
  LIBRARY_OUTPUT_DIRECTORY "${MANISHA_NATIVE_BIN}"
  RUNTIME_OUTPUT_DIRECTORY_RELEASE "${MANISHA_NATIVE_BIN}"
  LIBRARY_OUTPUT_DIRECTORY_RELEASE "${MANISHA_NATIVE_BIN}"
  ARCHIVE_OUTPUT_DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}/lib")
include(CTest)
if(BUILD_TESTING)
  add_executable(manisha_native_tests tests/native_tests.cpp)
  target_link_libraries(manisha_native_tests PRIVATE manisha_native)
  add_custom_command(TARGET manisha_native_tests POST_BUILD
    COMMAND ${CMAKE_COMMAND} -E copy_if_different
      $<TARGET_FILE:manisha_native> $<TARGET_FILE_DIR:manisha_native_tests>)
  add_test(NAME manisha_native_contract COMMAND manisha_native_tests)
endif()

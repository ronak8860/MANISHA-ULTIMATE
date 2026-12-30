cmake_minimum_required(VERSION 3.20)
project(manisha_native LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

add_library(manisha_native SHARED src/native.cpp)
target_include_directories(manisha_native PUBLIC include)
set_target_properties(manisha_native PROPERTIES
  RUNTIME_OUTPUT_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}/bin"
  LIBRARY_OUTPUT_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}/bin"
  ARCHIVE_OUTPUT_DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}/lib"
)

include(CTest)
if(BUILD_TESTING)
  add_executable(manisha_native_tests tests/native_tests.cpp)
  target_link_libraries(manisha_native_tests PRIVATE manisha_native)
  add_test(NAME manisha_native_contract COMMAND manisha_native_tests)
endif()

cmake_minimum_required(VERSION 3.20)
project(alex_outlier_study CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)
if(NOT CMAKE_BUILD_TYPE)
  set(CMAKE_BUILD_TYPE Release)
endif()
set(CMAKE_CXX_FLAGS_RELEASE "-O3 -march=native -DNDEBUG -fno-sanitize=all -Wno-deprecated-declarations")

set(THIRD_PARTY ${CMAKE_SOURCE_DIR}/third_party)
set(SRC ${CMAKE_SOURCE_DIR}/src)

file(READ ${THIRD_PARTY}/stx-btree/include/stx/btree.h stx_header)
string(REPLACE "if (0 && sizeof" "if (sizeof" stx_header "${stx_header}")
file(WRITE ${CMAKE_BINARY_DIR}/stx/stx/btree.h "${stx_header}")
file(COPY ${THIRD_PARTY}/stx-btree/include/stx/btree_map.h DESTINATION ${CMAKE_BINARY_DIR}/stx/stx)

add_executable(alex_benchmark ${THIRD_PARTY}/alex/src/benchmark/main.cpp)
target_compile_options(alex_benchmark PRIVATE -include ${SRC}/common.h)

function(add_bench name key)
  add_executable(${name} ${SRC}/bench.cpp)
  target_compile_definitions(${name} PRIVATE KEY_TYPE=${key})
  target_include_directories(${name} PRIVATE ${SRC})
  target_include_directories(${name} SYSTEM PRIVATE ${CMAKE_BINARY_DIR}/stx ${THIRD_PARTY}/alex/src)
endfunction()

add_bench(bench_f64 double)
add_bench(bench_i64 int64_t)
add_bench(bench_u64 uint64_t)

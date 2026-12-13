cmake_minimum_required(VERSION 3.20)
project(acoustic_wasm_toolchain_smoke LANGUAGES CXX)

add_executable(acoustic_wasm_smoke wasm_smoke.cpp)
target_compile_features(acoustic_wasm_smoke PRIVATE cxx_std_17)
set_target_properties(acoustic_wasm_smoke PROPERTIES SUFFIX ".wasm")

target_link_options(acoustic_wasm_smoke PRIVATE
  "-sSTANDALONE_WASM=1"
  "-sALLOW_MEMORY_GROWTH=1"
  "-Wl,--no-entry"
  "-Wl,--export=acoustic_create"
  "-Wl,--export=acoustic_process"
  "-Wl,--export=acoustic_destroy"
  "-Wl,--export=malloc"
  "-Wl,--export=free"
)

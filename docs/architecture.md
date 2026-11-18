# Architecture

- `apps/api` owns request validation and HTTP responses using FastAPI and Pydantic.
- `packages/engine` owns C++20 polygon validation and measurement. CMake builds the native library and tests. scikit-build-core packages the pybind11 extension for Python.
- `fixtures` holds sample polygons shared by the API tests and UI.
- The frontend should retain the approved Offcut pages and their styling. In local development it can use a same-origin proxy to the API.

## Development prerequisites

Use Python 3.12, uv, CMake 3.20 or newer, and a C++20 compiler. On macOS, install the Xcode command line tools if the compiler or SDK is missing.

```sh
uv --version
cmake --version
c++ --version
```

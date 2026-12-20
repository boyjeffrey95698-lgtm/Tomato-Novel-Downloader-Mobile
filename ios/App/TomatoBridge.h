#ifndef TOMATO_BRIDGE_H
#define TOMATO_BRIDGE_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/// Starts the embedded Web UI server in a background thread.
/// `data_dir` is a writable directory inside the app sandbox.
/// Returns 0 on success, a negative value on invalid arguments / spawn failure.
int32_t tomato_ios_start(const char *data_dir);

/// ABI sanity check; returns 1.
int32_t tomato_ios_abi_version(void);

#ifdef __cplusplus
}
#endif

#endif // TOMATO_BRIDGE_H

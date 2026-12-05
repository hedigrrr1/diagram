#ifndef DIAGRAM_NATIVE_H
#define DIAGRAM_NATIVE_H

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* ABI v1. Integer registers contain signed 64-bit values. Boolean registers
 * contain 0 or 1. The bytecode artifact supplies the ordered type boundaries.
 * Status: 0 success, 1 integer overflow, 2 invalid ABI input.
 * Output storage is unchanged on nonzero status. Callers must provide valid
 * buffers of the advertised length. NULL is permitted for an empty boundary.
 * The digest is an artifact identifier, not a native-code security certificate. */
const char *diagram_bytecode_sha256(void);
int diagram_run(const int64_t *in, size_t ni, int64_t *out, size_t no);

#ifdef __cplusplus
}
#endif
#endif

/* Link against the C source generated for examples/rewrite.cat pipeline. */
#include <inttypes.h>
#include <stdio.h>
#include "diagram_native.h"

int main(void) {
    int64_t input[] = {2, 3, 4, 1};
    int64_t output[2];
    int status = diagram_run(input, 4, output, 2);
    if (status != 0) return status;
    printf("%" PRId64 " %" PRId64 "\n", output[0], output[1]);
    return 0;
}

// SPDX-License-Identifier: Apache-2.0
// No knowledge of the replacement protocol or expected register value.
#include "TMC2209.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

uint8_t tmc2209_getNodeAddress(uint16_t id)
{
    if (id) exit(2);
    return 1;
}

bool tmc2209_readWriteUART(uint16_t id, uint8_t *data, size_t out, size_t in)
{
    if (id || !((out == 4 && in == 8) || (out == 8 && !in))) exit(3);
    for (size_t i = 0; i < out; i++) printf("%02x", (unsigned)data[i]);
    puts("");
    fflush(stdout);
    char line[32];
    if (!fgets(line, sizeof line, stdin)) exit(4);
    if (!in) return !strcmp(line, "-\n");
    if (strlen(line) != 2*in + 1) exit(5);
    for (size_t i = 0; i < in; i++)
        if (sscanf(line + 2*i, "%2hhx", &data[i]) != 1) exit(6);
    return true;
}

int main(int argc, char **argv)
{
    if (argc != 2) return 7;
    if (!strcmp(argv[1], "seed"))
        tmc2209_writeRegister(0, TMC2209_GCONF, 0x41);
    else if (strcmp(argv[1], "cold"))
        return 8;

    // The fixture releases this call after the code change and rollback.
    if (getchar() != 'G') return 9;
    tmc2209_fieldWrite(0, TMC2209_SHAFT_FIELD, 1);
    printf("readback %02lx\n", (unsigned long)tmc2209_readRegister(0, TMC2209_GCONF));
    return 0;
}

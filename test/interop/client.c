// SPDX-License-Identifier: Apache-2.0
// A TMC-API application with a synchronous UART callback over standard I/O.
#include "TMC2209.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static uint8_t node = 1;

uint8_t tmc2209_getNodeAddress(uint16_t icID)
{
    if (icID != 0) exit(2);
    return node;
}

bool tmc2209_readWriteUART(uint16_t icID, uint8_t *data, size_t out, size_t in)
{
    if (icID || !((out == 4 && in == 8) || (out == 8 && !in))) exit(3);
    for (size_t i = 0; i < out; i++) printf("%02x", (unsigned)data[i]);
    puts("");
    fflush(stdout);

    char line[32];
    if (!fgets(line, sizeof line, stdin)) exit(4);
    if (!strcmp(line, "-\n")) return in == 0;
    if (strlen(line) != 2*in + 1) exit(5);
    for (size_t i = 0; i < in; i++)
        if (sscanf(line + 2*i, "%2hhx", &data[i]) != 1) exit(6);
    return true;
}

static void expect(uint32_t value, uint32_t target)
{
    if (value != target) {
        fprintf(stderr, "driver got %lx, expected %lx\n",
                (unsigned long)value, (unsigned long)target);
        exit(7);
    }
}

int main(void)
{
    expect(tmc2209_fieldRead(0, TMC2209_VERSION_FIELD), 0x21);
    tmc2209_writeRegister(0, TMC2209_GCONF, 0x41);
    tmc2209_fieldWrite(0, TMC2209_SHAFT_FIELD, 1);
    expect(tmc2209_fieldRead(0, TMC2209_SHAFT_FIELD), 1);

    tmc2209_writeRegister(0, TMC2209_GCONF, 0x6f);  // Damage write CRC on wire.
    expect(tmc2209_readRegister(0, TMC2209_GCONF), 0x49);
    node = 2;
    expect(tmc2209_readRegister(0, TMC2209_GCONF), 0);
    node = 1;
    expect(tmc2209_readRegister(0, TMC2209_GSTAT), 0);
    expect(tmc2209_readRegister(0, TMC2209_GCONF), 0);  // Damage request CRC.

    tmc2209_writeRegister(0, TMC2209_GCONF, 0x7a);  // Bad stop bit.
    expect(tmc2209_readRegister(0, TMC2209_GCONF), 0x49);
    expect(tmc2209_readRegister(0, TMC2209_GCONF), 0);  // Damage reply CRC.
    expect(tmc2209_readRegister(0, TMC2209_GCONF), 0x49);
    tmc2209_writeRegister(0, TMC2209_GCONF, 0x141); // Outside the low-byte subset.
    tmc2209_fieldWrite(0, TMC2209_EN_SPREADCYCLE_FIELD, 1);
    tmc2209_fieldWrite(0, TMC2209_SHAFT_FIELD, 0);
    expect(tmc2209_readRegister(0, TMC2209_GCONF), 0x45);
    puts("pass");
    return 0;
}

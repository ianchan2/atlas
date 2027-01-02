/* Host adapter for the no-OS AD7124 register routines. */
#include <errno.h>
#include <stdio.h>
#include <string.h>

#include "ad7124.h"

/* Both the longest command (W 2a ffffff) and response fit, including LF. */
enum { LINE_SIZE = 16 };

static int read_line(char *line)
{
    if (!fgets(line, LINE_SIZE, stdin))
        return feof(stdin) ? 0 : -1;
    char *lf = strchr(line, '\n');
    if (!lf || lf == line)
        return -1;
    *lf = '\0';
    return (int)(lf - line);
}

/* Callers validate field lengths first. Fields contain at most six digits. */
static int hex_value(const char *p, int digits)
{
    int value = 0;
    for (int i = 0; i < digits; ++i) {
        char c = p[i];
        value <<= 4;
        if (c >= '0' && c <= '9')
            value += c - '0';
        else if (c >= 'a' && c <= 'f')
            value += c - 'a' + 10;
        else if (c >= 'A' && c <= 'F')
            value += c - 'A' + 10;
        else
            return -1;
    }
    return value;
}

/* Replace only the platform transfer. The driver owns the whole SPI frame. */
int32_t no_os_spi_write_and_read(struct no_os_spi_desc *desc,
                                 uint8_t *data, uint16_t count)
{
    (void)desc;
    char line[LINE_SIZE];
    if (count != 4 && count != 5)
        return -EINVAL;
    for (int i = 0; i < count; ++i)
        printf("%02x", (unsigned)data[i]);
    if (putchar('\n') == EOF || fflush(stdout) || ferror(stdout))
        return -EIO;

    if (read_line(line) != 2 * count)
        return -EIO;
    for (int i = 0; i < count; ++i) {
        int byte = hex_value(line + 2 * i, 2);
        if (byte < 0)
            return -EIO;
        data[i] = (uint8_t)byte;
    }
    return 0;
}

static int command(struct ad7124_dev *dev, const char *line, int len)
{
    if (len < 4 || line[1] != ' ')
        return -EINVAL;
    struct ad7124_st_reg reg = { .addr = hex_value(line + 2, 2), .rw = AD7124_RW };
    switch (reg.addr) {
    case AD7124_CH0_MAP_REG:
    case AD7124_CH1_MAP_REG:
        reg.size = 2;
        break;
    case AD7124_OFFS0_REG:
    case AD7124_OFFS1_REG:
        reg.size = 3;
        break;
    default:
        return -EINVAL;
    }

    int digits = 2 * reg.size;
    if (line[0] == 'W' && len == 5 + digits && line[4] == ' ') {
        reg.value = hex_value(line + 5, digits);
        if (reg.value < 0)
            return -EINVAL;
        int32_t status = ad7124_no_check_write_register(dev, reg);
        if (status)
            return status;
        puts("OK");
    } else if (line[0] == 'R' && len == 4) {
        int32_t status = ad7124_no_check_read_register(dev, &reg);
        if (status == -EBADMSG)
            puts("CRC");
        else if (status)
            return status;
        else
            printf("OK %0*x\n", digits, (unsigned)reg.value);
    } else {
        return -EINVAL;
    }
    return (fflush(stdout) || ferror(stdout)) ? -EIO : 0;
}

int main(void)
{
    struct no_os_spi_desc spi = {0};
    struct ad7124_dev dev = { .spi_desc = &spi, .use_crc = AD7124_USE_CRC };
    char line[LINE_SIZE];
    int n;
    while ((n = read_line(line)) > 0) {
        if (command(&dev, line, n)) {
            fputs("AD7124 command or transfer failed\n", stderr);
            return 1;
        }
    }
    return n == 0 ? 0 : 1;
}

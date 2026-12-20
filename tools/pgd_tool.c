#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "pspdecrypt/libkirk/kirk_engine.h"
#include "pspdecrypt/libkirk/amctrl.h"

int main(int argc, char **argv) {
    if (argc < 3) {
        fprintf(stderr, "Usage: %s <input.pgd> <output.bin> [pgd_flag]\n", argv[0]);
        return 1;
    }
    const char *in_path = argv[1];
    const char *out_path = argv[2];
    int flag = (argc >= 4) ? atoi(argv[3]) : 0;

    FILE *f = fopen(in_path, "rb");
    if (!f) { perror("fopen input"); return 1; }
    fseek(f, 0, SEEK_END);
    long sz = ftell(f);
    fseek(f, 0, SEEK_SET);
    u8 *buf = malloc(sz);
    if (!buf) { fprintf(stderr, "OOM\n"); return 1; }
    if ((long)fread(buf, 1, sz, f) != sz) { fprintf(stderr, "short read\n"); return 1; }
    fclose(f);

    kirk_init();

    PGD_DESC *pgd = NULL;
    u8 *hdr = malloc(0x90);
    int used_flag = 0;
    int flags_to_try[] = {1, 2, 0};
    if (flag != 0) {
        memcpy(hdr, buf, 0x90);
        pgd = pgd_open(hdr, flag, NULL);
        used_flag = flag;
    } else {
        for (int i = 0; flags_to_try[i] != 0; i++) {
            memcpy(hdr, buf, 0x90);
            pgd = pgd_open(hdr, flags_to_try[i], NULL);
            if (pgd) { used_flag = flags_to_try[i]; break; }
        }
    }
    if (!pgd) {
        fprintf(stderr, "Failed to open PGD (try another flag or vkey)\n");
        return 2;
    }

    printf("Opened PGD: flag=%d key_index=%u drm_type=%u mac_type=%u cipher_type=%u\n",
           used_flag, pgd->key_index, pgd->drm_type, pgd->mac_type, pgd->cipher_type);
    printf("  data_size=%u block_size=%u block_nr=%u data_offset=%u table_offset=%u (file_sz=%ld)\n",
           pgd->data_size, pgd->block_size, pgd->block_nr, pgd->data_offset, pgd->table_offset, sz);
    printf("  vkey: ");
    for (int i = 0; i < 16; i++) printf("%02x", pgd->vkey[i]);
    printf("\n  dkey: ");
    for (int i = 0; i < 16; i++) printf("%02x", pgd->dkey[i]);
    printf("\n");

    FILE *out = fopen(out_path, "wb");
    if (!out) { perror("fopen output"); return 1; }

    u32 remaining = pgd->data_size;
    for (u32 b = 0; b < pgd->block_nr; b++) {
        u32 off = pgd->data_offset + b * pgd->block_size;
        u32 to_read = pgd->block_size;
        if (off + to_read > (u32)sz) to_read = (u32)sz - off;
        memset(pgd->block_buf, 0, pgd->block_size);
        memcpy(pgd->block_buf, buf + off, to_read);
        pgd_decrypt_block(pgd, b);
        u32 to_write = (remaining < pgd->block_size) ? remaining : pgd->block_size;
        fwrite(pgd->block_buf, 1, to_write, out);
        remaining -= to_write;
    }
    fclose(out);
    pgd_close(pgd);
    free(hdr);
    free(buf);
    printf("Wrote %s\n", out_path);
    return 0;
}

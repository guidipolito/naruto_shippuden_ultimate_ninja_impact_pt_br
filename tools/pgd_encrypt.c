#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "pspdecrypt/libkirk/kirk_engine.h"
#include "pspdecrypt/libkirk/amctrl.h"

/*
 * Re-encrypts a decrypted payload into a valid PGD (drm_type=1, key_index=1, flag=2)
 * using the original PGD header/template's keys so the game loader accepts it natively.
 */
static const u8 dnas_key1AA0[] = {0x27,0x74,0xFB,0xEB,0xA4,0xA0,0x01,0xD7,0x02,0x56,0x9E,0x33,0x8C,0x19,0x57,0x83};
static const u8 dnas_key1A90[] = {0xED,0xE2,0x5D,0x2D,0xBB,0xF8,0x12,0xE5,0x3C,0x5C,0x59,0x32,0xFA,0xE3,0xE2,0x43};

int main(int argc, char **argv) {
    if (argc < 4) {
        fprintf(stderr, "Usage: %s <template_orig.pgd> <new_payload.dec.bin> <output.pgd>\n", argv[0]);
        return 1;
    }

    FILE *ft = fopen(argv[1], "rb");
    if (!ft) { perror("fopen template"); return 1; }
    u8 orig_hdr[0x90];
    if (fread(orig_hdr, 1, 0x90, ft) != 0x90) { fprintf(stderr, "short template hdr\n"); return 1; }
    fclose(ft);

    FILE *fp = fopen(argv[2], "rb");
    if (!fp) { perror("fopen payload"); return 1; }
    fseek(fp, 0, SEEK_END);
    u32 data_size = (u32)ftell(fp);
    fseek(fp, 0, SEEK_SET);
    u32 align_size = (data_size + 15) & ~15U;
    u8 *payload = calloc(1, align_size + 1024);
    if (fread(payload, 1, data_size, fp) != data_size) { fprintf(stderr, "short payload read\n"); return 1; }
    fclose(fp);

    kirk_init();

    // Open template header to extract vkey, dkey, key_index, drm_type, block_size, data_offset
    u8 tmp_hdr[0x90];
    memcpy(tmp_hdr, orig_hdr, 0x90);
    PGD_DESC *tpgd = pgd_open(tmp_hdr, 2, NULL);
    if (!tpgd) { fprintf(stderr, "Failed to parse template PGD header (flag=2)\n"); return 2; }

    u32 block_size = tpgd->block_size;
    u32 data_offset = tpgd->data_offset;
    u32 block_nr = (align_size + block_size - 1) / block_size;
    u32 table_size = block_nr * 16;
    u32 total_size = data_offset + align_size + table_size;

    // Build encrypted PGD header (0x90 bytes)
    u8 out_hdr[0x90];
    memcpy(out_hdr, orig_hdr, 0x90);
    // Keep plaintext desc fields updated
    u8 desc[0x30];
    memcpy(desc, tmp_hdr + 0x30, 0x30);
    memcpy(desc + 0x00, tpgd->dkey, 16);
    *(u32*)(desc + 0x14) = data_size;
    *(u32*)(desc + 0x18) = block_size;
    *(u32*)(desc + 0x1c) = data_offset;

    // Encrypt desc with a copy of header key (sceDrmBBCipherInit mutates header_key in place!)
    CIPHER_KEY ckey;
    u8 hdr_key_copy[16];
    memcpy(hdr_key_copy, out_hdr + 0x10, 16);
    sceDrmBBCipherInit(&ckey, tpgd->cipher_type, 2 /* XOR keystream */, hdr_key_copy, tpgd->vkey, 0);
    sceDrmBBCipherUpdate(&ckey, desc, 0x30);
    sceDrmBBCipherFinal(&ckey);
    memcpy(out_hdr + 0x30, desc, 0x30);

    // Compute MAC_0x70 with vkey
    MAC_KEY mkey;
    sceDrmBBMacInit(&mkey, tpgd->mac_type);
    sceDrmBBMacUpdate(&mkey, out_hdr, 0x70);
    sceDrmBBMacFinal(&mkey, out_hdr + 0x70, tpgd->vkey);

    // Compute MAC_0x80 with fkey (flag=2 -> dnas_key1A90)
    sceDrmBBMacInit(&mkey, tpgd->mac_type);
    sceDrmBBMacUpdate(&mkey, out_hdr, 0x80);
    sceDrmBBMacFinal(&mkey, out_hdr + 0x80, (u8*)dnas_key1A90);

    FILE *fo = fopen(argv[3], "wb");
    if (!fo) { perror("fopen output"); return 1; }
    fwrite(out_hdr, 1, 0x90, fo);

    // Encrypt blocks and record per-block MAC table
    u8 *mac_table = calloc(1, table_size);
    u8 *blk = malloc(block_size);
    u32 remaining = align_size;
    for (u32 b = 0; b < block_nr; b++) {
        u32 block_offset = b * block_size;
        u32 to_write = (remaining < block_size) ? remaining : block_size;
        memset(blk, 0, block_size);
        memcpy(blk, payload + block_offset, to_write);

        sceDrmBBCipherInit(&ckey, tpgd->cipher_type, 2 /* XOR keystream */, tpgd->dkey, tpgd->vkey, block_offset >> 4);
        sceDrmBBCipherUpdate(&ckey, blk, to_write);
        sceDrmBBCipherFinal(&ckey);

        fwrite(blk, 1, to_write, fo);

        // Per-block MAC (over ciphertext of this block)
        sceDrmBBMacInit(&mkey, tpgd->mac_type);
        sceDrmBBMacUpdate(&mkey, blk, to_write);
        sceDrmBBMacFinal(&mkey, mac_table + b * 16, tpgd->vkey);

        remaining -= to_write;
    }
    fwrite(mac_table, 1, table_size, fo);

    fclose(fo);
    free(blk);
    free(mac_table);
    free(payload);
    pgd_close(tpgd);
    printf("Encrypted %u bytes -> %s (total %u bytes, %u blocks)\n", data_size, argv[3], total_size, block_nr);
    return 0;
}

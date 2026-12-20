#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <iostream>
#include <vector>
#include "racjin/racjin.hpp"

int main(int argc, char** argv) {
    if (argc < 4) {
        std::cerr << "Usage:\n"
                  << "  " << argv[0] << " c <in.bin> <out.lz>\n"
                  << "  " << argv[0] << " d <in.lz> <out.bin> <uncompressed_size>\n";
        return 1;
    }
    std::string mode = argv[1];
    std::ifstream in(argv[2], std::ios::binary | std::ios::ate);
    if (!in) { std::cerr << "Failed to open input: " << argv[2] << "\n"; return 1; }
    std::streamsize sz = in.tellg();
    in.seekg(0, std::ios::beg);
    std::vector<uint8_t> buf(sz);
    if (!in.read(reinterpret_cast<char*>(buf.data()), sz)) {
        std::cerr << "Failed to read input\n"; return 1;
    }

    std::vector<uint8_t> out;
    if (mode == "c") {
        out = Compress(buf);
    } else if (mode == "d") {
        if (argc < 5) { std::cerr << "Missing uncompressed_size\n"; return 1; }
        uint32_t usz = static_cast<uint32_t>(std::strtoul(argv[4], nullptr, 0));
        out = Decompress(buf, usz);
    } else {
        std::cerr << "Unknown mode: " << mode << "\n";
        return 1;
    }

    std::ofstream of(argv[3], std::ios::binary);
    if (!of) { std::cerr << "Failed to open output: " << argv[3] << "\n"; return 1; }
    of.write(reinterpret_cast<const char*>(out.data()), out.size());
    return 0;
}

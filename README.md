# FPK Toolset

A lightweight Python toolset for unpacking and repacking Eighting FPK archive files.

## Features
*   **Unpacking**: Extracts GameCube/Wii FPK archives, supporting both short (16-byte) and long (32-byte) inner file paths, big-endian and little-endian formats, and on-the-fly PRS decompression.
*   **Packing**: Reassembles folders back into FPK archives with optional PRS compression and header integrity check calculation.
*   **Reference Templates**: Replicates file ordering, names, and compression settings of a original reference FPK file.
*   **GNT4 File Name Support**: Corrects and restores truncated path prefixes for Naruto: Gekitou Ninja Taisen! games.

## Usage

This toolset consists of two main command-line scripts: [fpk_unpacker.py](fpk_unpacker.py) and [fpk_packer.py](fpk_packer.py).

### Unpacking Archives ([fpk_unpacker.py](fpk_unpacker.py))

Extract single FPK files or entire directories containing FPK archives.

```bash
python fpk_unpacker.py <input_path> [options]
```

#### Arguments
*   `input_path`: Path to a single FPK file or a directory containing FPK files.

#### Options
*   `-o`, `--output <dir>`: Target directory for extracted files. Defaults to a `files` directory next to the input path.
*   `-l`, `--long-paths`: Enable 32-byte inner file path headers (Wii-style) instead of default 16-byte headers.
*   `-b`, `--big-endian`: Enable big-endian byte-order (necessary for GameCube/Wii console games).
*   `-g`, `--gnt4`: Apply GNT4-specific name correction (e.g. restores prefixes like `aki/` to `maki/` for *Naruto: Gekitou Ninja Taisen! 4*).
*   `-v`, `--verbose`: Print detailed extraction and PRS decompression logs.

#### Examples
```bash
# Extract a single Wii game FPK file with long paths and big-endian order
python fpk_unpacker.py data.fpk -o ./extracted -l -b

# Extract all FPKs in a folder using Naruto GNT4 name resolution
python fpk_unpacker.py ./rom_dump/ -g -b
```

---

### Packing Archives ([fpk_packer.py](fpk_packer.py))

Reassemble directories back into FPK archives. You can pack files either by scanning a folder dynamically or by matching the file ordering and compression settings of a reference FPK.

```bash
python fpk_packer.py <input_directory> <output_fpk> [options]
```

#### Arguments
*   `input_directory`: Directory containing the uncompressed files to pack.
*   `output_fpk`: Target path of the generated FPK archive.

#### Options
*   `-r`, `--reference <path>`: Replicate the file order, headers, and compression settings of an original reference FPK.
*   `-c`, `--compress`: Compress files inside the archive using PRS. If a reference FPK is provided, files that were compressed in the original will be compressed.
*   `-i`, `--integrity`: Calculate and write the 16-bit payload checksum in the first 4 bytes of the FPK header (required by some games).
*   `-l`, `--long-paths`: Use 32-byte inner file path headers. (Ignored if `--reference` is used).
*   `-b`, `--big-endian`: Pack using big-endian byte-order. (Ignored if `--reference` is used).
*   `-g`, `--gnt4`: Convert GNT4 full name paths back to their original truncated/short forms (e.g. `maki/` to `aki/`).
*   `-v`, `--verbose`: Show compression ratios and progress details.

#### Examples
```bash
# Repack folder using a reference FPK (retains original format, ordering, and compression settings)
python fpk_packer.py ./extracted/ ./new_data.fpk -r ./data.fpk -i

# Pack folder from scratch using big-endian byte order, long paths, and PRS compression
python fpk_packer.py ./extracted/ ./new_data.fpk -b -l -c -i
```

## FPK File Structure

An FPK file consists of:
1.  **Main FPK Header** (16 bytes)
2.  **File Header Table** (Array of File Headers, one per file)
3.  **Payload Data** (Concatenated and padded file bytes)

```text
┌──────────────────────────────────────────────────────────┐
│                    Main FPK Header                       │
│                       (16 bytes)                         │
├──────────────────────────────────────────────────────────┤
│                 File Header Table (N entries)            │
│          (N * 32 bytes OR N * 48 bytes if long paths)    │
├──────────────────────────────────────────────────────────┤
│                                                          │
│                      Payload Data                        │
│          (Each file payload aligned to 16 bytes)         │
│                                                          │
└──────────────────────────────────────────────────────────┘
```

### 1. Main FPK Header (16 bytes)

| Offset | Size (Bytes) | Type | Description |
| :--- | :--- | :--- | :--- |
| `0x00` | 4 | `uint32` | Integrity Checksum (or `0x00000000` if unused) |
| `0x04` | 4 | `uint32` | File Count ($N$) |
| `0x08` | 4 | `uint32` | Header Size (Always `16` / `0x00000010`) |
| `0x0C` | 4 | `uint32` | Total FPK File Size (including payloads) |

---

### 2. File Header Table

Each file entry has a header whose size depends on the path length format:
*   **Standard / Short Path Format**: 32 bytes per file entry (typically GameCube).
*   **Long Path Format**: 48 bytes per file entry (typically Wii).

#### Short Path Entry Header (32 bytes)

| Offset | Size (Bytes) | Type | Description |
| :--- | :--- | :--- | :--- |
| `0x00` | 16 | `char[16]` | File path / name (Shift-JIS encoded, null-padded) |
| `0x10` | 4 | `uint32` | Unused / Reserved (Always `0`) |
| `0x14` | 4 | `uint32` | Absolute offset to file payload in the archive |
| `0x18` | 4 | `uint32` | Compressed size of file payload |
| `0x1C` | 4 | `uint32` | Uncompressed size of file payload |

#### Long Path Entry Header (48 bytes)

| Offset | Size (Bytes) | Type | Description |
| :--- | :--- | :--- | :--- |
| `0x00` | 32 | `char[32]` | File path / name (Shift-JIS encoded, null-padded) |
| `0x20` | 4 | `uint32` | Unused / Reserved (Always `0`) |
| `0x24` | 4 | `uint32` | Absolute offset to file payload in the archive |
| `0x28` | 4 | `uint32` | Compressed size of file payload |
| `0x2C` | 4 | `uint32` | Uncompressed size of file payload |

---

### 3. Payload Data and Compression

*   **Payload Boundary Alignment**: Every file payload is padded with zero bytes (`0x00`) so that its starting offset in the FPK file aligns to a **16-byte boundary**.
*   **Compression Detection**: If a file's `compressed size` is strictly less than its `uncompressed size` in the file header, the payload is compressed. Otherwise, the payload is stored as raw/uncompressed bytes.

#### Eighting PRS Compression Details

The compression method used inside FPK files is **PRS Compression**, a lossless dictionary-based algorithm derived from the classic **LZ77** sliding-window algorithm. It uses a stream of control/flag bits (consumed from MSB to LSB) to guide the decompressor:

1.  **Literal Byte (Flag bit `1`)**: Read $1$ raw byte from the input stream and write it directly to the output.
2.  **Short Match (Flag bits `0` then `0`)**: Copies a short sequence of already-decompressed bytes:
    *   **Length**: $2$ to $5$ bytes (encoded in $2$ flag bits as `bits(2) + 2`).
    *   **Offset**: $-256$ to $-1$ bytes relative to the current position (encoded in $1$ stream byte as `byte_val - 256`).
3.  **Long Match (Flag bits `0` then `1`)**: Copies a sequence of bytes from up to 8192 bytes back:
    *   Reads a 16-bit word `v` (`(b1 << 8) | b2`).
    *   **Offset**: Computed from the upper 13 bits of `v` as `(v >> 3) - 65536` (relative to the current position).
    *   **Length**:
        *   If the lower 3 bits of `v` (`v & 0x07`) are non-zero: The length is `(v & 0x07) + 2` (range: $3$ to $9$ bytes).
        *   If the lower 3 bits are zero: Reads an additional byte from the stream, and the length is `size_byte + 1` (allowing lengths up to $256$ bytes).


## How It Works

### Unpacking Process ([fpk_unpacker.py](fpk_unpacker.py))
1.  **Main Header Read**: Reads the first 16 bytes of the FPK file to retrieve the file count. Endianness is automatically handled.
2.  **File Header Iteration**: Iterates through each file header (32 bytes for GameCube, 48 bytes for Wii/long-paths) to extract metadata: file name (decoded as Shift-JIS), absolute offset in the archive, compressed size, and uncompressed size.
3.  **Extraction and Decompression**:
    *   Navigates to the file's absolute offset in the archive.
    *   If `compressed_size == uncompressed_size`, the file is written directly to disk.
    *   Otherwise, it decompresses the data on the fly using the proprietary Eighting PRS decompression algorithm (interpreting flag bits, resolving RLE-based search commands, and writing back uncompressed streams).
4.  **Name Resolution**: If GNT4 name resolution is enabled, standard game prefixes (like `aki/` or `ame/`) are automatically mapped to their corrected full names (like `maki/` or `game/`).

### Packing Process ([fpk_packer.py](fpk_packer.py))
1.  **File Selection & Ordering**: Scans the input folder to pack files (sorted alphabetically) or matches the ordering, names, and compression options of a provided reference `.fpk` file.
2.  **File Name Conversion**: Path names are converted back to Shift-JIS. If GNT4 mode is active, folder prefixes are reversed back to short prefixes (e.g. `maki/` to `aki/`) and names are truncated to fit in the 16-byte/32-byte headers.
3.  **PRS Compression**: Files are compressed using the Python implementation of the Eighting PRS compressor. If compression is turned off or if a file doesn't benefit from compression, it remains uncompressed.
4.  **Offset & Size Calculations**: File offsets are calculated after sizing the main FPK header (16 bytes) and all file headers (file count × header size).
5.  **Payload Alignment**: Each file payload is padded with zero-bytes to maintain strict 16-byte boundary alignment.
6.  **Integrity Sum (Optional)**: If requested, a 16-bit checksum is calculated by summing all aligned payload bytes. This checksum is packed in the first 4 bytes of the FPK file.
7.  **File Output**: Writes the main 16-byte FPK header, followed by the compiled file headers, and finally the padded, concatenated payload bytes.

## What I Used It For

I played [Fullmetal Alchemist: Prince of the Dawn](https://fma.fandom.com/wiki/Prince_of_the_Dawn), and wanted to make sure I saw all the CGs. I dumped the rom and then got the raw files which were FPK format. With this tool, I was able to unpack the files and view all the texture files. I then used [BrawlCrate](https://github.com/soopercool101/BrawlCrate) to view these Wii game files.

## License
This project is licensed under the GNU General Public License v3 - see the [LICENSE](LICENSE) file for details.

## Credits
This project is based on and derived from the original [GNTool repository](https://github.com/NicholasMoser/GNTool/tree/main) by Nicholas Moser.

## Disclaimer
This Python toolset and its test suite were developed and refactored with the assistance of the Antigravity CLI AI agentic coding assistant.



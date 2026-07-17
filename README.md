# FPK Toolset

A lightweight Python toolset for unpacking and repacking Eighting FPK archive files.

## Features
*   **Unpacking**: Extracts GameCube/Wii FPK archives, supporting both short (16-byte) and long (32-byte) inner file paths, big-endian and little-endian formats, and on-the-fly PRS decompression.
*   **Packing**: Reassembles folders back into FPK archives with optional PRS compression and header integrity check calculation.
*   **Reference Templates**: Replicates file ordering, names, and compression settings of a original reference FPK file.
*   **GNT4 File Name Support**: Corrects and restores truncated path prefixes for Naruto: Gekitou Ninja Taisen! games.

## How It Works

### Unpacking Process (`fpk_unpacker.py`)
1.  **Main Header Read**: Reads the first 16 bytes of the FPK file to retrieve the file count. Endianness is automatically handled.
2.  **File Header Iteration**: Iterates through each file header (32 bytes for GameCube, 48 bytes for Wii/long-paths) to extract metadata: file name (decoded as Shift-JIS), absolute offset in the archive, compressed size, and uncompressed size.
3.  **Extraction and Decompression**:
    *   Navigates to the file's absolute offset in the archive.
    *   If `compressed_size == uncompressed_size`, the file is written directly to disk.
    *   Otherwise, it decompresses the data on the fly using the proprietary Eighting PRS decompression algorithm (interpreting flag bits, resolving RLE-based search commands, and writing back uncompressed streams).
4.  **Name Resolution**: If GNT4 name resolution is enabled, standard game prefixes (like `aki/` or `ame/`) are automatically mapped to their corrected full names (like `maki/` or `game/`).

### Packing Process (`fpk_packer.py`)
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


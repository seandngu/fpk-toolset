#!/usr/bin/env python3
# FPK Packer - Reassembles files back into GameCube/Wii FPK archives.
# Copyright (C) 2026  Sean
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <http://www.gnu.org/licenses/>.

import os
import sys
import struct
import logging
import argparse

from pathlib import Path
from typing import Optional, List, Tuple

# Set up logger
logger = logging.getLogger("FPKPacker")

# Import unpacker components for reuse and compatibility
try:
    from fpk_unpacker import (
        GNT4FileNames,
        FPKFileHeader,
        read_fpk_header,
        read_fpk_file_header,
        stream_skip
    )
except ImportError:
    # Fallback/stub definitions if run in an environment where fpk_unpacker is missing
    class GNT4FileNames:
        def fix(self, file_name: str) -> str:
            if file_name.startswith("aki/"):
                file_name = file_name.replace("aki/", "maki/")
            elif file_name.startswith("ame/"):
                file_name = file_name.replace("ame/", "game/")
            elif file_name.startswith("g/"):
                file_name = file_name.replace("g/", "stg/")
            elif file_name.startswith("hr/"):
                file_name = file_name.replace("hr/", "chr/")
            elif file_name.startswith("ki/"):
                file_name = file_name.replace("ki/", "maki/")
            elif file_name.startswith("me/"):
                file_name = file_name.replace("me/", "game/")
            elif file_name.startswith("ru/"):
                file_name = file_name.replace("ru/", "furu/")
            elif file_name.startswith("te/"):
                file_name = file_name.replace("te/", "unite/")
            elif file_name.startswith("tg/"):
                file_name = file_name.replace("tg/", "stg/")
            elif file_name.startswith("uro/"):
                file_name = file_name.replace("uro/", "kuro/")
            elif file_name.endswith("4201.txg"):
                file_name = "vs/" + file_name
            return file_name

        def get_compressed_name(self, file_name: str) -> str:
            try:
                bytes_val = file_name.encode('shift-jis')
            except Exception:
                bytes_val = file_name.encode('utf-8', errors='ignore')
            if len(bytes_val) < 16:
                return file_name
            concat_bytes = bytes_val[-15:]
            return concat_bytes.decode('shift-jis', errors='replace')

    class FPKFileHeader:
        def __init__(self, file_name: str, offset: int = -1, compressed_size: int = 0, uncompressed_size: int = 0, long_paths: bool = False, big_endian: bool = False):
            self.file_name = file_name
            self.offset = offset
            self.compressed_size = compressed_size
            self.uncompressed_size = uncompressed_size
            self.long_paths = long_paths
            self.big_endian = big_endian

        def get_bytes(self) -> bytes:
            full_length = 32 if self.long_paths else 16
            fn_bytes = self.file_name.encode('shift-jis', errors='replace')
            if len(fn_bytes) < full_length:
                fn_bytes = fn_bytes + b'\x00' * (full_length - len(fn_bytes))
            else:
                fn_bytes = fn_bytes[:full_length]
                
            endian = '>' if self.big_endian else '<'
            header_ints = struct.pack(f'{endian}iiii', 0, self.offset, self.compressed_size, self.uncompressed_size)
            return fn_bytes + header_ints

    def read_fpk_header(stream, big_endian: bool) -> int:
        stream.read(4)
        file_count_bytes = stream.read(4)
        stream.read(8)
        endian = '>' if big_endian else '<'
        return struct.unpack(f'{endian}i', file_count_bytes)[0]

    def read_fpk_file_header(stream, long_paths: bool, big_endian: bool) -> FPKFileHeader:
        path_length = 32 if long_paths else 16
        file_name_word = stream.read(path_length)
        stream.read(4)
        offset_word = stream.read(4)
        compressed_size_word = stream.read(4)
        uncompressed_size_word = stream.read(4)
        
        file_name = file_name_word.decode('shift_jis', errors='replace').strip('\x00 \t\n\r')
        endian = '>' if big_endian else '<'
        
        offset = struct.unpack(f'{endian}i', offset_word)[0]
        compressed_size = struct.unpack(f'{endian}i', compressed_size_word)[0]
        uncompressed_size = struct.unpack(f'{endian}i', uncompressed_size_word)[0]
        
        return FPKFileHeader(
            file_name=file_name,
            offset=offset,
            compressed_size=compressed_size,
            uncompressed_size=uncompressed_size,
            long_paths=long_paths,
            big_endian=big_endian
        )


class PRSCompressor:
    """
    An encoder for Eighting PRS compression algorithm.
    Takes in the full byte array of the file and returns the compressed byte stream.
    """
    def __init__(self, input_bytes: bytes):
        self.input = input_bytes
        self.output = bytearray(len(input_bytes) * 2 + 10)
        self.flag_index = 0
        self.input_index = 0
        self.output_index = 1
        self.flag_bit_index = 7
        self.current_compression_length = 0
        self.pos = 0

    def compress(self) -> bytes:
        while self.input_index < len(self.input):
            if self.check_window():
                self.write_compressed_bytes()
                self.input_index += self.current_compression_length
            elif self.check_rle():
                self.write_compressed_bytes()
                self.input_index += self.current_compression_length
            else:
                self.write_uncompressed_byte()
                self.input_index += 1
        self.terminate_file()
        # Return output slice plus three 0s as in Java
        return bytes(self.output[:self.output_index] + b'\x00\x00\x00')

    def terminate_file(self):
        self.write_bit(0)
        self.write_bit(1)

    def check_rle(self) -> bool:
        self.current_compression_length = 0
        self.pos = 1
        if self.input_index < 1:
            return False
        scan_index = self.input_index
        while (scan_index < len(self.input) and 
               self.input[self.input_index - 1] == self.input[scan_index] and 
               self.current_compression_length < 256):
            self.current_compression_length += 1
            scan_index += 1
        return self.current_compression_length > 1

    def check_window(self) -> bool:
        if self.input_index < 1:
            return False
        
        max_match_len = 256
        bytes_left = len(self.input) - self.input_index
        if bytes_left < max_match_len:
            max_match_len = bytes_left + 1
            
        match_len = 1
        scan_index = self.input_index - 1
        current_index = self.input_index
        saved_index = scan_index
        
        while ((current_index - scan_index) < 8192 and 
               scan_index >= 0 and 
               match_len < max_match_len):
            while (self.memcmp(current_index, scan_index, match_len) and 
                   match_len < max_match_len):
                saved_index = scan_index
                match_len += 1
            scan_index -= 1
            
        match_len -= 1
        self.current_compression_length = match_len
        self.pos = current_index - saved_index
        if match_len == 2 and self.pos > 255:
            return False
        return match_len >= 2

    def memcmp(self, idx1: int, idx2: int, size: int) -> bool:
        return self.input[idx1:idx1+size] == self.input[idx2:idx2+size]

    def write_bit(self, bit: int):
        if self.flag_bit_index == -1:
            self.flag_bit_index = 7
            self.flag_index = self.output_index
            self.output_index = self.flag_index + 1
        self.output[self.flag_index] |= (bit << self.flag_bit_index)
        self.flag_bit_index -= 1

    def write_bytes_short_compression(self, length: int, posy: int):
        self.write_bit(0)
        self.write_bit(0)
        length -= 2
        self.write_bit((length >> 1) & 0x01)
        length = (length << 1) & 0x02
        self.write_bit((length >> 1) & 0x01)
        self.output[self.output_index] = (~posy + 1) & 0xff
        self.output_index += 1

    def write_bytes_long_compression(self, length: int, posy: int):
        self.write_bit(0)
        self.write_bit(1)
        posy = ((~posy + 1) << 3) & 0xffff
        if length <= 9:
            posy |= ((length - 2) & 0x07)
        self.output[self.output_index] = (posy >> 8) & 0xff
        self.output_index += 1
        self.output[self.output_index] = posy & 0xff
        self.output_index += 1
        if length > 9:
            self.output[self.output_index] = (length - 1) & 0xff
            self.output_index += 1

    def write_compressed_bytes(self):
        if self.pos > 255 or self.current_compression_length > 5:
            self.write_bytes_long_compression(self.current_compression_length, self.pos)
        else:
            self.write_bytes_short_compression(self.current_compression_length, self.pos)

    def write_uncompressed_byte(self):
        self.write_bit(1)
        self.output[self.output_index] = self.input[self.input_index]
        self.output_index += 1


def align(size: int, alignment: int = 16) -> int:
    """Byte align a size."""
    mod = size % alignment
    if mod != 0:
        return size + (alignment - mod)
    return size


def get_integrity_checksum(file_data_bytes: bytes) -> bytes:
    """
    Sum all bytes in the compressed data modulo 0x10000.
    Returns 4 bytes big-endian encoded.
    """
    total = sum(file_data_bytes)
    checksum = total & 0xFFFF
    return struct.pack('>I', checksum)


def reverse_gnt4_name(file_name: str) -> str:
    """
    Reverses standard GNT4 file name corrections.
    e.g. maki/ -> aki/, game/ -> ame/, stg/ -> g/ etc.
    """
    if file_name.startswith("maki/"):
        file_name = "aki/" + file_name[5:]
    elif file_name.startswith("game/"):
        file_name = "ame/" + file_name[5:]
    elif file_name.startswith("stg/"):
        file_name = "g/" + file_name[4:]
    elif file_name.startswith("chr/"):
        file_name = "hr/" + file_name[4:]
    elif file_name.startswith("furu/"):
        file_name = "ru/" + file_name[5:]
    elif file_name.startswith("unite/"):
        file_name = "te/" + file_name[6:]
    elif file_name.startswith("kuro/"):
        file_name = "uro/" + file_name[5:]
    
    if file_name.startswith("vs/") and file_name.endswith("4201.txg"):
        file_name = file_name[3:]
        
    return file_name


def detect_fpk_format(fpk_path: Path) -> Tuple[bool, bool]:
    """
    Detects (big_endian, long_paths) of an FPK file by looking at the header structure.
    """
    with open(fpk_path, 'rb') as f:
        header_bytes = f.read(16)
        if len(header_bytes) < 16:
            raise ValueError(f"Reference FPK '{fpk_path}' is too small.")
        
        # Bytes 8-11 should be the header size (16)
        val_be = struct.unpack('>I', header_bytes[8:12])[0]
        val_le = struct.unpack('<I', header_bytes[8:12])[0]
        
        if val_be == 16:
            big_endian = True
        elif val_le == 16:
            big_endian = False
        else:
            logger.warning("Could not definitively detect endianness, defaulting to Big Endian.")
            big_endian = True
            
        # Get file count
        endian = '>' if big_endian else '<'
        file_count = struct.unpack(f'{endian}I', header_bytes[4:8])[0]
        
        if file_count == 0:
            return big_endian, False
            
        # Read the first file header to determine if it is 32 or 48 bytes.
        # Short paths (32-byte header): name (16) + pad (4) + offset (4) at bytes 36-39
        # Long paths (48-byte header): name (32) + pad (4) + offset (4) at bytes 52-55
        f.seek(16)
        header_data = f.read(48)
        if len(header_data) < 32:
            return big_endian, False
            
        offset_short = struct.unpack(f'{endian}I', header_data[20:24])[0]
        offset_long = struct.unpack(f'{endian}I', header_data[36:40])[0] if len(header_data) >= 40 else -1
        
        if offset_short == 16 + file_count * 32:
            return big_endian, False
        elif offset_long == 16 + file_count * 48:
            return big_endian, True
            
        return big_endian, False


class FPKPacker:
    """
    Class for packing files back into an FPK archive.
    """
    def __init__(self, output_path: Path, long_paths: bool = False, big_endian: bool = False, gnt4: bool = False):
        self.output_path = output_path
        self.long_paths = long_paths
        self.big_endian = big_endian
        self.gnt4 = gnt4

    def pack_directory(self, input_directory: Path, compress_all: bool = False, add_integrity: bool = False) -> None:
        """
        Packs all files in the input directory alphabetically.
        """
        logger.info(f"Scanning directory {input_directory}...")
        all_files = []
        for root, _, files in os.walk(input_directory):
            for file in files:
                abs_path = Path(root) / file
                rel_path = abs_path.relative_to(input_directory)
                all_files.append((rel_path, abs_path))

        # Sort alphabetically for determinism
        all_files.sort(key=lambda x: x[0].as_posix().lower())

        if not all_files:
            raise ValueError(f"No files found in {input_directory} to pack.")

        logger.info(f"Found {len(all_files)} files. Packing...")

        file_payloads = []
        headers = []

        # Start of data offset: 16 byte main header + N * header_size
        header_size = 48 if self.long_paths else 32
        current_offset = 16 + len(all_files) * header_size

        for rel_path, abs_path in all_files:
            rel_path_str = rel_path.as_posix()
            
            # Determine the inner path name to put in the header
            header_path = rel_path_str
            if self.gnt4:
                header_path = reverse_gnt4_name(header_path)
                header_path = GNT4FileNames().get_compressed_name(header_path)

            with open(abs_path, 'rb') as f:
                input_bytes = f.read()

            uncompressed_size = len(input_bytes)
            
            # Perform compression if requested
            if compress_all:
                compressor = PRSCompressor(input_bytes)
                compressed_bytes = compressor.compress()
                # Check if it actually shrank the file
                if len(compressed_bytes) < uncompressed_size:
                    file_bytes = compressed_bytes
                    compressed_size = len(file_bytes)
                else:
                    file_bytes = input_bytes
                    compressed_size = uncompressed_size
            else:
                file_bytes = input_bytes
                compressed_size = uncompressed_size

            # Ensure payload is padded to a 16-byte boundary
            aligned_bytes = file_bytes
            if len(file_bytes) % 16 != 0:
                aligned_bytes += b'\x00' * (16 - (len(file_bytes) % 16))

            header = FPKFileHeader(
                file_name=header_path,
                offset=current_offset,
                compressed_size=compressed_size,
                uncompressed_size=uncompressed_size,
                long_paths=self.long_paths,
                big_endian=self.big_endian
            )
            headers.append(header)
            file_payloads.append(aligned_bytes)

            current_offset += len(aligned_bytes)

        self._write_fpk(headers, file_payloads, add_integrity, current_offset)

    def pack_with_reference(self, input_directory: Path, reference_fpk: Path, force_compress: bool = False, add_integrity: bool = False) -> None:
        """
        Packs files in the input directory matching the order, names, and compression settings of a reference FPK.
        """
        logger.info(f"Reading reference FPK: {reference_fpk}...")
        ref_headers, self.big_endian, self.long_paths = read_reference_fpk(reference_fpk, self.gnt4)
        logger.info(f"Detected settings from reference: Big Endian = {self.big_endian}, Long Paths = {self.long_paths}")

        headers = []
        file_payloads = []

        header_size = 48 if self.long_paths else 32
        current_offset = 16 + len(ref_headers) * header_size

        for ref_h in ref_headers:
            # Determine expected filename on disk
            if self.gnt4:
                disk_name = GNT4FileNames().fix(ref_h.file_name)
            else:
                disk_name = ref_h.file_name

            disk_path = input_directory / disk_name
            # Fallback to direct name if fixed doesn't exist
            if not disk_path.is_file():
                disk_path = input_directory / ref_h.file_name

            if not disk_path.is_file():
                raise FileNotFoundError(f"Missing file required by reference FPK: '{disk_name}' (expected at {disk_path})")

            with open(disk_path, 'rb') as f:
                input_bytes = f.read()

            uncompressed_size = len(input_bytes)

            # Determine whether to compress this file
            # If original was compressed, or if force_compress is True, we compress.
            should_compress = (ref_h.compressed_size != ref_h.uncompressed_size) or force_compress

            if should_compress:
                compressor = PRSCompressor(input_bytes)
                compressed_bytes = compressor.compress()
                file_bytes = compressed_bytes
                compressed_size = len(file_bytes)
            else:
                file_bytes = input_bytes
                compressed_size = uncompressed_size

            # Ensure payload is padded to a 16-byte boundary
            aligned_bytes = file_bytes
            if len(file_bytes) % 16 != 0:
                aligned_bytes += b'\x00' * (16 - (len(file_bytes) % 16))

            header = FPKFileHeader(
                file_name=ref_h.file_name, # keep original reference name
                offset=current_offset,
                compressed_size=compressed_size,
                uncompressed_size=uncompressed_size,
                long_paths=self.long_paths,
                big_endian=self.big_endian
            )
            headers.append(header)
            file_payloads.append(aligned_bytes)

            current_offset += len(aligned_bytes)

        self._write_fpk(headers, file_payloads, add_integrity, current_offset)

    def _write_fpk(self, headers: List[FPKFileHeader], file_payloads: List[bytes], add_integrity: bool, total_size: int) -> None:
        """
        Internal method to assemble and write FPK bytes to self.output_path.
        """
        # Concat all file payload data
        all_payload_data = b"".join(file_payloads)

        # Generate integrity checksum
        integrity_bytes = get_integrity_checksum(all_payload_data) if add_integrity else b"\x00\x00\x00\x00"

        # Pack main FPK header (16 bytes)
        # 4 bytes integrity + 4 bytes file count + 4 bytes header size (16) + 4 bytes total size
        endian = '>' if self.big_endian else '<'
        main_header = integrity_bytes + struct.pack(f'{endian}III', len(headers), 16, total_size)

        logger.info(f"Writing packed FPK to {self.output_path}...")
        self.output_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.output_path, 'wb') as f:
            f.write(main_header)
            for header in headers:
                f.write(header.get_bytes())
            f.write(all_payload_data)
        logger.info("Packing complete.")


def read_reference_fpk(reference_path: Path, gnt4: bool) -> Tuple[List[FPKFileHeader], bool, bool]:
    big_endian, long_paths = detect_fpk_format(reference_path)
    
    headers = []
    with open(reference_path, 'rb') as f:
        file_count = read_fpk_header(f, big_endian)
        for _ in range(file_count):
            header = read_fpk_file_header(f, long_paths, big_endian)
            headers.append(header)
            
    return headers, big_endian, long_paths


def main():
    parser = argparse.ArgumentParser(description="Pack files back into an Eighting FPK archive.")
    parser.add_argument("input_directory", type=str, help="Directory containing the uncompressed files to pack.")
    parser.add_argument("output_fpk", type=str, help="Target path of the packed output FPK file.")
    parser.add_argument("-r", "--reference", type=str, default=None, help="Path to original reference FPK (replicates file order, names, format, and compression).")
    parser.add_argument("-l", "--long-paths", action="store_true", help="Use 32-byte inner file paths instead of 16-byte paths (ignored if reference is provided).")
    parser.add_argument("-b", "--big-endian", action="store_true", help="Pack in big-endian mode (ignored if reference is provided).")
    parser.add_argument("-c", "--compress", action="store_true", help="Compress files inside the archive (forced if reference FPK had compression).")
    parser.add_argument("-i", "--integrity", action="store_true", help="Calculate and write the integrity checksum bytes in the FPK header.")
    parser.add_argument("-g", "--gnt4", action="store_true", help="Convert GNT4 file name mappings back to short/original forms.")
    parser.add_argument("-v", "--verbose", action="store_true", help="Enable verbose logging.")

    args = parser.parse_args()

    log_level = logging.DEBUG if args.verbose else logging.INFO
    logging.basicConfig(level=log_level, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")

    input_dir = Path(args.input_directory)
    output_fpk = Path(args.output_fpk)

    if not input_dir.is_dir():
        print(f"Error: Input directory {input_dir} does not exist.", file=sys.stderr)
        sys.exit(1)

    packer = FPKPacker(
        output_path=output_fpk,
        long_paths=args.long_paths,
        big_endian=args.big_endian,
        gnt4=args.gnt4
    )

    try:
        if args.reference:
            ref_path = Path(args.reference)
            if not ref_path.is_file():
                print(f"Error: Reference FPK file {ref_path} does not exist.", file=sys.stderr)
                sys.exit(1)
            packer.pack_with_reference(
                input_directory=input_dir,
                reference_fpk=ref_path,
                force_compress=args.compress,
                add_integrity=args.integrity
            )
        else:
            packer.pack_directory(
                input_directory=input_dir,
                compress_all=args.compress,
                add_integrity=args.integrity
            )
    except Exception as e:
        logger.exception("Failed to pack FPK.")
        sys.exit(1)


if __name__ == "__main__":
    main()

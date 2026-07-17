#!/usr/bin/env python3
# FPK Unpacker - Extracts GameCube/Wii FPK archives.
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

import sys
import logging

import struct
import shutil
from pathlib import Path
from typing import Optional, List

logger = logging.getLogger("FPKUnpacker")

class FileNames:
    """
    File names interface used to fix truncated file names in compressed fpk files.
    """
    def fix(self, file_name: str) -> str:
        raise NotImplementedError()

    def get_compressed_name(self, file_name: str) -> str:
        raise NotImplementedError()


class GNT4FileNames(FileNames):
    """
    Class to help fix GNT4 file names extracted from fpk files.
    """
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
        parts = file_name.split("files/")
        after_files = parts[-1]
        try:
            bytes_val = after_files.encode('shift-jis')
        except Exception:
            bytes_val = after_files.encode('utf-8', errors='ignore')
        if len(bytes_val) < 16:
            return after_files
        concat_bytes = bytes_val[-15:]
        return concat_bytes.decode('shift-jis', errors='replace')


class FPKFileHeader:
    def __init__(self, file_name: str, offset: int = -1, compressed_size: int = 0, uncompressed_size: int = 0, long_paths: bool = False, big_endian: bool = False):
        """
        Creates an FPK file header.
        """
        self.file_name = file_name
        self.offset = offset
        self.compressed_size = compressed_size
        self.uncompressed_size = uncompressed_size
        self.long_paths = long_paths
        self.big_endian = big_endian

    def get_bytes(self) -> bytes:
        """
        Generates byte representation of the file header.
        This will be 48 bytes for Wii FPKs and 32 for GameCube FPKs.
        """
        full_length = 32 if self.long_paths else 16
        fn_bytes = self.file_name.encode('shift-jis', errors='replace')
        if len(fn_bytes) < full_length:
            fn_bytes = fn_bytes + b'\x00' * (full_length - len(fn_bytes))
        else:
            fn_bytes = fn_bytes[:full_length]
            
        endian = '>' if self.big_endian else '<'
        header_ints = struct.pack(f'{endian}iiii', 0, self.offset, self.compressed_size, self.uncompressed_size)
        return fn_bytes + header_ints


class PRSUncompressor:
    """
    An uncompressor for Eighting PRS compressed files. Takes in the full byte array of the file and
    returns the uncompressed byte stream.
    """
    def __init__(self, input_bytes: bytes, output_length: int):
        self.input = input_bytes
        self.output_length = output_length
        self.input_index = 0
        self.bits_left = 0
        self.flag_byte = 0

    def uncompress(self) -> bytes:
        output = bytearray(self.output_length)
        output_ptr = 0
        
        while self.input_index < len(self.input):
            flag = self.get_flag_bits(1)
            if flag == 1:  # Uncompressed value
                if output_ptr < len(output):
                    output[output_ptr] = self.input[self.input_index]
                    output_ptr += 1
                    self.input_index += 1
            else:  # Compressed value
                flag = self.get_flag_bits(1)
                if flag == 0:  # Short search (length between 2 and 5)
                    len_val = self.get_flag_bits(2) + 2
                    val = self.input[self.input_index] & 0xff
                    self.input_index += 1
                    pos = val - 256
                else:  # Long search
                    b1 = self.input[self.input_index] & 0xff
                    self.input_index += 1
                    b2 = self.input[self.input_index] & 0xff
                    self.input_index += 1
                    
                    v = (b1 << 8) | b2
                    pos = v - 65536
                    len_val = pos & 0x07
                    pos >>= 3
                    if len_val == 0:
                        len_val = (self.input[self.input_index] & 0xff) + 1
                        self.input_index += 1
                    else:
                        len_val += 2
                
                pos += output_ptr
                for _ in range(len_val):
                    if output_ptr < len(output):
                        output[output_ptr] = output[pos]
                        output_ptr += 1
                        pos += 1
                        
        return bytes(output)

    def get_flag_bits(self, n: int) -> int:
        bits = 0
        while n > 0:
            bits <<= 1
            if self.bits_left == 0:
                if self.input_index < len(self.input):
                    self.flag_byte = self.input[self.input_index]
                    self.input_index += 1
                else:
                    self.flag_byte = 0
                self.bits_left = 8
            
            if (self.flag_byte & 0x80) > 0:
                bits |= 1
            
            self.flag_byte = (self.flag_byte << 1) & 0xff
            self.bits_left -= 1
            n -= 1
        return bits


def stream_skip(stream, n: int) -> int:
    """
    Helper function to skip n bytes in a file-like stream.
    """
    if n <= 0:
        return 0
    try:
        current = stream.tell()
        stream.seek(n, 1)
        return stream.tell() - current
    except Exception:
        # Fallback for streams that don't support seek
        chunk_size = 65536
        skipped = 0
        while skipped < n:
            to_read = min(chunk_size, n - skipped)
            data = stream.read(to_read)
            if not data:
                break
            skipped += len(data)
        return skipped


def read_fpk_header(stream, big_endian: bool) -> int:
    """
    Reads the header of the FPK file itself. Returns the number of files from the header.
    Always reads exactly 16 bytes.
    """
    if len(stream.read(4)) != 4:
        raise OSError("Unable to read FPK header (failed to skip first 4 bytes).")
    
    file_count_bytes = stream.read(4)
    if len(file_count_bytes) != 4:
        raise OSError("Unable to read FPK header (failed to read file count).")
    
    if len(stream.read(8)) != 8:
        raise OSError("Unable to read FPK header (failed to skip next 8 bytes).")
    
    endian = '>' if big_endian else '<'
    file_count = struct.unpack(f'{endian}i', file_count_bytes)[0]
    return file_count


def read_fpk_file_header(stream, long_paths: bool, big_endian: bool) -> FPKFileHeader:
    """
    Reads an individual file header from an FPK file.
    Always reads exactly 32 or 48 bytes depending on long_paths.
    """
    path_length = 32 if long_paths else 16
    file_name_word = stream.read(path_length)
    if len(file_name_word) != path_length:
        raise OSError("Unable to read file name from FPK file header.")
        
    if len(stream.read(4)) != 4:
        raise OSError("Unable to skip first null bytes of FPK file header.")
        
    offset_word = stream.read(4)
    if len(offset_word) != 4:
        raise OSError("Unable to read offset from FPK file header.")
        
    compressed_size_word = stream.read(4)
    if len(compressed_size_word) != 4:
        raise OSError("Unable to read compressed word from FPK file header.")
        
    uncompressed_size_word = stream.read(4)
    if len(uncompressed_size_word) != 4:
        raise OSError("Unable to read uncompressed word from FPK file header.")
        
    file_name = file_name_word.decode('shift_jis', errors='replace').strip('\x00 \t\n\r')
    
    offset = get_value(offset_word, big_endian)
    compressed_size = get_value(compressed_size_word, big_endian)
    uncompressed_size = get_value(uncompressed_size_word, big_endian)
    
    return FPKFileHeader(
        file_name=file_name,
        offset=offset,
        compressed_size=compressed_size,
        uncompressed_size=uncompressed_size,
        long_paths=long_paths,
        big_endian=big_endian
    )


def get_value(val_bytes: bytes, big_endian: bool) -> int:
    """
    Converts 4-byte array to signed 32-bit integer, checking for negative results.
    """
    endian = '>' if big_endian else '<'
    value = struct.unpack(f'{endian}i', val_bytes)[0]
    if value < 0:
        msg = "This is likely the result of reading past the last file in the FPK header."
        raise OSError("Found invalid values in FPK file header. " + msg)
    return value


class FPKUnpacker:
    """
    Class for unpacking fpk files. Fpk files are compressed archives of files used by Eighting that
    use a proprietary PRS based compression algorithm. This class can be used as an object to unpack
    an entire directory or to simply unpack a single fpk file. An optional file names object is used
    for cases where the file name in the fpk is truncated and must be fixed.
    """
    def __init__(self, input_directory: Path, file_names: Optional[FileNames] = None, long_paths: bool = False, big_endian: bool = False):
        if not input_directory.is_dir():
            raise ValueError(f"{input_directory} is not a directory.")
        self.input_directory = input_directory
        self.files_directory = input_directory / "files"
        self.file_names = file_names
        self.long_paths = long_paths
        self.big_endian = big_endian

    def unpack_directory(self) -> None:
        """
        Unpacks all fpks in the input directory. The contents will be stored in the "files" directory
        in the input directory. The "fpack" directory in the "files" directory will be deleted upon
        completion.
        """
        logger.info("Unpacking FPKs...")
        self._extract_directory(self.input_directory)
        fpack_dir = self.files_directory / "fpack"
        if fpack_dir.is_dir():
            try:
                shutil.rmtree(fpack_dir)
            except Exception as e:
                logger.warning(f"Failed to remove fpack directory: {e}")
        logger.info("Finished unpacking FPKs.")

    def _extract_directory(self, directory: Path) -> None:
        """
        Extracts and uncompresses the files inside an FPK from a given directory recursively.
        """
        for item in directory.iterdir():
            if item.is_dir():
                self._extract_directory(item)
            elif item.is_file():
                if item.suffix.lower() == ".fpk":
                    self.extract_fpk(
                        fpk_path=item,
                        output_directory=self.files_directory,
                        file_names=self.file_names,
                        long_paths=self.long_paths,
                        big_endian=self.big_endian
                    )

    @staticmethod
    def extract_fpk(fpk_path: Path, output_directory: Path, file_names: Optional[FileNames], long_paths: bool, big_endian: bool) -> None:
        """
        Extracts the given Wii or GameCube fpk file to the given output directory path.
        """
        bytes_read = 0
        with open(fpk_path, 'rb') as f:
            file_count = read_fpk_header(f, big_endian)
            bytes_read += 16
            
            fpk_headers = []
            for _ in range(file_count):
                fpk_headers.append(read_fpk_file_header(f, long_paths, big_endian))
                bytes_read += 48 if long_paths else 32
                
            for header in fpk_headers:
                file_name = header.file_name
                if file_names is not None:
                    file_name = file_names.fix(file_name)
                    
                offset = header.offset
                compressed_size = header.compressed_size
                uncompressed_size = header.uncompressed_size
                
                # Skip to the next offset if we are not already there
                if bytes_read < offset:
                    bytes_to_move = offset - bytes_read
                    skipped = stream_skip(f, bytes_to_move)
                    if skipped != bytes_to_move:
                        raise OSError(f"Failed to skip to binary data of {file_name}")
                    bytes_read += bytes_to_move
                    
                file_bytes = f.read(compressed_size)
                if len(file_bytes) != compressed_size:
                    raise OSError(f"Failed to read all binary data of {file_name}")
                bytes_read += compressed_size
                
                # Create directories from file_name and get output file path
                output_file_path = output_directory / file_name
                output_file_path.parent.mkdir(parents=True, exist_ok=True)
                
                # Files with the same compressed and uncompressed size are not compressed
                if compressed_size == uncompressed_size:
                    with open(output_file_path, 'wb') as out_f:
                        out_f.write(file_bytes)
                else:
                    uncompressor = PRSUncompressor(file_bytes, uncompressed_size)
                    output_data = uncompressor.uncompress()
                    with open(output_file_path, 'wb') as out_f:
                        out_f.write(output_data)


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Unpack Eighting FPK archive files.")
    parser.add_argument("input_path", type=str, help="Input directory containing FPKs or path to a single FPK file.")
    parser.add_argument("-o", "--output", type=str, default=None, help="Output directory. Defaults to 'files' directory next to/inside input_path.")
    parser.add_argument("-l", "--long-paths", action="store_true", help="Use 32-byte inner file paths instead of 16-byte paths.")
    parser.add_argument("-b", "--big-endian", action="store_true", help="Extract in big-endian mode (e.g. for GC/Wii games).")
    parser.add_argument("-g", "--gnt4", action="store_true", help="Fix truncated file names using GNT4 file name correction.")
    parser.add_argument("-v", "--verbose", action="store_true", help="Enable verbose logging.")
    
    args = parser.parse_args()
    
    log_level = logging.DEBUG if args.verbose else logging.INFO
    logging.basicConfig(level=log_level, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    
    input_path = Path(args.input_path)
    file_names = GNT4FileNames() if args.gnt4 else None
    
    if input_path.is_file():
        output_dir = Path(args.output) if args.output else input_path.parent / "files"
        logger.info(f"Extracting single FPK: {input_path} to {output_dir}")
        FPKUnpacker.extract_fpk(
            fpk_path=input_path,
            output_directory=output_dir,
            file_names=file_names,
            long_paths=args.long_paths,
            big_endian=args.big_endian
        )
        logger.info("Extraction complete.")
    elif input_path.is_dir():
        unpacker = FPKUnpacker(
            input_directory=input_path,
            file_names=file_names,
            long_paths=args.long_paths,
            big_endian=args.big_endian
        )
        if args.output:
            unpacker.files_directory = Path(args.output)
        unpacker.unpack_directory()
    else:
        print(f"Error: Path {input_path} does not exist.", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()

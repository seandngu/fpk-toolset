# FPK Toolset Tests - Unit tests for FPK Packer and Unpacker.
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

import unittest
import random
import struct
import shutil

import tempfile
from pathlib import Path

# Import our written components
from fpk_unpacker import (
    PRSUncompressor,
    FPKFileHeader,
    FPKUnpacker,
    GNT4FileNames,
    read_fpk_header,
    read_fpk_file_header
)
from fpk_packer import FPKPacker, PRSCompressor



class TestFPKUnpacker(unittest.TestCase):
    def test_prs_ten_zeroes(self):
        original = b'\x00' * 10
        compressor = PRSCompressor(original)
        compressed = compressor.compress()
        
        uncompressor = PRSUncompressor(compressed, len(original))
        decompressed = uncompressor.uncompress()
        self.assertEqual(original, decompressed)

    def test_prs_random_bytes(self):
        random.seed(42)
        for size in range(10, 1000, 50):
            original = bytes(random.choices(range(256), k=size))
            compressor = PRSCompressor(original)
            compressed = compressor.compress()
            
            uncompressor = PRSUncompressor(compressed, len(original))
            decompressed = uncompressor.uncompress()
            self.assertEqual(original, decompressed)

    def test_file_names_fix(self):
        fn = GNT4FileNames()
        self.assertEqual(fn.fix("aki/test.txg"), "maki/test.txg")
        self.assertEqual(fn.fix("ame/test.txg"), "game/test.txg")
        self.assertEqual(fn.fix("g/test.txg"), "stg/test.txg")
        self.assertEqual(fn.fix("hr/test.txg"), "chr/test.txg")
        self.assertEqual(fn.fix("ki/test.txg"), "maki/test.txg")
        self.assertEqual(fn.fix("me/test.txg"), "game/test.txg")
        self.assertEqual(fn.fix("ru/test.txg"), "furu/test.txg")
        self.assertEqual(fn.fix("te/test.txg"), "unite/test.txg")
        self.assertEqual(fn.fix("tg/test.txg"), "stg/test.txg")
        self.assertEqual(fn.fix("uro/test.txg"), "kuro/test.txg")
        self.assertEqual(fn.fix("test_4201.txg"), "vs/test_4201.txg")

    def test_pack_and_unpack_fpk(self):
        # Create a mock FPK file in a temporary folder, then unpack it and verify contents.
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            
            # Sub-files to pack
            files_data = {
                "aki/file1.txt": b"Hello World!",
                "ame/file2.bin": b"\x00\x01\x02\x03\x04\x05\x06\x07\x08\x09" * 20, # compressable
            }
            
            # Let's pack them into a mock FPK
            # Determine options
            big_endian = True
            long_paths = False
            
            # Compile file headers and payload data
            headers = []
            payload_data = []
            
            # Start of data offset in FPK:
            # 16 bytes for FPK header + N * 32 bytes for file headers
            current_offset = 16 + len(files_data) * 32
            
            for name, data in files_data.items():
                # Let's compress or keep raw
                if name.endswith(".bin"):
                    compressor = PRSCompressor(data)
                    compressed = compressor.compress()
                else:
                    compressed = data
                    
                header = FPKFileHeader(
                    file_name=name,
                    offset=current_offset,
                    compressed_size=len(compressed),
                    uncompressed_size=len(data),
                    long_paths=long_paths,
                    big_endian=big_endian
                )
                headers.append(header)
                payload_data.append(compressed)
                
                # Align offset to 16 bytes
                aligned_size = len(compressed)
                if aligned_size % 16 != 0:
                    aligned_size += (16 - (aligned_size % 16))
                current_offset += aligned_size
                
            # Create FPK Header:
            # 4 bytes integrity + 4 bytes file count + 4 bytes header size (16) + 4 bytes total size
            endian = '>' if big_endian else '<'
            fpk_header = struct.pack(f'{endian}IIII', 0, len(files_data), 16, current_offset)
            
            # Concat everything
            fpk_bytes = bytearray(fpk_header)
            for header in headers:
                fpk_bytes.extend(header.get_bytes())
                
            for p_data in payload_data:
                # Align payload in the binary data as well
                fpk_bytes.extend(p_data)
                aligned_len = len(p_data)
                if aligned_len % 16 != 0:
                    padding = 16 - (aligned_len % 16)
                    fpk_bytes.extend(b'\x00' * padding)
                    
            # Write FPK to file
            fpk_file_path = temp_path / "test_archive.fpk"
            with open(fpk_file_path, "wb") as f:
                f.write(fpk_bytes)
                
            # Run FPKUnpacker
            unpacker = FPKUnpacker(
                input_directory=temp_path,
                file_names=GNT4FileNames(),
                long_paths=long_paths,
                big_endian=big_endian
            )
            unpacker.unpack_directory()
            
            # Verify extracted files
            # Note: GNT4FileNames will map "aki/file1.txt" -> "maki/file1.txt"
            # and "ame/file2.bin" -> "game/file2.bin"
            extracted_file1 = temp_path / "files" / "maki" / "file1.txt"
            extracted_file2 = temp_path / "files" / "game" / "file2.bin"
            
            self.assertTrue(extracted_file1.is_file())
            self.assertTrue(extracted_file2.is_file())
            
            with open(extracted_file1, "rb") as f:
                self.assertEqual(f.read(), files_data["aki/file1.txt"])
                
            with open(extracted_file2, "rb") as f:
                self.assertEqual(f.read(), files_data["ame/file2.bin"])

    def test_fpk_packer_standalone(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            
            # Create a directory containing files to pack
            src_dir = temp_path / "src"
            src_dir.mkdir()
            
            # GNT4 files under fixed names
            (src_dir / "maki").mkdir()
            (src_dir / "game").mkdir()
            
            file1_path = src_dir / "maki" / "file1.txt"
            file2_path = src_dir / "game" / "file2.bin"
            
            file1_data = b"Hello, Standalone Packer!"
            file2_data = b"Some binary data that can be compressed." * 50
            
            with open(file1_path, "wb") as f:
                f.write(file1_data)
            with open(file2_path, "wb") as f:
                f.write(file2_data)
                
            # Pack it
            output_fpk = temp_path / "output.fpk"
            packer = FPKPacker(
                output_path=output_fpk,
                long_paths=False,
                big_endian=True,
                gnt4=True
            )
            packer.pack_directory(src_dir, compress_all=True, add_integrity=True)
            
            # Now unpack to verify
            dest_dir = temp_path / "dest"
            dest_dir.mkdir()
            
            # Let's copy output.fpk to dest_dir to allow unpack_directory to work
            shutil.copy(output_fpk, dest_dir / "output.fpk")
            
            unpacker = FPKUnpacker(
                input_directory=dest_dir,
                file_names=GNT4FileNames(),
                long_paths=False,
                big_endian=True
            )
            unpacker.unpack_directory()
            
            # Check files in dest/files/maki/file1.txt and dest/files/game/file2.bin
            unpacked_file1 = dest_dir / "files" / "maki" / "file1.txt"
            unpacked_file2 = dest_dir / "files" / "game" / "file2.bin"
            
            self.assertTrue(unpacked_file1.is_file())
            self.assertTrue(unpacked_file2.is_file())
            
            with open(unpacked_file1, "rb") as f:
                self.assertEqual(f.read(), file1_data)
            with open(unpacked_file2, "rb") as f:
                self.assertEqual(f.read(), file2_data)

    def test_fpk_packer_reference(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            
            # Sub-files to pack originally
            files_data = {
                "aki/file1.txt": b"Original File 1",
                "ame/file2.bin": b"Original File 2" * 10,
            }
            
            big_endian = True
            long_paths = False
            
            headers = []
            payload_data = []
            current_offset = 16 + len(files_data) * 32
            
            for name, data in files_data.items():
                header = FPKFileHeader(
                    file_name=name,
                    offset=current_offset,
                    compressed_size=len(data), # uncompressed originally
                    uncompressed_size=len(data),
                    long_paths=long_paths,
                    big_endian=big_endian
                )
                headers.append(header)
                payload_data.append(data)
                
                aligned_size = len(data)
                if aligned_size % 16 != 0:
                    aligned_size += (16 - (aligned_size % 16))
                current_offset += aligned_size
                
            endian = '>' if big_endian else '<'
            fpk_header = struct.pack(f'{endian}IIII', 0, len(files_data), 16, current_offset)
            
            fpk_bytes = bytearray(fpk_header)
            for header in headers:
                fpk_bytes.extend(header.get_bytes())
            for p_data in payload_data:
                fpk_bytes.extend(p_data)
                if len(p_data) % 16 != 0:
                    fpk_bytes.extend(b'\x00' * (16 - (len(p_data) % 16)))
                    
            ref_fpk_path = temp_path / "reference.fpk"
            with open(ref_fpk_path, "wb") as f:
                f.write(fpk_bytes)
                
            # Unpack reference FPK first
            unpacked_dir = temp_path / "unpacked"
            unpacked_dir.mkdir()
            shutil.copy(ref_fpk_path, unpacked_dir / "reference.fpk")
            
            unpacker = FPKUnpacker(
                input_directory=unpacked_dir,
                file_names=GNT4FileNames(),
                long_paths=long_paths,
                big_endian=big_endian
            )
            unpacker.unpack_directory()
            
            # Now edit the files in the unpacked folder
            # Note: GNT4FileNames will map aki/file1.txt -> maki/file1.txt, ame/file2.bin -> game/file2.bin
            edited_file1_path = unpacked_dir / "files" / "maki" / "file1.txt"
            edited_file2_path = unpacked_dir / "files" / "game" / "file2.bin"
            
            new_file1_data = b"New Edited Content 1"
            new_file2_data = b"New Edited Content 2 which is longer" * 15 # compressable
            
            with open(edited_file1_path, "wb") as f:
                f.write(new_file1_data)
            with open(edited_file2_path, "wb") as f:
                f.write(new_file2_data)
                
            # Repack using reference
            repacked_fpk_path = temp_path / "repacked.fpk"
            packer = FPKPacker(
                output_path=repacked_fpk_path,
                gnt4=True
            )
            packer.pack_with_reference(
                input_directory=unpacked_dir / "files",
                reference_fpk=ref_fpk_path,
                force_compress=True,
                add_integrity=True
            )
            
            # Finally, unpack the repacked FPK to verify
            verify_dir = temp_path / "verify"
            verify_dir.mkdir()
            shutil.copy(repacked_fpk_path, verify_dir / "repacked.fpk")
            
            verify_unpacker = FPKUnpacker(
                input_directory=verify_dir,
                file_names=GNT4FileNames(),
                long_paths=long_paths,
                big_endian=big_endian
            )
            verify_unpacker.unpack_directory()
            
            verified_file1 = verify_dir / "files" / "maki" / "file1.txt"
            verified_file2 = verify_dir / "files" / "game" / "file2.bin"
            
            self.assertTrue(verified_file1.is_file())
            self.assertTrue(verified_file2.is_file())
            
            with open(verified_file1, "rb") as f:
                self.assertEqual(f.read(), new_file1_data)
            with open(verified_file2, "rb") as f:
                self.assertEqual(f.read(), new_file2_data)

    def test_pack_and_unpack_real_photos_compressed(self):
        # Locate the photo directory
        test_dir = Path(__file__).parent / "tests"
        photo1_path = test_dir / "1.jpg"
        photo2_path = test_dir / "2.jpg"
        
        self.assertTrue(photo1_path.is_file(), f"Expected to find {photo1_path}")
        self.assertTrue(photo2_path.is_file(), f"Expected to find {photo2_path}")
        
        with open(photo1_path, "rb") as f:
            photo1_data = f.read(500)
        with open(photo2_path, "rb") as f:
            photo2_data = f.read(500)
            
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            
            # Setup source directory for packing
            src_dir = temp_path / "src"
            src_dir.mkdir()
            
            with open(src_dir / "1.jpg", "wb") as f:
                f.write(photo1_data)
            with open(src_dir / "2.jpg", "wb") as f:
                f.write(photo2_data)

            
            # Pack with FPKPacker
            output_fpk = temp_path / "photos_compressed.fpk"
            packer = FPKPacker(
                output_path=output_fpk,
                long_paths=True,      # Test long paths
                big_endian=False,     # Test little endian
                gnt4=False
            )
            # JPEGs don't compress well, but testing the workflow
            packer.pack_directory(src_dir, compress_all=True, add_integrity=True)
            
            # Unpack the packed FPK to verify
            dest_dir = temp_path / "dest"
            dest_dir.mkdir()
            shutil.copy(output_fpk, dest_dir / "photos_compressed.fpk")
            
            unpacker = FPKUnpacker(
                input_directory=dest_dir,
                file_names=None,
                long_paths=True,
                big_endian=False
            )
            unpacker.unpack_directory()
            
            # Verify extracted files
            extracted_photo1 = dest_dir / "files" / "1.jpg"
            extracted_photo2 = dest_dir / "files" / "2.jpg"
            
            self.assertTrue(extracted_photo1.is_file())
            self.assertTrue(extracted_photo2.is_file())
            
            with open(extracted_photo1, "rb") as f:
                self.assertEqual(f.read(), photo1_data)
            with open(extracted_photo2, "rb") as f:
                self.assertEqual(f.read(), photo2_data)

    def test_pack_and_unpack_real_photos_uncompressed(self):
        # Locate the photo directory
        test_dir = Path(__file__).parent / "tests"
        photo1_path = test_dir / "1.jpg"
        photo2_path = test_dir / "2.jpg"
        
        self.assertTrue(photo1_path.is_file(), f"Expected to find {photo1_path}")
        self.assertTrue(photo2_path.is_file(), f"Expected to find {photo2_path}")
        
        with open(photo1_path, "rb") as f:
            photo1_data = f.read()
        with open(photo2_path, "rb") as f:
            photo2_data = f.read()
            
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            
            # Setup source directory for packing
            src_dir = temp_path / "src"
            src_dir.mkdir()
            
            shutil.copy(photo1_path, src_dir / "1.jpg")
            shutil.copy(photo2_path, src_dir / "2.jpg")
            
            # Pack with FPKPacker
            output_fpk = temp_path / "photos_uncompressed.fpk"
            packer = FPKPacker(
                output_path=output_fpk,
                long_paths=False,     # Test short paths
                big_endian=True,      # Test big endian
                gnt4=False
            )
            # Pack without compression
            packer.pack_directory(src_dir, compress_all=False, add_integrity=False)
            
            # Unpack the packed FPK to verify
            dest_dir = temp_path / "dest"
            dest_dir.mkdir()
            shutil.copy(output_fpk, dest_dir / "photos_uncompressed.fpk")
            
            unpacker = FPKUnpacker(
                input_directory=dest_dir,
                file_names=None,
                long_paths=False,
                big_endian=True
            )
            unpacker.unpack_directory()
            
            # Verify extracted files
            extracted_photo1 = dest_dir / "files" / "1.jpg"
            extracted_photo2 = dest_dir / "files" / "2.jpg"
            
            self.assertTrue(extracted_photo1.is_file())
            self.assertTrue(extracted_photo2.is_file())
            
            with open(extracted_photo1, "rb") as f:
                self.assertEqual(f.read(), photo1_data)
            with open(extracted_photo2, "rb") as f:
                self.assertEqual(f.read(), photo2_data)

    def test_unpack_stored_photos_fpk(self):
        # Locate the photo and FPK paths in scripts/tests
        test_dir = Path(__file__).parent / "tests"
        stored_fpk_path = test_dir / "photos.fpk"
        photo1_path = test_dir / "1.jpg"
        photo2_path = test_dir / "2.jpg"
        
        self.assertTrue(stored_fpk_path.is_file(), f"Expected to find {stored_fpk_path}")
        self.assertTrue(photo1_path.is_file(), f"Expected to find {photo1_path}")
        self.assertTrue(photo2_path.is_file(), f"Expected to find {photo2_path}")
        
        with open(photo1_path, "rb") as f:
            photo1_data = f.read()
        with open(photo2_path, "rb") as f:
            photo2_data = f.read()
            
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            
            # Copy stored photos.fpk to the temporary directory
            shutil.copy(stored_fpk_path, temp_path / "photos.fpk")
            
            # Unpack it
            unpacker = FPKUnpacker(
                input_directory=temp_path,
                file_names=None,
                long_paths=False,
                big_endian=False
            )
            unpacker.unpack_directory()
            
            # Verify extracted files
            extracted_photo1 = temp_path / "files" / "1.jpg"
            extracted_photo2 = temp_path / "files" / "2.jpg"
            
            self.assertTrue(extracted_photo1.is_file())
            self.assertTrue(extracted_photo2.is_file())
            
            with open(extracted_photo1, "rb") as f:
                self.assertEqual(f.read(), photo1_data)
            with open(extracted_photo2, "rb") as f:
                self.assertEqual(f.read(), photo2_data)


if __name__ == "__main__":
    unittest.main()




import os
import sys
import time
import shutil
import tarfile
import zstandard as zstd

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from src.core.security import SecurityManager
from src.drivers.file_backup import FileBackupEngine


def test_file_backup_engine_full(tmp_path, monkeypatch):
    # Mock NTFS ACL protection so it runs in tests without needing elevated privileges
    monkeypatch.setattr(SecurityManager, "apply_ntfs_protection", lambda self, path: None)

    source_dir = tmp_path / "source"
    dest_dir = tmp_path / "dest"
    source_dir.mkdir()
    dest_dir.mkdir()

    # Create dummy files
    (source_dir / "file1.txt").write_text("Hello World 1")
    (source_dir / "sub").mkdir()
    (source_dir / "sub" / "file2.pdf").write_text("Fake PDF Content")

    engine = FileBackupEngine()
    final_paths = engine.execute_backup(
        source_dir=str(source_dir),
        destinations=[str(dest_dir)],
        backup_type="full",
        profile_name="test_profile",
        compression_level=15
    )

    assert len(final_paths) == 1
    assert os.path.exists(final_paths[0])
    assert final_paths[0].endswith(".pgb-files")

    # Read manifest and verify its self-describing state
    manifest = engine.read_manifest(final_paths[0])
    assert manifest["backup_type"] == "full"
    assert "chain_id" in manifest
    assert manifest["backup_id"].startswith("full_")
    
    files = manifest["files"]
    assert "file1.txt" in files
    assert "sub/file2.pdf" in files
    assert files["file1.txt"]["size"] == len("Hello World 1")
    assert files["sub/file2.pdf"]["size"] == len("Fake PDF Content")
    assert len(files["file1.txt"]["sha256"]) == 64


def test_file_backup_incremental_hybrid_heuristics(tmp_path, monkeypatch):
    monkeypatch.setattr(SecurityManager, "apply_ntfs_protection", lambda self, path: None)

    source_dir = tmp_path / "source"
    dest_dir = tmp_path / "dest"
    source_dir.mkdir()
    dest_dir.mkdir()

    # Base state files
    f1 = source_dir / "unchanged.txt"
    f1.write_text("Initial content for unchanged")
    
    f2 = source_dir / "modified_hash.txt"
    f2.write_text("Initial content for modified hash")
    
    f3 = source_dir / "modified_mtime_same_hash.txt"
    f3.write_text("Initial content for modified mtime")

    engine = FileBackupEngine()
    
    # 1. Full Backup
    full_paths = engine.execute_backup(
        source_dir=str(source_dir),
        destinations=[str(dest_dir)],
        backup_type="full",
        profile_name="heuristics",
        compression_level=15
    )
    
    manifest_full = engine.read_manifest(full_paths[0])
    chain_id = manifest_full["chain_id"]
    
    # Let's wait a bit to ensure mtime changes are distinct
    time.sleep(1.1)

    # 2. Modify files to trigger heuristics:
    # f1: unchanged (mtime and size same)
    
    # f2: modified size/hash
    f2.write_text("Initial content for modified hash - changed completely")
    
    # f3: modified mtime only, keep same content (same size & same hash)
    # Use os.utime to simulate touch with same contents
    new_mtime = time.time() + 100
    os.utime(str(f3), (new_mtime, new_mtime))
    
    # Add new file
    f4 = source_dir / "new_file.txt"
    f4.write_text("New file content")

    # 3. Incremental Backup
    inc_paths = engine.execute_backup(
        source_dir=str(source_dir),
        destinations=[str(dest_dir)],
        backup_type="incremental",
        profile_name="heuristics",
        compression_level=15
    )

    assert len(inc_paths) == 1
    manifest_inc = engine.read_manifest(inc_paths[0])
    
    assert manifest_inc["backup_type"] == "incremental"
    assert manifest_inc["chain_id"] == chain_id
    
    files = manifest_inc["files"]
    assert "unchanged.txt" in files
    assert "modified_hash.txt" in files
    assert "modified_mtime_same_hash.txt" in files
    assert "new_file.txt" in files

    # Verify which files were actually packaged inside the ZSTD TAR envelope
    # We can extract the ZSTD file manually to verify its TAR members
    temp_tar_path = dest_dir / "temp_test_check.tar"
    dctx = zstd.ZstdDecompressor()
    with open(inc_paths[0], 'rb') as f_in:
        with open(temp_tar_path, 'wb') as f_out:
            dctx.copy_stream(f_in, f_out)
            
    with tarfile.open(temp_tar_path, "r") as tar:
        members = [m.name for m in tar.getmembers()]
        
        # New file and Modified-Hash file MUST be packaged
        assert "new_file.txt" in members
        assert "modified_hash.txt" in members
        
        # Unchanged file MUST NOT be packaged (Passo Rápido)
        assert "unchanged.txt" not in members
        
        # Modified-Mtime but SAME HASH file MUST NOT be packaged (Passo Seguro / Tira-teima)
        assert "modified_mtime_same_hash.txt" not in members
        
        # Manifest MUST be inside the archive
        assert "PONEGLYPH-FILE-MANIFEST.json" in members

    os.remove(temp_tar_path)


def test_stateless_restore_disaster_recovery(tmp_path, monkeypatch):
    monkeypatch.setattr(SecurityManager, "apply_ntfs_protection", lambda self, path: None)

    source_dir = tmp_path / "source"
    dest_dir = tmp_path / "dest"
    restore_dir = tmp_path / "restore"
    
    source_dir.mkdir()
    dest_dir.mkdir()
    restore_dir.mkdir()

    engine = FileBackupEngine()

    # Step 1: Create Full base
    (source_dir / "a.txt").write_text("AAA")
    (source_dir / "b.txt").write_text("BBB")
    
    full_paths = engine.execute_backup(
        source_dir=str(source_dir),
        destinations=[str(dest_dir)],
        backup_type="full",
        profile_name="dr",
        compression_level=15
    )
    
    # Wait a bit
    time.sleep(1.1)

    # Step 2: Create Incremental 1 (modify b.txt, add c.txt)
    (source_dir / "b.txt").write_text("BBB modified")
    (source_dir / "c.txt").write_text("CCC")
    
    inc1_paths = engine.execute_backup(
        source_dir=str(source_dir),
        destinations=[str(dest_dir)],
        backup_type="incremental",
        profile_name="dr",
        compression_level=15
    )

    # Step 3: Discover restore points
    chains = engine.discover_restore_points(str(dest_dir))
    assert len(chains) == 1
    chain_id = list(chains.keys())[0]
    packages = chains[chain_id]
    
    assert len(packages) == 2
    assert packages[0]["backup_type"] == "full"
    assert packages[1]["backup_type"] == "incremental"

    # Step 4: Run restore up to Incremental 1
    engine.execute_restore(
        target_package_path=inc1_paths[0],
        packages_dir=str(dest_dir),
        destination_dir=str(restore_dir)
    )

    # Verify all restored files are matching the exact state of Inc 1
    assert (restore_dir / "a.txt").read_text() == "AAA"
    assert (restore_dir / "b.txt").read_text() == "BBB modified"
    assert (restore_dir / "c.txt").read_text() == "CCC"
    
    # Verify manifest file is NOT extracted inside the destination target
    assert not os.path.exists(restore_dir / "PONEGLYPH-FILE-MANIFEST.json")
